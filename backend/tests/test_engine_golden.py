"""ENG-001..009 (handoff_v2/docs/13 §3): the 23 golden vectors and the engine's own rules."""
from decimal import Decimal as D

import pytest

from app.engine import run, canon
from app.engine.normalise import role_key
from engine_cases import GOLDEN_CASES, GOLDEN_EXPECTED, PARAMS, RATES, d15_sums_hold, diffs, lines_of, run_case


@pytest.mark.parametrize("case_id", list(GOLDEN_CASES))
def test_eng_001_golden_vector(case_id):
    result = run_case(GOLDEN_CASES[case_id])
    problems = diffs(result, GOLDEN_EXPECTED[case_id])
    assert not problems, "\n".join(problems)
    assert d15_sums_hold(result)
    assert sum((l["hours"] for l in result.lines), D(0)) == result.totals["scope_hours"]


@pytest.mark.parametrize("case_id", list(GOLDEN_CASES))
def test_eng_002_determinism(case_id):
    a, b = run_case(GOLDEN_CASES[case_id]), run_case(GOLDEN_CASES[case_id])
    assert [(r.row_key, r.weekly, r.hours, r.revenue) for r in a.rows] == [(r.row_key, r.weekly, r.hours, r.revenue) for r in b.rows]
    assert a.lines == b.lines and a.totals == b.totals and [c.code for c in a.checks] == [c.code for c in b.checks]


def test_eng_003_platform_normalisation():
    for spelling in ("mulesoft", " MuleSoft ", "Mule Soft", "ANYPOINT", "MuleSoft Anypoint Platform", "PLT-MS", "MS"):
        assert canon(spelling, PARAMS) == "MuleSoft", spelling
    assert canon("Financial services cloud", PARAMS) == "Financial Services Cloud"
    assert canon("Salesforce Service Cloud", PARAMS) == "Salesforce Service Cloud"
    result = run([{"id": "L1", "line_no": 1, "platform": "Salesforce Service Cloud", "role": "Developer", "hours": 100}],
                 {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}, PARAMS, RATES)
    assert [c.code for c in result.checks if c.code == "UNKNOWN_PLATFORM"] == ["UNKNOWN_PLATFORM"]
    assert result.lines[0]["normalized_platform"] == "Salesforce Service Cloud" and result.lines[0]["route"] == "lane:Salesforce Service Cloud|developer"


def test_eng_005_a_zero_hour_line_routes_nowhere_and_receives_nothing():
    case = {"deal": {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"},
            "lines": [{"platform": "Data Cloud", "role": "Consultant", "hours": 100}, {"platform": "Data Cloud", "role": "Developer", "hours": 0}]}
    result = run_case(case)
    zero = result.lines[1]
    assert zero["route"] == "none" and zero["staffed_hours"] == 0 and zero["revenue"] == 0 and zero["cost"] == 0
    assert len(result.lines) == 2 and d15_sums_hold(result)


def test_eng_006_all_rates_zero_gives_null_margins_and_no_missing_rate():
    zero_rates = {role: {"bill": 0, "cost": 0} for role in RATES}
    result = run_case(GOLDEN_CASES["G-LT01"], rates=zero_rates)
    assert result.totals["revenue"] == 0 and result.totals["revenue_with_contingency"] == 0 and result.totals["cost"] == 0
    assert result.totals["margin"] is None and result.totals["margin_before_contingency"] is None
    assert not [c for c in result.checks if c.code in ("MISSING_RATE", "MISSING_COST_RATE")]
    assert result.totals["staffed_hours"] == GOLDEN_EXPECTED["G-LT01"]["totals"]["staffedHours"]


def test_eng_007_no_routed_scope():
    case = {"deal": {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"},
            "lines": [{"platform": "FSC", "role": "Tester", "hours": 40}, {"platform": "FSC", "role": "QA", "hours": 20}]}
    result = run_case(case)
    assert result.derived["total_weeks"] == 10
    assert [(r.staffing_role, r.hours) for r in result.rows] == [("Principal Consultant", D(50))]
    assert [l["staffed_hours"] for l in result.lines] == [D("33.333333"), D("16.666667")]
    assert sorted(c.code for c in result.checks) == ["NO_ROUTED_SCOPE", "UNMAPPED_ROLE"]
    assert d15_sums_hold(result)
    assert all(r.drivers for r in result.rows)


def test_eng_008_roles_match_by_key_without_aliases():
    def one(role):
        return run([{"id": "L1", "line_no": 1, "platform": "Data Cloud", "role": role, "hours": 100}],
                   {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"}, PARAMS, RATES)
    base = one("Developer")
    for spelling in (" developer ", "DEVELOPER"):
        other = one(spelling)
        assert [(r.row_key, r.weekly, r.revenue) for r in other.rows] == [(r.row_key, r.weekly, r.revenue) for r in base.rows]
        assert other.totals == base.totals
        assert other.lines[0]["role"] == spelling          # stored as written, never rewritten
    dev = one("Dev")
    assert dev.lines[0]["route"] == "excluded" and "UNMAPPED_ROLE" in [c.code for c in dev.checks]
    assert role_key("  Change   Management Consultant ") == "change management consultant"


def test_eng_009_change_management_row_type():
    seen = 0
    for case_id, expected in GOLDEN_EXPECTED.items():
        result = run_case(GOLDEN_CASES[case_id])
        for r in result.rows:
            if r.role_key == "changeManagement":
                assert r.row_type == "Scoped hours, spread evenly"
                seen += 1
        assert sum(1 for x in expected["rows"] if x["role"] == "Change Management Consultant") == \
            sum(1 for r in result.rows if r.role_key == "changeManagement")
    assert seen == 6
