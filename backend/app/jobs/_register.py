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

from psycopg.types.json import Jsonb

JOBS = ("catalogue-sync", "insight-nightly", "dataset-snapshot", "scope-item-import")


def start(conn, job_name: str, actor: str, channel: str = "job") -> int:
    if job_name not in JOBS:
        raise ValueError(f"unknown job {job_name!r}")
    row = conn.execute(
        "INSERT INTO govern.job_run (job_name, actor, channel) VALUES (%s, %s, %s) RETURNING run_id",
        (job_name, actor, channel),
    ).fetchone()
    return row["run_id"]


def finish(conn, run_id: int, status: str, summary: dict | None = None, error: str | None = None) -> None:
    conn.execute(
        """
        UPDATE govern.job_run
           SET finished_at = now(), status = %s, summary = %s, error = %s
         WHERE run_id = %s
        """,
        (status, Jsonb(json.loads(json.dumps(summary, default=str))) if summary is not None else None,
         error, run_id),
    )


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
