"""The five gates before a full estimate exists (PLAN.md §52.4, decision D25; document 09 §4.1), the one
hours figure (§52.10 row 1) and the four settings chosen at Calculate (§52.5).

Each gate alone: a minimal failing scope gets no timeline, staffing plan or price and is told its
lines; the one correction lets it through. Synthetic scopes; nothing here is a real estimate.
"""
import copy
import json
from pathlib import Path

import pytest
from conftest import TESTER, grant
from app.modules import gates
from refined_estimates import PLATFORM, SETTINGS, WORKED, add_line, calculate, d, raw_line, worked_estimate

REPO = Path(__file__).resolve().parents[2]
PARAMS = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())["params"]
ADMIN = {"X-Dev-User": "estimating.admin@zennify.com"}
OUTPUT_TABLES = ("estimate.calculation_run", "estimate.calculation_result", "estimate.staffing_row", "estimate.role_allocation",
                 "estimate.line_allocation", "estimate.phase_allocation")


def _counts(conn):
    return {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in OUTPUT_TABLES}


def _line(line_no, role="Developer", hours=40, platform=PLATFORM, name="Synthetic line", kind="CUSTOM"):
    return {"line_no": line_no, "line_kind": kind, "snap_platform": platform, "snap_template_name": name, "snap_role": role, "hours": hours}


def _failing(result):
    return [g["id"] for g in result if not g["ok"]]


def _gate(result, gate_id):
    return next(g for g in result if g["id"] == gate_id)


def _refused(r, *failing):
    """409 ESTIMATE_GATES_FAILED with every gate listed, exactly these failing, and no full estimate."""
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "ESTIMATE_GATES_FAILED"
    assert [g["id"] for g in detail["gates"]] == ["G1", "G2", "G3", "G4", "G5"]
    assert _failing(detail["gates"]) == list(failing), detail["gates"]
    assert "full_estimate" not in detail
    for g in detail["gates"]:
        assert isinstance(g["text"], str) and g["text"] and isinstance(g["lines"], list)
    return detail["gates"]


# ---- the function itself: one named place, every gate always listed ----------------------------------
def test_a_complete_scope_passes_every_gate_and_every_gate_is_listed():
    result = gates.evaluate([_line(1), _line(2, role="Consultant")], PARAMS, settings_chosen=True)
    assert [(g["id"], g["ok"]) for g in result] == [("G1", True), ("G2", True), ("G3", True), ("G4", True), ("G5", True)]
    assert all(g["lines"] == [] and g["problems"] == [] for g in result)
    assert gates.all_pass(result)


@pytest.mark.parametrize("change,code", [
    ({"role": ""}, "NO_ROLE"), ({"role": "   "}, "NO_ROLE"), ({"hours": 0}, "NO_HOURS"),
    ({"name": "NEW"}, "PLACEHOLDER_NAME"), ({"name": " new "}, "PLACEHOLDER_NAME"), ({"name": "Unnamed Item"}, "PLACEHOLDER_NAME"),
    ({"name": ""}, "PLACEHOLDER_NAME"),
])
def test_g1_names_the_incomplete_line_and_what_it_lacks(change, code):
    second = {"role": "Change Management Consultant", "platform": "Change Management", "hours": 28, **change}   # not a build line: G1 alone
    g1 = _gate(gates.evaluate([_line(1), _line(2, **second)], PARAMS, settings_chosen=True), "G1")
    assert not g1["ok"] and g1["lines"] == [2]
    assert [(p["code"], p["lines"]) for p in g1["problems"]] == [(code, [2])]


def test_g1_asks_a_platform_and_a_real_name_of_a_custom_line_only():
    library = _line(2, kind="GSIM", name="NEW", role="Consultant")              # a library item's own name is never a placeholder
    assert _gate(gates.evaluate([_line(1), library], PARAMS, settings_chosen=True), "G1")["ok"]
    custom = _line(2, role="Change Management Consultant", platform="  ")       # not a build line, so G3 is silent
    result = gates.evaluate([_line(1), custom], PARAMS, settings_chosen=True)
    assert _failing(result) == ["G1"] and _gate(result, "G1")["problems"][0]["code"] == "NO_PLATFORM"


