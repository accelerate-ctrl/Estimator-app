"""API-001..008, 011..014 of handoff_v2/docs/13 §6: calculate as the full estimate, the stored
outputs, the hash, the settings refusal and the error mapping. API-009/010/015/016 are in
test_v2_api_try_clear.py (Phase 4)."""
import json
from decimal import Decimal as D
from pathlib import Path

import psycopg
import pytest
from conftest import TESTER, grant, make_estimate, calculate
from app.engine import canon
from app.snapshot import input_hash, input_snapshot

REPO = Path(__file__).resolve().parents[2]
GOLDEN = {c["id"]: c for c in json.loads((REPO / "handoff_v2" / "tests" / "v2_golden_cases.json").read_text())}
EXPECTED = json.loads((REPO / "handoff_v2" / "tests" / "v2_golden_expected.json").read_text())
PARAMS = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())["params"]
MARGIN_VIEWER = {"X-Dev-User": "margin.viewer@zennify.com"}


def build(client, case_id, headers=TESTER, name=None):
    """A revision holding a golden case's lines as custom lines (platform, role and hours as the
    case gives them), with the case's deal settings."""
    case = GOLDEN[case_id]
    est, rev = make_estimate(client, name=name or f"golden {case_id}", headers=headers)
    for i, ln in enumerate(case["lines"], 1):
        # the custom-line API accepts GSIM platforms only; a case written with an alias ("FSC") is built
        # under its canonical name, and the alias spellings are exercised through raw lines (API-007)
        r = client.post(f"/api/revisions/{rev}/lines/custom", headers=headers, json={
            "template_name": f"{case_id} line {i}", "platform": canon(ln["platform"], PARAMS), "role": ln["role"],
            "level_1_hours": ln["hours"], "level_2_hours": ln["hours"], "level_3_hours": ln["hours"],
            "selected_complexity": 2, "quantity": 1, "estimating_factor": "Fixed Estimate"})
        assert r.status_code == 201, r.text
    deal = case["deal"]
    r = client.put(f"/api/revisions/{rev}/settings", headers=headers, json={
        "overall_complexity": deal["complexity"], "risk_level": deal["risk"], "new_logo": deal["newLogo"],
        "delivery_location": deal["location"]})
    assert r.status_code == 200, r.text
    return est, rev


def test_api_001_lt01_calculates_to_the_golden_vector(client, writer, margin_viewer):
    est, rev = build(client, "G-LT01", headers=MARGIN_VIEWER)
    r = calculate(client, rev, MARGIN_VIEWER)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rule_version"] == "v2.0.0" and body["rate_card_version"] == "PSA-2026-10-16" and body["status"] == "SUCCEEDED"
    fe = body["full_estimate"]
    exp = EXPECTED["G-LT01"]
    assert fe["derived"]["size"] == "Small" and fe["derived"]["total_weeks"] == 14
    assert [(p["key"], p["weeks"], p["start_week"], p["end_week"]) for p in fe["phases"]] == \
        [(p["key"], p["weeks"], p["start"], p["end"]) for p in exp["phases"]]
    assert [(r_["staffing_role"], r_["platform_scope"], r_["row_type"], r_["headcount"], [D(str(w)) for w in r_["weekly_hours"]],
             D(str(r_["hours"])), D(str(r_["revenue"])), D(str(r_["cost"]))) for r_ in fe["rows"]] == \
        [(x["role"], x["platform"], x["type"], x["hc"], [D(str(w)) for w in x["weeklyHours"]], D(str(x["hours"])), D(str(x["revenue"])),
          D(str(x["cost"]))) for x in exp["rows"]]
    t = fe["totals"]
    # G-LT01 on the refined shared roles (PLAN §52.3), from the independent expected file: 1,880 staffed hours,
    # G-LT01 as regenerated on 2026-11-18 (decision D12 removed: the Marketing Cloud Solution Architect line is excluded):
    # 1,810 h, 416,400 + 5 % = 437,220, cost 164,110; margins 273,110 / 437,220 = 0.6247 and 252,290 / 416,400 = 0.6059
    assert D(str(t["staffed_hours"])) == 1810 and D(str(t["revenue_with_contingency"])) == D("437220.00")
    assert D(str(t["cost"])) == 164110 and D(str(t["margin"])) == D("0.6247") and D(str(t["margin_before_contingency"])) == D("0.6059")
    assert [c["code"] for c in fe["checks"]] == ["UNMAPPED_ROLE"]        # CHANGED 2026-11-18: LT-01's Solution Architect line is excluded and reported
    payload = client.get(f"/api/revisions/{rev}", headers=MARGIN_VIEWER).json()
    assert payload["status"] == "CALCULATED" and payload["overall_size"] == "Small"
    assert payload["rule_version"] == "v2.0.0" and payload["rate_card_version"] == "PSA-2026-10-16"
    assert payload["full_estimate"]["totals"]["revenue_with_contingency"] == t["revenue_with_contingency"]
    assert payload["full_estimate"]["stale"] is False and payload["rules_outdated"] is False and payload["rate_card_outdated"] is False
    # the v1 fields are unchanged
    assert D(str(body["scope_hours"])) == 390 and body["hours_by_role"]["Developer"] == 194


