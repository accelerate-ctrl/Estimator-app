"""Reference Synchronisation screen: releases, runs, impact reports, trigger.

In the cloud the synchronisation executes as a Cloud Run job on a schedule or
on demand (TRD-ARC-006); this endpoint is the on-demand trigger. It runs on
its own connection under the synchronisation role — the application role
cannot write the reference schemas (TRD-SEC-004).
"""
import os

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from psycopg.rows import dict_row

from .. import config
from ..db import get_db
from ..identity import GOVERNED, User, require_roles
from ..jobs import sync_catalogue

router = APIRouter(tags=["sync"])

ADMIN = GOVERNED


def _sources_dir() -> str:
    default = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "handoff", "sources")
    return os.environ.get("ESTIMATOR_SOURCES_DIR", default)


def _sync_connection():
    conn = psycopg.connect(config.conninfo(), row_factory=dict_row)
    conn.execute("SET ROLE estimator_sync")
    return conn


@router.post("/sync/capability")
def trigger_capability_sync(user: User = Depends(require_roles(*ADMIN))):
    with _sync_connection() as conn:
        result = sync_catalogue.run_capability_sync(conn, user.user_id, _sources_dir())
        conn.commit()
    return result


@router.post("/sync/offering")
def trigger_offering_sync(user: User = Depends(require_roles(*ADMIN))):
    with _sync_connection() as conn:
        result = sync_catalogue.run_offering_sync(conn, user.user_id, _sources_dir())
        conn.commit()
    return result


@router.get("/sync/runs")
def list_runs(db=Depends(get_db), user: User = Depends(require_roles(*ADMIN))):
    capability = db.execute(
        "SELECT sync_run_id, release_id, started_at, finished_at, started_by, status FROM capref.capability_sync_run ORDER BY started_at DESC LIMIT 50"
    ).fetchall()
    offering = db.execute(
        "SELECT sync_run_id, release_id, started_at, finished_at, started_by, status FROM offref.offering_sync_run ORDER BY started_at DESC LIMIT 50"
    ).fetchall()
    releases = db.execute(
        """
        SELECT r.release_id, r.release_label, r.loaded_at, r.loaded_by, r.is_current,
               (SELECT count(*) FROM capref.release_source_file f WHERE f.release_id = r.release_id) AS files
          FROM capref.capability_release r ORDER BY r.release_id DESC
        """
    ).fetchall()
    return {"releases": releases, "capability_runs": capability, "offering_runs": offering}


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
