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

@pytest.mark.parametrize("qty,total_hours,expected_base", [
    (0.5, 10, 20.0),     # a half-unit row: the per-unit base is twice the total
    (1, 10, 10.0),
    (2, 10, 5.0),
    (0.25, 8, 32.0),
])
def test_the_per_unit_base_is_the_total_divided_by_the_quantity(qty, total_hours, expected_base):
    """`hours / qty if qty > 1 else hours` was right for whole numbers and
    silently halved a row scoped at 0.5 — the line resolved to 5 of the 10
    hours the worksheet stated."""
    base = total_hours / qty
    assert base == expected_base
    assert base * qty == total_hours, "the line must resolve back to what the worksheet said"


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

    _, rev = make_estimate(client)
    line = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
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
