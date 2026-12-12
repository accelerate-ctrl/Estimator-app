"""The engine's optional timeline input (PLAN.md §72.3; approved 2026-12-12).

Without it the engine is the rules alone: the golden vectors are reproduced exactly (test_engine_golden.py runs
unchanged) and an empty adjustment gives the same result. With it the calculated phases are produced as always,
the differences are laid over them, and the plan, its prices and the line trace are built on the adjusted phases
by the same rules. Expected timelines here are worked by hand from the calculated ones; no expected figure is
taken from the engine except where a test compares the engine with itself.
"""
from decimal import Decimal as D

import pytest

from app.engine import run
from app.engine.timeline import PHASE_KEYS, adjust, phases_of, sprints_in
from engine_cases import GOLDEN_CASES, GOLDEN_EXPECTED, PARAMS, RATES, d15_sums_hold, diffs, lines_of, run_case

DEAL = {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}
# the worked estimate of refined_estimates.py: 320 Developer and 160 Consultant hours; 4 sprints, 19 weeks
LINES = [{"id": "L1", "line_no": 1, "platform": "Financial Services Cloud", "role": "Developer", "hours": 320},
         {"id": "L2", "line_no": 2, "platform": "Financial Services Cloud", "role": "Consultant", "hours": 160}]
CALCULATED = {"pre": 1, "disc": 2, "s0": 1, "build": 8, "uat": 2, "train": 2, "golive": 1, "post": 2}
SPRINT_WEEKS = int(PARAMS["time"]["sprintLengthWeeks"])


def go(timeline=None):
    return run(LINES, DEAL, PARAMS, RATES, timeline=timeline)


def picture(result):
    """Everything a run decides, for comparing one run with another."""
    return ([(p.key, p.weeks, p.start, p.end) for p in result.phases],
            [(r.row_key, r.seq, r.weekly, r.hours, r.revenue, r.cost) for r in result.rows],
            result.lines, result.totals, result.derived, [(c.code, c.text) for c in result.checks], result.fact_record)


def weeks_of(result):
    return {p.key: p.weeks for p in result.phases}


def contiguous(result):
    at = 1
    for p in result.phases:
        if p.weeks:
            assert (p.start, p.end) == (at, at + p.weeks - 1), p
        else:
            assert p.start is None and p.end is None
        at += p.weeks
    return at - 1


# ---- no adjustment: the rules alone -------------------------------------------------------------------------
@pytest.mark.parametrize("case_id", list(GOLDEN_CASES))
def test_no_adjustment_and_an_empty_one_reproduce_the_golden_vectors(case_id):
    case = GOLDEN_CASES[case_id]
    plain = run_case(case)
    for nothing in (None, {}):
        result = run(lines_of(case), case["deal"], PARAMS, RATES, timeline=nothing)
        assert not diffs(result, GOLDEN_EXPECTED[case_id])
        assert picture(result) == picture(plain) and result.timeline is None


def test_the_worked_estimate_is_the_calculated_timeline():
    base = go()
    assert weeks_of(base) == CALCULATED and base.derived["total_weeks"] == 19 and base.derived["sprints"] == 4


# ---- one more sprint ----------------------------------------------------------------------------------------
def test_one_more_sprint_lengthens_build_alone_and_rebuilds_the_plan_and_every_total():
    base, more = go(), go({"build": {"delta_sprints": 1}})
    assert weeks_of(more) == {**CALCULATED, "build": 8 + SPRINT_WEEKS}            # only Build changes length
    assert contiguous(more) == more.derived["total_weeks"] == 19 + SPRINT_WEEKS
    assert more.derived["build_weeks"] == 8 + SPRINT_WEEKS and more.derived["sprints"] == 5
    # what the scope decides is untouched: size, tier, builders, contingency percentage, scope and build hours
    for key in ("size", "role_tier", "builders", "largest_lane_hours"):
        assert more.derived[key] == base.derived[key]
    for key in ("scope_hours", "build_hours", "contingency_pct"):
        assert more.totals[key] == base.totals[key]
    # the plan is rebuilt: every row spans the new weeks, and staffed hours, revenue, cost, contingency and margin all move
    assert all(len(r.weekly) == 19 + SPRINT_WEEKS for r in more.rows)
    for key in ("staffed_hours", "revenue", "cost", "contingency", "revenue_with_contingency", "margin", "margin_before_contingency"):
        assert more.totals[key] != base.totals[key], key
    # and it is the rules' plan: the totals are the sum of the rows, the line trace reconciles
    assert more.totals["staffed_hours"] == sum(r.hours for r in more.rows)
    assert more.totals["revenue"] == sum(r.revenue for r in more.rows) and d15_sums_hold(more)
    assert more.totals["contingency"] == (more.totals["revenue"] * more.totals["contingency_pct"]).quantize(D("0.01"))
    assert more.timeline["calculated_total_weeks"] == 19 and more.timeline["calculated_sprints"] == 4
    assert more.timeline["phases"] == [{"key": "build", "label": "Build", "calculated_weeks": 8, "weeks": 8 + SPRINT_WEEKS,
                                        "delta_weeks": 0, "delta_sprints": 1}]


