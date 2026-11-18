"""An active rule set published before the shared-role rounding (PLAN.md §52.3; QA review R1).

A database that already held a published rule set keeps it untouched, so until an Administrator
publishes a new version the active set has no `ratioRoles.bands` and the engine cannot run on it.
The calculation module refuses cleanly, with a named code and the remedy, wherever a calculation
would otherwise reach the engine: Calculate, Try changes, validate, the rate-card publish and its
preview, and the recalculation job. Nothing is written. Through HTTP; synthetic scope.
"""
import copy
import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from conftest import TESTER, grant, calculate
from test_v2_api import build

REPO = Path(__file__).resolve().parents[2]
SEED = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())
ADMIN = {"X-Dev-User": "estimating.admin@zennify.com"}
RUN_TABLES = ("estimate.calculation_run", "estimate.calculation_result", "estimate.staffing_row", "estimate.role_allocation",
              "estimate.line_allocation", "estimate.rate_card_version", "insight.estimate_event", "audit.audit_event")


def _counts(conn):
    return {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in RUN_TABLES}


def _activate_rules_without_bands(conn, bands="missing"):
    """What a deployed database holds after this code arrives and before the bands are published."""
    earlier = copy.deepcopy(SEED["params"])
    if bands == "missing":
        del earlier["ratioRoles"]["bands"]
    else:
        earlier["ratioRoles"]["bands"] = bands
    conn.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE is_active")
    conn.execute("""INSERT INTO estimate.calculation_rule_version
                      (rule_version, description, is_active, state, params, created_by, published_by, published_at, change_note)
                    VALUES ('v2.0.5', 'a rule set published before the bands', true, 'PUBLISHED', %s, 'test', 'test', now(), 'before the bands')""",
                 (json.dumps(earlier),))


def _refused(r):
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "RULES_NEED_PUBLISHING"
    assert "v2.0.5" in detail["rule"] and "Admin Console" in detail["rule"] and "publish" in detail["rule"].lower()
    return detail


@pytest.fixture
def calculated(client, conn, writer):
    """One open revision calculated on the seeded rules, then the active rule set replaced by one without bands."""
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    est, rev = build(client, "G-T02", name="rules need publishing")
    assert calculate(client, rev, TESTER).status_code == 200
    _activate_rules_without_bands(conn)
    return est, rev


def test_calculate_is_refused_and_nothing_is_written(client, conn, calculated):
    _est, rev = calculated
    before = _counts(conn)
    _refused(calculate(client, rev, TESTER))
    assert _counts(conn) == before
    # nothing about the stored run changed. (In this test the active rule set was swapped for another
    # version, so the run made on v2.0.0 is on superseded rules and the payload withdraws it; on a
    # deployed database the pre-bands set is the one the runs were made on, and they stay served.)
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["latest_run"]["rule_version"] == "v2.0.0" and payload["full_estimate"] is None
    assert payload["full_estimate_withdrawn"]["code"] == "RULES_SUPERSEDED" and payload["gates"] is not None


def test_try_changes_is_refused(client, conn, calculated):
    _est, rev = calculated
    before = _counts(conn)
    _refused(client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "High"}))
    assert _counts(conn) == before


def test_validate_reports_it_and_does_not_fail(client, conn, calculated):
    """validate never refuses (it answers 200 for a missing rule set too): it reports why the engine checks could not run."""
    _est, rev = calculated
    r = client.post(f"/api/revisions/{rev}/validate", headers=TESTER)
    assert r.status_code == 200, r.text
    checks = r.json()["engine_checks"]
    assert [c["code"] for c in checks] == ["RULES_NEED_PUBLISHING"]
    assert "v2.0.5" in checks[0]["text"] and "Admin Console" in checks[0]["text"]