def test_g2_a_role_the_rule_set_does_not_recognise():
    result = gates.evaluate([_line(1), _line(2, role="Tester"), _line(3, role="QA")], PARAMS, settings_chosen=True)
    assert _failing(result) == ["G2"] and _gate(result, "G2")["lines"] == [2, 3]
    assert _gate(result, "G2")["problems"][0]["code"] == "UNMAPPED_ROLE"
    # matched on the key, and the Solution Architect scope labels are recognised (PLAN §52.4: "treat them as it does today")
    ok = gates.evaluate([_line(1, role=" developer "), _line(2, role="SOLUTION ARCHITECT", platform="Marketing Cloud"),
                         _line(3, role="Architect", platform="Agentforce"), _line(4, role="Data Architect", platform="Data Migration"),
                         _line(5, role="Change Management Consultant", platform="Change Management")], PARAMS, settings_chosen=True)
    assert gates.all_pass(ok)


def test_g3_a_build_lines_platform_must_be_in_the_rule_set_and_a_blank_one_is_named_so():
    result = gates.evaluate([_line(1), _line(2, platform="Service Cloud"), _line(3, role="Consultant", platform="", kind="GSIM")],
                            PARAMS, settings_chosen=True)
    g3 = _gate(result, "G3")
    assert _failing(result) == ["G3"] and g3["lines"] == [2, 3]
    assert {p["code"]: p["lines"] for p in g3["problems"]} == {"UNKNOWN_PLATFORM": [2], "BLANK_PLATFORM": [3]}
    # after normalisation: an alias and a case variant are the platform
    assert gates.all_pass(gates.evaluate([_line(1, platform="fsc"), _line(2, platform=" mulesoft ")], PARAMS, settings_chosen=True))
    # a line that is not a build line may sit on any platform text (the pools take any platform)
    assert gates.all_pass(gates.evaluate([_line(1), _line(2, role="Data Architect", platform="Legacy CRM")], PARAMS, settings_chosen=True))


def test_g4_a_scope_with_no_build_hours():
    """PLAN §52.4: a scope of Change Management or Data Architect hours only stops here; the files hold no rule for it."""
    result = gates.evaluate([_line(1, role="Change Management Consultant", platform="Change Management", hours=28),
                             _line(2, role="Data Architect", platform="Data Migration", hours=80)], PARAMS, settings_chosen=True)
    assert _failing(result) == ["G4"] and _gate(result, "G4")["problems"][0]["code"] == "NO_BUILD_HOURS"
    assert gates.all_pass(gates.evaluate([_line(1, role="Consultant", hours="0.01")], PARAMS, settings_chosen=True))


def test_g5_the_four_settings_have_not_been_chosen():
    result = gates.evaluate([_line(1)], PARAMS, settings_chosen=False)
    assert _failing(result) == ["G5"] and _gate(result, "G5")["problems"][0]["code"] == "SETTINGS_NOT_CHOSEN"


def test_an_empty_scope_fails_g4_and_no_other_line_gate():
    assert _failing(gates.evaluate([], PARAMS, settings_chosen=True)) == ["G4"]