def test_the_build_lanes_are_staffed_over_the_adjusted_build_weeks_by_the_lane_rule():
    """320 Developer hours over 10 Build weeks: no full-time builder (320 < 40 × 10), 32 a week rounded to the
    nearest 5 is 30, for 10 weeks. The rule (document 11 §7.1) is the same; only the weeks it is given differ."""
    more = go({"build": {"delta_sprints": 1}})
    dev = next(r for r in more.rows if r.row_key == "lane:Financial Services Cloud|developer|pt")
    assert dev.weekly[4:14] == [D(30)] * 10 and dev.weekly[:4] == [D(0)] * 4
    assert not any(r.row_key == "lane:Financial Services Cloud|developer|ft" for r in more.rows)


# ---- a week added to, and taken from, each phase ------------------------------------------------------------
@pytest.mark.parametrize("phase", PHASE_KEYS)
@pytest.mark.parametrize("delta", (1, -1))
def test_a_week_added_to_and_taken_from_each_phase(phase, delta):
    base, result = go(), go({phase: {"delta_weeks": delta}})
    assert weeks_of(result) == {**CALCULATED, phase: CALCULATED[phase] + delta}
    assert contiguous(result) == result.derived["total_weeks"] == 19 + delta
    assert all(len(r.weekly) == 19 + delta for r in result.rows) and d15_sums_hold(result)
    assert result.totals["staffed_hours"] == sum(r.hours for r in result.rows) != base.totals["staffed_hours"]
    assert result.derived["sprints"] == sprints_in(result.derived["build_weeks"], PARAMS)


def test_a_zero_week_phase_stays_in_the_list_and_the_others_close_up():
    result = go({"pre": {"delta_weeks": -1}, "golive": {"delta_weeks": -1}})
    by = {p.key: p for p in result.phases}
    assert [p.key for p in result.phases] == list(PHASE_KEYS)
    assert (by["pre"].weeks, by["pre"].start, by["pre"].end) == (0, None, None) and (by["disc"].start, by["disc"].end) == (1, 2)
    assert by["golive"].weeks == 0 and by["post"].start == by["train"].end + 1
    assert contiguous(result) == 17 and d15_sums_hold(result)


def test_weeks_and_sprints_on_build_add_up_and_a_part_sprint_counts_as_one():
    result = go({"build": {"delta_sprints": 1, "delta_weeks": 1}})
    assert result.derived["build_weeks"] == 8 + SPRINT_WEEKS + 1 and result.derived["sprints"] == sprints_in(8 + SPRINT_WEEKS + 1, PARAMS) == 6


# ---- a difference, not a step; set then clear ---------------------------------------------------------------
def test_a_difference_is_whole_not_a_step_and_clearing_returns_the_calculated_figures_exactly():
    base = go()
    once, again = go({"uat": {"delta_weeks": 1}}), go({"uat": {"delta_weeks": 1}})
    assert picture(once) == picture(again) and weeks_of(once)["uat"] == 3              # +1 given twice is one week more
    for back in (go({"uat": {"delta_weeks": 0}}), go({"uat": {"delta_weeks": 0, "delta_sprints": 0}}), go({}), go(None)):
        assert weeks_of(back) == CALCULATED
        assert [(r.row_key, r.weekly, r.hours, r.revenue, r.cost) for r in back.rows] == [(r.row_key, r.weekly, r.hours, r.revenue, r.cost) for r in base.rows]
        assert back.totals == base.totals and back.lines == base.lines and back.derived == base.derived


def test_the_fact_record_keeps_what_the_rules_gave_beside_the_adjusted_weeks():
    result = go({"build": {"delta_sprints": 1}, "uat": {"delta_weeks": -1}})
    derived = {e["key"]: e for e in result.fact_record["derived"]}
    assert derived["phase:build"]["inputs"]["weeks"] == 8 and derived["phase:build"]["inputs"]["adjusted_weeks"] == 10
    assert (derived["phase:build"]["inputs"]["start_week"], derived["phase:build"]["inputs"]["end_week"]) == (5, 14)
    assert derived["phase:uat"]["inputs"]["adjusted_weeks"] == 1 and "adjusted_weeks" not in derived["phase:pre"]["inputs"]
    assert derived["total_weeks"]["inputs"]["total_weeks"] == 20 and derived["total_weeks"]["inputs"]["calculated_total_weeks"] == 19
    assert derived["sprints"]["inputs"]["sprints"] == 4                                 # the sprints the builders need: the rules' own


# ---- what the engine refuses (the application refuses these first, with a message) --------------------------
@pytest.mark.parametrize("timeline", [{"pre": {"delta_weeks": -2}}, {"uat": {"delta_sprints": 1}}, {"design": {"delta_weeks": 1}},
                                      {"build": {"delta_weeks": 0.5}}])
def test_an_impossible_adjustment_is_an_error_never_a_silently_different_timeline(timeline):
    with pytest.raises(ValueError):
        go(timeline)


def test_adjust_reads_only_the_sprint_length_from_the_rule_set():
    phases = phases_of(4, DEAL, PARAMS)
    longer_sprints = {**PARAMS, "time": {**PARAMS["time"], "sprintLengthWeeks": 3}}
    assert {p.key: p.weeks for p in adjust(phases, {"build": {"delta_sprints": 2}}, longer_sprints)}["build"] == 8 + 2 * 3
    assert {p.key: p.weeks for p in adjust(phases, {"build": {"delta_sprints": 2}}, {"time": {"sprintLengthWeeks": SPRINT_WEEKS}})}["build"] == 8 + 2 * SPRINT_WEEKS
