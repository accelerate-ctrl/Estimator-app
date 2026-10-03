"""The findings from the seven-way review that have no home of their own.

Each test names the defect it pins. PLAN.md §25 and REVIEW_FINDINGS.md carry
the full account.
"""
import pytest

from app import config
from app.modules import console


# ---- a job with no schedule is never overdue (and could never be answered) ----

def test_a_job_with_no_schedule_in_this_environment_is_not_overdue(monkeypatch):
    monkeypatch.setenv("ESTIMATOR_JOB_SCHEDULES",
                       '{"catalogue-sync": "0 16 * * 1", "insight-nightly": "0 16 * * 1-5", "dataset-snapshot": ""}')
    assert console.scheduled("catalogue-sync") is True
    assert console.scheduled("insight-nightly") is True
    assert console.scheduled("dataset-snapshot") is False, (
        "a job Terraform did not schedule was reported overdue for ever, and an overdue "
        "run cannot be acknowledged")
    assert "on demand" in console.describe_schedule("dataset-snapshot")


def test_an_uploaded_import_is_never_overdue():
    """It is a person pressing a button; there is nothing to be late for."""
    assert console.scheduled("scope-item-import") is False


def test_without_the_variable_the_built_in_descriptions_stand(monkeypatch):
    monkeypatch.delenv("ESTIMATOR_JOB_SCHEDULES", raising=False)
    assert console.scheduled("dataset-snapshot") is True
    assert console.describe_schedule("dataset-snapshot") == console.JOB_SCHEDULES["dataset-snapshot"]


@pytest.mark.parametrize("raw", ["", "   ", "not json", "[1,2]", "null"])
def test_a_broken_schedules_variable_does_not_take_the_console_down(monkeypatch, raw):
    monkeypatch.setenv("ESTIMATOR_JOB_SCHEDULES", raw)
    assert config.job_schedules() == {}


# ---- the fractional-quantity import (half the hours vanished) ----

