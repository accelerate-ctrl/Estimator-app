"""Answering a run that is still going must not destroy what that run is doing.

Migration 0012 lets an Administrator answer a failure, and answers a still-
RUNNING run by closing it FAILED. The job owning that row may be merely slow
rather than dead — and until v1.21.2 its own success then violated 0012's
check constraint from outside recorded()'s try, so the rollback took the job's
real work with it (PLAN.md §25).
"""
import psycopg
import pytest
from psycopg.rows import dict_row

from app import config
from app.jobs import _register as register


@pytest.fixture
def own_conn():
    """A connection of this test's own, as the login role.

    recorded() commits on its way out, so the shared `conn` fixture's rollback
    could not undo what this test writes — and govern.job_run is append-only to
    estimator_app by grant, which is deliberate and stays that way. The login
    role may delete, so the rows this test creates are removed at the end rather
    than left for the next reader of the register."""
    c = psycopg.connect(config.conninfo(), row_factory=dict_row)
    high_water = c.execute("SELECT coalesce(max(run_id), 0) AS m FROM govern.job_run").fetchone()["m"]
    try:
        yield c
    finally:
        c.rollback()
        c.execute("DELETE FROM govern.job_run WHERE run_id > %s", (high_water,))
        c.commit()
        c.close()


def _answer(conn, run_id, who="admin@zennify.com", note="looked dead"):
    conn.execute(
        """UPDATE govern.job_run
              SET status='FAILED', finished_at=now(),
                  acknowledged_at=now(), acknowledged_by=%s, acknowledged_note=%s
            WHERE run_id=%s""",
        (who, note, run_id),
    )


def test_finish_closes_a_run_that_was_not_answered(conn):
    run_id = register.start(conn, "insight-nightly", "tester")
    assert register.finish(conn, run_id, "SUCCEEDED", {"rows": 3}) is True
    row = conn.execute("SELECT status, summary FROM govern.job_run WHERE run_id=%s", (run_id,)).fetchone()
    assert row["status"] == "SUCCEEDED" and row["summary"]["rows"] == 3


def test_a_job_that_finishes_after_being_answered_does_not_raise(conn):
    """The regression: this used to raise CheckViolation."""
    run_id = register.start(conn, "insight-nightly", "tester")
    _answer(conn, run_id)
    assert register.finish(conn, run_id, "SUCCEEDED", {"rows": 3}) is False


def test_the_answer_is_left_standing(conn):
    run_id = register.start(conn, "insight-nightly", "tester")
    _answer(conn, run_id, note="looked dead to me")
    register.finish(conn, run_id, "SUCCEEDED", {"rows": 3})
    row = conn.execute(
        "SELECT status, acknowledged_by, acknowledged_note FROM govern.job_run WHERE run_id=%s", (run_id,)
    ).fetchone()
    assert row["status"] == "FAILED"
    assert row["acknowledged_note"] == "looked dead to me"


def test_the_late_completion_is_recorded_rather_than_lost(conn):
    run_id = register.start(conn, "insight-nightly", "tester")
    started = conn.execute("SELECT started_at FROM govern.job_run WHERE run_id=%s", (run_id,)).fetchone()["started_at"]
    _answer(conn, run_id)
    register.finish(conn, run_id, "SUCCEEDED", {"rows": 3})

    late = conn.execute(
        "SELECT * FROM govern.job_run WHERE job_name='insight-nightly' AND run_id > %s ORDER BY run_id", (run_id,)
    ).fetchall()
    assert len(late) == 1, "the run finished and nothing recorded that it had"
    row = late[0]
    assert row["status"] == "SUCCEEDED"
    assert row["summary"]["rows"] == 3, "the job's own summary is carried over"
    assert row["summary"]["completed_after_being_answered"]["answered_run_id"] == run_id
    assert row["started_at"] == started, "the late row keeps the real start, so its duration is honest"


def test_the_job_keeps_its_work(own_conn):
    """What the whole finding is about. recorded() commits on its way out; when
    finish() raised there, that commit never happened and the body's work was
    rolled back with it — a night of statistics discarded because someone
    answered a job that was only slow."""
    own_conn.execute("CREATE TEMP TABLE job_output (n int)")
    own_conn.commit()
    with register.recorded(own_conn, "insight-nightly", "tester") as holder:
        run_id = holder["run_id"]
        own_conn.execute("INSERT INTO job_output (n) VALUES (1), (2), (3)")
        # an Administrator answers it mid-flight, on a separate committed statement
        with psycopg.connect(config.conninfo(), row_factory=dict_row) as other:
            _answer(other, run_id)
            other.commit()
        holder["summary"] = {"rows": 3}
    assert own_conn.execute("SELECT count(*) AS n FROM job_output").fetchone()["n"] == 3, \
        "the job's work was rolled back by the register's own bookkeeping"
    # and the truth is on the register twice: the answer, and what really happened
    rows = own_conn.execute(
        "SELECT status FROM govern.job_run WHERE run_id >= %s ORDER BY run_id", (run_id,)).fetchall()
    assert [r["status"] for r in rows] == ["FAILED", "SUCCEEDED"]


def test_a_failing_job_that_was_answered_also_records_its_real_outcome(conn):
    run_id = register.start(conn, "catalogue-sync", "tester")
    _answer(conn, run_id)
    register.finish(conn, run_id, "FAILED", None, "ValueError: two Pillar 3 files")
    late = conn.execute(
        "SELECT status, error FROM govern.job_run WHERE job_name='catalogue-sync' AND run_id > %s", (run_id,)
    ).fetchone()
    assert late["status"] == "FAILED" and "Pillar 3" in late["error"]


# ---- recorded_alongside: the reason it exists, which had no test at all ----

def test_a_failed_import_leaves_a_failure_on_the_register(own_conn, monkeypatch):
    """The whole point of putting the register row on its own connection.

    Opened on the REQUEST's connection it was rolled back by the very failure
    it existed to record, so govern.job_run could only ever hold SUCCEEDED rows
    for scope-item-import and the console called the job healthy while imports
    were failing. Nothing tested that until now — only the SUCCEEDED path was
    covered, and that passed before the change too (PLAN.md §25.6)."""
    with pytest.raises(ValueError):
        with register.recorded_alongside("scope-item-import", "tester", "browser") as run:
            run["summary"] = {"candidates": 3}
            raise ValueError("the commit blew up")

    row = own_conn.execute(
        """SELECT status, error, summary FROM govern.job_run
            WHERE job_name = 'scope-item-import' AND actor = 'tester'
            ORDER BY run_id DESC LIMIT 1""").fetchone()
    assert row["status"] == "FAILED"
    assert "the commit blew up" in row["error"]
    assert row["summary"]["candidates"] == 3, "what the run had done before it failed is kept"


def test_a_cancellation_does_not_leave_the_row_running(own_conn):
    """BaseException, not Exception: a GeneratorExit or a CancelledError used to
    close the connection and leave the row RUNNING for ever, which the console
    then reports as STALE_RUNNING for an Administrator to answer by hand."""
    class Cancelled(BaseException):
        pass

    with pytest.raises(Cancelled):
        with register.recorded_alongside("scope-item-import", "tester", "browser"):
            raise Cancelled()

    row = own_conn.execute(
        """SELECT status FROM govern.job_run
            WHERE job_name = 'scope-item-import' AND actor = 'tester'
            ORDER BY run_id DESC LIMIT 1""").fetchone()
    assert row["status"] == "FAILED"