def test_a_rate_card_publish_and_its_preview_are_refused_and_nothing_is_written(client, conn, calculated):
    r = client.post("/api/admin/estimating/rate-cards/draft", headers=ADMIN)
    assert r.status_code == 201, r.text
    rates = [{k: x[k] for k in ("staffing_role", "bill_rate", "cost_rate")} for x in r.json()["draft"]["rates"]]
    next(x for x in rates if x["staffing_role"] == "Developer")["bill_rate"] = "240"
    assert client.put("/api/admin/estimating/rate-cards/draft", headers=ADMIN, json={"rates": rates}).status_code == 200
    before = _counts(conn)
    _refused(client.post("/api/admin/estimating/rate-cards/draft/impact", headers=ADMIN))
    _refused(client.post("/api/admin/estimating/rate-cards/draft/publish", headers=ADMIN, json={"change_note": "Developer 230 to 240"}))
    assert _counts(conn) == before
    active = conn.execute("SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active").fetchone()["rate_card_version"]
    assert active == "PSA-2026-10-16"                       # the card was not published


def test_the_recalculation_job_is_refused(conn, client, calculated):
    from app.jobs.recalculate_open import recalculate_open
    before = _counts(conn)
    with pytest.raises(HTTPException) as raised:
        recalculate_open(conn, reason="REPAIR")
    assert raised.value.status_code == 409 and raised.value.detail["code"] == "RULES_NEED_PUBLISHING"
    assert _counts(conn) == before


def test_an_empty_list_of_bands_is_refused_the_same_way(client, conn, writer):
    est, rev = build(client, "G-T02", name="rules with no bands")
    _activate_rules_without_bands(conn, bands=[])
    _refused(calculate(client, rev, TESTER))


def test_publishing_rules_that_carry_the_bands_is_the_remedy(client, conn, calculated):
    """The draft from the pre-bands rule set is given the bands and published: the open revision is
    recalculated in that publish, and Calculate works again."""
    _est, rev = calculated
    r = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    assert r.status_code == 201, r.text
    params = copy.deepcopy(r.json()["draft"]["params"])
    params["ratioRoles"]["bands"] = [10, 20, 40]
    assert client.put("/api/admin/estimating/rules/draft", headers=ADMIN, json={"params": params}).status_code == 200
    r = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "the shared-role bands (PLAN §52.3)"})
    assert r.status_code == 200, r.text
    assert r.json()["recalculated"] == 1
    r = calculate(client, rev, TESTER)
    assert r.status_code == 200 and r.json()["full_estimate"]["totals"]["staffed_hours"] is not None


# ---- release 2.1.0: a rule set published while a Solution Architect was also staffed from scope lines (decision D12) ----

LABELS = ["Solution Architect", "Architect"]


def _activate_rules_of_the_previous_release(conn, with_bands: bool):
    """The rule set as release 2.0.0 published it: the list of Solution Architect scope labels, and no bands
    (or, for a development database that published the bands during the build, with them)."""
    earlier = copy.deepcopy(SEED["params"])
    earlier["staffing"]["solutionArchitectScopeLabels"] = list(LABELS)
    if not with_bands:
        del earlier["ratioRoles"]["bands"]
    conn.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE is_active")
    conn.execute("""INSERT INTO estimate.calculation_rule_version
                      (rule_version, description, is_active, state, params, created_by, published_by, published_at, change_note)
                    VALUES ('v2.0.5', 'a rule set of the previous release', true, 'PUBLISHED', %s, 'test', 'test', now(), 'release 2.0.0')""",
                 (json.dumps(earlier),))
    return earlier


@pytest.mark.parametrize("with_bands", [False, True])
def test_a_rule_set_of_the_previous_release_still_loads_and_is_not_calculated_on(client, conn, writer, with_bands):
    """It is read wherever the active rule set is read (the revision, its gates, the console), and every calculation is
    refused with RULES_NEED_PUBLISHING, with or without the bands, because it still carries the retired setting."""
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    _est, rev = build(client, "G-LT01", name="previous release rules")
    assert calculate(client, rev, TESTER).status_code == 200
    earlier = _activate_rules_of_the_previous_release(conn, with_bands)
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER)
    assert payload.status_code == 200 and payload.json()["gates"] is not None and payload.json()["scope_rules"]["counted_roles"][0] == "Developer"
    console = client.get("/api/admin/estimating/rules", headers=ADMIN)
    assert console.status_code == 200 and console.json()["active"]["params"] == earlier        # shown as it was published, untouched
    before = _counts(conn)
    detail = _refused(calculate(client, rev, TESTER))
    assert ("ratioRoles.bands" in detail["rule"]) == (not with_bands)
    assert "staffing.solutionArchitectScopeLabels" in detail["rule"] and "no longer have" in detail["rule"]
    _refused(client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "High"}))
    assert _counts(conn) == before
    # the export still works in the window (found by the upgrade rehearsal: it used to fail on a set with no bands);
    # it holds the saved lines and says why there is no full estimate
    exported = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert exported.status_code == 201, exported.text