# ---- through HTTP: each gate alone, then the one correction ---------------------------------------------
def test_g5_the_first_calculate_carries_the_four_settings_and_later_ones_need_not(client, conn, writer):
    _est, rev = worked_estimate(client)
    before = _counts(conn)
    _refused(client.post(f"/api/revisions/{rev}/calculate", headers=TESTER), "G5")
    _refused(client.post(f"/api/revisions/{rev}/calculate", headers=TESTER, json={"complexity": "Medium", "risk": "Low", "new_logo": False}), "G5")
    assert _counts(conn) == before                                          # nothing was written
    r = calculate(client, rev, settings={"complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [g["ok"] for g in body["gates"]] == [True] * 5
    assert body["full_estimate"]["settings"] == {"complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"}
    saved = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert (saved["overall_complexity"], saved["risk_level"], saved["new_logo"], saved["delivery_location"]) == ("High", "High", True, "Offshore")
    # the settings are chosen now: a later Calculate uses the stored ones, and may change some of them
    again = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    assert again.status_code == 200 and again.json()["full_estimate"]["settings"]["location"] == "Offshore"
    some = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER, json={"location": "Onshore"})
    assert some.status_code == 200 and some.json()["full_estimate"]["settings"] == {"complexity": "High", "risk": "High", "new_logo": True, "location": "Onshore"}
    # size is never a setting of Calculate
    assert client.post(f"/api/revisions/{rev}/calculate", headers=TESTER, json={**SETTINGS, "overall_size": "Large"}).status_code == 422


def test_g5_a_new_revision_has_not_met_it(client, conn, writer):
    est, rev = worked_estimate(client)
    assert calculate(client, rev).status_code == 200
    new_rev = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()["revision_id"]
    _refused(client.post(f"/api/revisions/{new_rev}/calculate", headers=TESTER), "G5")
    assert calculate(client, new_rev).status_code == 200


def test_g1_alone_then_corrected(client, conn, writer):
    _est, rev = worked_estimate(client)
    line_id = raw_line(conn, rev, 3, name="NEW", role="Consultant", hours=40)
    before = _counts(conn)
    found = _refused(calculate(client, rev), "G1")
    assert _gate(found, "G1")["lines"] == [3] and _counts(conn) == before
    conn.execute("UPDATE estimate.estimate_line SET snap_template_name = 'Synthetic referral form' WHERE line_id = %s", (line_id,))
    assert calculate(client, rev).status_code == 200


@pytest.mark.parametrize("column,broken,fixed", [("snap_role", "", "Change Management Consultant"), ("snap_level_2_hours", 0, 28)])
def test_g1_a_line_without_a_role_or_without_hours(client, conn, writer, column, broken, fixed):
    _est, rev = worked_estimate(client)
    line_id = raw_line(conn, rev, 3, role="Change Management Consultant", platform="Change Management", hours=28)
    conn.execute(f"UPDATE estimate.estimate_line SET {column} = %s WHERE line_id = %s", (broken, line_id))
    found = _refused(calculate(client, rev), "G1")
    assert _gate(found, "G1")["lines"] == [3]
    conn.execute(f"UPDATE estimate.estimate_line SET {column} = %s WHERE line_id = %s", (fixed, line_id))
    assert calculate(client, rev).status_code == 200


def test_g2_alone_then_corrected(client, conn, writer):
    _est, rev = worked_estimate(client)
    line_id = raw_line(conn, rev, 3, role="Tester", hours=40)
    found = _refused(calculate(client, rev), "G2")
    assert _gate(found, "G2")["lines"] == [3]
    conn.execute("UPDATE estimate.estimate_line SET snap_role = 'Developer' WHERE line_id = %s", (line_id,))
    assert calculate(client, rev).status_code == 200


def test_g3_alone_then_corrected(client, conn, writer):
    _est, rev = worked_estimate(client)
    line_id = raw_line(conn, rev, 3, platform="Service Cloud", role="Developer", hours=40)
    found = _refused(calculate(client, rev), "G3")
    assert _gate(found, "G3")["lines"] == [3] and _gate(found, "G3")["problems"][0]["code"] == "UNKNOWN_PLATFORM"
    conn.execute("UPDATE estimate.estimate_line SET snap_platform = 'data cloud' WHERE line_id = %s", (line_id,))      # canonical after normalisation
    assert calculate(client, rev).status_code == 200


def test_g4_alone_then_corrected(client, conn, writer):
    from conftest import make_estimate
    _est, rev = make_estimate(client, name="refined: no build hours")
    add_line(client, rev, "Synthetic change plan", "Change Management Consultant", 28, platform="Change Management")
    add_line(client, rev, "Synthetic migration assessment", "Data Architect", 80, platform="Data Migration")
    before = _counts(conn)
    found = _refused(calculate(client, rev), "G4")
    assert _gate(found, "G4")["lines"] == [] and _counts(conn) == before
    add_line(client, rev, "Synthetic configuration work", "Consultant", 40)
    r = calculate(client, rev)
    assert r.status_code == 200 and r.json()["full_estimate"]["totals"]["build_hours"] is not None


def test_no_lines_is_still_its_own_refusal(client, conn, writer):
    from conftest import make_estimate
    _est, rev = make_estimate(client, name="refined: empty")
    r = calculate(client, rev)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NO_LINES"


def test_validate_answers_200_with_the_gates_and_no_engine_checks_when_one_fails(client, conn, writer):
    _est, rev = worked_estimate(client)
    r = client.post(f"/api/revisions/{rev}/validate", headers=TESTER)
    assert r.status_code == 200, r.text
    body = r.json()
    assert _failing(body["gates"]) == ["G5"] and body["engine_checks"] == [] and body["blocking"] == ["G5"]
    assert not any(k in body for k in ("full_estimate", "phases", "rows", "totals"))
    assert calculate(client, rev).status_code == 200
    body = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    assert _failing(body["gates"]) == [] and body["blocking"] == []


def test_try_changes_is_refused_until_the_scope_passes_the_gates(client, conn, writer):
    _est, rev = worked_estimate(client)
    _refused(client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "High"}), "G5")     # never calculated
    assert calculate(client, rev).status_code == 200
    assert client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "High"}).status_code == 200
    raw_line(conn, rev, 3, role="Tester", hours=40)
    _refused(client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "High"}), "G2")


