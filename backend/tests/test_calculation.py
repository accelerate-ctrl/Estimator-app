"""The calculation seam: v1-hours-only, reproducible input hash, warnings."""
from conftest import TESTER, make_estimate


def _setup(client):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER,
                json={"si_id": "SI-DC-037", "selected_complexity": 2, "quantity": 3})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER,
                json={"si_id": "SI-MS-001", "selected_complexity": 1, "quantity": 1})
    return est, rev


def test_hours_by_role_and_platform(client, writer, conn):
    est, rev = _setup(client)
    ms = conn.execute("SELECT role_name, level_1_hours, platform_name FROM gsim.scope_item WHERE si_id='SI-MS-001'").fetchone()
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert run["status"] == "SUCCEEDED" and run["rule_version"] == "v1-hours-only"
    expected_ms = float(ms["level_1_hours"])
    assert run["scope_hours"] == 48 + expected_ms
    assert run["hours_by_platform"]["Data Cloud"] == 48
    assert run["hours_by_platform"][ms["platform_name"]] == expected_ms
    assert run["hours_by_role"]["Consultant"] >= 48
    rev_status = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["status"]
    assert rev_status == "CALCULATED"


def test_same_input_same_hash_and_result(client, writer):
    _, rev = _setup(client)
    first = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    second = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert first["input_hash"] == second["input_hash"]
    assert first["scope_hours"] == second["scope_hours"]
    assert first["run_id"] != second["run_id"]  # every run is recorded


def test_changed_input_changes_the_hash(client, writer):
    _, rev = _setup(client)
    first = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    client.patch(f"/api/lines/{line_id}", headers=TESTER, json={"quantity": 4})
    second = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert first["input_hash"] != second["input_hash"]
    assert second["scope_hours"] == first["scope_hours"] - 48 + 64  # 16 x 4


def test_override_wins_over_tier_times_quantity(client, writer):
    _, rev = _setup(client)
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    client.patch(f"/api/lines/{line_id}", headers=TESTER,
                 json={"adjusted_hours": 100, "adjustment_reason": "fixed bid"})
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert run["hours_by_platform"]["Data Cloud"] == 100  # adjusted, not 48


def test_validate_reports_the_three_warning_kinds(client, writer):
    est, rev = make_estimate(client)
    line1 = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    client.patch(f"/api/lines/{line1['line_id']}", headers=TESTER,
                 json={"adjusted_hours": 9, "adjustment_reason": "why not"})
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER,
                json={"si_id": "SI-FSC-032"})  # one of the 13 legitimately blank Estimating Factors
    client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "Bespoke widget", "platform": "Data Cloud", "group": "Custom",
        "description": "bespoke", "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3})
    result = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    kinds = {w["warning"] for w in result["warnings"]}
    assert kinds == {"OVERRIDE_PRESENT", "CUSTOM_LINE", "BLANK_ESTIMATING_FACTOR"}
    assert result["blocking"] == []


def test_custom_line_must_be_monotonic(client, writer):
    _, rev = make_estimate(client)
    r = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "Broken", "platform": "Data Cloud", "description": "x",
        "level_1_hours": 9, "level_2_hours": 2, "level_3_hours": 3})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "HOURS_NOT_MONOTONIC"