@pytest.mark.parametrize("with_bands", [False, True])
def test_the_draft_from_it_drops_the_retired_setting_and_publishing_it_recalculates_the_open_revisions(client, conn, writer, with_bands):
    """The remedy, through the Admin Console's own endpoints: Edit as draft copies the active set without the retired list
    (the published row keeps it); the draft lacks only the bands when the old set had none; published with a change note,
    it recalculates the open revision, which then has no Solution Architect row from its scope line (G-LT01: 1,810 hours)."""
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    _est, rev = build(client, "G-LT01", name="previous release rules, published over")
    assert calculate(client, rev, TESTER).status_code == 200
    earlier = _activate_rules_of_the_previous_release(conn, with_bands)
    r = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    assert r.status_code == 201, r.text
    draft = r.json()["draft"]
    assert "solutionArchitectScopeLabels" not in draft["params"]["staffing"]
    assert {f["path"] for f in draft["failures"]} == (set() if with_bands else {"ratioRoles.bands"})
    assert any(d["path"].startswith("staffing.solutionArchitectScopeLabels") for d in draft["diff"])     # the console shows it as removed
    if not with_bands:
        # not publishable until the bands are given
        refused = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "release 2.1.0"})
        assert refused.status_code == 422 and refused.json()["detail"]["code"] == "RULES_INVALID"
        params = copy.deepcopy(draft["params"])
        params["ratioRoles"]["bands"] = [10, 20, 40]
        assert client.put("/api/admin/estimating/rules/draft", headers=ADMIN, json={"params": params}).status_code == 200
    r = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "release 2.1.0: the shared-role bands; decision D12 removed"})
    assert r.status_code == 200, r.text
    assert r.json()["recalculated"] == 1 and r.json()["previous"] == "v2.0.5"
    # the old row is as it was; the new one is active and carries no retired setting
    old = conn.execute("SELECT params, is_active FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.5'").fetchone()
    assert old["params"] == earlier and old["is_active"] is False
    new = conn.execute("SELECT rule_version, params FROM estimate.calculation_rule_version WHERE is_active").fetchone()
    assert "solutionArchitectScopeLabels" not in new["params"]["staffing"] and new["params"]["ratioRoles"]["bands"] == [10, 20, 40]
    fe = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"]
    assert fe is not None and fe["rule_version"] == new["rule_version"]
    assert fe["totals"]["staffed_hours"] == 1810 and not [x for x in fe["rows"] if x["row_key"] == "sa|Marketing Cloud"]
    assert calculate(client, rev, TESTER).status_code == 200


# ---- QA review of P10b, U1: a stored full estimate produced under earlier rules is not shown as current ----

def _owner(conn, sql, params):
    """A write the application role may not make: what an earlier release left behind."""
    conn.execute("RESET ROLE")
    conn.execute("SET session_replication_role = replica")        # stored run output is guarded by a trigger; an earlier release wrote it as it is
    conn.execute(sql, params)
    conn.execute("SET session_replication_role = origin")
    conn.execute("SET ROLE estimator_app")


