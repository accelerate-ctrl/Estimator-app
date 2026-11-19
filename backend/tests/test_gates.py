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


def _calculated_with(r, *informing):
    """PLAN.md §53.9 answer 16: G1, G2 and G3 inform. The calculation is made (200), every gate is listed, exactly these
    fail, and none of them blocks."""
    assert r.status_code == 200, r.text
    found = r.json()["gates"]
    assert [g["id"] for g in found] == ["G1", "G2", "G3", "G4", "G5"]
    assert _failing(found) == list(informing), found
    assert all(not g["blocks"] for g in found if not g["ok"]) and r.json()["full_estimate"] is not None
    return found


def _no_build_hours(conn, rev):
    """Every line of the revision on Change Management: no Developer or Consultant hours, gate G4."""
    conn.execute("UPDATE estimate.estimate_line SET snap_role = 'Change Management Consultant', snap_platform = 'Change Management' "
                 "WHERE revision_id = %s", (rev,))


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
    ({"role": ""}, "NO_ROLE"), ({"role": "   "}, "NO_ROLE"),
    ({"name": "NEW"}, "PLACEHOLDER_NAME"), ({"name": " new "}, "PLACEHOLDER_NAME"), ({"name": "Unnamed Item"}, "PLACEHOLDER_NAME"),
    ({"name": ""}, "PLACEHOLDER_NAME"),
])
def test_g1_names_the_incomplete_line_and_what_it_lacks(change, code):
    second = {"role": "Change Management Consultant", "platform": "Change Management", "hours": 28, **change}   # not a build line: G1 alone
    g1 = _gate(gates.evaluate([_line(1), _line(2, **second)], PARAMS, settings_chosen=True), "G1")
    assert not g1["ok"] and g1["lines"] == [2]
    assert [(p["code"], p["lines"]) for p in g1["problems"]] == [(code, [2])]


def test_zero_hours_are_a_number_and_complete():
    """CHANGED 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 17, the owner: "Zero is also a number for hours please").
    A line with 0 hours used to fail G1 (NO_HOURS); it is complete, and calculates as 0."""
    result = gates.evaluate([_line(1), _line(2, role="Change Management Consultant", platform="Change Management", hours=0)],
                            PARAMS, settings_chosen=True)
    assert _gate(result, "G1")["ok"] and gates.missing_fields("CUSTOM", "Developer", 0, "Synthetic line", PLATFORM) == []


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
    # CHANGED 2026-11-18 (PLAN §53.9 answer 9; it read the removed list of Solution Architect scope labels). Matched on the key;
    # a role the library carries and the rules do not count passes G2 (its hours are left out, and said so); a role the library does
    # not carry still fails, with the library's roles known or not
    library = ["Developer", "Consultant", "Change Management Consultant", "Data Architect", "Solution Architect", "Architect"]
    scope = [_line(1, role=" developer "), _line(2, role="SOLUTION ARCHITECT", platform="Marketing Cloud"),
             _line(3, role="Architect", platform="Agentforce"), _line(4, role="Data Architect", platform="Data Migration"),
             _line(5, role="Change Management Consultant", platform="Change Management")]
    assert gates.all_pass(gates.evaluate(scope, PARAMS, settings_chosen=True, library_roles=library))
    with_tester = gates.evaluate(scope + [_line(6, role="Tester")], PARAMS, settings_chosen=True, library_roles=library)
    assert _failing(with_tester) == ["G2"] and _gate(with_tester, "G2")["lines"] == [6]
    # the four scope roles need no library to be recognised; the other two are recognised only as library roles
    assert _gate(gates.evaluate(scope, PARAMS, settings_chosen=True), "G2")["lines"] == [2, 3]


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
    partial = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER, json={"complexity": "Medium", "risk": "Low", "new_logo": False})
    _refused(partial, "G5")
    # nothing is written on a refusal, the settings sent included: they are echoed for the screen to send again
    assert partial.json()["detail"]["settings_received"] == {"complexity": "Medium", "risk": "Low", "new_logo": False}
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["risk_level"] == "Medium"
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


