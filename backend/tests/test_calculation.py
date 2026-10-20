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
    assert run["status"] == "SUCCEEDED" and run["rule_version"] == "v2.0.0"      # the active rule set (version 2; handoff_v2/docs/13 §11)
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


# ---- the run and the lines in front of it ----------------------------------
# A total belongs to the run that produced it. The export has always refused a
# workbook whose lines no longer match its run; until now every screen showed
# the same stale figure without saying so, and a line changed after a run read
# as the old arithmetic — "40 x 3 = 48 h" on the open line.

def test_line_carries_its_current_hours_not_the_last_runs(client, writer):
    _, rev = _setup(client)
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert line["current_hours"] == line["resolved_hours"] == 48  # Medium 16 x 3

    client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"selected_complexity": 3})
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert line["current_hours"] == 120        # High 40 x 3, what the line now says
    assert line["resolved_hours"] == 48        # what the last run wrote, kept as the run's record


def test_calculation_stale_tracks_whether_a_run_describes_these_lines(client, writer):
    _, rev = _setup(client)
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is False
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is False

    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    client.patch(f"/api/lines/{line_id}", headers=TESTER, json={"quantity": 4})
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is True

    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is False


def test_a_deal_setting_change_makes_the_total_stale(client, writer):
    _, rev = _setup(client)
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={
        "overall_complexity": "High", "risk_level": "Low",            # size is derived (B3), so the four settings
        "new_logo": True, "delivery_location": "Offshore"})
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is True


def test_returning_to_a_calculated_input_is_not_stale(client, writer):
    """Staleness asks whether a run describes these lines, not whether anything
    was ever touched — so undoing a change is as good as recalculating."""
    _, rev = _setup(client)
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    client.patch(f"/api/lines/{line_id}", headers=TESTER,
                 json={"adjusted_hours": 99, "adjustment_reason": "capped"})
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is True
    client.patch(f"/api/lines/{line_id}", headers=TESTER, json={"clear_override": True})
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["calculation_stale"] is False


def test_the_shown_run_is_the_one_that_describes_the_lines(client, writer):
    """calculation_run.run_at defaults to now(), the transaction clock, so two
    runs in one transaction tie on it and 'the latest' is arbitrary. The run
    shown is chosen by what it calculated, which is never ambiguous."""
    _, rev = _setup(client)
    first = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={
        "overall_complexity": "High", "risk_level": "Low",            # size is derived (B3), so the four settings
        "new_logo": True, "delivery_location": "Offshore"})
    second = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert first["input_hash"] != second["input_hash"]
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["latest_run"]["input_hash"] == second["input_hash"]
    assert payload["calculation_stale"] is False


def test_a_new_revision_starts_with_no_run_of_its_own(client, writer):
    est, rev = _setup(client)
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    new = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()
    assert new["latest_run"] is None and new["calculation_stale"] is False
    assert [l["current_hours"] for l in new["lines"]][0] == 48  # carried forward from the snapshot


def test_clearing_an_override_and_setting_one_at_once_is_refused(client, writer):
    """`if clear_override: ... elif adjusted_hours is not None:` answered the
    first and said nothing about the second, so "replace the override with 12"
    silently cleared it. Neither reading is safe to guess at."""
    _, rev = _setup(client)
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    client.patch(f"/api/lines/{line_id}", headers=TESTER,
                 json={"adjusted_hours": 99, "adjustment_reason": "capped"})
    r = client.patch(f"/api/lines/{line_id}", headers=TESTER,
                     json={"clear_override": True, "adjusted_hours": 12, "adjustment_reason": "replace it"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "OVERRIDE_AMBIGUOUS"
    # and the override it was ambiguous about is exactly as it was
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert float(line["adjusted_hours"]) == 99 and line["adjustment_reason"] == "capped"
