"""Reference Synchronisation screen: releases, runs, impact reports, trigger.

WHERE THE SYNCHRONISATION ACTUALLY RUNS, and why the trigger has two shapes.

In the cloud the synchronisation is the Cloud Run job estimator-catalogue-sync
(TRD-ARC-006): it runs weekly on a schedule, as the jobs service account, with
the sources bucket mounted read-only — so a new catalogue release is uploaded
to that bucket and the job stages, validates and applies it. This endpoint is
the on-demand trigger, and in the cloud it EXECUTES THAT JOB. It used to run
the synchronisation in process instead, which could not work there twice over:
the API's database user is a member of estimator_app, not estimator_sync, so
the SET ROLE was refused (the gate grants estimator_sync to the jobs user
only — deliberately, TRD-SEC-004); and even with the grant, the process would
have read the Pillar files baked into the image at build time, which never
change, and reported "no change" for ever.

Locally and in CI there is no Cloud Run and no bucket. There the trigger runs
the synchronisation in process on its own connection, as it always has — the
local user may SET ROLE — against handoff/sources. ESTIMATOR_SYNC_JOB being set
is what selects the cloud shape; nothing else differs.

Either way the trigger writes an audit row: who asked for a synchronisation,
when, and which shape ran. The run itself is recorded by the synchronisation
in capref.capability_sync_run, which is what the screen lists.
"""
import logging
import os

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.rows import dict_row

from .. import config
from ..db import current_release_id, get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles
from ..jobs import sync_catalogue

log = logging.getLogger("estimator.sync")
router = APIRouter(tags=["sync"])

ADMIN = GOVERNED


def _sources_dir() -> str:
    default = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "handoff", "sources")
    return os.environ.get("ESTIMATOR_SOURCES_DIR", default)


def _sync_connection():
    conn = psycopg.connect(config.conninfo(), row_factory=dict_row, connect_timeout=10)
    try:
        conn.execute("SET ROLE estimator_sync")
    except Exception:
        conn.close()   # a refused SET ROLE must not leak the connection (QA 2026-10-07)
        raise
    return conn


def execute_cloud_job(job: str) -> str:
    """Start one execution of the job and return the execution's name.

    Cloud Run Admin API v2, with the service's own identity (google-auth's
    default credentials — the metadata server on Cloud Run). No overrides are
    sent: the job runs exactly as its template says, which is what the weekly
    schedule runs too, so the button and the schedule cannot drift apart. The
    permission this needs is run.jobs.run on that one job, granted to the API
    service account in infra/modules/estimator/main.tf.
    """
    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    try:
        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        response = AuthorizedSession(credentials).post(f"https://run.googleapis.com/v2/{job}:run", json={}, timeout=30)
    except Exception as exc:
        # No credentials, no route to the metadata server, a timeout. On Cloud
        # Run the identity is always there, so this is the environment being
        # wrong rather than the request — but a person pressing a button must
        # read what went wrong, not a bare 500, which is what happened before
        # this was caught (merge-gate QA, 2026-09-08).
        log.exception("could not reach Cloud Run to start %s", job)
        raise HTTPException(status_code=502, detail={
            "code": "SYNC_JOB_UNREACHABLE",
            "rule": f"The synchronisation job could not be started: {type(exc).__name__}. "
                    "The service needs its own Google credentials and run.invoker on the job."}) from exc
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail={
            "code": "SYNC_JOB_NOT_STARTED",
            "rule": f"Cloud Run refused to start the synchronisation job ({response.status_code}): "
                    f"{response.text[:300]}"})
    operation = response.json()
    # the long-running operation's metadata is the Execution being created
    return (operation.get("metadata") or {}).get("name") or operation.get("name") or "(execution)"


def _trigger(kind: str, user: User, db) -> dict:
    """Run one of the two synchronisations, wherever this deployment runs them.

    THE KIND IS NOT DECORATIVE ON THIS PATH. ESTIMATOR_SYNC_JOB names the
    catalogue-sync Cloud Run job and nothing else; there is no offering job,
    because the offering synchronisation is a drift REPORT that changes nothing
    (see sync_catalogue.run_offering_sync). Until v1.21.2 this function read the
    job name and dispatched it for either kind, so in the cloud the button
    labelled "Run offering synchronisation" applied a whole catalogue release —
    creating a release, flipping is_current and carrying, staling or retiring
    every bridge row — while the same button locally ran the read-only report.
    The tests exercised the local path, so nothing caught it (PLAN.md §25).

    It cannot simply fall through to the in-process branch either: the sources
    bucket is mounted into the jobs at /gcs/sources and NOT into the service
    (infra/modules/estimator/main.tf), so the report has nothing to read there.
    Refusing says so, rather than doing something else under the same name."""
    job = config.sync_job()
    if job and kind != "capability":
        raise HTTPException(status_code=409, detail={
            "code": "NO_JOB_FOR_THIS_SYNC",
            "rule": "The offering drift report reads the source workbooks, which are mounted "
                    "into the synchronisation job and not into this service. Run it from a "
                    "local checkout, or read the last report on this screen."})
    if job:
        execution = execute_cloud_job(job)
        log.info("sync job started by %s: %s", user.user_id, execution)
        record_audit(db, user.user_id, "SYNC_TRIGGERED", "capref.capability_sync_run", execution,
                     {"kind": kind, "mode": "job", "job": job})
        return {"mode": "job", "kind": kind, "execution": execution, "started_by": user.user_id}

    with _sync_connection() as conn:
        run = (sync_catalogue.run_capability_sync if kind == "capability" else sync_catalogue.run_offering_sync)
        result = run(conn, user.user_id, _sources_dir())
        conn.commit()
    record_audit(db, user.user_id, "SYNC_TRIGGERED", "capref.capability_sync_run",
                 str(result.get("sync_run_id", "")), {"kind": kind, "mode": "in-process", "status": result.get("status")})
    return {"mode": "in-process", "kind": kind, **result}