# CHANGED 2026-11-19 (PLAN.md §53.9 answer 16, the owner: "the changes were to impact the estimate only through the numbers
# not the errors i am seeing"). G1, G2 and G3 used to refuse the calculation here; they now inform, and the estimate is
# calculated as release 2.0.0 calculated it. Each test below asserts that, and that the correction clears the gate.
def test_g1_alone_informs_then_corrected(client, conn, writer):
    _est, rev = worked_estimate(client)
    line_id = raw_line(conn, rev, 3, name="NEW", role="Consultant", hours=40)
    found = _calculated_with(calculate(client, rev), "G1")
    assert _gate(found, "G1")["lines"] == [3]
    conn.execute("UPDATE estimate.estimate_line SET snap_template_name = 'Synthetic referral form' WHERE line_id = %s", (line_id,))
    assert _failing(calculate(client, rev).json()["gates"]) == []


# (the 0-hours case left this test in 2.1.2: 0 hours are complete, test_zero_hours_are_a_number_and_complete)
@pytest.mark.parametrize("column,broken,fixed", [("snap_role", "", "Change Management Consultant")])
def test_g1_a_line_without_a_role(client, conn, writer, column, broken, fixed):
    _est, rev = worked_estimate(client)
    line_id = raw_line(conn, rev, 3, role="Change Management Consultant", platform="Change Management", hours=28)
    conn.execute(f"UPDATE estimate.estimate_line SET {column} = %s WHERE line_id = %s", (broken, line_id))
    r = calculate(client, rev)
    found = _calculated_with(r, "G1")
    assert _gate(found, "G1")["lines"] == [3]
    # the incomplete line adds nothing: the worked estimate's own figures (a blank role is excluded, 0 hours are 0)
    assert d(r.json()["full_estimate"]["totals"]["staffed_hours"]) == WORKED["staffed_hours"]
    conn.execute(f"UPDATE estimate.estimate_line SET {column} = %s WHERE line_id = %s", (fixed, line_id))
    assert _failing(calculate(client, rev).json()["gates"]) == []


def test_g2_alone_informs_then_corrected(client, conn, writer):
    _est, rev = worked_estimate(client)
    line_id = raw_line(conn, rev, 3, role="Tester", hours=40)
    r = calculate(client, rev)
    found = _calculated_with(r, "G2")
    assert _gate(found, "G2")["lines"] == [3]
    # as in 2.0.0: the line is excluded, with the engine's UNMAPPED_ROLE check, and adds no staffing
    assert d(r.json()["full_estimate"]["totals"]["staffed_hours"]) == WORKED["staffed_hours"]
    assert "UNMAPPED_ROLE" in [c["code"] for c in r.json()["full_estimate"]["checks"]]
    conn.execute("UPDATE estimate.estimate_line SET snap_role = 'Developer' WHERE line_id = %s", (line_id,))
    assert _failing(calculate(client, rev).json()["gates"]) == []