def test_api_002_every_output_table_is_written_and_reconciles(client, conn, writer):
    est, rev = build(client, "G-LT01")
    run_id = calculate(client, rev, TESTER).json()["run_id"]
    c = conn.execute("SELECT * FROM estimate.calculation_result WHERE run_id = %s", (run_id,)).fetchone()
    for col in ("build_hours", "derived_size", "role_tier", "builders", "build_weeks", "contingency_pct", "contingency",
                "revenue_with_contingency", "margin_before_contingency", "calc_complexity", "calc_risk_level", "calc_new_logo",
                "calc_delivery_location", "total_weeks", "sprints", "phases", "allocated_hours", "revenue", "cost", "margin"):
        assert c[col] is not None, col
    assert conn.execute("SELECT count(*) AS n FROM estimate.phase_allocation WHERE run_id = %s", (run_id,)).fetchone()["n"] == 8
    fe = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"]
    assert conn.execute("SELECT count(*) AS n FROM estimate.staffing_row WHERE run_id = %s", (run_id,)).fetchone()["n"] == len(fe["rows"])
    assert conn.execute("SELECT sum(hours) AS h FROM estimate.role_allocation WHERE run_id = %s", (run_id,)).fetchone()["h"] == c["allocated_hours"]
    sums = conn.execute("SELECT count(*) AS n, sum(staffed_hours) AS s, sum(revenue) AS r, sum(cost) AS k, sum(resolved_hours) AS h "
                        "FROM estimate.line_allocation WHERE run_id = %s", (run_id,)).fetchone()
    assert sums["n"] == 10 and sums["s"] == c["allocated_hours"] and sums["r"] == c["revenue"] and sums["k"] == c["cost"] and sums["h"] == c["scope_hours"]


def test_api_003_calculating_twice_is_reproducible_and_both_runs_are_kept(client, conn, writer):
    est, rev = build(client, "G-T02")
    a = calculate(client, rev, TESTER).json()
    b = calculate(client, rev, TESTER).json()
    assert a["input_hash"] == b["input_hash"] and a["run_id"] != b["run_id"]
    for key in ("derived", "phases", "rows", "totals", "lines", "checks"):
        assert a["full_estimate"][key] == b["full_estimate"][key], key
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"] == 2


def test_api_004_size_is_derived_and_the_other_settings_save(client, conn, writer):
    est, rev = make_estimate(client)
    before = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"overall_size": "Large"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "SIZE_IS_DERIVED"
    after = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert after["overall_size"] == before["overall_size"]
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'UPDATE_SETTINGS' AND entity_id = %s", (str(rev),)).fetchone()["n"] == 0
    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={
        "overall_complexity": "High", "risk_level": "High", "new_logo": True, "delivery_location": "Nearshore"})
    assert r.status_code == 200
    after = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert (after["overall_complexity"], after["risk_level"], after["new_logo"], after["delivery_location"]) == ("High", "High", True, "Nearshore")
    # an invalid value is still the v1 VALIDATION refusal naming the field
    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"overall_size": "Enormous"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "VALIDATION"


