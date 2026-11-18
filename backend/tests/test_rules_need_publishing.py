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