def test_the_revision_payload_carries_the_gates(client, conn, writer):
    _est, rev = worked_estimate(client)
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert _failing(payload["gates"]) == ["G5"] and payload["full_estimate"] is None
    assert calculate(client, rev).status_code == 200
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert _failing(payload["gates"]) == [] and d(payload["full_estimate"]["totals"]["staffed_hours"]) == WORKED["staffed_hours"]


def test_the_engine_checks_that_became_gates_are_no_longer_application_checks(client, conn, writer):
    """PLAN §52.11: UNMAPPED_ROLE, UNKNOWN_PLATFORM and NO_ROUTED_SCOPE are gate results; a calculation that
    passes the gates cannot carry them. Every other check still reports and never blocks."""
    from conftest import make_estimate
    _est, rev = make_estimate(client, name="refined: a check that is not a gate")
    add_line(client, rev, "Synthetic development work", "Developer", 321)          # 321 h: the lane shortfall of the ladder edge
    r = calculate(client, rev)
    assert r.status_code == 200, r.text
    codes = [c["code"] for c in r.json()["full_estimate"]["checks"]]
    assert "LANE_SHORTFALL" in codes and not {"UNMAPPED_ROLE", "UNKNOWN_PLATFORM", "NO_ROUTED_SCOPE"} & set(codes)


# ---- one hours figure (PLAN §52.10 row 1) -----------------------------------------------------------------
def test_one_hours_figure_for_calculate_try_validate_and_the_publish_preview(client, conn, writer):
    """97.56 h × 4.10 = 399.996: the line stores 400.00 (numeric(10,2)). At 400.00 the size is Medium (P17:
    Small below 400); on the unrounded 399.996 a preview said Small. Every path now uses 400.00."""
    from conftest import make_estimate
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    _est, rev = make_estimate(client, name="refined: one hours figure")
    add_line(client, rev, "Synthetic fractional work", "Developer", "97.56", quantity="4.10")
    low = {"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"}
    calc = calculate(client, rev, settings=low).json()
    fe = calc["full_estimate"]
    assert d(calc["scope_hours"]) == d("400.00") and fe["derived"]["size"] == "Medium" and d(fe["totals"]["build_hours"]) == d("400.00")
    tried = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={}).json()["tried"]
    assert tried["derived"] == fe["derived"]
    for key in ("scope_hours", "build_hours", "staffed_hours", "revenue", "revenue_with_contingency"):
        assert d(tried["totals"][key]) == d(fe["totals"][key]), key
    # the publish preview of an unchanged rule set: before and after are the same estimate
    client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    impact = client.post("/api/admin/estimating/rules/draft/impact", headers=ADMIN).json()["impact"]
    row = next(x for x in impact["revisions"] if x["revision_id"] == rev)
    assert d(row["after"]["staffed_hours"]) == d(row["before"]["staffed_hours"]) == d(fe["totals"]["staffed_hours"])
    assert d(row["after"]["revenue_with_contingency"]) == d(fe["totals"]["revenue_with_contingency"])
    assert d(row["delta"]["staffed_hours"]) == 0 and d(row["delta"]["revenue_with_contingency"]) == 0


# ---- a publish and the recalculation job: skip, count and list; the earlier full estimate withdrawn ----------
def _publish_p8(client, value=0.5, note="P8 for a test"):
    r = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    assert r.status_code == 201, r.text
    params = copy.deepcopy(r.json()["draft"]["params"])
    params["ratioRoles"]["projectManagerPct"] = value
    assert client.put("/api/admin/estimating/rules/draft", headers=ADMIN, json={"params": params}).status_code == 200
    return client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": note})


