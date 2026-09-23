"""The Reference Synchronisation trigger, in both of its shapes.

In the cloud it executes the catalogue-sync job; locally it runs in process.
ESTIMATOR_SYNC_JOB selects the shape and nothing else differs — including the
audit row, which names who asked and which shape ran.
"""
import pytest

from app.modules import sync as sync_module

from conftest import grant  # noqa: E402

STEWARD = {"X-Dev-User": "steward@zennify.com"}


@pytest.fixture
def admin(conn):
    grant(conn, "steward@zennify.com", "GSIM_STEWARD", "ADMIN")
    return STEWARD


def test_the_trigger_is_closed_to_an_estimator(client, writer):
    assert client.post("/api/sync/capability", headers=writer).status_code == 403


def test_in_the_cloud_the_trigger_executes_the_job_and_audits_who_asked(client, conn, admin, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_SYNC_JOB", "projects/p/locations/r/jobs/estimator-catalogue-sync")
    started = []

    def fake_execute(job):
        started.append(job)
        return "projects/p/locations/r/jobs/estimator-catalogue-sync/executions/abc"

    monkeypatch.setattr(sync_module, "execute_cloud_job", fake_execute)
    r = client.post("/api/sync/capability", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "job" and body["execution"].endswith("/executions/abc")
    assert started == ["projects/p/locations/r/jobs/estimator-catalogue-sync"]
    row = conn.execute(
        "SELECT actor, detail FROM audit.audit_event WHERE action = 'SYNC_TRIGGERED' ORDER BY occurred_at DESC LIMIT 1"
    ).fetchone()
    assert row["actor"] == "steward@zennify.com"
    assert row["detail"]["mode"] == "job" and row["detail"]["kind"] == "capability"


def test_the_offering_report_is_not_dispatched_as_a_catalogue_sync(client, admin, monkeypatch):
    """This test replaces one that asserted the opposite.

    `test_both_buttons_run_the_same_job_in_the_cloud` pinned the defect in place
    as though it were the design: ESTIMATOR_SYNC_JOB names the catalogue-sync
    job and there is no offering job, so in the cloud the button labelled "Run
    offering synchronisation" — documented in run_offering_sync as a report that
    changes nothing — applied a whole catalogue release. Locally the same button
    ran the read-only report, which is the behaviour every other test in this
    file exercises (PLAN.md §25)."""
    monkeypatch.setenv("ESTIMATOR_SYNC_JOB", "projects/p/locations/r/jobs/estimator-catalogue-sync")
    monkeypatch.setattr(sync_module, "execute_cloud_job", lambda job: "exec")
    r = client.post("/api/sync/offering", headers=admin)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "NO_JOB_FOR_THIS_SYNC"


def test_the_capability_sync_still_dispatches_its_job(client, admin, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_SYNC_JOB", "projects/p/locations/r/jobs/estimator-catalogue-sync")
    seen = {}
    monkeypatch.setattr(sync_module, "execute_cloud_job", lambda job: seen.setdefault("job", job) and "exec")
    r = client.post("/api/sync/capability", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "job"
    assert seen["job"].endswith("estimator-catalogue-sync")


def test_when_cloud_run_refuses_the_person_is_told_rather_than_left_waiting(client, admin, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_SYNC_JOB", "projects/p/locations/r/jobs/estimator-catalogue-sync")

    def refused(job):
        from fastapi import HTTPException
        raise HTTPException(status_code=502, detail={"code": "SYNC_JOB_NOT_STARTED", "rule": "refused"})

    monkeypatch.setattr(sync_module, "execute_cloud_job", refused)
    r = client.post("/api/sync/capability", headers=admin)
    assert r.status_code == 502 and r.json()["detail"]["code"] == "SYNC_JOB_NOT_STARTED"


class _OnTheTestTransaction:
    """The endpoint opens its own connection and commits — by design, in
    production. In a test that would leave a real run row behind for every
    other test to count. This stands in for that connection: same statements,
    on the test's own transaction, as the sync role, and commit is a no-op."""
    def __init__(self, conn): self.conn = conn
    def __enter__(self):
        self.conn.execute("SET ROLE estimator_sync"); return self
    def __exit__(self, *exc):
        self.conn.execute("SET ROLE estimator_app"); return False
    def execute(self, *a, **k): return self.conn.execute(*a, **k)
    def commit(self): pass


def test_a_credential_or_network_failure_is_readable_rather_than_a_500(client, admin, monkeypatch):
    """Pressing the button with the job configured but no way to reach Cloud
    Run answered a bare 500 until this was caught: google.auth.default() raises
    when there are no credentials, and nothing wrapped it."""
    monkeypatch.setenv("ESTIMATOR_SYNC_JOB", "projects/p/locations/r/jobs/estimator-catalogue-sync")
    r = client.post("/api/sync/capability", headers=admin)
    assert r.status_code == 502, r.status_code
    detail = r.json()["detail"]
    assert detail["code"] == "SYNC_JOB_UNREACHABLE"
    assert "run.invoker" in detail["rule"]


def test_locally_the_trigger_runs_in_process_against_the_source_files(client, conn, admin, monkeypatch):
    monkeypatch.delenv("ESTIMATOR_SYNC_JOB", raising=False)
    monkeypatch.setattr(sync_module, "_sync_connection", lambda: _OnTheTestTransaction(conn))
    r = client.post("/api/sync/capability", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "in-process" and body["status"] == "APPLIED"
    # identical files: a recorded run, zero changes
    assert body.get("unchanged") is True