def test_a_full_estimate_on_a_rule_set_of_the_previous_release_is_withdrawn_while_that_set_is_still_active(client, conn, writer):
    """After the upgrade and before the publish the old rule set is still the active one, under its own name, so the versions
    of a stored run equal the active ones (`rules_outdated` is false). The run was produced under rules that are no longer
    the rules: it is withdrawn as RULES_SUPERSEDED, on the revision, on My Estimates and in the export."""
    est, rev = build(client, "G-LT01", name="stored under the previous release")
    assert calculate(client, rev, TESTER).status_code == 200
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"] is not None
    _activate_rules_of_the_previous_release(conn, with_bands=True)
    _owner(conn, "UPDATE estimate.calculation_run SET rule_version = 'v2.0.5' WHERE revision_id = %s", (rev,))
    _owner(conn, "UPDATE estimate.estimate_revision SET rule_version = 'v2.0.5' WHERE revision_id = %s", (rev,))
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["rules_outdated"] is False and payload["latest_run"]["rule_version"] == "v2.0.5"
    assert payload["full_estimate"] is None and payload["checks"] is None
    withdrawn = payload["full_estimate_withdrawn"]
    assert withdrawn["code"] == "RULES_SUPERSEDED" and "v2.0.5" in withdrawn["text"] and "staffing.solutionArchitectScopeLabels" in withdrawn["text"]
    row = next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["estimate_id"] == est)
    assert row["full_estimate_withdrawn"] is True and row["price"] is None and row["staffed_hours"] is None
    exported = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert exported.status_code == 201


def test_a_full_estimate_made_by_a_release_before_this_one_is_withdrawn_and_a_frozen_one_is_kept(client, conn, writer):
    """A run of a release before 2.1.0 has no fact record. On an open revision its full estimate is withdrawn until the
    estimate is calculated again; calculating again restores it. On a frozen revision the figures stay as they were."""
    est, rev = build(client, "G-T02", name="stored by an earlier release")
    assert calculate(client, rev, TESTER).status_code == 200
    _owner(conn, "UPDATE estimate.calculation_result c SET fact_record = NULL FROM estimate.calculation_run r WHERE r.run_id = c.run_id AND r.revision_id = %s", (rev,))
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["full_estimate"] is None
    assert payload["full_estimate_withdrawn"]["code"] == "RULES_SUPERSEDED" and "earlier release" in payload["full_estimate_withdrawn"]["text"]
    assert next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["estimate_id"] == est)["full_estimate_withdrawn"] is True
    # a new revision freezes this one: the frozen revision keeps the figures it was calculated on
    assert client.post(f"/api/estimates/{est}/revisions", headers=TESTER).status_code == 201
    frozen = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert frozen["status"] == "SUPERSEDED" and frozen["full_estimate"] is not None and frozen["full_estimate_withdrawn"] is None
    # and the open one is given its full estimate by calculating again
    new = client.get(f"/api/estimates/{est}", headers=TESTER).json()["revisions"][-1]["revision_id"]
    assert calculate(client, new, TESTER).status_code == 200
    assert client.get(f"/api/revisions/{new}", headers=TESTER).json()["full_estimate"] is not None


def test_what_makes_a_published_rule_set_need_publishing():
    """Only its shape: a setting the rules need and it lacks, or one it carries and the rules no longer have."""
    from app import rule_params
    assert rule_params.publishing_problem(SEED["params"]) is None
    lacks = copy.deepcopy(SEED["params"]); del lacks["ratioRoles"]["bands"]
    assert rule_params.publishing_problem(lacks) == "it has no ratioRoles.bands"
    empty = copy.deepcopy(SEED["params"]); empty["ratioRoles"]["bands"] = []
    assert rule_params.publishing_problem(empty) == "it has no ratioRoles.bands"
    carries = copy.deepcopy(SEED["params"]); carries["staffing"]["solutionArchitectScopeLabels"] = ["Architect"]
    assert rule_params.publishing_problem(carries) == "it carries staffing.solutionArchitectScopeLabels, which the rules no longer have"
    both = copy.deepcopy(lacks); both["staffing"]["solutionArchitectScopeLabels"] = ["Architect"]; both["anythingElse"] = 1
    assert rule_params.publishing_problem(both) == ("it has no ratioRoles.bands and it carries staffing.solutionArchitectScopeLabels, anythingElse, "
                                                    "which the rules no longer have")
    # a value a later validation would refuse is not a reason: the set was valid when it was published
    odd = copy.deepcopy(SEED["params"]); odd["phases"][next(iter(odd["phases"]))] = 2.5
    assert rule_params.publishing_problem(odd) is None