def test_api_005_a_settings_change_makes_the_run_stale_and_recalculating_records_the_new_settings(client, conn, writer):
    est, rev = build(client, "G-T02")
    calculate(client, rev, TESTER)
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is False
    client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"delivery_location": "Offshore", "risk_level": "High"})
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is True
    run_id = calculate(client, rev, TESTER).json()["run_id"]
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["calculation_stale"] is False and payload["full_estimate"]["run_id"] == run_id
    c = conn.execute("SELECT calc_complexity, calc_risk_level, calc_new_logo, calc_delivery_location FROM estimate.calculation_result WHERE run_id = %s", (run_id,)).fetchone()
    assert (c["calc_complexity"], c["calc_risk_level"], c["calc_new_logo"], c["calc_delivery_location"]) == ("Medium", "High", False, "Offshore")
    assert payload["full_estimate"]["settings"] == {"complexity": "Medium", "risk": "High", "new_logo": False, "location": "Offshore"}


def test_api_006_structural_refusals_write_nothing(client, conn, writer):
    est, rev = make_estimate(client)
    r = calculate(client, rev, TESTER)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NO_LINES"
    est, rev = build(client, "G-T01")
    runs = conn.execute("SELECT count(*) AS n FROM estimate.calculation_run").fetchone()["n"]
    conn.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE is_active")
    r = calculate(client, rev, TESTER)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NO_ACTIVE_RULES", r.text
    conn.execute("UPDATE estimate.calculation_rule_version SET is_active = true WHERE rule_version = 'v2.0.0'")
    conn.execute("UPDATE estimate.rate_card_version SET is_active = false WHERE is_active")
    r = calculate(client, rev, TESTER)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NO_ACTIVE_RATE_CARD", r.text
    conn.execute("UPDATE estimate.rate_card_version SET is_active = true WHERE rate_card_version = 'PSA-2026-10-16'")
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run").fetchone()["n"] == runs
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["status"] == "DRAFT"


def _raw_lines(conn, rev, lines):
    """Lines the custom-line API would refuse (an unknown platform, an unrecognised role), as a
    worksheet import writes them: raw text on the line."""
    for i, (platform, role, hours) in enumerate(lines, 1):
        conn.execute(
            """INSERT INTO estimate.estimate_line (revision_id, line_no, line_kind, si_id, snap_platform, snap_group, snap_template_name,
                                                   snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours, selected_complexity, quantity)
               VALUES (%s, %s, 'CUSTOM', NULL, %s, 'Custom', %s, %s, %s, %s, %s, 2, 1)""",
            (rev, i, platform, f"raw line {i}", role, hours, hours, hours))