def test_a_worksheet_row_with_a_fractional_quantity_keeps_its_hours(client, conn, writer):
    """The import stores a PER-UNIT base and resolves base x quantity, so a row
    the worksheet states as 10 hours at quantity 0.5 must resolve to 10, not 5.

    THIS TEST REPLACES ONE THAT PROVED NOTHING. The first version computed
    `total_hours / qty` on local variables and asserted the arithmetic — it
    passed with the defect (`hours / qty if qty > 1 else hours`) fully present,
    because it never touched the code that had it. A test that re-implements
    the fix cannot fail when the fix is missing (PLAN.md §25.6)."""
    from conftest import make_estimate
    from app.modules import imports

    _, rev = make_estimate(client)
    revision = conn.execute(
        "SELECT * FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()
    job = conn.execute(
        """INSERT INTO estimate.import_job (revision_id, file_name, file_checksum, storage_uri, sheet_name, status, created_by)
           VALUES (%s, 'half.xlsx', 'sum', 'file:///tmp/half.xlsx', 'Sheet1', 'PARSED', 'tester@zennify.com') RETURNING *""",
        (rev,)).fetchone()
    rows = [conn.execute(
        """INSERT INTO estimate.import_row
             (import_id, row_no, raw_platform, raw_item, raw_role, raw_level, raw_quantity, raw_hours,
              match_method, matched_si_id, override_detected)
           VALUES (%s, 1, 'Custom', 'A half-unit of work', 'Consultant', '2', '0.5', '10', 'NONE', NULL, false)
           RETURNING *""", (job["import_id"],)).fetchone()]

    class _User:
        user_id = "tester@zennify.com"

    created = imports._commit_rows(conn, _User(), revision, job, rows)
    assert len(created) == 1
    line = conn.execute(
        "SELECT * FROM estimate.estimate_line WHERE line_id = %s", (created[0],)).fetchone()
    assert float(line["quantity"]) == 0.5
    resolved = conn.execute(
        "SELECT estimate.line_resolved_hours(l) AS h FROM estimate.estimate_line l WHERE l.line_id = %s",
        (created[0],)).fetchone()["h"]
    assert float(resolved) == 10.0, (
        f"the worksheet said 10 hours and the line resolves to {resolved}: half the scope vanished")


# ---- the natural key is taken by the QUEUE as well as by the master ----

def test_a_second_candidate_for_the_same_natural_key_is_flagged(client, conn, steward):
    from conftest import TESTER, make_estimate

    _, rev = make_estimate(client)

    def propose(name):
        return client.post("/api/candidates", headers=steward, json={
            "platform_name": "Data Cloud", "group_name": "Data Cloud Setup", "template_name": name,
            "description": "a proposal", "role_name": "Consultant",
            "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3,
        })

    first = propose("Twice Proposed Widget")
    assert first.status_code in (200, 201), first.text
    assert first.json()["duplicate_natural_key"] is False

    second = propose("Twice Proposed Widget")
    assert second.status_code in (200, 201), second.text
    assert second.json()["duplicate_natural_key"] is True, (
        "the duplicate flag was computed against gsim.scope_item only, so two candidates for "
        "one natural key were both reported clean — and publishing the first made the second "
        "permanently unpublishable")


def test_promoting_the_same_line_twice_returns_the_same_candidate(client, conn, writer, steward):
    from conftest import TESTER, make_estimate

    _, rev = make_estimate(client, headers=steward)   # promoting is the builder's (§28)
    line = client.post(f"/api/revisions/{rev}/lines/custom", headers=steward, json={
        "template_name": "Promoted Once Only", "platform": "Data Cloud", "group": "Data Cloud Setup",
        "description": "d", "role": "Consultant",
        "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3,
    }).json()

    first = client.post(f"/api/lines/{line['line_id']}/promote", headers=steward, json={})
    second = client.post(f"/api/lines/{line['line_id']}/promote", headers=steward, json={})
    assert first.json()["candidate_id"] == second.json()["candidate_id"], (
        "si_id stays NULL until publication, so nothing refused a second promote: three clicks "
        "made three candidates and publishing one left the rest unpublishable")
    n = conn.execute(
        "SELECT count(*) AS n FROM govern.scope_item_candidate WHERE origin_line_id = %s",
        (line["line_id"],)).fetchone()["n"]
    assert n == 1


# ---- the training export's owner pseudonym is keyed, not a bare digest ----

def test_the_owner_pseudonym_cannot_be_reversed_from_the_user_table(conn, monkeypatch):
    """It was encode(sha256(convert_to(owner_user_id,'UTF8')),'hex') over a
    domain that IS the staff list in auth.app_user, so one join reversed every
    row — while dataset_snapshot.pseudonymised was recorded as true
    (TRD-INT-041, migration 0014)."""
    conn.execute("SET LOCAL estimator.dataset_pepper = 'a-key-only-this-deployment-has'")
    keyed = conn.execute(
        "SELECT encode(hmac('someone@zennify.com', current_setting('estimator.dataset_pepper', true), 'sha256'),'hex') AS h"
    ).fetchone()["h"]
    bare = conn.execute(
        "SELECT encode(sha256(convert_to('someone@zennify.com','UTF8')),'hex') AS h").fetchone()["h"]
    assert keyed != bare, "the pseudonym is still the digest anyone can compute"

    # and it is not reversible by enumerating the user table
    match = conn.execute(
        """SELECT 1 FROM auth.app_user u
            WHERE encode(sha256(convert_to(u.user_id,'UTF8')),'hex') = %s LIMIT 1""", (keyed,)).fetchone()
    assert match is None


@pytest.mark.parametrize("prepare", [
    lambda c: None,                                          # never set: reads NULL
    lambda c: c.execute("SET LOCAL estimator.dataset_pepper = ''"),   # set to nothing
    lambda c: (c.execute("SET LOCAL estimator.dataset_pepper = 'x'"),
               c.execute("RESET estimator.dataset_pepper")),  # set and then reset: reads ''
])
def test_a_missing_pepper_yields_no_pseudonym_rather_than_a_reversible_one(conn, prepare):
    """The column must come back visibly empty, never fall back to something
    anyone can compute.

    The third case is the one that nearly slipped through: an unset custom GUC
    reads as NULL, but one that has been SET and then RESET reads as the EMPTY
    STRING — and hmac(x, '', 'sha256') is a fine hash with a key everybody
    knows, which is the reversible digest again wearing a hat. Hence the nullif
    in migration 0014."""
    prepare(conn)
    value = conn.execute(
        "SELECT encode(hmac('someone@zennify.com', nullif(current_setting('estimator.dataset_pepper', true), ''), 'sha256'),'hex') AS h"
    ).fetchone()["h"]
    assert value is None


def test_the_snapshot_refuses_to_run_without_the_pepper(monkeypatch, conn):
    from app.jobs import dataset_snapshot

    monkeypatch.setenv("ESTIMATOR_ENV", "production")
    monkeypatch.delenv("ESTIMATOR_DATASET_PEPPER", raising=False)
    with pytest.raises(RuntimeError, match="ESTIMATOR_DATASET_PEPPER"):
        dataset_snapshot.run_dataset_snapshot(conn, "tester")


# ---- the two shapes of /api/data-quality want different amounts of data ----

def test_the_all_views_answer_carries_the_whole_view_by_default(client, conn, steward):
    """The Data Quality screen asks with no query string and pages client-side,
    so capping the all-views branch at `limit`'s default of 50 silently lost it
    95% of its rows while still printing the true count beside them."""
    body = client.get("/api/data-quality", headers=steward).json()
    busiest = max(body.values(), key=lambda v: v["count"])
    assert busiest["count"] > 50, "pick a database where at least one view has more than a page"
    assert len(busiest["rows"]) == busiest["count"], (
        "the screen pages over the rows it was given, so it must be given all of them")


def test_the_connector_can_ask_for_a_first_page_of_each(client, conn, steward):
    """The other shape: the MCP tool advertises 'a first page of each' and one
    call used to be able to pull ten thousand rows."""
    body = client.get("/api/data-quality?rows_per_view=2", headers=steward).json()
    assert all(len(v["rows"]) <= 2 for v in body.values())
    assert any(v["count"] > 2 for v in body.values()), "and the full count is still reported"


def test_the_single_view_page_size_is_untouched(client, conn, steward):
    body = client.get("/api/data-quality?view=v_pending_review&limit=5", headers=steward).json()
    assert len(body["rows"]) == 5 and body["total"] > 5


# ---- the Overview's attention list, asserted where the decision is made ----
#
# The first versions of these called console.scheduled() and
# console.describe_schedule() directly. Unwire either from _job_health and every
# one of them still passed — which is exactly how the `overdue` defect below
# shipped inside the release that was fixing `overdue` (PLAN.md §25.6). These
# state the decision itself, and the last one proves _job_health makes it.

from datetime import datetime, timedelta, timezone


def _flags(job, status, started_h, finished_h):
    from app.modules import console
    now = datetime.now(timezone.utc)
    return console.attention_flags(
        job, status, now - timedelta(hours=started_h),
        None if finished_h is None else now - timedelta(hours=finished_h), now)


def test_a_run_that_just_finished_is_not_overdue():
    """register.finish gives a late completion the ORIGINAL started_at so its
    duration stays honest. Measuring `overdue` from started_at therefore
    announced a run that had just succeeded as one that had not run — and a
    SUCCEEDED run cannot be acknowledged (migration 0012), so the Overview
    could never be cleared."""
    assert _flags("insight-nightly", "SUCCEEDED", started_h=200, finished_h=0)["overdue"] is False


def test_a_job_that_really_has_not_run_is_overdue():
    assert _flags("insight-nightly", "SUCCEEDED", started_h=200, finished_h=199)["overdue"] is True


def test_a_job_inside_its_window_is_not_overdue():
    assert _flags("insight-nightly", "SUCCEEDED", started_h=2, finished_h=1)["overdue"] is False


def test_a_long_running_job_is_stale_and_measured_from_its_start():
    """The two clocks: this run taking too long is about started_at, and a
    RUNNING row has no finish at all."""
    flags = _flags("insight-nightly", "RUNNING", started_h=200, finished_h=None)
    assert flags["stale"] is True and flags["overdue"] is True
    assert _flags("insight-nightly", "RUNNING", started_h=1, finished_h=None)["stale"] is False


def test_a_finished_run_is_never_stale_however_long_it_took():
    assert _flags("insight-nightly", "SUCCEEDED", started_h=500, finished_h=0)["stale"] is False


def test_a_job_with_no_schedule_here_is_never_overdue(monkeypatch):
    monkeypatch.setenv("ESTIMATOR_JOB_SCHEDULES", '{"dataset-snapshot": ""}')
    assert _flags("dataset-snapshot", "SUCCEEDED", started_h=24 * 60, finished_h=24 * 60)["overdue"] is False


def test_job_health_reports_what_attention_flags_decided(conn, monkeypatch):
    """The link the earlier tests did not make: unwire the decision from the
    answer and this fails."""
    from app.jobs import _register as register
    from app.modules import console

    run_id = register.start(conn, "catalogue-sync", "qa")
    conn.execute("UPDATE govern.job_run SET status='SUCCEEDED', finished_at=now() WHERE run_id=%s", (run_id,))
    monkeypatch.setattr(console, "attention_flags",
                        lambda *a, **k: {"stale": True, "overdue": True})
    job = next(j for j in console._job_health(conn) if j["job_name"] == "catalogue-sync")
    assert job["overdue"] is True and job["status"] == "STALE_RUNNING"


def test_the_late_completion_wins_the_tie_break(conn):
    """finish() gives the late row the original started_at, so the two rows tie
    on the sort key and only `run_id DESC` decides which the console shows."""
    from app.jobs import _register as register
    from app.modules import console

    run_id = register.start(conn, "catalogue-sync", "qa")
    conn.execute(
        """UPDATE govern.job_run SET status='FAILED', finished_at=now(),
              acknowledged_at=now(), acknowledged_by='admin@zennify.com', acknowledged_note='looked dead'
            WHERE run_id=%s""", (run_id,))
    register.finish(conn, run_id, "SUCCEEDED", {"rows": 1})
    job = next(j for j in console._job_health(conn) if j["job_name"] == "catalogue-sync")
    assert job["status"] == "SUCCEEDED", "the console showed the answer, not what the job actually did"
    assert job["last_run"]["run_id"] > run_id