def test_g3_alone_informs_then_corrected(client, conn, writer):
    _est, rev = worked_estimate(client)
    line_id = raw_line(conn, rev, 3, platform="Service Cloud", role="Developer", hours=40)
    r = calculate(client, rev)
    found = _calculated_with(r, "G3")
    assert _gate(found, "G3")["lines"] == [3] and _gate(found, "G3")["problems"][0]["code"] == "UNKNOWN_PLATFORM"
    assert "UNKNOWN_PLATFORM" in [c["code"] for c in r.json()["full_estimate"]["checks"]]           # the engine's check, as in 2.0.0
    conn.execute("UPDATE estimate.estimate_line SET snap_platform = 'data cloud' WHERE line_id = %s", (line_id,))      # canonical after normalisation
    assert _failing(calculate(client, rev).json()["gates"]) == []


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
    raw_line(conn, rev, 3, role="Tester", hours=40)                       # G2 informs (PLAN.md §53.9 answer 16)
    assert client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "High"}).status_code == 200
    _no_build_hours(conn, rev)                                            # G4 blocks
    _refused(client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "High"}), "G4")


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
    # the scope now fails G4 (CHANGED 2026-11-19: it failed G2, which informs since PLAN.md §53.9 answer 16)
    _no_build_hours(conn, failing)
    stored = {t: conn.execute(f"SELECT count(*) AS n FROM {t} x JOIN estimate.calculation_run r ON r.run_id = x.run_id WHERE r.revision_id = %s",
                              (failing,)).fetchone()["n"] for t in OUTPUT_TABLES[1:]}
    r = _publish_p8(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["recalculated"] == 1 and body["skipped_gates"] == 1
    assert [(x["revision_id"], x["failing"]) for x in body["gate_failures"]] == [(failing, ["G4"])]
    assert body["gate_failures"][0]["estimate_name"] == "refined: fails a gate" and body["gate_failures"][0]["gates"][3]["ok"] is False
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
    assert withdrawn["full_estimate_withdrawn"]["code"] == "GATES_FAILED" and _failing(withdrawn["full_estimate_withdrawn"]["gates"]) == ["G4"]
    assert _failing(withdrawn["gates"]) == ["G4"]
    mine = {e["latest_revision_id"]: e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"]}
    assert mine[failing]["revenue_with_contingency"] is None and mine[failing]["full_estimate_withdrawn"] is True
    assert mine[failing]["to_complete"] is True and mine[failing]["gates_failing"] == ["G4"]
    assert mine[passing]["revenue_with_contingency"] is not None and mine[passing]["full_estimate_withdrawn"] is False
    assert mine[passing]["to_complete"] is False
    # corrected and calculated, it has a full estimate again, on the new rule set
    add_line(client, failing, "Synthetic configuration work", "Consultant", 160)
    r = client.post(f"/api/revisions/{failing}/calculate", headers=TESTER)
    assert r.status_code == 200 and r.json()["rule_version"] == new_version
    assert client.get(f"/api/revisions/{failing}", headers=TESTER).json()["full_estimate"] is not None


def test_an_open_revision_that_fails_a_gate_shows_no_full_estimate(client, conn, writer):
    """The two reasons a full estimate is withdrawn from an open revision, neither of which touches anything
    stored: the scope fails a gate as it stands (GATES_FAILED, with the gate list), or the run shown was made
    on a rule set or rate card that is no longer the active one (RULES_SUPERSEDED)."""
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    _est, rev = worked_estimate(client, name="refined: withdrawn")
    assert calculate(client, rev).status_code == 200
    shown = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert shown["full_estimate"] is not None and shown["full_estimate_withdrawn"] is None
    runs = conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"]
    # the scope loses its build hours on the current rules: no publish, no recalculation, and no price is shown (G4;
    # CHANGED 2026-11-19: an incomplete line, G1, did this before PLAN.md §53.9 answer 16)
    _no_build_hours(conn, rev)
    gone = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert gone["full_estimate"] is None and gone["full_estimate_withdrawn"]["code"] == "GATES_FAILED"
    assert _failing(gone["full_estimate_withdrawn"]["gates"]) == ["G4"] and gone["latest_run"] is not None
    # nothing of the withdrawn estimate is served: not its weeks, not the size it derived (QA review S1)
    assert gone["latest_run"]["total_weeks"] is None and gone["overall_size"] is None
    mine = next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["latest_revision_id"] == rev)
    assert mine["revenue_with_contingency"] is None and mine["to_complete"] is True and mine["gates_failing"] == ["G4"]
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"] == runs
    # the roles put back: the scope passes again, and the run that describes it is served again
    conn.execute("UPDATE estimate.estimate_line SET snap_role = CASE line_no WHEN 1 THEN 'Developer' ELSE 'Consultant' END, "
                 "snap_platform = %s WHERE revision_id = %s", (PLATFORM, rev))
    back = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert back["full_estimate"] is not None and back["full_estimate_withdrawn"] is None and back["calculation_stale"] is False
    # (RULES_SUPERSEDED, for a revision that passes the gates and whose run is on other versions than the
    # active ones, is exercised in test_rules_need_publishing.py: a publish recalculates every open
    # revision that passes, so it arises only where the active versions changed without one.)


def _exported(client, rev):
    import io
    import openpyxl
    out = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert out.status_code == 201, out.text
    wb = openpyxl.load_workbook(io.BytesIO(client.get(out.json()["download_url"], headers=TESTER).content), data_only=True)
    # the estimate's own sheets: Parameters and Rates are the rule set and the rate card, which name every role whatever the estimate holds
    text = " | ".join(str(c) for ws in wb.worksheets if ws.title not in ("Parameters", "Rates")
                      for row in ws.iter_rows(values_only=True) for c in row if c is not None)
    return out.json(), wb, text


def test_an_export_carries_a_full_estimate_only_when_the_payload_would_serve_one(client, conn, writer):
    """QA review of P5, B2. The worked estimate is 2,320 staffed hours over 19 weeks. Exported as calculated it
    says so; once the scope fails a gate the workbook holds the saved lines only and says why, although a
    stored run still exists; a frozen revision exports the figures it was calculated on."""
    est, rev = worked_estimate(client, name="refined: export")
    assert calculate(client, rev).status_code == 200
    out, wb, text = _exported(client, rev)
    assert out["calculated"] is True and out["full_estimate_withdrawn"] is None
    staffing = [[c for c in row] for row in wb["Staffing"].iter_rows(values_only=True)]
    assert any("Project Manager" in [str(c) for c in row] for row in staffing)
    # a line with no hours and no role: the same lines hash to no run, and the gate holds the estimate
    line_id = raw_line(conn, rev, 3, name="NEW", role="", hours=0)
    out, wb, text = _exported(client, rev)
    assert out["calculated"] is False and "Project Manager" not in text and "2320" not in text
    assert "Synthetic development work" in text


def test_an_export_of_a_revision_whose_run_is_on_superseded_rules_holds_the_saved_lines_only(client, conn, writer):
    """The run matches the lines by hash and gates pass, but the active rule set is another version: the payload
    withdraws the full estimate (RULES_SUPERSEDED) and so does the export."""
    import copy as _copy
    _est, rev = worked_estimate(client, name="refined: export on superseded rules")
    assert calculate(client, rev).status_code == 200
    seed = _copy.deepcopy(PARAMS)
    conn.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE is_active")
    conn.execute("""INSERT INTO estimate.calculation_rule_version
                      (rule_version, description, is_active, state, params, created_by, published_by, published_at, change_note)
                    VALUES ('v2.0.7', 'another published version', true, 'PUBLISHED', %s, 'test', 'test', now(), 'test')""", (json.dumps(seed),))
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["full_estimate"] is None and payload["full_estimate_withdrawn"]["code"] == "RULES_SUPERSEDED"
    out, wb, text = _exported(client, rev)
    assert out["calculated"] is False and out["full_estimate_withdrawn"]["code"] == "RULES_SUPERSEDED"
    assert "No full estimate is exported" in text and "v2.0.0" in text
    assert "Project Manager" not in text and "527625" not in text and "2320" not in text
    assert "Synthetic development work" in text                           # the saved lines are there
    summary = {row[0]: row[1] for row in wb["Summary"].iter_rows(values_only=True) if row and row[0]}
    assert summary.get("Overall size") in (None, "")                      # the size the withdrawn estimate derived is not printed


def test_a_frozen_revision_exports_the_full_estimate_it_was_calculated_on(client, conn, writer):
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    est, rev = worked_estimate(client, name="refined: frozen export")
    assert calculate(client, rev).status_code == 200
    client.post(f"/api/estimates/{est}/revisions", headers=TESTER)          # rev is now SUPERSEDED
    assert _publish_p8(client).status_code == 200
    out, wb, text = _exported(client, rev)
    assert out["calculated"] is True and out["full_estimate_withdrawn"] is None and "Project Manager" in text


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
    _no_build_hours(conn, failing)                  # fails G4 (CHANGED 2026-11-19: G3, which informs since PLAN.md §53.9 answer 16)
    out = recalculate_open(conn, reason="BACKFILL")
    assert out["recalculated"] == 1 and out["revisions"] == [passing]
    assert out["skipped_gates"] == 1 and [(x["revision_id"], x["failing"]) for x in out["gate_failures"]] == [(failing, ["G4"])]
    runs = conn.execute("SELECT revision_id, count(*) AS n FROM estimate.calculation_run WHERE revision_id = ANY(%s) GROUP BY revision_id",
                        ([passing, failing],)).fetchall()
    assert {str(r["revision_id"]): r["n"] for r in runs} == {passing: 2, failing: 1}
    audits = conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'RECALCULATE_ON_PUBLISH' AND entity_id = ANY(%s)",
                          ([passing, failing],)).fetchone()["n"]
    assert audits == 1
