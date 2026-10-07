"""The Admin Console's own endpoints (PLAN.md §19.3): what an Administrator
opens the console to see, and nothing an estimator's screen needs.

  overview     one row of counts (mapping.v_console_overview) and job health
  health       the checks a person runs when something looks wrong
  environment  the non-secret facts of this deployment
  jobs         the register (govern.job_run) and run-now
  estimates    everyone's estimates, READ-ONLY — the workspace owner's alone
  files        exports and worksheet uploads, with a fresh link — the owner's too
  database     who has a database login, access requests, the query runner and two links
  connector    what the Claude connector exposes and how often it is used

Every endpoint is ADMIN (identity.GOVERNED), except the ones that show
everyone's estimates — estimates and files — which are the workspace owner's
(PLAN.md §28). The query runner is every Administrator's, and withholds
estimate data from one who is not the owner (§29). Every write is audited with
its channel. Nothing here creates a Cloud SQL user or a Terraform change: the
console records, shows and links; the infrastructure applies.
"""
import hashlib
import logging
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from psycopg.rows import tuple_row
from pydantic import AfterValidator, BaseModel, Field

from .. import channel, config, storage
from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_owner, require_roles
from ..jobs import _register as register
from ..mcp import tools as mcp_tools
from .sync import _sources_dir, _sync_connection, execute_cloud_job

log = logging.getLogger("estimator.console")
router = APIRouter(tags=["console"])

ADMINS = GOVERNED
JOB_SCHEDULES = {"catalogue-sync": "weekly, Monday 06:00 UTC", "insight-nightly": "nightly 03:00 UTC",
                 "dataset-snapshot": "monthly, the 1st 04:00 UTC", "scope-item-import": "on demand",
                 "custom-scope-scout": "every night as the last step of insight-nightly; or on demand from here"}
STALE_AFTER_HOURS = {"catalogue-sync": 24 * 8, "insight-nightly": 48, "dataset-snapshot": 24 * 40, "scope-item-import": 6,
                     "custom-scope-scout": 6}


def attention_flags(job_name: str, status: str, started_at, finished_at, now) -> dict:
    """Whether this run is taking too long, and whether the job is late.

    A FUNCTION BECAUSE IT IS THE DECISION, and the decision is what a test
    should be able to state. The first tests written for this called
    `scheduled()` and `describe_schedule()` directly and never touched the field
    they feed, so unwiring either from _job_health broke nothing — which is how
    the `overdue` defect below shipped inside the release that was fixing
    `overdue` (PLAN.md §25.6).

    The two answers run off different clocks and that is the whole substance:
      stale   — THIS RUN has been going too long, so it is measured from
                started_at, and it only means anything while the row is RUNNING.
      overdue — THE JOB has not run when it should have, so it is measured from
                the last COMPLETION. Measuring it from started_at reported a run
                that had just succeeded as overdue, because register.finish
                gives a late completion the original started_at to keep its
                duration honest — and a SUCCEEDED run cannot be acknowledged,
                so the Overview could never be cleared."""
    threshold = STALE_AFTER_HOURS[job_name]
    # a weekday-only schedule (Development and Staging run the nightly 1-5) is not late on
    # Sunday evening: the longest legitimate gap is Friday to Monday (QA 2026-10-07, PLAN.md §41 J3)
    cron = (config.job_schedules().get(job_name) or "").split()
    if len(cron) == 5 and cron[4] in ("1-5", "MON-FRI") and threshold < 80:
        threshold = 80
    age_h = (now - started_at).total_seconds() / 3600
    since_h = (now - (finished_at or started_at)).total_seconds() / 3600
    return {
        "stale": status == "RUNNING" and age_h > threshold / 4,
        "overdue": scheduled(job_name) and since_h > threshold,
    }


def scheduled(job_name: str) -> bool:
    """Does this job run on a schedule in THIS environment?

    scope-item-import never does — it is a person uploading a file. For the
    other three, Terraform's own job_schedules map reaches the container as
    ESTIMATOR_JOB_SCHEDULES, and an empty entry there means the Cloud Scheduler
    job was not created. With nothing configured we fall back to the built-in
    descriptions, which is the behaviour every environment had before."""
    if job_name in ("scope-item-import", "custom-scope-scout"):
        # the scout has no schedule of its own: it runs inside insight-nightly
        # and on demand, so its register rows are never "overdue"
        return False
    configured = config.job_schedules()
    if job_name in configured:
        return bool(configured[job_name].strip())
    return True


def describe_schedule(job_name: str) -> str:
    configured = config.job_schedules()
    if job_name in configured and not configured[job_name].strip():
        return "on demand (no schedule in this environment)"
    if job_name in configured and configured[job_name].strip():
        return configured[job_name].strip()
    return JOB_SCHEDULES[job_name]


def _stated(v: str) -> str:
    if not v or not v.strip():
        raise ValueError("must say something")
    return v.strip()


# ---------------- overview ----------------

def _job_health(db) -> list[dict]:
    """The latest run of each job, and what the console should say about it.

    The ORDER BY carries run_id as well as started_at because the two are not
    always distinct: when a run is answered while it is still going and then
    finishes anyway, register.finish records the late completion as a second row
    carrying the ORIGINAL started_at (so its duration stays honest). Without the
    tie-break the two rows sort arbitrarily and the console would show either
    one. The later row — the one that says what the job actually did — wins."""
    rows = db.execute(
        """
        SELECT DISTINCT ON (job_name) job_name, run_id, started_at, finished_at, status, actor, channel, error,
               acknowledged_at, acknowledged_by, acknowledged_note,
               extract(epoch FROM (coalesce(finished_at, now()) - started_at)) AS seconds
          FROM govern.job_run ORDER BY job_name, started_at DESC, run_id DESC
        """
    ).fetchall()
    latest = {r["job_name"]: r for r in rows}
    # THE SCOUT'S LAST RUN MAY BE THE NIGHTLY'S. The nightly runs the scout as its
    # last step inside its own register row (insight_stats.run_insight_stats), so
    # the scout's own rows only ever come from "Run now" — and the card said
    # NEVER_RUN on an environment where the scout had run every weeknight
    # (PLAN.md §39). The later of the two is the scout's last run; a step is
    # named as one so the card does not claim a run that was never triggered.
    step = db.execute(
        """
        SELECT 'custom-scope-scout' AS job_name, run_id, started_at, finished_at, status, actor, channel, error,
               acknowledged_at, acknowledged_by, acknowledged_note,
               extract(epoch FROM (coalesce(finished_at, now()) - started_at)) AS seconds
          FROM govern.job_run
         WHERE job_name = 'insight-nightly' AND summary ? 'custom_scope_scout'
         ORDER BY started_at DESC, run_id DESC LIMIT 1
        """
    ).fetchone()
    as_step_of: dict[str, str] = {}
    own = latest.get("custom-scope-scout")
    if step is not None and (own is None or (step["started_at"], step["run_id"]) > (own["started_at"], own["run_id"])):
        latest["custom-scope-scout"] = step
        as_step_of["custom-scope-scout"] = "insight-nightly"
    out = []
    now = datetime.now(timezone.utc)
    for name in register.JOBS:
        # THE DATASET SNAPSHOT IS NOT THE CONSOLE'S TO RUN (product owner,
        # 2026-10-05, PLAN.md §29), so it is only shown where it runs on its
        # own: Production's monthly schedule. Where Terraform gives it no
        # schedule (Development), it is a card for a job that can never run.
        if name == "dataset-snapshot" and not scheduled(name):
            continue
        r = latest.get(name)
        if r is None:
            out.append({"job_name": name, "schedule": describe_schedule(name), "status": "NEVER_RUN", "last_run": None})
            continue
        flags = attention_flags(name, r["status"], r["started_at"], r["finished_at"], now)
        # STALE MEASURES FROM THE START, OVERDUE FROM THE FINISH, and the two are
        # not the same clock. "This run has been going too long" is about
        # started_at. "This job has not run when it should have" is about when
        # it last COMPLETED — and using started_at for both meant a run that had
        # just finished successfully could be announced as overdue, because
        # register.finish records a late completion with the ORIGINAL started_at
        # so its duration stays honest. A SUCCEEDED run cannot be acknowledged
        # (migration 0012), so that was a permanent attention item: the very
        # defect the `scheduled()` change beside it was written to remove, put
        # back by the other half of the same release (PLAN.md §25.6).
        stale = flags["stale"]
        out.append({"job_name": name, "schedule": describe_schedule(name),
                    "status": "STALE_RUNNING" if stale else r["status"],
                    "last_run": {**{k: r[k] for k in ("run_id", "started_at", "finished_at", "actor", "channel", "error", "seconds")},
                                 "as_step_of": as_step_of.get(name)},
                    # an answered failure keeps its status — the register stays
                    # truthful — and stops asking for attention (PLAN.md §23)
                    "acknowledged": None if r["acknowledged_at"] is None else {
                        "at": r["acknowledged_at"], "by": r["acknowledged_by"], "note": r["acknowledged_note"]},
                    # A JOB WITH NO SCHEDULE IS NEVER OVERDUE. Terraform takes
                    # "" for exactly that (infra variables.tf, job_schedules)
                    # and the console had no way to know — so a job whose
                    # schedule was removed, or that was only ever run on demand,
                    # pinned the Overview and the rail badge for good. It could
                    # not be answered either: acknowledge_job_run refuses
                    # anything that is not FAILED, and migration 0012 enforces
                    # that in the database. It is the same shape of defect 0012
                    # fixed, for the other half of the attention list
                    # (PLAN.md §25).
                    "overdue": flags["overdue"]})
    return out


