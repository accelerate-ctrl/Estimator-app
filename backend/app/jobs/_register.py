"""The job register (govern.job_run, migration 0011, PLAN.md §19.3).

Every scheduled or triggered job writes a row when it starts and closes it
when it ends, on the same connection it works on, so the row commits with the
work — and a job that dies leaves a RUNNING row with no finish, which the
console flags rather than a silence nobody notices. The nightly statistics and
the dataset snapshot left no record at all before this; the catalogue sync had
its own run table and keeps it, with a register row beside it so the console
reads one shape for all three.
"""
from contextlib import contextmanager
import json

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .. import config

JOBS = ("catalogue-sync", "insight-nightly", "dataset-snapshot", "scope-item-import", "custom-scope-scout")


def start(conn, job_name: str, actor: str, channel: str = "job") -> int:
    if job_name not in JOBS:
        raise ValueError(f"unknown job {job_name!r}")
    row = conn.execute(
        "INSERT INTO govern.job_run (job_name, actor, channel) VALUES (%s, %s, %s) RETURNING run_id",
        (job_name, actor, channel),
    ).fetchone()
    return row["run_id"]


def _as_jsonb(summary: dict | None):
    return Jsonb(json.loads(json.dumps(summary, default=str))) if summary is not None else None


def finish(conn, run_id: int, status: str, summary: dict | None = None, error: str | None = None) -> bool:
    """Close a run. True if this row was the one closed.

    THE `acknowledged_at IS NULL` IS LORE-BEARING. An Administrator can answer a
    run that is still RUNNING — that is the point of the button, for a job that
    has plainly died — and answering sets status FAILED and acknowledged_at
    together. Migration 0012 then pins the row with
    CHECK (acknowledged_at IS NULL OR status = 'FAILED').

    A job that was merely slow rather than dead is still alive at that moment,
    and its own success would UPDATE the same row to SUCCEEDED, violating that
    check. The violation was raised from `recorded`'s else-branch, outside its
    try, so nothing caught it and the rollback took the job's real work with it:
    a whole night of statistics discarded because someone answered a slow job
    (PLAN.md §25). Guarding the UPDATE here is what stops that.

    The late completion is not dropped on the floor either. The answer stays as
    the record of what the Administrator did; a second row records what the job
    actually did, carrying the original started_at so the duration stays honest
    and pointing back at the run that was answered."""
    row = conn.execute(
        """
        UPDATE govern.job_run
           SET finished_at = now(), status = %s, summary = %s, error = %s
         WHERE run_id = %s AND acknowledged_at IS NULL
        RETURNING run_id
        """,
        (status, _as_jsonb(summary), error, run_id),
    ).fetchone()
    if row is not None:
        return True

    answered = conn.execute(
        "SELECT job_name, actor, channel, started_at, acknowledged_at FROM govern.job_run WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    if answered is None or answered["acknowledged_at"] is None:
        # not an acknowledgement — the row simply is not there any more. Nothing
        # to record against, and nothing to raise about either: the job's work
        # matters more than the bookkeeping for it.
        return False

    late = dict(summary or {})
    late["completed_after_being_answered"] = {
        "answered_run_id": run_id,
        "note": "this run finished after an Administrator answered it as failed",
    }
    conn.execute(
        """
        INSERT INTO govern.job_run
               (job_name, actor, channel, started_at, finished_at, status, summary, error)
        VALUES (%s, %s, %s, %s, now(), %s, %s, %s)
        """,
        (answered["job_name"], answered["actor"], answered["channel"], answered["started_at"],
         status, _as_jsonb(late), error),
    )
    return False


@contextmanager
def recorded(conn, job_name: str, actor: str, channel: str = "job"):
    """Wrap a job body: the row is opened before it and closed after it. On an
    exception the row is closed FAILED with the error's text on a committed
    statement, then the exception is re-raised — the caller decides whether the
    process exits non-zero (it should)."""
    run_id = start(conn, job_name, actor, channel)
    conn.commit()
    holder: dict = {"run_id": run_id, "summary": None}
    try:
        yield holder
    except Exception as exc:  # noqa: BLE001 — recorded, then re-raised
        conn.rollback()
        finish(conn, run_id, "FAILED", holder.get("summary"), f"{type(exc).__name__}: {exc}"[:2000])
        conn.commit()
        raise
    else:
        finish(conn, run_id, "SUCCEEDED", holder.get("summary"))
        conn.commit()


@contextmanager
def recorded_alongside(job_name: str, actor: str, channel: str = "job"):
    """Record a run on a connection of this register's own.

    For work that happens on a REQUEST's connection, which `recorded` cannot be
    used for. get_db rolls the request's connection back on any exception, and
    register.start does not commit — so the failure record went down with the
    very failure it existed to record, and govern.job_run could only ever hold
    SUCCEEDED rows for scope-item-import. The console's job health then showed
    the last SUCCESSFUL import and called the job healthy while imports were
    failing, which is exactly the silence the table's own comment says the
    register exists to prevent (PLAN.md §25).

    A connection of its own means the RUNNING row commits before the work
    starts and the outcome commits whichever way the work goes, independently
    of the request's transaction."""
    # connect_timeout, for the reason console._query_connection gives: an
    # unreachable database must answer rather than hold the request open. This
    # one matters more than most — commit_import calls it while holding both a
    # pooled connection and a FOR UPDATE row lock, so a database or proxy
    # hiccup here queues every concurrent commit of that import behind it, each
    # holding a pool slot (PLAN.md §25.6).
    conn = psycopg.connect(config.conninfo(), row_factory=dict_row, connect_timeout=10)
    try:
        role = config.db_role()
        if role:
            conn.execute(f"SET ROLE {role}")   # noqa: S608 — validated by config.db_role
        run_id = start(conn, job_name, actor, channel)
        conn.commit()
        holder: dict = {"run_id": run_id, "summary": None}
        try:
            yield holder
        # BaseException, not Exception: a GeneratorExit or a CancelledError
        # through the body used to close the connection in the finally below
        # and leave the row RUNNING for ever — which the console then reports
        # as STALE_RUNNING and an Administrator has to answer by hand.
        except BaseException as exc:  # noqa: BLE001 — recorded, then re-raised
            conn.rollback()
            finish(conn, run_id, "FAILED", holder.get("summary"), f"{type(exc).__name__}: {exc}"[:2000])
            conn.commit()
            raise
        else:
            finish(conn, run_id, "SUCCEEDED", holder.get("summary"))
            conn.commit()
    finally:
        conn.close()