def test_api_007_an_unknown_platform_and_an_unmapped_role_are_reported_and_never_block(client, conn, writer):
    """API-007 as the owner restored it for release 2.1.1 (PLAN.md §53.9 answer 16, amending D25): "the changes were to
    impact the estimate only through the numbers not the errors i am seeing." The G-UNK lines carry a build line on an
    unknown platform and a line with a role the rules do not recognise. As in release 2.0.0 the estimate is calculated:
    the role is excluded with UNMAPPED_ROLE, the platform reported with UNKNOWN_PLATFORM, and gates G2 and G3 name the lines
    without blocking. CHANGED 2026-11-19: from 2.1.0 to this release these were blocking gates (409)."""
    est, rev = make_estimate(client)
    unk = [(ln["platform"], ln["role"], ln["hours"]) for ln in GOLDEN["G-UNK"]["lines"]]
    _raw_lines(conn, rev, unk)
    r = calculate(client, rev, TESTER, complexity="Low", risk="Low")
    assert r.status_code == 200, r.text
    body = r.json()
    found = {g["id"]: g for g in body["gates"]}
    assert [g for g, x in found.items() if not x["ok"]] == ["G2", "G3"] and not found["G2"]["blocks"] and not found["G3"]["blocks"]
    assert [p["code"] for p in found["G2"]["problems"]] == ["UNMAPPED_ROLE"] and [p["code"] for p in found["G3"]["problems"]] == ["UNKNOWN_PLATFORM"]
    v1 = [w for w in body["warnings"] if "warning" in w]
    engine = [w for w in body["warnings"] if w.get("source") == "engine"]
    assert body["warnings"] == v1 + engine and len(v1) == 2 * len(unk)   # BLANK_ESTIMATING_FACTOR and CUSTOM_LINE on each raw line
    assert {"UNKNOWN_PLATFORM", "UNMAPPED_ROLE", "LANE_SHORTFALL"} <= {w["code"] for w in engine}
    stored = conn.execute("SELECT warnings FROM estimate.calculation_run WHERE run_id = %s", (body["run_id"],)).fetchone()["warnings"]
    assert stored == body["warnings"]
    # the two lines corrected (the platform to one the rule set has, the role to a build role): the two checks are gone
    for line_no in found["G3"]["lines"]:
        conn.execute("UPDATE estimate.estimate_line SET snap_platform = 'Data Cloud' WHERE revision_id = %s AND line_no = %s", (rev, line_no))
    for line_no in found["G2"]["lines"]:
        conn.execute("UPDATE estimate.estimate_line SET snap_role = 'Consultant' WHERE revision_id = %s AND line_no = %s", (rev, line_no))
    r = calculate(client, rev, TESTER, complexity="Low", risk="Low")
    assert r.status_code == 200, r.text
    engine = [w for w in r.json()["warnings"] if w.get("source") == "engine"]
    assert "LANE_SHORTFALL" in [w["code"] for w in engine] and not {"UNKNOWN_PLATFORM", "UNMAPPED_ROLE", "NO_ROUTED_SCOPE"} & {w["code"] for w in engine}
    assert all(g["ok"] for g in r.json()["gates"])


def test_api_008_validate_returns_the_gates_and_the_engine_checks_of_a_scope_that_passes_them(client, conn, writer):
    """API-008 as superseded in its last clause (document 13): validate answers 200 with the gates; when one
    fails there is nothing for the engine to check, and when all pass its checks are the ones Calculate stores."""
    est, rev = make_estimate(client)
    _raw_lines(conn, rev, [(ln["platform"], ln["role"], ln["hours"]) for ln in GOLDEN["G-UNK"]["lines"]])
    v = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): only G5 blocks here; G2 and G3 inform
    assert v["blocking"] == ["G5"] and v["engine_checks"] == []
    est, rev = build(client, "G-T04")                                    # 321 h: the lane shortfall, a check that is not a gate
    assert calculate(client, rev, TESTER).status_code == 200
    v = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    calc = calculate(client, rev, TESTER).json()
    assert v["blocking"] == [] and [c["code"] for c in v["engine_checks"]] == ["LANE_SHORTFALL"]
    assert [c["code"] for c in v["engine_checks"]] == [w["code"] for w in calc["warnings"] if w.get("source") == "engine"]


def test_api_011_removing_a_line_after_calculating_keeps_the_stored_run(client, conn, writer):
    est, rev = build(client, "G-T02")
    run_id = calculate(client, rev, TESTER).json()["run_id"]
    before = conn.execute("SELECT line_id, staffed_hours FROM estimate.line_allocation WHERE run_id = %s ORDER BY line_no", (run_id,)).fetchall()
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][1]["line_id"]
    assert client.delete(f"/api/lines/{line_id}", headers=TESTER).status_code == 200
    after = conn.execute("SELECT line_id, staffed_hours FROM estimate.line_allocation WHERE run_id = %s ORDER BY line_no", (run_id,)).fetchall()
    assert after == before
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["calculation_stale"] is True and payload["full_estimate"]["stale"] is True