@router.post("/sync/capability")
def trigger_capability_sync(db=Depends(get_db), user: User = Depends(require_roles(*ADMIN))):
    return _trigger("capability", user, db)


@router.post("/sync/offering")
def trigger_offering_sync(db=Depends(get_db), user: User = Depends(require_roles(*ADMIN))):
    return _trigger("offering", user, db)


@router.get("/sync/runs")
def list_runs(limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
              db=Depends(get_db), user: User = Depends(require_roles(*ADMIN))):
    total = db.execute("SELECT count(*) AS n FROM capref.capability_sync_run").fetchone()["n"]
    capability = db.execute(
        "SELECT sync_run_id, release_id, started_at, finished_at, started_by, status FROM capref.capability_sync_run ORDER BY started_at DESC LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()
    offering = db.execute(
        "SELECT sync_run_id, release_id, started_at, finished_at, started_by, status FROM offref.offering_sync_run ORDER BY started_at DESC LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()
    releases = db.execute(
        """
        SELECT r.release_id, r.release_label, r.loaded_at, r.loaded_by, r.is_current,
               (SELECT count(*) FROM capref.release_source_file f WHERE f.release_id = r.release_id) AS files
          FROM capref.capability_release r ORDER BY r.release_id DESC
        """
    ).fetchall()
    return {"total": total, "limit": limit, "offset": offset, "releases": releases,
            "capability_runs": capability, "offering_runs": offering}


@router.get("/sync/runs/{sync_run_id}")
def get_run(sync_run_id: int, db=Depends(get_db), user: User = Depends(require_roles(*ADMIN))):
    run = db.execute(
        "SELECT * FROM capref.capability_sync_run WHERE sync_run_id = %s", (sync_run_id,)
    ).fetchone()
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "SYNC_RUN_NOT_FOUND", "rule": "No such capability synchronisation run."})
    issues = db.execute(
        "SELECT severity, entity, reference, detail FROM capref.capability_sync_issue WHERE sync_run_id = %s ORDER BY issue_id LIMIT 500",
        (sync_run_id,),
    ).fetchall()
    return {**run, "issues": issues}


@router.get("/sync/sources")
def list_sources(db=Depends(get_db), user: User = Depends(require_roles(*ADMIN))):
    """The Pillar files the job will read, and whether they are the files the
    current release was loaded from. Locally that is the sources directory;
    in the cloud it is the sources bucket the job mounts, listed through the
    storage API with the service's own identity (PLAN.md §18.5 named the blind
    spot: nothing could say whether the bucket held any files at all)."""
    import hashlib
    from pathlib import Path

    rel = current_release_id(db)
    # the seed and the sync record the lineage name with spaces ("Pillar 1
    # Comprehensive Capability Mapping v7.1.xlsx"); the file on disk has
    # underscores — compared under one spelling
    recorded = {r["file_name"].replace("_", " "): r["sha256"] for r in db.execute(
        "SELECT file_name, sha256 FROM capref.release_source_file WHERE release_id = %s", (rel,)).fetchall()}
    lineage = lambda name: name.replace("_", " ")  # noqa: E731
    files = []
    bucket = config.sources_bucket()
    if config.sync_job() and bucket:
        try:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession
            credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/devstorage.read_only"])
            response = AuthorizedSession(credentials).get(
                f"https://storage.googleapis.com/storage/v1/b/{bucket}/o", params={"fields": "items(name,size,updated,md5Hash)"}, timeout=20)
            response.raise_for_status()
            for item in response.json().get("items", []):
                files.append({"name": item["name"], "size": int(item.get("size", 0)), "updated": item.get("updated"),
                              "recorded": lineage(item["name"]) in recorded, "matches_release": None})
            mode = {"mode": "bucket", "bucket": bucket}
        except Exception as exc:  # noqa: BLE001 — reported, not raised: the screen says the bucket could not be read
            mode = {"mode": "bucket", "bucket": bucket, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    else:
        d = Path(_sources_dir())
        for p in sorted(d.glob("*.xlsx")):
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            files.append({"name": p.name, "size": p.stat().st_size, "updated": None,
                          "recorded": lineage(p.name) in recorded, "matches_release": recorded.get(lineage(p.name)) == digest})
        mode = {"mode": "directory", "dir": str(d)}
    pillars = [f for f in files if f["name"].startswith("Pillar_")]
    return {**mode, "release_id": rel, "files": files, "pillar_files": len(pillars),
            "complete": len(pillars) == 4, "recorded_files": sorted(recorded)}