def test_a_publish_skips_counts_and_lists_a_revision_that_fails_a_gate_and_withdraws_its_full_estimate(client, conn, writer):
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    _e1, passing = worked_estimate(client, name="refined: passes the gates")
    _e2, failing = worked_estimate(client, name="refined: fails a gate")
    for rev in (passing, failing):
        assert calculate(client, rev).status_code == 200
    raw_line(conn, failing, 3, role="Tester", hours=40)                    # the scope now fails G2
    stored = {t: conn.execute(f"SELECT count(*) AS n FROM {t} x JOIN estimate.calculation_run r ON r.run_id = x.run_id WHERE r.revision_id = %s",
                              (failing,)).fetchone()["n"] for t in OUTPUT_TABLES[1:]}
    r = _publish_p8(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["recalculated"] == 1 and body["skipped_gates"] == 1
    assert [(x["revision_id"], x["failing"]) for x in body["gate_failures"]] == [(failing, ["G2"])]
    assert body["gate_failures"][0]["estimate_name"] == "refined: fails a gate" and body["gate_failures"][0]["gates"][1]["lines"] == [3]
    assert [x["revision_id"] for x in body["impact"]["revisions"]] == [passing]
    summary = conn.execute("SELECT publish_summary FROM estimate.calculation_rule_version WHERE is_active").fetchone()["publish_summary"]
    assert summary["skipped_gates"] == 1 and summary["gate_failures"][0]["revision_id"] == failing
    # the passing revision has a run on the new rule set: the Project Manager at 50 % of 60 = 30, which rounds up to 40
    new_version = body["version"]
    shown = client.get(f"/api/revisions/{passing}", headers=TESTER).json()
    assert shown["full_estimate"]["rule_version"] == new_version and shown["full_estimate_withdrawn"] is None
    pm = next(x for x in shown["full_estimate"]["rows"] if x["row_key"] == "pm")
    assert d(pm["hours"]) == 40 * 19
    # the failing revision: no run was made, nothing stored was touched, and its earlier full estimate is withdrawn
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (failing,)).fetchone()["n"] == 1
    assert stored == {t: conn.execute(f"SELECT count(*) AS n FROM {t} x JOIN estimate.calculation_run r ON r.run_id = x.run_id WHERE r.revision_id = %s",
                                      (failing,)).fetchone()["n"] for t in OUTPUT_TABLES[1:]}
    withdrawn = client.get(f"/api/revisions/{failing}", headers=TESTER).json()
    assert withdrawn["full_estimate"] is None
    assert withdrawn["full_estimate_withdrawn"]["code"] == "RULES_SUPERSEDED" and "v2.0.0" in withdrawn["full_estimate_withdrawn"]["text"]
    assert _failing(withdrawn["gates"]) == ["G2"] and _gate(withdrawn["gates"], "G2")["lines"] == [3]
    mine = {e["latest_revision_id"]: e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"]}
    assert mine[failing]["revenue_with_contingency"] is None and mine[failing]["full_estimate_withdrawn"] is True
    assert mine[passing]["revenue_with_contingency"] is not None and mine[passing]["full_estimate_withdrawn"] is False
    # corrected and calculated, it has a full estimate again, on the new rule set
    conn.execute("DELETE FROM estimate.estimate_line WHERE revision_id = %s AND line_no = 3", (failing,))
    r = client.post(f"/api/revisions/{failing}/calculate", headers=TESTER)
    assert r.status_code == 200 and r.json()["rule_version"] == new_version
    assert client.get(f"/api/revisions/{failing}", headers=TESTER).json()["full_estimate"] is not None


def test_a_frozen_revision_keeps_its_full_estimate_on_the_rule_set_it_was_calculated_on(client, conn, writer):
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    est, rev = worked_estimate(client, name="refined: frozen")
    assert calculate(client, rev).status_code == 200
    client.post(f"/api/estimates/{est}/revisions", headers=TESTER)          # rev is now SUPERSEDED
    assert _publish_p8(client).status_code == 200
    frozen = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert frozen["status"] == "SUPERSEDED" and frozen["full_estimate"]["rule_version"] == "v2.0.0" and frozen["full_estimate_withdrawn"] is None
    assert d(frozen["full_estimate"]["totals"]["staffed_hours"]) == WORKED["staffed_hours"]


def test_the_recalculation_job_skips_and_lists_the_same_way(client, conn, writer):
    from app.jobs.recalculate_open import recalculate_open
    _e1, passing = worked_estimate(client, name="refined job: passes")
    _e2, failing = worked_estimate(client, name="refined job: fails")
    for rev in (passing, failing):
        assert calculate(client, rev).status_code == 200
    raw_line(conn, failing, 3, platform="Service Cloud", role="Developer", hours=40)      # fails G3
    out = recalculate_open(conn, reason="BACKFILL")
    assert out["recalculated"] == 1 and out["revisions"] == [passing]
    assert out["skipped_gates"] == 1 and [(x["revision_id"], x["failing"]) for x in out["gate_failures"]] == [(failing, ["G3"])]
    runs = conn.execute("SELECT revision_id, count(*) AS n FROM estimate.calculation_run WHERE revision_id = ANY(%s) GROUP BY revision_id",
                        ([passing, failing],)).fetchall()
    assert {str(r["revision_id"]): r["n"] for r in runs} == {passing: 2, failing: 1}
    audits = conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'RECALCULATE_ON_PUBLISH' AND entity_id = ANY(%s)",
                          ([passing, failing],)).fetchone()["n"]
    assert audits == 1