def test_api_012_deleting_an_estimate_removes_every_output(client, conn, writer):
    est, rev = build(client, "G-T02")
    run_id = calculate(client, rev, TESTER).json()["run_id"]
    audits = conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'DELETE_ESTIMATE'").fetchone()["n"]
    assert client.delete(f"/api/estimates/{est}", headers=TESTER).status_code == 200
    for table in ("staffing_row", "role_allocation", "phase_allocation", "line_allocation", "calculation_result"):
        assert conn.execute(f"SELECT count(*) AS n FROM estimate.{table} WHERE run_id = %s", (run_id,)).fetchone()["n"] == 0, table  # noqa: S608
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'DELETE_ESTIMATE'").fetchone()["n"] == audits + 1


def test_api_013_published_versions_and_frozen_revisions_are_refused_as_rules(client, conn, writer):
    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        with conn.transaction():
            conn.execute("UPDATE estimate.calculation_rule_version SET params = '{}' WHERE rule_version = 'v2.0.0'")
    assert exc.value.diag.constraint_name == "rule_version_is_published"
    from app.errors import translate_db_error
    mapped = translate_db_error(exc.value)
    assert mapped.status_code == 409 and mapped.detail["code"] == "RULES_PUBLISHED"
    # a write to a frozen revision through the database guard maps to REVISION_IMMUTABLE, not 500
    est, rev = build(client, "G-T01")
    calculate(client, rev, TESTER)
    client.post(f"/api/estimates/{est}/revisions", headers=TESTER)
    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        with conn.transaction():
            conn.execute("UPDATE estimate.estimate_line SET quantity = 9 WHERE revision_id = %s", (rev,))
    mapped = translate_db_error(exc.value)
    assert mapped.status_code == 409 and mapped.detail["code"] == "REVISION_IMMUTABLE"