@router.get("/admin/overview")
def overview(db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    # two views, one row: the catalogue side's counts (mapping.v_console_overview,
    # which the offering layer never touches) and the offering layer's own
    # (offering.v_overview), merged here (PLAN.md §33.4)
    counts = {**db.execute("SELECT * FROM mapping.v_console_overview").fetchone(),
              **db.execute("SELECT * FROM offering.v_overview").fetchone()}
    jobs = _job_health(db)
    attention = []
    for j in jobs:
        if j.get("acknowledged"):
            continue  # a person answered this run; it is on the record, not in the way
        if j["status"] in ("FAILED", "STALE_RUNNING"):
            attention.append({"kind": "job", "what": f"{j['job_name']} {j['status'].lower().replace('_', ' ')}",
                              "to": "/admin/jobs"})
        elif j.get("overdue"):
            attention.append({"kind": "job", "what": f"{j['job_name']} has not run on its schedule", "to": "/admin/jobs"})
    if counts["imports_staged"]:
        attention.append({"kind": "import", "what": f"{counts['imports_staged']} import(s) staged and not committed",
                          "to": "/admin/scope-items/import"})
    if counts["db_access_requests_open"]:
        attention.append({"kind": "access", "what": f"{counts['db_access_requests_open']} database access request(s) open",
                          "to": "/admin/database/access"})
    pending = (counts["platform_links_pending"] + counts["group_links_pending"] + counts["item_links_pending"]
               + counts["classifications_pending"] + counts["offering_exceptions_pending"])
    if pending:
        attention.append({"kind": "review", "what": f"{pending} linkage row(s) awaiting a decision", "to": "/admin/capability"})
    if counts["candidates_awaiting_review"]:
        attention.append({"kind": "candidates", "what": f"{counts['candidates_awaiting_review']} candidate(s) awaiting review",
                          "to": "/admin/candidates"})
    if counts["scouted_candidates_awaiting_review"]:
        attention.append({"kind": "scout", "what": f"{counts['scouted_candidates_awaiting_review']} scouted candidate(s) awaiting review — the same custom scope in five or more estimates",
                          "to": "/admin/candidates?scouted=true"})
    if counts["offering_links_pending"]:
        attention.append({"kind": "offering", "what": f"{counts['offering_links_pending']} offering decision(s) awaiting approval",
                          "to": "/admin/offering?state=PROPOSED"})
    if counts["offering_links_unconfirmed"]:
        attention.append({"kind": "offering", "what": f"{counts['offering_links_unconfirmed']} automatic offering decision(s) not yet confirmed by a person",
                          "to": "/admin/offering?state=UNCONFIRMED"})
    if counts.get("offering_rulings_pending"):
        attention.append({"kind": "offering", "what": f"{counts['offering_rulings_pending']} business ruling(s) on the offering mapping awaiting a decision ({counts['offering_rows_pending_ruling']} rows)",
                          "to": "/admin/offering?state=PENDING_RULING"})
    if counts.get("offering_reference_changes_pending"):
        attention.append({"kind": "offering", "what": f"{counts['offering_reference_changes_pending']} later-reference proposal(s) against reviewed offering decisions",
                          "to": "/admin/offering?panel=reference-changes"})
    if counts.get("offering_integrity_violations"):
        attention.append({"kind": "offering", "what": f"{counts['offering_integrity_violations']} integrity violation(s) in the offering layer — the gate every save checks must be empty",
                          "to": "/admin/data-quality?view=v_integrity_violations"})
    if counts.get("items_without_offering_link"):
        attention.append({"kind": "offering", "what": f"{counts['items_without_offering_link']} published item(s) with no offering decision — the linker could not place them; a person decides",
                          "to": "/admin/data-quality?view=v_dq_items_without_decision"})
    if counts.get("offering_line_sync_violations"):
        attention.append({"kind": "offering", "what": f"{counts['offering_line_sync_violations']} estimate line(s) disagree with the rails for their Scope Item — the deploy-time repair should have cleared this (PLAN.md §43)",
                          "to": "/admin/data-quality?view=v_line_sync_violations"})
    if counts.get("offering_delivery_service_disagreements"):
        attention.append({"kind": "offering", "what": f"{counts['offering_delivery_service_disagreements']} item(s) a delivery service on one rail only — decide each on its own screen so both rails say the same",
                          "to": "/admin/offering?panel=disagreement"})
    if counts.get("offering_gap_estimate_lines"):
        attention.append({"kind": "offering", "what": f"{counts['offering_gap_estimate_lines']} estimate line(s) in live revisions resolve to a gap cluster — work no productised offering covers",
                          "to": "/admin/offering?panel=gaps"})
    if counts.get("offering_companion_proposals_pending"):
        attention.append({"kind": "offering", "what": f"{counts['offering_companion_proposals_pending']} companion link proposal(s) awaiting a decision",
                          "to": "/admin/offering?panel=companions"})
    return {"counts": counts, "jobs": jobs, "attention": attention,
            "version": config.version(), "environment": config.env(),
            "release": {"id": counts["current_release_id"], "label": counts["current_release_label"]},
            "instance": config.cloudsql_instance()}


# ---------------- health ----------------

def _auth_mode_report() -> tuple[str, bool, str | None]:
    """The configured identity mode, whether the connector can actually be used
    with it, and the reason it cannot — without raising.

    Two screens read this and neither should go down over one bad setting: the
    Health screen turns the reason into a red row, and the Environment and
    Connector screens show it as text. `usable` is not simply "oauth or stub"
    any more: the stub believes an unverified header, so identity._asserted_email
    refuses it outside ESTIMATOR_ENV=local, and reporting it as usable there was
    a green tick over an authentication bypass (PLAN.md §25)."""
    try:
        mode = config.auth_mode()
    except config.ConfigurationError as exc:
        return "invalid", False, str(exc)
    if mode == "oauth":
        return mode, True, None
    if mode == "stub":
        if config.env() == "local":
            return mode, True, None
        return mode, False, ("the development identity stub is refused outside "
                             f"ESTIMATOR_ENV=local (this is {config.env()})")
    return mode, False, f"the connector needs oauth; this deployment is on {mode}"


def _check(name: str, fn, db=None) -> dict:
    """One check, in its own savepoint when it touches the database, so a
    failing check reports itself and leaves the next one a live transaction."""
    try:
        if db is not None:
            with db.transaction():
                detail = fn()
        else:
            detail = fn()
        return {"check": name, "ok": True, "detail": detail}
    except Exception as exc:  # noqa: BLE001 — a failed check is the answer, not a fault
        return {"check": name, "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:300]}"}


@router.get("/admin/health")
def health(request: Request, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    def database():
        row = db.execute("SELECT current_user AS who, version() AS v, now() AS at").fetchone()
        return {"role": row["who"], "server": row["v"].split(",")[0], "at": row["at"]}

    def migrations():
        applied = {r["filename"]: r["sha256"] for r in db.execute("SELECT filename, sha256 FROM public.schema_migrations").fetchall()}
        on_disk = {}
        for p in sorted(Path(config.migrations_dir()).glob("*.sql")):
            on_disk[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
        missing = [f for f in on_disk if f not in applied]
        drift = [f for f in on_disk if f in applied and applied[f] != on_disk[f]]
        unknown = [f for f in applied if f not in on_disk]
        if missing or drift:
            raise RuntimeError(f"not applied: {missing}; drifted: {drift}")
        return {"applied": len(applied), "on_disk": len(on_disk), "ledger_only": unknown}

    def storage_dir():
        probe = storage.save(b"probe", "health", "probe.txt")
        try:
            data = storage.load(probe)
        finally:
            # without the finally a failed read leaves one probe file behind
            # per failed health check, in the directory the check is about
            Path(probe.removeprefix("file://")).unlink(missing_ok=True)
        return {"dir": os.environ.get("ESTIMATOR_STORAGE_DIR", "build/storage"), "writable": data == b"probe"}

    def sources():
        if config.sync_job():
            return {"mode": "job", "job": config.sync_job(), "bucket": config.sources_bucket()}
        d = Path(_sources_dir())
        files = sorted(p.name for p in d.glob("Pillar_*_Comprehensive_Capability_Mapping_v*.xlsx"))
        if len(files) != 4:
            raise RuntimeError(f"expected four Pillar files in {d}, found {files}")
        return {"mode": "in-process", "dir": str(d), "files": files}

    def release():
        row = db.execute("SELECT release_id, release_label FROM capref.capability_release WHERE is_current").fetchone()
        if row is None:
            raise RuntimeError("no current catalogue release")
        return dict(row)

    def version():
        v = config.version()
        if v == "unknown":
            raise RuntimeError("VERSION file not found in the image")
        return v

    def connector():
        mode, usable, why = _auth_mode_report()
        if mode == "invalid":
            raise RuntimeError(why)          # a red row: the setting is not a mode at all
        return {"public_url": config.public_url(), "session_secret_set": bool(config.session_secret()),
                "auth_mode": mode, "usable": usable, "unusable_because": why}

    checks = [_check("database", database, db), _check("migrations", migrations, db), _check("storage", storage_dir),
              _check("sources", sources), _check("release", release, db), _check("version", version),
              _check("connector", connector)]
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "checked_at": datetime.now(timezone.utc)}


@router.get("/admin/environment")
def environment(user: User = Depends(require_roles(*ADMINS))):
    """The non-secret facts. No secret value is ever returned — only whether it is set."""
    instance = config.cloudsql_instance()
    parts = instance.split(":") if instance else []
    return {
        "environment": config.env(), "version": config.version(), "auth_mode": _auth_mode_report()[0],
        "public_url": config.public_url(), "gcp_project": config.gcp_project() or (parts[0] if len(parts) == 3 else None),
        "cloudsql_connection_name": instance,
        "cloudsql_instance": parts[2] if len(parts) == 3 else None,
        "cloudsql_region": parts[1] if len(parts) == 3 else None,
        "storage_dir": os.environ.get("ESTIMATOR_STORAGE_DIR"),
        "sources_dir": None if config.sync_job() else _sources_dir(),
        "sources_bucket": config.sources_bucket(),
        "jobs": {"catalogue-sync": config.sync_job(), "insight-nightly": config.insight_job(),
                 "dataset-snapshot": config.snapshot_job(), "custom-scope-scout": config.scout_job()},
        "secrets_set": {"session_secret": bool(config.session_secret()),
                        "oauth_client": bool(config.oauth_client_id()),
                        "download_secret": bool(os.environ.get("ESTIMATOR_DOWNLOAD_SECRET"))},
        "owner_email": config.owner_email(),
        "db_role": config.db_role(),
    }


# ---------------- jobs ----------------

@router.get("/admin/jobs")
def list_jobs(job_name: str | None = None, status: str | None = None,
              limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
              db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    params = {"j": job_name, "s": status, "limit": limit, "offset": offset}
    where = "WHERE (%(j)s::text IS NULL OR job_name = %(j)s) AND (%(s)s::text IS NULL OR status = %(s)s)"
    total = db.execute(f"SELECT count(*) AS n FROM govern.job_run {where}", params).fetchone()["n"]  # noqa: S608
    rows = db.execute(
        f"""SELECT run_id, job_name, started_at, finished_at, status, actor, channel, error,
                   acknowledged_at, acknowledged_by, acknowledged_note,
                   extract(epoch FROM (coalesce(finished_at, now()) - started_at)) AS seconds
              FROM govern.job_run {where} ORDER BY started_at DESC LIMIT %(limit)s OFFSET %(offset)s""",  # noqa: S608
        params).fetchall()
    return {"total": total, "limit": limit, "offset": offset, "runs": rows, "health": _job_health(db)}


@router.get("/admin/jobs/{run_id}")
def get_job(run_id: int, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    row = db.execute("SELECT * FROM govern.job_run WHERE run_id = %s", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "RUN_NOT_FOUND", "rule": "No such job run."})
    return row


class AcknowledgeBody(BaseModel):
    # the same shape as the override reason below: a blank one is a 422, not a
    # 500, and the refusal reads as the rule it broke
    note: Annotated[str, AfterValidator(_stated)]


@router.post("/admin/jobs/runs/{run_id}/acknowledge")
def acknowledge_job_run(run_id: int, body: AcknowledgeBody,
                        db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Answer a failed run, with a reason (PLAN.md §23).

    The Overview flags a job while its latest run failed, and for a job with no
    schedule nothing could ever supersede that run — so one failed import asked
    for attention for good. Ageing it out would have been cheaper and wrong:
    govern.job_run exists so a dead job is flagged rather than passing in
    silence, and a failure that goes quiet on a timer is that silence.

    So a person answers it. The run keeps its status and its error, leaves the
    attention list, stays in this screen marked with who and when and why, and
    the act is in the audit ledger. An hours override without a reason is
    rejected; a silenced failure without a reason is rejected for the same
    reason.

    A run still honestly RUNNING is closed by this statement rather than by a
    background reaper: nothing invents a finished_at the system never saw."""
    note = body.note
    row = db.execute(
        "SELECT run_id, job_name, status, acknowledged_at FROM govern.job_run WHERE run_id = %s", (run_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "RUN_NOT_FOUND", "rule": "No such job run."})
    if row["acknowledged_at"] is not None:
        raise HTTPException(status_code=409, detail={
            "code": "ALREADY_ACKNOWLEDGED", "rule": "This run has already been answered."})
    if row["status"] == "SUCCEEDED":
        raise HTTPException(status_code=409, detail={
            "code": "NOTHING_TO_ANSWER", "rule": "That run succeeded. Only a failure can be answered."})

    # RUNNING becomes FAILED in the same statement: answering an abandoned run
    # is what closes it, and the error says so rather than pretending it ended.
    updated = db.execute(
        """
        UPDATE govern.job_run
           SET status            = 'FAILED',
               finished_at       = coalesce(finished_at, now()),
               error             = coalesce(error, 'abandoned: no finish was recorded'),
               acknowledged_at   = now(),
               acknowledged_by   = %s,
               acknowledged_note = %s
         WHERE run_id = %s AND status <> 'SUCCEEDED' AND acknowledged_at IS NULL
        RETURNING run_id, job_name, status, finished_at, error,
                  acknowledged_at, acknowledged_by, acknowledged_note
        """,
        (user.user_id, note, run_id),
    ).fetchone()
    if updated is None:
        # the job finished, or someone else answered, between the read above and this write
        raise HTTPException(status_code=409, detail={
            "code": "RUN_CHANGED", "rule": "This run finished or was answered a moment ago; read it again before answering."})
    record_audit(db, user.user_id, "ACKNOWLEDGE_JOB_FAILURE", "govern.job_run", str(run_id),
                 {"job": updated["job_name"], "was": row["status"], "note": note})
    return updated


@router.post("/admin/jobs/{job_name}/run", status_code=202)
def run_job(job_name: str, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Run the nightly statistics now — a Cloud Run job in the cloud, in
    process locally and in CI. The catalogue sync keeps its own trigger
    (/api/sync/capability); a spreadsheet import is not a job to run.

    The dataset snapshot is no longer run from here (product owner,
    2026-10-05, PLAN.md §29). Only Production forms the dataset (TRD-INT-014),
    so everywhere else the button could only ever refuse; Production's monthly
    schedule takes it, and nothing in the application needs it on demand."""
    if job_name == "custom-scope-scout":
        return _run_scout_now(db, user)
    if job_name != "insight-nightly":
        raise HTTPException(status_code=404, detail={
            "code": "NOT_RUNNABLE_HERE",
            "rule": "Only the nightly statistics run from here. The catalogue synchronisation runs from "
                    "Reference Synchronisation, imports run when committed, and the dataset snapshot runs on "
                    "Production's own schedule."})
    cloud = config.insight_job()
    if cloud:
        execution = execute_cloud_job(cloud)
        record_audit(db, user.user_id, "RUN_JOB", "govern.job_run", execution, {"job": job_name, "mode": "job"})
        return {"mode": "job", "job_name": job_name, "execution": execution}
    from ..jobs import insight_stats

    with _jobs_connection(job_name) as conn:
        conn.commit()
        # SETTLED BEFORE A RUN EXISTS. Taking the lock inside `recorded` meant a
        # refusal was written to the register as a FAILURE and answered 500 —
        # and the loser always has the later started_at, so that row won the
        # console's DISTINCT ON and reported the job as failed while the run
        # that held the lock succeeded (PLAN.md §25.6).
        if not insight_stats.try_lock(conn):
            raise HTTPException(status_code=409, detail={
                "code": "ANOTHER_RUN_IN_PROGRESS",
                "rule": "insight-nightly is already running. Wait for it to finish rather than "
                        "starting a second one; two at once duplicate the Steward's queue."})
        try:
            with register.recorded(conn, job_name, user.user_id, channel.current()) as run:
                run["summary"] = insight_stats.run_insight_stats(conn, holds_lock=True)
                run_id = run["run_id"]
                summary = run["summary"]
        finally:
            insight_stats.release_lock(conn)
    record_audit(db, user.user_id, "RUN_JOB", "govern.job_run", run_id, {"job": job_name, "mode": "in-process"})
    return {"mode": "in-process", "job_name": job_name, "run_id": run_id, "summary": summary}


def _jobs_connection(job_name: str):
    """The jobs connection for an in-process run, or a readable refusal.

    THE IN-PROCESS PATH IS LOCAL AND CI ONLY. `_sync_connection` does
    SET ROLE estimator_sync, and in the cloud the API's database user is a
    member of estimator_app alone (the gate grants estimator_sync to the jobs
    user only, TRD-SEC-004) — so the console's "Run now" for the scout answered
    500 "permission denied to set role" on Development from v1.26.0 to v1.31.0,
    while the tests, which connect as a superuser, passed (PLAN.md §39). The
    cloud shape is a Cloud Run job of its own, selected by ESTIMATOR_SCOUT_JOB
    exactly as ESTIMATOR_INSIGHT_JOB selects the nightly's; this refusal is
    what a person reads if an environment has neither."""
    try:
        return _sync_connection()
    except psycopg.errors.InsufficientPrivilege as exc:
        raise HTTPException(status_code=503, detail={
            "code": "JOB_NOT_RUNNABLE_IN_PROCESS",
            "rule": f"{job_name} cannot run inside the API here: its database user may not act as estimator_sync. "
                    "In the cloud the job runs as a Cloud Run job; this environment has none configured "
                    f"({'ESTIMATOR_SCOUT_JOB' if job_name == 'custom-scope-scout' else 'ESTIMATOR_INSIGHT_JOB'} is unset)."}) from exc


def _run_scout_now(db, user: User):
    """The custom-scope scout on demand (PLAN.md §31.3.4, §39): a Cloud Run job
    of its own in the cloud (app.jobs.custom_scope_scout, which takes the
    nightly's lock and writes its own register row); in process locally and in
    CI, on the jobs connection, under insight-nightly's lock — the two must not
    overlap because the nightly runs the scout as its last step."""
    from ..jobs import custom_scope_scout, insight_stats

    cloud = config.scout_job()
    if cloud:
        execution = execute_cloud_job(cloud)
        record_audit(db, user.user_id, "RUN_JOB", "govern.job_run", execution, {"job": custom_scope_scout.JOB_NAME, "mode": "job"})
        return {"mode": "job", "job_name": custom_scope_scout.JOB_NAME, "execution": execution}
    with _jobs_connection(custom_scope_scout.JOB_NAME) as conn:
        conn.commit()
        if not insight_stats.try_lock(conn):
            raise HTTPException(status_code=409, detail={
                "code": "ANOTHER_RUN_IN_PROGRESS",
                "rule": "insight-nightly or the custom-scope scout is already running. Wait for it to finish "
                        "rather than starting a second one; two at once would propose the same cluster twice."})
        try:
            with register.recorded(conn, custom_scope_scout.JOB_NAME, user.user_id, channel.current()) as run:
                run["summary"] = custom_scope_scout.run_scout(conn, actor=custom_scope_scout.ACTOR)
                run_id = run["run_id"]
                summary = run["summary"]
        finally:
            insight_stats.release_lock(conn)
    record_audit(db, user.user_id, "RUN_JOB", "govern.job_run", run_id, {"job": custom_scope_scout.JOB_NAME, "mode": "in-process"})
    return {"mode": "in-process", "job_name": custom_scope_scout.JOB_NAME, "run_id": run_id, "summary": summary}


# ---------------- estimates (read-only, the workspace owner's) ----------------
#
# EVERYONE'S ESTIMATES ARE THE WORKSPACE OWNER'S TO READ, AND ONLY HERE. Until
# v1.23.0 every Administrator could read them — here, in My estimates and by
# address. The product owner narrowed that (2026-09-30, PLAN.md §28): an
# Administrator runs the catalogue, the linkage and the jobs, and sees their own
# estimates like anyone else; the one account named by ESTIMATOR_OWNER_EMAIL
# reads everyone's, in this console and nowhere else. The estimate endpoints
# (modules/estimates) serve an estimate to its builder alone, so the owner reads
# other people's through admin_estimate below rather than through the workspace.

@router.get("/admin/estimates")
def list_all_estimates(q: str | None = None, owner: str | None = None, status: str | None = None,
                       include_archived: bool = True,
                       limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                       db=Depends(get_db), user: User = Depends(require_owner)):
    """Everyone's estimates, to read — the workspace owner's view (PLAN.md §28).
    Nothing here changes, archives, deletes or reassigns one."""
    like = f"%{(q or '').strip().lower()}%" if (q or "").strip() else None
    params = {"like": like, "owner": owner, "status": status, "archived": include_archived, "limit": limit, "offset": offset}
    where = """
         WHERE (%(like)s::text IS NULL OR lower(e.estimate_name) LIKE %(like)s OR lower(coalesce(e.client_name, '')) LIKE %(like)s
                OR lower(e.owner_user_id) LIKE %(like)s)
           AND (%(owner)s::text IS NULL OR e.owner_user_id = %(owner)s)
           AND (%(status)s::text IS NULL OR e.status = %(status)s)
           AND (%(archived)s OR e.status <> 'ARCHIVED')
    """
    total = db.execute(f"SELECT count(*) AS n FROM estimate.estimate e {where}", params).fetchone()["n"]  # noqa: S608
    rows = db.execute(
        f"""
        SELECT e.estimate_id, e.estimate_name, e.client_name, e.owner_user_id, e.status, e.created_at, e.updated_at,
               r.revision_id AS latest_revision_id, r.revision_no AS latest_revision_no, r.status AS latest_revision_status,
               (SELECT count(*) FROM estimate.estimate_line l WHERE l.revision_id = r.revision_id) AS line_count,
               (SELECT count(*) FROM estimate.estimate_revision x WHERE x.estimate_id = e.estimate_id) AS revisions,
               (SELECT c.scope_hours FROM estimate.calculation_run cr JOIN estimate.calculation_result c ON c.run_id = cr.run_id
                 WHERE cr.revision_id = r.revision_id ORDER BY cr.run_at DESC LIMIT 1) AS scope_hours,
               (SELECT max(cr.run_at) FROM estimate.calculation_run cr WHERE cr.revision_id = r.revision_id) AS last_calculated_at,
               (SELECT count(*) FROM estimate.export_job x JOIN estimate.estimate_revision xr ON xr.revision_id = x.revision_id
                 WHERE xr.estimate_id = e.estimate_id) AS exports
          FROM estimate.estimate e
          JOIN LATERAL (SELECT * FROM estimate.estimate_revision x WHERE x.estimate_id = e.estimate_id ORDER BY x.revision_no DESC LIMIT 1) r ON true
          {where}
         ORDER BY e.updated_at DESC
         LIMIT %(limit)s OFFSET %(offset)s
        """,  # noqa: S608 — fixed fragment, bound values
        params,
    ).fetchall()
    owners = db.execute("SELECT owner_user_id AS owner, count(*) AS n FROM estimate.estimate GROUP BY 1 ORDER BY 1").fetchall()
    return {"total": total, "limit": limit, "offset": offset, "estimates": rows, "owners": owners, "read_only": True}


@router.get("/admin/estimates/{estimate_id}")
def admin_estimate(estimate_id: UUID, db=Depends(get_db), user: User = Depends(require_owner)):
    """One estimate, read in full by the workspace owner: its revisions, and the
    latest revision's lines as they were snapshotted. Read-only by construction —
    this is a GET, and nothing in this module writes an estimate.

    It exists so that reading someone else's estimate never goes through the
    workspace, whose endpoints serve an estimate to its builder alone."""
    est = db.execute("SELECT * FROM estimate.estimate WHERE estimate_id = %s", (estimate_id,)).fetchone()
    if est is None:
        raise HTTPException(status_code=404, detail={"code": "ESTIMATE_NOT_FOUND", "rule": "No such estimate."})
    revisions = db.execute(
        """SELECT r.revision_id, r.revision_no, r.status, r.created_at, r.overall_complexity, r.overall_size,
                  r.risk_level, r.new_logo, r.delivery_location,
                  (SELECT c.scope_hours FROM estimate.calculation_run cr JOIN estimate.calculation_result c ON c.run_id = cr.run_id
                    WHERE cr.revision_id = r.revision_id ORDER BY cr.run_at DESC LIMIT 1) AS scope_hours
             FROM estimate.estimate_revision r WHERE r.estimate_id = %s ORDER BY r.revision_no DESC""",
        (estimate_id,)).fetchall()
    lines = []
    if revisions:
        lines = db.execute(
            """SELECT line_id, line_no, line_kind, si_id, snap_platform, snap_group, snap_template_name, snap_role,
                      snap_estimating_factor, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
                      selected_complexity, quantity, adjusted_hours, adjustment_reason, resolved_hours
                 FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no""",
            (revisions[0]["revision_id"],)).fetchall()
    record_audit(db, user.user_id, "READ_ESTIMATE_AS_OWNER", "estimate.estimate", estimate_id,
                 {"owner": est["owner_user_id"]})
    return {**est, "revisions": revisions, "latest_lines": lines, "read_only": True}


# ---------------- files ----------------

@router.get("/admin/files/exports")
def list_exports(limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                 db=Depends(get_db), user: User = Depends(require_owner)):
    # every export names its estimate, its client and its owner, and a link can
    # be re-minted from here: everyone's estimates, so the owner's (PLAN.md §28)
    total = db.execute("SELECT count(*) AS n FROM estimate.export_job").fetchone()["n"]
    rows = db.execute(
        """
        SELECT x.export_id, x.revision_id, x.run_id, x.format, x.status, x.created_by, x.created_at,
               r.revision_no, e.estimate_id, e.estimate_name, e.client_name, e.owner_user_id
          FROM estimate.export_job x
          JOIN estimate.estimate_revision r ON r.revision_id = x.revision_id
          JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
         ORDER BY x.created_at DESC LIMIT %s OFFSET %s
        """, (limit, offset)).fetchall()
    return {"total": total, "limit": limit, "offset": offset, "exports": rows}


@router.post("/admin/files/exports/{export_id}/link")
def reissue_export_link(export_id: UUID, db=Depends(get_db), user: User = Depends(require_owner)):
    job = db.execute("SELECT export_id, status, storage_uri FROM estimate.export_job WHERE export_id = %s", (export_id,)).fetchone()
    if job is None or job["status"] != "DONE" or not job["storage_uri"]:
        raise HTTPException(status_code=404, detail={"code": "EXPORT_NOT_FOUND", "rule": "No such completed export."})
    token = storage.sign_download(str(export_id))
    record_audit(db, user.user_id, "REISSUE_EXPORT_LINK", "estimate.export_job", export_id)
    return {"export_id": export_id, "download_url": f"/api/exports/{export_id}/file?token={token}", "expires_in_seconds": 600}


@router.get("/admin/files/imports")
def list_sdw_imports(limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                     db=Depends(get_db), user: User = Depends(require_owner)):
    # worksheet uploads name the estimate they went into: the owner's (PLAN.md §28)
    total = db.execute("SELECT count(*) AS n FROM estimate.import_job").fetchone()["n"]
    rows = db.execute(
        """
        SELECT i.import_id, i.revision_id, i.file_name, i.file_checksum, i.sheet_name, i.status,
               i.matched_count, i.unmatched_count, i.created_by, i.created_at,
               r.revision_no, e.estimate_id, e.estimate_name, e.owner_user_id
          FROM estimate.import_job i
          LEFT JOIN estimate.estimate_revision r ON r.revision_id = i.revision_id
          LEFT JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
         ORDER BY i.created_at DESC LIMIT %s OFFSET %s
        """, (limit, offset)).fetchall()
    return {"total": total, "limit": limit, "offset": offset, "imports": rows}


# ---------------- database access ----------------

DB_LEVELS = {"READ": "estimator_readonly", "READ_WRITE": "estimator_superuser"}


@router.get("/admin/database/users")
def database_users(db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Who can log in to the database and what they are a member of, as the
    database itself sees it (pg_roles carries no password). Cloud SQL IAM users
    are login roles named after the address; the application's own roles are
    listed too, so the picture is complete."""
    rows = db.execute(
        """
        SELECT r.rolname AS role_name, r.rolcanlogin AS can_login,
               coalesce(array_agg(m.rolname ORDER BY m.rolname) FILTER (WHERE m.rolname IS NOT NULL), '{}') AS member_of
          FROM pg_roles r
          LEFT JOIN pg_auth_members am ON am.member = r.oid
          LEFT JOIN pg_roles m ON m.oid = am.roleid
         WHERE r.rolname NOT LIKE 'pg\\_%%' AND r.rolname NOT IN ('cloudsqladmin', 'cloudsqlsuperuser', 'cloudsqlagent',
               'cloudsqlimportexport', 'cloudsqlreplica', 'cloudsqliamuser', 'cloudsqliamserviceaccount')
         GROUP BY r.rolname, r.rolcanlogin
         ORDER BY r.rolcanlogin DESC, r.rolname
        """
    ).fetchall()
    people = [r for r in rows if r["can_login"] and "@" in r["role_name"]]
    for p in people:
        p["access_level"] = ("READ_WRITE" if "estimator_superuser" in p["member_of"]
                             else "READ" if "estimator_readonly" in p["member_of"] else None)
    return {"people": people, "roles": [r for r in rows if not r["can_login"]],
            "service_logins": [r for r in rows if r["can_login"] and "@" not in r["role_name"]],
            "levels": DB_LEVELS}


class AccessRequestBody(BaseModel):
    email: str
    access_level: str = Field(pattern="^(READ|READ_WRITE)$")
    action: str = Field("GRANT", pattern="^(GRANT|REVOKE)$")
    reason: Annotated[str, AfterValidator(_stated)]


class AccessStatusBody(BaseModel):
    status: str = Field(pattern="^(APPLIED|DECLINED)$")
    note: str | None = None


def _fulfilment(email: str, level: str, action: str) -> dict:
    role = DB_LEVELS[level]
    instance = config.cloudsql_instance()
    parts = instance.split(":") if instance else []
    project = config.gcp_project() or (parts[0] if len(parts) == 3 else "<project>")
    inst = parts[2] if len(parts) == 3 else "estimator-<environment>"
    region = parts[1] if len(parts) == 3 else "us-central1"
    tf_key = email
    terraform = (f'  "{tf_key}" = {{ level = "{level}" }}' if action == "GRANT"
                 else f'  # remove the "{tf_key}" entry')
    return {
        "database_role": role,
        "terraform": {
            "file": f"infra/{config.env() if config.env() in ('development', 'staging', 'production') else 'development'}/main.tf",
            "variable": "database_users",
            "entry": terraform,
            "apply": f"cd infra/{config.env() if config.env() in ('development', 'staging', 'production') else 'development'} && terraform apply",
        },
        "gcloud": [
            (f"gcloud sql users create {email} --instance={inst} --type=cloud_iam_user --project={project}"
             if action == "GRANT" else
             f"gcloud sql users delete {email} --instance={inst} --project={project}"),
            f"gcloud projects add-iam-policy-binding {project} --member=user:{email} --role=roles/cloudsql.client",
            f"gcloud projects add-iam-policy-binding {project} --member=user:{email} --role=roles/cloudsql.instanceUser",
            (f"gcloud run jobs execute estimator-db-gate --region={region} --project={project} "
             f"--args=^~^psql~-v~ON_ERROR_STOP=1~-c~'GRANT {role} TO \"{email}\"'"
             if action == "GRANT" else
             f"gcloud run jobs execute estimator-db-gate --region={region} --project={project} "
             f"--args=^~^psql~-v~ON_ERROR_STOP=1~-c~'REVOKE {role} FROM \"{email}\"'"),
        ],
        "local": [f'psql -h localhost -U postgres -d estimator -c \'{"GRANT" if action == "GRANT" else "REVOKE"} {role} {"TO" if action == "GRANT" else "FROM"} "{email}"\''],
    }


@router.get("/admin/database/access-requests")
def list_access_requests(status: str | None = None, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                         db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    params = {"s": status, "limit": limit, "offset": offset}
    where = "WHERE (%(s)s::text IS NULL OR status = %(s)s)"
    total = db.execute(f"SELECT count(*) AS n FROM auth.db_access_request {where}", params).fetchone()["n"]  # noqa: S608
    rows = db.execute(f"SELECT * FROM auth.db_access_request {where} ORDER BY requested_at DESC LIMIT %(limit)s OFFSET %(offset)s", params).fetchall()  # noqa: S608
    for r in rows:
        r["fulfilment"] = _fulfilment(r["email"], r["access_level"], r["action"])
    return {"total": total, "limit": limit, "offset": offset, "requests": rows}


@router.post("/admin/database/access-requests", status_code=201)
def create_access_request(body: AccessRequestBody, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    email = body.email.strip().lower()
    if not email.endswith("@zennify.com"):
        raise HTTPException(status_code=422, detail={
            "code": "EMAIL_NOT_ZENNIFY", "rule": "Database access is for Zennify accounts; the address must end @zennify.com."})
    row = db.execute(
        """
        INSERT INTO auth.db_access_request (email, access_level, action, reason, requested_by)
        VALUES (%s, %s, %s, %s, %s) RETURNING *
        """, (email, body.access_level, body.action, body.reason, user.user_id)).fetchone()
    record_audit(db, user.user_id, "REQUEST_DB_ACCESS", "auth.db_access_request", row["request_id"],
                 {"email": email, "level": body.access_level, "action": body.action})
    row["fulfilment"] = _fulfilment(email, body.access_level, body.action)
    return row


@router.post("/admin/database/access-requests/{request_id}/status")
def set_access_request_status(request_id: int, body: AccessStatusBody,
                              db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    row = db.execute("SELECT * FROM auth.db_access_request WHERE request_id = %s", (request_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "REQUEST_NOT_FOUND", "rule": "No such access request."})
    if row["status"] != "OPEN":
        raise HTTPException(status_code=409, detail={"code": "REQUEST_CLOSED", "rule": f"This request is already {row['status'].lower()}."})
    if body.status == "APPLIED":
        # applied means the database agrees: the login exists and holds the role (or no longer does)
        role = DB_LEVELS[row["access_level"]]
        member = db.execute(
            """SELECT 1 FROM pg_roles r JOIN pg_auth_members am ON am.member = r.oid JOIN pg_roles m ON m.oid = am.roleid
                WHERE lower(r.rolname) = %s AND m.rolname = %s""", (row["email"], role)).fetchone()
        if row["action"] == "GRANT" and member is None:
            raise HTTPException(status_code=409, detail={
                "code": "NOT_YET_APPLIED",
                "rule": f"The database does not show {row['email']} as a member of {role}; apply the steps first, then mark it applied."})
        if row["action"] == "REVOKE" and member is not None:
            raise HTTPException(status_code=409, detail={
                "code": "NOT_YET_APPLIED", "rule": f"{row['email']} still holds {role}; revoke it first."})
    db.execute(
        "UPDATE auth.db_access_request SET status = %s, applied_by = %s, applied_at = now(), note = %s WHERE request_id = %s",
        (body.status, user.user_id, body.note, request_id))
    record_audit(db, user.user_id, f"DB_ACCESS_REQUEST_{body.status}", "auth.db_access_request", request_id,
                 {"email": row["email"], "note": body.note})
    return {**row, "status": body.status, "applied_by": user.user_id}


# ---------------- the read-only query console ----------------
#
# WHY THIS EXISTS. The instance has no public address (TRD-SEC-003): it answers
# only inside the VPC. Cloud Shell is not in the VPC and neither is Cloud SQL
# Studio's connect path, so an Administrator holding every role in this
# application still could not ask the database a question — the documented
# routes assumed a network position nobody actually has. This service IS in the
# VPC and already holds SELECT on every schema (db/bootstrap/roles.sql), so it
# can ask on their behalf. That is the whole idea: the console borrows the
# application's reach, never its write privileges.
#
# FOUR THINGS STAND BETWEEN THIS AND A WRITE, because one would not be enough:
#   1. the statement must begin SELECT or WITH, and carry no second statement;
#   2. it runs in a transaction opened READ ONLY, so a data-modifying CTE, a
#      SELECT INTO or a volatile function that writes all fail in the engine
#      rather than in this parser;
#   3. it runs on its own connection, so nothing it does can touch the
#      request's transaction, and that connection is rolled back either way;
#   4. statement_timeout bounds it, so one careless join cannot hold a pooled
#      connection while the rest of the application waits.
# Writing to this database stays where it was: a person's own IAM login at
# READ_WRITE (§6a), audited under their own address.

QUERY_TIMEOUT_MS = 15_000
QUERY_ROW_CAP = 1_000
QUERY_BYTE_CAP = 4_000_000
QUERY_CELL_CHARS = 32_768
QUERY_AUDIT_CHARS = 4_000
QUERY_MAX_CONCURRENT = 4
QUERY_WAIT_SECONDS = 2.0
_LEADS = re.compile(r"(?i)(select|with)\b")
# Statements that a SELECT may legally contain and that would undo the
# confinement this console depends on. `SET ROLE estimator_app` is applied to
# the console's connection so a query runs with the application's reach and not
# the deploy identity's — but set_config('role', ...) is an ordinary function
# call inside a SELECT, so `select set_config('role','postgres',false)` passed
# the leading-keyword check and changed the role back. Writes stayed blocked by
# the READ ONLY transaction, so this was a read-confinement break rather than a
# write one, and the "ran_as" field returned to the operator was a static config
# string that no longer described what had run (PLAN.md §25).
_ROLE_ESCAPES = re.compile(r"(?i)\b(set_config|set\s+role|reset\s+role|reset\s+all|set\s+session\s+authorization)\b")
# FUNCTIONS THAT RUN A STRING AS SQL. Every guard above reads the statement as
# typed — and these take a statement as a string, built at run time, which no
# reading of the text can see. `query_to_xml('select set_con' || 'fig(...)')`
# changed the role back to the deploy identity past _ROLE_ESCAPES (reproduced on
# PostgreSQL 16, 2026-10-05). Nothing in this schema runs dynamic SQL, so these
# are the complete list of ways in; table_to_xml and its kin take a table, not
# a statement, and are counted like any other read (_estimate_reads).
_EVALUATORS = re.compile(
    r"(?i)\b(query_to_xml|query_to_xmlschema|query_to_xml_and_xmlschema|cursor_to_xml|cursor_to_xmlschema"
    r"|ts_stat|ts_rewrite)\b")
# The planner's statistics. pg_stats shows a column's most common values for
# any table the role may read — estimate names and client names among them —
# without reading the table, so the scan count below never sees it.
_STATISTICS = re.compile(r"(?i)\b(pg_stats|pg_stats_ext|pg_stats_ext_exprs|pg_statistic|pg_statistic_ext|pg_statistic_ext_data)\b")
_DOLLAR_TAG = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")

# a console query holds a connection of its own, so the number that may run at
# once is the number of connections it may take; the pool is not among them
_query_slots = threading.BoundedSemaphore(QUERY_MAX_CONCURRENT)


class QueryBody(BaseModel):
    statement: str = Field(min_length=1, max_length=20_000)
    limit: int = Field(200, ge=1, le=QUERY_ROW_CAP)


def _reject(rule: str) -> HTTPException:
    return HTTPException(status_code=400, detail={"code": "QUERY_REFUSED", "rule": rule})


def _mask(sql: str, keep_identifiers: bool = False) -> str:
    """The statement with every comment, string, identifier and dollar-quoted
    body blanked out, character for character.

    `keep_identifiers` keeps the CONTENT of a double-quoted identifier (its
    quotes still become spaces, so the length is unchanged). The default mask
    is right for finding syntax — a semicolon inside an identifier is not a
    statement separator — and exactly wrong for finding a FUNCTION NAME, because
    PostgreSQL resolves "set_config" and set_config to the same function while
    the default mask shows only the second. That is how the role guard below was
    bypassed (PLAN.md §25.5).

    The checks read this and never the raw text, so a `--` or a `;` a person
    typed *inside* a literal is neither mistaken for a comment nor for a second
    statement — and one inside a literal is no longer refused for being there.
    Same length as the input, so an offset in the mask is an offset in the
    statement. What PostgreSQL runs is still exactly what was typed."""
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            end = n if end == -1 else end
            out.append(" " * (end - i))
            i = end
        elif sql.startswith("/*", i):
            depth, j = 1, i + 2
            while j < n and depth:                      # PostgreSQL nests these
                if sql.startswith("/*", j):
                    depth, j = depth + 1, j + 2
                elif sql.startswith("*/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            if depth:
                raise _reject("The statement has a /* comment that is never closed.")
            out.append(" " * (j - i))
            i = j
        elif c in "'\"":
            keep = keep_identifiers and c == '"'
            backslashes = c == "'" and i > 0 and sql[i - 1] in "eE" and (
                i == 1 or not (sql[i - 2].isalnum() or sql[i - 2] == "_"))
            j = i + 1
            while j < n:
                if backslashes and sql[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if sql[j] == c:
                    if j + 1 < n and sql[j + 1] == c:   # '' and "" are one quote
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            else:
                raise _reject(f"The statement has a {c} that is never closed.")
            if keep:
                # the quotes go, the name stays, the length is the same
                out.append(" " + sql[i + 1:j - 1] + " ")
            else:
                out.append(" " * (j - i))
            i = j
        elif c == "$" and (m := _DOLLAR_TAG.match(sql, i)):
            close = sql.find(m.group(0), m.end())
            if close == -1:
                raise _reject(f"The statement has a {m.group(0)} quote that is never closed.")
            j = close + len(m.group(0))
            out.append(" " * (j - i))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _check_statement(raw: str, sees_estimates: bool = True) -> str:
    """The statement this console will run, or a refusal saying why not.

    `sees_estimates` is False for an Administrator who is not the workspace
    owner: everyone's estimates are the owner's to read (PLAN.md §28-29)."""
    sql = raw.strip()
    mask = _mask(sql)

    # THE CUT POINT COMES FROM THE MASK AND IS APPLIED TO THE MASK'S LENGTH, and
    # that is the whole subtlety here. _mask blanks string and dollar-quoted
    # literals to spaces so that semicolons and keywords inside them cannot be
    # mistaken for syntax. It is therefore WRONG to rstrip the mask and cut the
    # real SQL at the result: a statement ENDING in a literal has that literal
    # blanked, so rstrip ate it and the console ran a prefix with the value
    # chopped off —
    #     SELECT si_id FROM gsim.scope_item WHERE platform_name = 'Data Cloud'
    # ran as
    #     SELECT si_id FROM gsim.scope_item WHERE platform_name =
    # and answered "syntax error at end of input", for the commonest shape a
    # person types. It failed safe, since a prefix of a SELECT cannot become a
    # write, but silently wrong is harder to diagnose than refused (PLAN.md §25).
    #
    # So only genuinely trailing blanks and semicolons are removed, and a
    # position is tracked rather than a stripped copy.
    # The test reads the ORIGINAL character for whitespace and the MASK for the
    # semicolon. Reading whitespace off the mask is the trap: a masked literal
    # or comment IS spaces, so `WHERE p = 'Data Cloud'` looked like trailing
    # blanks all the way back to the `=`. The original character at the end of a
    # literal is its closing quote, which is not whitespace, so the scan stops
    # exactly where it should. The semicolon is read off the mask because a `;`
    # inside a literal must not count as a terminator.
    end = len(mask)
    while end > 0 and (sql[end - 1].isspace() or mask[end - 1] == ";"):
        end -= 1
    body = mask[:end]
    if not body.strip():
        raise _reject("The statement is empty.")
    if ";" in body:
        raise _reject("One statement at a time. Remove the semicolon and everything after it.")
    if not _LEADS.match(body.lstrip()):
        raise _reject("Only SELECT and WITH are run here. Writing to this database is a person's own "
                      "login at READ_WRITE, not this screen (RUNBOOK.md §6a).")
    # checked against the MASK, so a role name mentioned inside a string literal
    # is not mistaken for an attempt to change one
    # Against a mask that KEEPS identifiers, because `"set_config"(...)` is the
    # same function as `set_config(...)` to PostgreSQL and the ordinary mask
    # blanks it — which defeated this guard entirely. Reproduced: the role
    # really did become postgres inside the statement while `ran_as` went on
    # saying estimator_app (PLAN.md §25.5).
    named = _mask(sql, keep_identifiers=True)[:end]
    escape = _ROLE_ESCAPES.search(named)
    if escape:
        raise _reject(f"{escape.group(0)} would change the role this statement runs as, and this "
                      "screen runs everything as the application's own role. Remove it.")
    evaluator = _EVALUATORS.search(named)
    if evaluator:
        raise _reject(f"{evaluator.group(0)} runs a string as SQL, which this screen cannot check. "
                      "Write the query itself instead.")
    if not sees_estimates:
        stats = _STATISTICS.search(named)
        if stats:
            raise _reject(f"{stats.group(0)} shows the values stored in every table, estimates included. "
                          "It is not available here.")
    return sql[:end].strip()


def _cell(v):
    # a console must never fail to render a row: anything the JSON encoder
    # cannot take (bytea, ranges, custom types) is shown as the database prints
    # it, and any one value is bounded so a single wide cell cannot be the
    # whole answer
    if v is None or isinstance(v, (bool, int, float)):
        return v
    if not isinstance(v, (str, dict, list)):
        v = str(v)
    if isinstance(v, str) and len(v) > QUERY_CELL_CHARS:
        return v[:QUERY_CELL_CHARS] + f"… [{len(v) - QUERY_CELL_CHARS} more characters]"
    return v


def _weigh(v) -> int:
    if isinstance(v, str):
        return len(v) + 2
    if isinstance(v, (dict, list)):
        return len(str(v))
    return 8


# THE ESTIMATE DATA. An estimate is visible only to the person who built it,
# and everyone's are the workspace owner's (PLAN.md §28). An Administrator who
# is not the owner may query everything else; these are the tables that hold
# what a person built. The estimate schema is listed by exclusion, so a table
# added to it later is protected without anyone remembering to add it here —
# only its three reference tables (the rule and the empty version-2 rate card)
# say nothing about anyone's estimate.
ESTIMATE_REFERENCE_TABLES = ("calculation_rule_version", "rate_card_version", "rate_card_rate")
ESTIMATE_INSIGHT_TABLES = ("estimate_event", "estimate_outcome", "suggestion", "suggestion_feedback")


def _estimate_reads(q) -> list[str]:
    """The estimate tables this transaction read, as the database counted them.

    Not a reading of the statement — PostgreSQL's own per-transaction scan
    counters (pg_stat_xact_user_tables), asked inside the same transaction after
    the statement ran. A view, a join, a subquery, a function, a statement that
    failed halfway, table_to_xml: each one scans the table it reads, and each
    scan is counted here whatever the text looked like. Verified on PostgreSQL
    16 for every one of those (2026-10-05). Fails closed: if the server is not
    counting, nothing is answered."""
    if q.execute("SELECT current_setting('track_counts')").fetchone()[0] != "on":
        return ["(the database is not counting table reads, so this cannot be confirmed)"]
    rows = q.execute(
        """SELECT schemaname || '.' || relname
             FROM pg_stat_xact_user_tables
            WHERE coalesce(seq_scan, 0) + coalesce(idx_scan, 0) > 0
              AND ((schemaname = 'estimate' AND relname <> ALL(%s))
                OR (schemaname = 'insight' AND relname = ANY(%s)))
            ORDER BY 1""",
        (list(ESTIMATE_REFERENCE_TABLES), list(ESTIMATE_INSIGHT_TABLES))).fetchall()
    return [r[0] for r in rows]


def _estimate_refusal(tables: list[str]) -> dict:
    return {"detail": {
        "code": "ESTIMATE_DATA",
        "rule": (f"This statement read estimate data ({', '.join(tables)}), so its answer is not shown. "
                 "An estimate is visible only to the person who built it — yours are under My estimates — "
                 "and everyone's are the workspace owner's."),
        "tables": tables}}


def _query_connection():
    """A connection of this console's own, outside the request pool.

    The pool has ten connections and every request already holds one; asking it
    for a second while holding the first is how ten concurrent queries wait on
    an eleventh that cannot come. This borrows nothing from the pool, so a
    careless query starves the console and never the application."""
    # bounded: an unreachable database must answer 503 rather than hold the
    # request open until something else times out
    conn = psycopg.connect(config.conninfo(), row_factory=tuple_row, connect_timeout=10)
    # Everything after the connect is inside the try, because a failure there
    # used to leave the connection open with nobody holding it: the caller's
    # `except psycopg.Error` has no handle on it, and its `finally` only closes
    # a connection that was successfully returned. A dropped ESTIMATOR_DB_ROLE
    # would then leak one server-side connection per console query, which is
    # the shape of problem that ends in an exhausted server.
    try:
        role = config.db_role()
        if role:
            conn.execute(f"SET ROLE {role}")   # noqa: S608 — validated by config.db_role
        conn.commit()                          # SET TRANSACTION needs an idle connection
    except BaseException:
        conn.close()
        raise
    return conn


def _answer(db, user, sql, started, status, payload):
    """Record the run and answer.

    The audit row is written for a refusal and a failure as much as for a
    result, and the answer is returned rather than raised so the request's own
    transaction commits it — an HTTPException would roll the ledger back with
    the request, which is exactly the class of event the ledger most needs
    (an Administrator attempting a write)."""
    elapsed_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
    outcome = "ok" if status == 200 else payload.get("detail", {}).get("code", "ERROR")
    record_audit(db, user.user_id, "DATABASE_QUERY", "database", "query",
                 {"statement": sql[:QUERY_AUDIT_CHARS], "outcome": outcome,
                  "rows": payload.get("row_count"), "ms": elapsed_ms})
    if status == 200:
        payload = {**payload, "elapsed_ms": elapsed_ms}
    return JSONResponse(status_code=status, content=jsonable_encoder(payload))


@router.post("/admin/database/query")
def database_query(body: QueryBody, request: Request, db=Depends(get_db),
                   user: User = Depends(require_roles(*ADMINS))):
    """Run one read-only statement and return its rows (PLAN.md §19.5a).

    EVERY ADMINISTRATOR, AND NOBODY ELSE'S ESTIMATES (product owner,
    2026-10-05, PLAN.md §29). v1.23.0 made this the workspace owner's alone,
    because the console runs as the application's role, which can SELECT the
    whole estimate schema. It is every Administrator's again, and for one who
    is not the owner the database itself says whether the statement read
    estimate data (_estimate_reads); if it did, the answer is withheld — rows
    and error text alike. The owner's statements are not checked.

    Deliberately not gated on `database_users` as well: that map is
    Terraform's, and needing an apply before you can count a table is the
    friction this screen exists to remove. Every run is audited with the
    statement — the ones this screen refused and the ones the database refused
    included — so the ledger answers who asked what."""
    started = datetime.now(timezone.utc)
    raw = body.statement.strip()
    sees_estimates = user.is_owner
    # the configured answer until the database gives the measured one; a path
    # that never reaches the query still has to report something
    ran_as = config.db_role() or "the connection's own role"
    try:
        sql = _check_statement(raw, sees_estimates=sees_estimates)
    except HTTPException as exc:
        return _answer(db, user, raw, started, exc.status_code, {"detail": exc.detail})

    if not _query_slots.acquire(timeout=QUERY_WAIT_SECONDS):
        return _answer(db, user, sql, started, 503, {"detail": {
            "code": "QUERY_BUSY",
            "rule": f"{QUERY_MAX_CONCURRENT} queries are already running on this console. Try again in a moment."}})
    try:
        try:
            q = _query_connection()
        except psycopg.Error as exc:
            log.exception("database console could not open a connection")
            return _answer(db, user, sql, started, 503, {"detail": {
                "code": "QUERY_UNAVAILABLE", "rule": str(exc).strip() or exc.__class__.__name__}})
        try:
            q.execute("SET TRANSACTION READ ONLY")
            q.execute(f"SET LOCAL statement_timeout = {QUERY_TIMEOUT_MS}")
            # a savepoint, so that a statement which FAILS can still be asked
            # what it read: an error can carry a value (`estimate_name::int`
            # answers with the name), and the counters survive the rollback
            q.execute("SAVEPOINT statement")
            with q.cursor(row_factory=tuple_row) as cur:
                try:
                    cur.execute(sql)
                except psycopg.Error as exc:
                    q.execute("ROLLBACK TO SAVEPOINT statement")
                    read = [] if sees_estimates else _estimate_reads(q)
                    if read:
                        return _answer(db, user, sql, started, 403, _estimate_refusal(read))
                    raise exc
                described = cur.description is not None      # [] is a real, empty, column list
                columns = [d.name for d in (cur.description or [])]
                rows, size, truncated = [], 0, False
                while described and len(rows) < body.limit:
                    batch = cur.fetchmany(min(100, body.limit - len(rows)))
                    if not batch:
                        break
                    for r in batch:
                        cells = [_cell(v) for v in r]
                        size += sum(_weigh(v) for v in cells)
                        rows.append(cells)
                        if size > QUERY_BYTE_CAP:
                            truncated = True
                            break
                    if truncated:
                        break
                if described and not truncated and len(rows) == body.limit and cur.fetchmany(1):
                    truncated = True
                # WHAT IT REALLY RAN AS, asked of the database rather than of
                # the configuration. `ran_as` used to be config.db_role(), a
                # static string — so a statement that changed the role reported
                # the confinement it had just left. Read inside the same
                # transaction, after the statement, so it describes that
                # statement. The guard above should make this impossible; if it
                # is ever wrong again, the operator sees it rather than being
                # told a comfortable fiction.
                ran_as = q.execute("SELECT current_role AS r").fetchone()[0]
                # and if it is wrong, nothing is answered: a statement that
                # left the confinement read with reach this screen never gives
                expected = config.db_role()
                if expected and ran_as != expected:
                    return _answer(db, user, sql, started, 400, {"detail": {
                        "code": "QUERY_REFUSED",
                        "rule": f"The statement changed the role it ran as (to {ran_as}), so its answer is not shown."}})
                read = [] if sees_estimates else _estimate_reads(q)
                if read:
                    return _answer(db, user, sql, started, 403, _estimate_refusal(read))
        except psycopg.Error as exc:
            # the database's own words are the useful answer here, not a 500
            return _answer(db, user, sql, started, 400, {"detail": {
                "code": "QUERY_FAILED", "rule": str(exc).strip() or exc.__class__.__name__}})
        finally:
            try:
                q.rollback()
            finally:
                q.close()
    finally:
        _query_slots.release()

    return _answer(db, user, sql, started, 200, {
        "columns": columns, "rows": rows, "row_count": len(rows), "truncated": truncated,
        "limit": body.limit, "ran_as": ran_as,
        "confined_to": config.db_role() or "the connection's own role"})


@router.get("/admin/database/console")
def database_console(db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """The two Google Cloud pages for this environment's database that open and
    work: the instance, and its pgaudit logs.

    Cut back (product owner, 2026-10-05, PLAN.md §29). This used to return the
    Cloud SQL Studio and Cloud Shell links, Auth Proxy and gate-job commands to
    paste into a terminal, and every role's grants. The instance has a private
    address only, and Studio and the Auth Proxy from Cloud Shell both fail
    against it (BUILD_LOG, v1.18.0) — so those were instructions for things that
    cannot be done, and the query box on this screen is the way in."""
    instance = config.cloudsql_instance()
    parts = instance.split(":") if instance else []
    project = config.gcp_project() or (parts[0] if len(parts) == 3 else None)
    inst = parts[2] if len(parts) == 3 else None
    links = []
    if project and inst:
        links = [
            {"label": "Instance in Google Cloud", "kind": "instance",
             "url": f"https://console.cloud.google.com/sql/instances/{inst}/overview?project={project}"},
            {"label": "Database logs", "kind": "logs",
             "url": f"https://console.cloud.google.com/logs/query;query=resource.type%3D%22cloudsql_database%22%20resource.labels.database_id%3D%22{project}%3A{inst}%22?project={project}"},
        ]
    return {"environment": config.env(), "instance": inst, "links": links}


# ---------------- connector ----------------

@router.get("/admin/connector")
def connector(db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    base = config.public_url() or ""
    tools = [{"name": t.name, "method": t.method, "path": t.path, "writes": t.writes, "destructive": t.destructive,
              "description": t.description} for t in mcp_tools.CATALOGUE]
    usage = db.execute(
        """
        SELECT count(*) AS calls_30d, count(DISTINCT actor) AS people_30d, max(occurred_at) AS last_call
          FROM audit.audit_event
         WHERE detail->>'channel' = 'connector' AND occurred_at > now() - interval '30 days'
        """
    ).fetchone()
    _mode, _usable, _why = _auth_mode_report()
    return {"endpoint": f"{base}/mcp", "auth_mode": _mode, "usable": _usable, "unusable_because": _why,
            "metadata": {"resource": f"{base}/.well-known/oauth-protected-resource",
                         "authorization_server": f"{base}/.well-known/oauth-authorization-server"},
            "tools": tools, "counts": {"read": sum(1 for t in tools if not t["writes"]),
                                       "write": sum(1 for t in tools if t["writes"] and not t["destructive"]),
                                       "destructive": sum(1 for t in tools if t["destructive"])},
            "usage": usage, "documentation": "docs/MCP_CONNECTOR.md"}
