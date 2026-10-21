"""The edge-case catalogue (handoff_v2/qa/edge_cases): 47 cases whose expectations were computed
by an independent cell-by-cell transcription of the workbook, not by this engine."""
import pytest

from engine_cases import EDGE_CASES, EDGE_EXPECTED, RATES, d15_sums_hold, diffs, run_case


@pytest.mark.parametrize("case_id", list(EDGE_CASES))
def test_edge_case(case_id):
    result = run_case(EDGE_CASES[case_id])
    problems = diffs(result, EDGE_EXPECTED[case_id])
    assert not problems, "\n".join(problems)
    assert d15_sums_hold(result)


def test_ec_17a_rate_zero_is_not_a_missing_rate():
    rates = {**RATES, "Consultant": {"bill": 0, "cost": 0}}
    result = run_case(EDGE_CASES["EC-17a"], rates=rates)
    assert not [c for c in result.checks if c.code.startswith("MISSING")]
    consultant_rows = [r for r in result.rows if r.priced_as == "Consultant"]
    assert consultant_rows and all(r.revenue == 0 and r.cost == 0 for r in consultant_rows)


def test_ec_17b_a_missing_rate_is_zero_and_reported():
    rates = {k: v for k, v in RATES.items() if k != "Consultant"}
    result = run_case(EDGE_CASES["EC-17b"], rates=rates)
    codes = {c.code: c for c in result.checks}
    assert "MISSING_RATE" in codes and "MISSING_COST_RATE" in codes and "Consultant" in codes["MISSING_RATE"].text
    unpriced = [r for r in result.rows if r.priced_as == "Consultant"]
    assert {r.staffing_role for r in unpriced} == {"Consultant", "Business Analyst Consultant"}
    assert all(r.bill_rate == 0 and r.revenue == 0 for r in unpriced)