def test_api_014_a_version_1_run_keeps_its_hash_and_is_not_stale_until_calculated(client, conn, writer):
    """A revision calculated by version 1 carries rule_version 'v1-hours-only', no rate card and a
    v1 result row. Its hash is the v1 hash (no rate_card_version key), the pinned value for the
    snapshot below, and the revision reads as not stale and as on outdated rules."""
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "selected_complexity": 2, "quantity": 3})
    conn.execute("UPDATE estimate.estimate_revision SET rule_version = 'v1-hours-only' WHERE revision_id = %s", (rev,))
    row = conn.execute("SELECT * FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()
    from app.snapshot import line_rows
    lines = line_rows(conn, rev)
    snapshot = input_snapshot(row, lines)
    assert "rate_card_version" not in snapshot
    v1_hash = input_hash(snapshot)
    # the pin: the v1 snapshot of exactly these fields hashes as v1.37.0 hashed it
    pinned = {"rule_version": "v1-hours-only", "capability_release_id": row["capability_release_id"],
              "settings": {"overall_complexity": "Medium", "overall_size": "Medium", "risk_level": "Medium", "new_logo": False,
                           "delivery_location": "Onshore"},
              "lines": [{k: lines[0][k] for k in ("line_no", "line_kind", "si_id", "snap_platform", "snap_group", "snap_template_name",
                                                   "snap_role", "snap_estimating_factor", "snap_level_1_hours", "snap_level_2_hours",
                                                   "snap_level_3_hours", "selected_complexity", "quantity", "adjusted_hours")}]}
    assert input_hash(pinned) == v1_hash
    conn.execute("UPDATE estimate.estimate_line l SET resolved_hours = estimate.line_resolved_hours(l) WHERE revision_id = %s", (rev,))
    run_id = conn.execute(
        "INSERT INTO estimate.calculation_run (revision_id, rule_version, rate_card_version, input_hash, status, warnings, run_by) "
        "VALUES (%s, 'v1-hours-only', NULL, %s, 'SUCCEEDED', '[]', 'v1') RETURNING run_id", (rev, v1_hash)).fetchone()["run_id"]
    conn.execute("INSERT INTO estimate.calculation_result (run_id, scope_hours, hours_by_role, hours_by_platform) VALUES (%s, 48, '{}', '{}')", (run_id,))
    conn.execute("UPDATE estimate.estimate_revision SET status = 'CALCULATED' WHERE revision_id = %s", (rev,))
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["calculation_stale"] is False and payload["latest_run"]["input_hash"] == v1_hash
    assert payload["full_estimate"] is None and payload["rules_outdated"] is True and payload["rate_card_outdated"] is False
    calc = calculate(client, rev, TESTER).json()
    assert calc["input_hash"] != v1_hash and calc["rule_version"] == "v2.0.0"
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["calculation_stale"] is False and payload["rules_outdated"] is False and payload["full_estimate"] is not None


@pytest.fixture
def margin_viewer(conn):
    grant(conn, "margin.viewer@zennify.com", "MARGIN_VIEWER")
    return MARGIN_VIEWER


# ---- Phase 6 additions to the payload (document 12 §1 principle 2, §2, §4) ----

def test_the_payload_explains_its_derived_values_and_labels_every_route(client, conn, writer, margin_viewer):
    est, rev = build(client, "G-LT01", headers=MARGIN_VIEWER)
    fe = calculate(client, rev, MARGIN_VIEWER).json()["full_estimate"]
    ex = fe["explanations"]
    assert ex["size"] == "Size Small: 266 build hours, below 400 (P17)"
    assert ex["role_tier"].startswith("Role tier Medium: the higher of complexity Medium and size Small")
    assert ex["contingency"] == "Contingency 5 % for Medium risk (P20)"
    assert ex["total_weeks"].startswith("14 weeks:") and "builder" in ex["builders"]
    labels = {l["line_no"]: l["route_label"] for l in fe["lines"]}
    assert labels[1] == "Consultant lane, Financial Services Cloud" and labels[6] == "Developer lane, MuleSoft"
    assert labels[8] == "Change management pool" and labels[9] == "Data Architect pool" and labels[10] == "Not used by the rules"      # CHANGED 2026-11-18: the Solution Architect line is excluded (D12 removed)
    # the stored run says the same as the engine
    stored = client.get(f"/api/revisions/{rev}", headers=MARGIN_VIEWER).json()
    assert stored["full_estimate"]["explanations"] == ex
    assert {l["line_no"]: l["route_label"] for l in stored["full_estimate"]["lines"]} == labels
    # the settings modal's footer and risk pills (document 12 §2)
    assert stored["rules_in_force"] == {"rule_version": "v2.0.0", "rate_card_version": "PSA-2026-10-16",
                                        "contingency_pct": {"Low": 0, "Medium": 0.05, "High": 0.1}}
    # Try changes carries the explanations of the tried settings
    tried = client.post(f"/api/revisions/{rev}/try", headers=MARGIN_VIEWER,
                        json={"complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"}).json()["tried"]
    assert tried["explanations"]["contingency"] == "Contingency 10 % for High risk (P21)" and "Role tier High" in tried["explanations"]["role_tier"]


def test_my_estimates_carries_the_price_and_the_rules_updated_marker(client, conn, writer):
    est, rev = build(client, "G-LT01")
    row = next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["estimate_id"] == est)
    assert row["scope_hours"] is None and row["revenue_with_contingency"] is None and row["rules_outdated"] is False
    calculate(client, rev, TESTER)
    row = next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["estimate_id"] == est)
    assert D(str(row["scope_hours"])) == 390 and D(str(row["revenue_with_contingency"])) == D("437220.00")
    assert row["rules_outdated"] is False and row["calculation_stale"] is False
    assert "cost" not in row
    # the active rule set moves on (a published successor): the row says so until the revision is calculated again
    conn.execute("INSERT INTO estimate.calculation_rule_version (rule_version, description, is_active, state, params, based_on, created_by, published_by, published_at) "
                 "SELECT 'v2.9.0-test', 'test successor', false, 'PUBLISHED', params, 'v2.0.0', 'test', 'test', now() FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'")
    conn.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE rule_version = 'v2.0.0'")
    conn.execute("UPDATE estimate.calculation_rule_version SET is_active = true WHERE rule_version = 'v2.9.0-test'")
    row = next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["estimate_id"] == est)
    assert row["rules_outdated"] is True
    calculate(client, rev, TESTER)
    row = next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["estimate_id"] == est)
    assert row["rules_outdated"] is False
