"""DRAFT for package P3 (PLAN.md 53.4 P3, 53.5): the engine on the refined model.

Proves, for `app.engine.run(lines, deal, params, rates)`:
  1  the regenerated golden file exactly (23 cases) and the nine hand-worked cases of hand_worked.md;
  2  for random scopes, each shared role's weekly hours = the nearest band of pct x its base, flat
     across its span (PLAN 52.12 "Shared roles"), the base being read from the run's own lanes;
  3  for random scopes, the whole output equals a calculation written from PLAN 52.3 that shares
     no code with the engine (`independent_shared_roles.py`);
  4  the boundaries: ties going up at 15 and 30, just below each, the Solution Architect minimum;
  5  case and spacing variants of every role, every platform and the MuleSoft label give identical
     output (PLAN 52.6, 52.12 "Matching");
  6  the output carries `lanes` and `fact_record`, with an entry per derived value and per row
     (PLAN 52.8, 53.4 P3);
  7  the hours-over-the-span base is gone, and no band value is written into the engine.

Expected to FAIL before P3 is built (the current engine computes Band(pct x hours / span weeks)
and has no `fact_record`).

ASSUMPTIONS (where the plan does not fix an interface detail; the builder matches these or tells QA)

  E1  The expected file is read from handoff_v2/qa/refined/ until the file of record is regenerated
      (refined_support.GOLDEN_EXPECTED).
  E2  `run` keeps its signature and `EngineResult` its attributes: derived (dict with size,
      role_tier, builders, sprints, build_weeks, total_weeks, largest_lane_hours), phases, rows
      (Row: row_key, role_key, staffing_role, platform_scope, row_type, headcount, weekly, hours,
      bill_rate, revenue, cost_rate, cost, drivers), lines (dicts), checks (code), totals (dict),
      lanes. Row keys and role keys are those of document 11 section 8.
  E3  `ratioRoles.bands` is read from `params` on every run; a rule set without it is not run
      (validation refuses it), so nothing is asserted about that case here.
  E4  `result.lanes` is a list of dicts in lane order with at least: platform, kind, hours, the
      full-time headcount ("ft" or "full_time"), the part-time weekly rate ("pRate" or
      "part_time_rate"), allocated, variance. Either spelling is accepted (refined_support.lane_value).
  E5  `result.fact_record` is JSON-serialisable and has two collections, "derived" and "rows",
      each either a dict keyed by the entry's key or a list of entries carrying "key". Every entry
      has "rule" (non-empty text), "branch" (text), "params" (dict: dotted parameter path -> the
      value read) and "lines" (list of line ids). Derived keys: build_hours, size, role_tier,
      builders, sprints, total_weeks, contingency and phase:<key> for the eight phases. Row keys:
      the row's row_key. If the builder names these differently, only FACT_DERIVED_KEYS and
      `_entries` below need changing.
  E6  RATIO_CAPPED is raised for a shared role when pct x base is above the highest band (with the
      seeded values the highest band and P5 are both 40, so this agrees with the wording drafted
      in document 11 section 7.2, "pct x weeklyBuildLoad > P5"). It is the only check that the
      refinement can add to a golden case (G-7P). See REVIEW_NOTES.md item 3.
  E7  Row revenue and cost are compared exactly on whole-hour grids with the seeded rates. Nothing
      here depends on whether a row's money is quantised before the total (document 11 section 2
      says "exact"; the engine keeps cents per row).
"""
import copy
import json
from decimal import Decimal as D

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from app.engine import run

from refined_support import (DEAL, GOLDEN_BASES, GOLDEN_CASES, GOLDEN_EXPECTED, GOLDEN_EXPECTED_QA, HAND_CASES, PARAMS, RATES, d, lane_load,
                             lane_value, lines_of, nearest_band, reconciles, refined_params, result_diffs, signature)
import independent_shared_roles as independent  # noqa: E402  (refined_support puts handoff_v2/qa/refined on the path)

MANY = settings(max_examples=500, deadline=None, database=None, suppress_health_check=[HealthCheck.too_slow])
SHARED_PCT = {"pm": "projectManagerPct", "ba": "businessAnalystPct", "qa": "offshoreQaPct", "damule": "dataArchitectMulesoftPct"}
FACT_DERIVED_KEYS = ["build_hours", "size", "role_tier", "builders", "sprints", "total_weeks", "contingency"] + \
                    [f"phase:{k}" for k in ("pre", "disc", "s0", "build", "uat", "train", "golive", "post")]


def run_case(case, params=PARAMS, rates=RATES):
    return run(lines_of(case), case["deal"], params, rates)


def one_lane(hours, role="Developer", platform="Data Cloud", **deal):
    return run([{"id": "L1", "line_no": 1, "platform": platform, "role": role, "hours": hours}], {**DEAL, **deal}, PARAMS, RATES)


def row(result, key):
    found = [r for r in result.rows if r.row_key == key]
    return found[0] if found else None


def is_mule(platform, params):
    return independent.key(platform) == independent.key(params["platformLabels"]["mulesoft"])


# ---- 1. the golden file and the hand-worked cases ---------------------------------------------------
def test_the_golden_file_has_the_23_cases():
    assert len(GOLDEN_CASES) == 23 and set(GOLDEN_CASES) == set(GOLDEN_EXPECTED)


def test_the_file_of_record_is_the_independent_file():
    """Added on adoption (assumption E1): handoff_v2/tests/v2_golden_expected.json was copied from the
    QA file, which no engine code produced; the two must stay the same expected values."""
    assert GOLDEN_EXPECTED == GOLDEN_EXPECTED_QA


@pytest.mark.parametrize("case_id", list(GOLDEN_CASES))
def test_golden_vector(case_id):
    result = run_case(GOLDEN_CASES[case_id])
    problems = result_diffs(result, GOLDEN_EXPECTED[case_id])
    assert not problems, "\n".join(problems)
    assert reconciles(result)


@pytest.mark.parametrize("case_id", list(HAND_CASES))
def test_hand_worked_case(case_id):
    """hand_worked.md: the rows typed from the hand working (with their row keys), then the full output."""
    case = HAND_CASES[case_id]
    result = run_case(case)
    hand = case["handWorked"]
    assert [r.row_key for r in result.rows] == [r["row_key"] for r in hand["rows"]]
    problems = result_diffs(result, {"derived": {"totalWeeks": hand["totalWeeks"], "roleTier": hand["roleTier"], "size": hand["size"]},
                                     "phases": [], "rows": hand["rows"]})
    assert not problems, "\n".join(problems)
    t = result.totals
    assert t["staffed_hours"] == d(hand["staffedHours"]) and t["revenue"] == d(hand["revenue"]) and t["cost"] == d(hand["cost"])
    assert t["contingency"] == d(hand["contingency"]) and t["revenue_with_contingency"] == d(hand["revenueWithContingency"])
    assert sorted(c.code for c in result.checks) == sorted(hand["checks"])
    problems = result_diffs(result, case["expected"])
    assert not problems, "\n".join(problems)
    assert reconciles(result)


def test_the_workbook_example_of_plan_52_3():
    """PLAN 52.3: weekly build load 40 + 20 = 60; 25 % = 15, which rounds up to 20. PLAN 53.2: 2,320 staffed hours, 527,625 revenue."""
    result = run_case(GOLDEN_CASES["G-T02"])
    for key in ("pm", "ba", "sa|Financial Services Cloud", "qa"):
        assert set(w for w in row(result, key).weekly if w) == {D(20)}, key
    assert result.totals["staffed_hours"] == 2320 and result.totals["revenue"] == D("527625")


@pytest.mark.parametrize("hours,staffed", [(40, 400), (140, 750), (320, 1125), (480, 2080), (960, 3430), (2000, 5890), (1, 335)])
def test_the_figures_of_plan_53_2(hours, staffed):
    assert one_lane(hours).totals["staffed_hours"] == staffed


# ---- 2. property: shared role = nearest band of pct x its base, flat across its span ----------------
PLATFORMS = ["Agentforce", "Data Cloud", "data cloud", "DATA CLOUD", "Marketing Cloud", "MuleSoft", "Mulesoft", "mule soft",
             "Financial Services Cloud", "FSC", "Experience Cloud", "Salesforce Personalization", "Change Management",
             "Data Migration", "Service Cloud", " Marketing Cloud Next "]
ROLES = ["Developer", "developer", " DEVELOPER ", "Consultant", "Change Management Consultant", "Data Architect",
         "Solution Architect", "Architect", "Tester", "QA", "Dev"]
HOURS = st.one_of(st.just(0), st.integers(0, 400), st.integers(0, 2500), st.decimals(min_value=0, max_value=300, places=2))
LINE = st.fixed_dictionaries({"platform": st.sampled_from(PLATFORMS), "role": st.sampled_from(ROLES), "hours": HOURS})
DEALS = st.fixed_dictionaries({"complexity": st.sampled_from(["Low", "Medium", "High"]), "risk": st.sampled_from(["Low", "Medium", "High"]),
                               "newLogo": st.booleans(), "location": st.sampled_from(["Onshore", "Nearshore", "Offshore"])})
ESTIMATE = st.tuples(st.lists(LINE, min_size=1, max_size=25), DEALS)
BAND_SETS = st.sampled_from([[10, 20, 40], [5, 15, 25], [8, 20, 50], [10, 30, 40], [2.5, 7.5, 40]])
PCTS = st.sampled_from([0, 0.05, 0.1, 0.25, 0.4, 0.5, 1])


def numbered(lines):
    return [{"id": f"L{i + 1}", "line_no": i + 1, **ln} for i, ln in enumerate(lines)]


def assert_shared_rows(result, params):
    """PLAN 52.3, row by row, from the run's own lanes."""
    rr = params["ratioRoles"]
    bands = rr["bands"]
    lanes = result.lanes
    total_weeks = result.derived["total_weeks"]
    build = next(p for p in result.phases if p.key == "build")
    load_all = sum((lane_load(l, params) for l in lanes), D(0))
    by_platform = {}
    for l in lanes:
        by_platform[l["platform"]] = by_platform.get(l["platform"], D(0)) + lane_load(l, params)
    hours_by_platform = {}
    for l in lanes:
        hours_by_platform[l["platform"]] = hours_by_platform.get(l["platform"], D(0)) + d(l["hours"])
    mule_dev = sum((lane_load(l, params) for l in lanes if is_mule(l["platform"], params) and l["kind"] == "developer"), D(0))

    def expect(key, pct, base, start, staffed=True):
        r = row(result, key)
        x = d(pct) * base
        if not staffed or x <= 0 or total_weeks - start + 1 <= 0:
            assert r is None, f"{key} is staffed at {r.weekly} with pct {pct}, base {base}"
            return
        assert r is not None, f"{key} is missing: pct {pct} x base {base} = {x}"
        want = nearest_band(x, bands)
        assert r.weekly == [D(0)] * (start - 1) + [want] * (total_weeks - start + 1), \
            f"{key}: {[str(w) for w in r.weekly]} is not {want} flat from week {start} (pct {pct} x base {base} = {x}, bands {bands})"
        assert r.headcount == 1

    expect("pm", rr["projectManagerPct"], load_all, 1)
    expect("ba", rr["businessAnalystPct"], load_all, 1)
    expect("qa", rr["offshoreQaPct"], load_all, build.pos_start if hasattr(build, "pos_start") else build.start,
           staffed=result.derived["role_tier"] >= 2 and bool(lanes))
    expect("damule", rr["dataArchitectMulesoftPct"], mule_dev, build.pos_start if hasattr(build, "pos_start") else build.start,
           staffed=mule_dev > 0)
    for platform in list(by_platform):                 # CHANGED 2026-11-18: no scoped rows any more (D12 removed), every row is the share
        eligible = (not is_mule(platform, params) and hours_by_platform.get(platform, D(0)) > 0
                    and hours_by_platform.get(platform, D(0)) >= d(rr["solutionArchitectMinPlatformHours"]))
        expect(f"sa|{platform}", rr["solutionArchitectPct"], by_platform.get(platform, D(0)), 1, staffed=eligible)
    for r in result.rows:                              # no Solution Architect for MuleSoft, ever, without scoped lines
        if r.row_key.startswith("sa|") and is_mule(r.row_key.split("|", 1)[1], params):
            assert r.row_key.split("|", 1)[1] in scoped


@MANY
@given(ESTIMATE)
def test_each_shared_role_is_the_nearest_band_of_pct_times_its_base_flat_across_its_span(est):
    lines, deal = est
    assert_shared_rows(run(numbered(lines), deal, PARAMS, RATES), PARAMS)


@MANY
@given(ESTIMATE, BAND_SETS, PCTS, PCTS)
def test_the_same_with_other_bands_and_other_percentages(est, bands, pct_a, pct_b):
    lines, deal = est
    params = refined_params(ratioRoles__bands=bands, ratioRoles__projectManagerPct=pct_a, ratioRoles__solutionArchitectPct=pct_a,
                            ratioRoles__offshoreQaPct=pct_b, ratioRoles__dataArchitectMulesoftPct=pct_b, ratioRoles__businessAnalystPct=pct_b)
    assert_shared_rows(run(numbered(lines), deal, params, RATES), params)


# ---- 3. property: the whole output equals the independent calculation -------------------------------
def assert_equals_independent(lines, deal, params):
    lines = numbered(lines)
    got = run(lines, deal, params, RATES)
    want = independent.run(lines, deal, params, RATES)
    assert [(r.row_key, r.staffing_role, r.platform_scope, r.row_type, r.headcount, [d(w) for w in r.weekly], d(r.hours)) for r in got.rows] == \
           [(r["key"], r["role"], r["platform"], r["type"], r["hc"], r["weeklyHours"], r["hours"]) for r in want["rows"]]
    assert [(p.key, p.weeks, p.start, p.end) for p in got.phases] == [(p["key"], p["weeks"], p["start"], p["end"]) for p in want["phases"]]
    for a, b in (("size", "size"), ("role_tier", "roleTier"), ("builders", "builders"), ("sprints", "sprints"),
                 ("build_weeks", "buildWeeks"), ("total_weeks", "totalWeeks")):
        assert got.derived[a] == want["derived"][b], a
    assert got.totals["staffed_hours"] == want["totals"]["staffedHours"]
    assert sorted(c.code for c in got.checks) == sorted(want["checks"])
    assert [l["route"] for l in got.lines] == [l["route"] for l in want["lines"]]
    # money: the engine keeps cents per row (E7), so compare each row to the cent and the totals to a cent per row
    for r, w in zip(got.rows, want["rows"]):
        assert abs(d(r.revenue) - w["revenue"]) <= D("0.005") and abs(d(r.cost) - w["cost"]) <= D("0.005"), r.row_key
    slack = D("0.01") * (len(got.rows) + 1)
    assert abs(got.totals["revenue"] - want["totals"]["revenue"]) <= slack
    assert abs(got.totals["cost"] - want["totals"]["cost"]) <= slack
    assert reconciles(got)


@MANY
@given(ESTIMATE)
def test_the_engine_equals_the_independent_calculation(est):
    lines, deal = est
    assert_equals_independent(lines, deal, PARAMS)


@settings(max_examples=300, deadline=None, database=None, suppress_health_check=[HealthCheck.too_slow])
@given(ESTIMATE, BAND_SETS, PCTS, st.sampled_from(["MuleSoft", "Mulesoft", " mulesoft "]), st.sampled_from([0, 1, 80, 300]))
def test_the_engine_equals_the_independent_calculation_on_other_rule_sets(est, bands, pct, mule_label, sa_min):
    lines, deal = est
    params = refined_params(ratioRoles__bands=bands, ratioRoles__projectManagerPct=pct, ratioRoles__dataArchitectMulesoftPct=pct,
                            platformLabels__mulesoft=mule_label, ratioRoles__solutionArchitectMinPlatformHours=sa_min)
    assert_equals_independent(lines, deal, params)


# ---- 4. boundaries (PLAN 52.12: just below, at, just above) -----------------------------------------
# One Developer lane on Data Cloud, Medium complexity: 16 weeks, Build weeks 5-10 (6 weeks), so the weekly build
# load is 40 x full-time + Band(remainder / 6). Worked in hand_worked.md (H1, H2) and extended here by the same steps.
#   hours  full-time  remainder  part-time  load   25 %    band
#   330    1          90         15         55     13.75   10
#   359    1          119        20         60     15      20   (119 / 6 = 19.83 -> Band 20)
#   360    1          120        20         60     15      20   tie -> up
#   390    1          150        25         65     16.25   20
@pytest.mark.parametrize("hours,load,weekly", [(330, 55, 10), (359, 60, 20), (360, 60, 20), (390, 65, 20)])
def test_the_tie_at_15_goes_up(hours, load, weekly):
    result = one_lane(hours, complexity="Medium")
    assert result.derived["total_weeks"] == 16
    assert sum((lane_load(l, PARAMS) for l in result.lanes), D(0)) == load
    assert row(result, "pm").weekly == [D(weekly)] * 16 and row(result, "ba").weekly == [D(weekly)] * 16
    assert row(result, "sa|Data Cloud").weekly == [D(weekly)] * 16
    assert row(result, "qa").weekly == [D(0)] * 4 + [D(weekly)] * 12


# One Developer lane on Agentforce, Low complexity, above 960 h: 3 builders, 6 sprints, 25 weeks, Build weeks 6-17
# (12 weeks). hand_worked.md H3 and H4.
#   hours  full-time  remainder  part-time  load   25 %    band
#   1380   2          420        35         115    28.75   20
#   1440   3          0          0          120    30      40   tie -> up
#   1410   2          450        40         120    30      40   (450 / 12 = 37.5 -> Band 40)
#   1200   2          240        20         100    25      20
@pytest.mark.parametrize("hours,load,weekly", [(1380, 115, 20), (1440, 120, 40), (1410, 120, 40), (1200, 100, 20)])
def test_the_tie_at_30_goes_up(hours, load, weekly):
    result = one_lane(hours, platform="Agentforce")
    assert result.derived["total_weeks"] == 25 and result.derived["builders"] == 3
    assert sum((lane_load(l, PARAMS) for l in result.lanes), D(0)) == load
    for key in ("pm", "ba", "sa|Agentforce"):
        assert row(result, key).weekly == [D(weekly)] * 25, key
    assert row(result, "qa").weekly == [D(0)] * 5 + [D(weekly)] * 20


@pytest.mark.parametrize("x,want", [("0.01", 10), ("3.75", 10), ("14.99", 10), ("15", 20), ("15.01", 20), ("29.99", 20), ("30", 40),
                                    ("30.01", 40), ("43.75", 40), ("500", 40)])
def test_the_band_boundaries_through_the_engine(x, want):
    """pct x base reaches the value exactly: one full-time builder (load 40) and a Project Manager share of x / 40."""
    params = refined_params(ratioRoles__projectManagerPct=float(D(x) / 40))
    result = run([{"id": "L1", "line_no": 1, "platform": "Data Cloud", "role": "Developer", "hours": 160}], DEAL, params, RATES)
    assert sum((lane_load(l, params) for l in result.lanes), D(0)) == 40
    assert set(row(result, "pm").weekly) == {D(want)}


def test_a_shared_role_is_never_below_the_lowest_band():
    """PLAN 52.3: 'a shared role is never below 10 hours a week'. One build hour: load 5, 25 % = 1.25 -> 10."""
    result = one_lane(1)
    assert sum((lane_load(l, PARAMS) for l in result.lanes), D(0)) == 5
    assert set(row(result, "pm").weekly) == {D(10)} and set(row(result, "ba").weekly) == {D(10)}
    assert result.totals["staffed_hours"] == 335                       # PLAN 53.2


def test_a_zero_share_staffs_no_one():
    for name, key in (("projectManagerPct", "pm"), ("businessAnalystPct", "ba"), ("solutionArchitectPct", "sa|Data Cloud"), ("offshoreQaPct", "qa")):
        params = refined_params(**{f"ratioRoles__{name}": 0})
        result = run([{"id": "L1", "line_no": 1, "platform": "Data Cloud", "role": "Developer", "hours": 500}], DEAL, params, RATES)
        assert row(result, key) is None, key
    no_build = run([{"id": "L1", "line_no": 1, "platform": "Change Management", "role": "Change Management Consultant", "hours": 80}], DEAL, PARAMS, RATES)
    assert [r.row_key for r in no_build.rows if r.row_key in ("pm", "ba", "qa", "damule") or r.row_key.startswith("sa|")] == []


def test_the_solution_architect_minimum_at_p10(  ):
    """hand_worked.md H9: 80 build hours is staffed (not below P10), 79 is not, although both lanes load 40 a week."""
    result = run_case(HAND_CASES["H9"])
    assert row(result, "sa|Agentforce").weekly == [D(10)] * 12 and row(result, "sa|Experience Cloud") is None
    assert [lane_load(l, PARAMS) for l in result.lanes] == [D(40), D(40)]


def test_the_mulesoft_data_architect_follows_the_developer_lane_only():
    """MuleSoft Developer 90 h and MuleSoft Consultant 480 h, Medium: 2 builders... the Consultant lane leads the timeline
    but only the Developer lane's weekly load is the Data Architect's base."""
    lines = [{"id": "L1", "line_no": 1, "platform": "MuleSoft", "role": "Developer", "hours": 90},
             {"id": "L2", "line_no": 2, "platform": "MuleSoft", "role": "Consultant", "hours": 480}]
    result = run(lines, {**DEAL, "complexity": "Medium"}, PARAMS, RATES)
    want = independent.run(lines, {**DEAL, "complexity": "Medium"}, PARAMS, RATES)
    dev = next(l for l in result.lanes if l["kind"] == "developer")
    assert lane_load(dev, PARAMS) == 15                                # 90 h over 6 build weeks: Band(15) = 15
    assert set(w for w in row(result, "damule").weekly if w) == {D(10)}   # 25 % x 15 = 3.75 -> the lowest band
    assert row(result, "sa|MuleSoft") is None and "MULESOFT_CONSULTANT" in [c.code for c in result.checks]
    assert [(r.row_key, r.weekly) for r in result.rows] == [(r["key"], r["weeklyHours"]) for r in want["rows"]]


def test_a_solution_architect_scope_line_is_excluded_and_the_platform_keeps_its_share():
    """hand_worked.md H7, REVERSED 2026-11-18 (PLAN 53.9 answer 9: decision D12 is removed, the files are followed). 160 Developer hours
    and 400 Solution Architect hours on Marketing Cloud: the 400 are in no calculation; the row is the share alone, the nearest band of
    25 % x 40 = 10 (it was 30, then 20, from the scoped hours)."""
    result = run_case(HAND_CASES["H7"])
    r = row(result, "sa|Marketing Cloud")
    assert r.weekly == [D(10)] * 14 and r.row_type == "Share of build hours"
    assert [l["route"] for l in result.lines] == ["lane:Marketing Cloud|developer", "excluded"] and result.lines[1]["staffed_hours"] == 0
    assert "UNMAPPED_ROLE" in [c.code for c in result.checks] and result.totals["staffed_hours"] == 940


def test_an_architect_scope_line_on_a_platform_with_no_lane_staffs_no_row():
    """hand_worked.md H8, REVERSED 2026-11-18 (PLAN 53.9 answer 9). 960 Developer hours on Marketing Cloud keep the share of 20; the 375
    Solution Architect hours there and the 100 Architect hours on Data Cloud are excluded, and Data Cloud, which has no lane, has no
    Solution Architect row at all (it had one of 5, then 10, hours a week from its scoped hours)."""
    result = run_case(HAND_CASES["H8"])
    mc = row(result, "sa|Marketing Cloud")
    assert mc.weekly == [D(20)] * 25 and mc.row_type == "Share of build hours"
    assert row(result, "sa|Data Cloud") is None
    assert [l["route"] for l in result.lines][1:] == ["excluded", "excluded"] and result.totals["staffed_hours"] == 3430


def test_no_solution_architect_week_comes_from_scope_hours():
    """REVERSED 2026-11-18 (PLAN 53.9 answer 9; it asserted 25, then 20, hours a week from 350 scoped hours). 350 Architect hours beside
    160 Developer hours: the row is the share, 25 % x 40 = 10, whatever the scope line says, and the same with the line removed."""
    deal = {**DEAL, "complexity": "Medium"}
    developer = {"platform": "Marketing Cloud", "role": "Developer", "hours": 160}
    with_line = run_case({"deal": deal, "lines": [developer, {"platform": "Marketing Cloud", "role": "Architect", "hours": 350}]})
    without = run_case({"deal": deal, "lines": [developer]})
    r = row(with_line, "sa|Marketing Cloud")
    assert r.weekly == [D(10)] * 14 and r.row_type == "Share of build hours"
    assert [(x.row_key, x.weekly) for x in with_line.rows] == [(x.row_key, x.weekly) for x in without.rows]
    assert with_line.totals["revenue"] == without.totals["revenue"]


def test_ratio_capped_when_the_share_is_above_the_highest_band():
    """Assumption E6. G-7P: seven lanes of 25 h a week, load 175, 25 % = 43.75 > 40: held at 40 and reported."""
    result = run_case(GOLDEN_CASES["G-7P"])
    assert GOLDEN_BASES["G-7P"]["weeklyBuildLoad"] == 175
    assert set(row(result, "pm").weekly) == {D(40)} and "RATIO_CAPPED" in [c.code for c in result.checks]
    exactly = run_case(HAND_CASES["H3"])                               # 25 % x 120 = 30 -> 40: at the band, not above it
    assert "RATIO_CAPPED" not in [c.code for c in exactly.checks]


# ---- 5. matching: case and spacing variants give identical output (PLAN 52.6, 52.12) -----------------
def variants(text):
    return [text, text.upper(), text.lower(), f"  {text} ", text.replace(" ", "   "), text.swapcase()]


BASE_SCOPE = [("Financial Services Cloud", "Developer", 400), ("Financial Services Cloud", "Consultant", 150), ("MuleSoft", "Developer", 120),
              ("MuleSoft", "Consultant", 40), ("Marketing Cloud", "Solution Architect", 60), ("Data Cloud", "Architect", 30),
              ("Change Management", "Change Management Consultant", 28), ("Data Migration", "Data Architect", 80)]
MATCH_DEAL = {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}


def _scope(swap=None):
    out = []
    for i, (platform, role, hours) in enumerate(BASE_SCOPE):
        if swap:
            platform, role = swap(platform, role)
        out.append({"id": f"L{i + 1}", "line_no": i + 1, "platform": platform, "role": role, "hours": hours})
    return out


def _same_but_for_the_text_as_written(a, b):
    sa, sb = signature(a), signature(b)
    assert sa == sb
    assert [l["normalized_platform"] for l in a.lines] == [l["normalized_platform"] for l in b.lines]


@pytest.mark.parametrize("role", sorted({r for _, r, _ in BASE_SCOPE}))
def test_role_variants_give_identical_output(role):
    base = run(_scope(), MATCH_DEAL, PARAMS, RATES)
    assert {r.row_key for r in base.rows} >= {"pm", "ba", "qa", "damule", "cm", "daa", "sa|Financial Services Cloud"}   # CHANGED 2026-11-18: no rows from the Architect scope lines (D12 removed)
    assert not {"sa|Marketing Cloud", "sa|Data Cloud"} & {r.row_key for r in base.rows}
    for v in variants(role):
        other = run(_scope(lambda p, r: (p, v if r == role else r)), MATCH_DEAL, PARAMS, RATES)
        _same_but_for_the_text_as_written(base, other)
        assert [l["role"] for l in other.lines if independent.key(l["role"]) == independent.key(role)] == \
               [v] * sum(1 for _, r, _ in BASE_SCOPE if r == role)       # stored as written, never rewritten


@pytest.mark.parametrize("platform", sorted({p for p, _, _ in BASE_SCOPE}))
def test_platform_variants_give_identical_output(platform):
    base = run(_scope(), MATCH_DEAL, PARAMS, RATES)
    for v in variants(platform):
        other = run(_scope(lambda p, r: (v if p == platform else p, r)), MATCH_DEAL, PARAMS, RATES)
        _same_but_for_the_text_as_written(base, other)


@pytest.mark.parametrize("canonical", PARAMS["platforms"]["canonical"])
def test_every_canonical_platform_in_any_case_or_spacing(canonical):
    def est(text):
        return run([{"id": "L1", "line_no": 1, "platform": text, "role": "Developer", "hours": 200},
                    {"id": "L2", "line_no": 2, "platform": text, "role": "Consultant", "hours": 90}], MATCH_DEAL, PARAMS, RATES)
    base = est(canonical)
    assert "UNKNOWN_PLATFORM" not in [c.code for c in base.checks]
    for v in variants(canonical):
        assert signature(est(v)) == signature(base), v


@pytest.mark.parametrize("alias,target", sorted(PARAMS["platforms"]["aliases"].items()))
def test_every_alias_in_any_case_or_spacing(alias, target):
    def est(text):
        return run([{"id": "L1", "line_no": 1, "platform": text, "role": "Developer", "hours": 200}], MATCH_DEAL, PARAMS, RATES)
    base = est(target)
    for v in variants(alias):
        assert signature(est(v)) == signature(base), v


@pytest.mark.parametrize("label", ["Mulesoft", "MULESOFT", "mulesoft", "MuleSoft ", "  MuleSoft"])
def test_the_mulesoft_label_in_any_case_or_spacing(label):
    """PLAN 52.6 row 1: saved as 'Mulesoft' or with a trailing space, MuleSoft must not gain a Solution Architect or lose its Data Architect."""
    base = run(_scope(), MATCH_DEAL, PARAMS, RATES)
    other = run(_scope(), MATCH_DEAL, refined_params(platformLabels__mulesoft=label), RATES)
    assert signature(other) == signature(base)
    keys = [r.row_key for r in other.rows]
    assert "damule" in keys and "sa|MuleSoft" not in keys


@pytest.mark.parametrize("case_id", ["G-MS01", "G-MS02", "G-LT01", "G-MS03"])
def test_the_mulesoft_golden_pairs_stay_equal(case_id):
    pair = {"G-MS01": "G-MS02", "G-MS02": "G-MS01", "G-LT01": "G-MS03", "G-MS03": "G-LT01"}[case_id]
    assert signature(run_case(GOLDEN_CASES[case_id])) == signature(run_case(GOLDEN_CASES[pair]))


# ---- 6. the output carries the lanes and the fact record (PLAN 52.8, 52.10 row 4, 53.4 P3) -----------
@pytest.mark.parametrize("case_id", list(GOLDEN_CASES))
def test_lanes_are_in_the_output(case_id):
    """The lane table is proven against the workbook in WORKBOOK_PROOF.md; refined_bases.json holds it."""
    result = run_case(GOLDEN_CASES[case_id])
    want = GOLDEN_BASES[case_id]["lanes"]
    assert [(l["platform"], l["kind"]) for l in result.lanes] == [(l["platform"], l["kind"]) for l in want]
    for got, exp in zip(result.lanes, want):
        assert d(got["hours"]) == d(exp["hours"])
        assert d(lane_value(got, "ft", "full_time", "fullTime")) == exp["fullTime"]
        assert d(lane_value(got, "pRate", "part_time_rate", "partTimeRate")) == d(exp["partTimeRate"])
        assert d(lane_value(got, "pWeeks", "part_time_weeks", "partTimeWeeks")) == exp["partTimeWeeks"]
        assert d(lane_value(got, "ftTail", "ft_tail")) == d(exp["ftTail"]) and d(lane_value(got, "pTail", "pt_tail", "ptTail")) == d(exp["ptTail"])
        assert d(got["allocated"]) == d(exp["allocated"]) and d(got["variance"]) == d(exp["variance"])
        assert lane_load(got, PARAMS) == d(exp["weeklyLoad"])
    assert sum((lane_load(l, PARAMS) for l in result.lanes), D(0)) == d(GOLDEN_BASES[case_id]["weeklyBuildLoad"])


def _entries(fact_record, section):
    """Assumption E5: a dict keyed by entry key, or a list of entries that carry 'key'."""
    part = fact_record[section]
    if isinstance(part, dict):
        return part
    return {e["key"]: e for e in part}


def _flat(params, prefix=""):
    out = {}
    for k, v in params.items():
        path = f"{prefix}{k}"
        out[path] = v
        if isinstance(v, dict):
            out.update(_flat(v, path + "."))
    return out


def _fact_record(result):
    assert hasattr(result, "fact_record"), "the engine output has no fact_record (PLAN 52.8, 53.4 P3)"
    return result.fact_record


@pytest.mark.parametrize("case_id", list(GOLDEN_CASES) + list(HAND_CASES))
def test_the_fact_record_has_an_entry_per_derived_value_and_per_row(case_id):
    case = GOLDEN_CASES.get(case_id) or HAND_CASES[case_id]
    result = run_case(case)
    record = _fact_record(result)
    json.dumps(record, default=str)                                     # storable as jsonb
    derived, rows = _entries(record, "derived"), _entries(record, "rows")
    assert set(FACT_DERIVED_KEYS) <= set(derived), f"missing derived entries: {sorted(set(FACT_DERIVED_KEYS) - set(derived))}"
    assert set(rows) == {r.row_key for r in result.rows}, "one entry for each staffing row, and none for a row that is not staffed"
    line_ids = {l["id"] for l in result.lines}
    known = _flat(PARAMS)
    for key, entry in list(derived.items()) + list(rows.items()):
        assert isinstance(entry.get("rule"), str) and entry["rule"].strip(), f"{key}: no rule"
        assert isinstance(entry.get("branch"), str), f"{key}: no branch"
        assert isinstance(entry.get("params"), dict), f"{key}: no parameters read"
        for path, value in entry["params"].items():
            assert path in known, f"{key}: reads {path}, which is not a parameter of the rule set"
            assert json.loads(json.dumps(value)) == json.loads(json.dumps(known[path])), f"{key}: {path} read as {value}, the rule set says {known[path]}"
        assert set(entry.get("lines", [])) <= line_ids, f"{key}: names a line that is not in the estimate"
    for r in result.rows:                                               # a row's lines are its drivers (document 11 section 10)
        assert set(rows[r.row_key]["lines"]) == {ln.id for ln in r.drivers}, r.row_key


def test_the_fact_record_of_a_shared_row_names_the_bands_and_its_percentage():
    result = run_case(HAND_CASES["H5"])
    rows = _entries(_fact_record(result), "rows")
    for key, pct in list(SHARED_PCT.items()) + [("sa|Financial Services Cloud", "solutionArchitectPct")]:
        read = rows[key]["params"]
        assert "ratioRoles.bands" in read and f"ratioRoles.{pct}" in read, key
    assert "ratioRoles.bands" not in rows["cm"]["params"] if "cm" in rows else True
    for key in ("pc", "td"):
        assert "ratioRoles.bands" not in rows[key]["params"]
    lane_key = "lane:Financial Services Cloud|developer|pt"
    assert "ratioRoles.bands" not in rows[lane_key]["params"] and "rounding.step" in rows[lane_key]["params"]


def test_the_fact_record_says_what_scope_was_left_out_and_on_which_rule_values():
    """REPLACES the test of the two D12 branches (2026-11-18, PLAN 53.9 answer 9: there is no scoped branch). H7's fact record has no
    scoped figure on the Solution Architect row, and one derived entry for the 400 hours left out, with the four role labels, the
    Solution Architect's name and its percentage, which is what the estimator is told."""
    record = _fact_record(run_case(HAND_CASES["H7"]))
    sa = _entries(record, "rows")["sa|Marketing Cloud"]
    assert sa["branch"] == "share" and not {"scoped_hours", "scoped_weekly"} & set(sa["inputs"])
    left = _entries(record, "derived")["scope_not_counted"]
    assert left["branch"] == "role_not_counted" and left["inputs"] == {"hours": 400, "lines": 1, "architect_lines": 1} and left["lines"] == ["L2"]
    assert left["params"] == {"scopeRoleLabels.developer": "Developer", "scopeRoleLabels.consultant": "Consultant",
                              "scopeRoleLabels.changeManagement": "Change Management Consultant", "scopeRoleLabels.dataArchitect": "Data Architect",
                              "staffing.roleNames.solutionArchitect": "Solution Architect", "ratioRoles.solutionArchitectPct": 0.25}
    assert "scope_not_counted" not in _entries(_fact_record(run_case(GOLDEN_CASES["G-T02"])), "derived")


def test_one_run_one_fact_record():
    a, b = run_case(GOLDEN_CASES["G-T08"]), run_case(GOLDEN_CASES["G-T08"])
    assert json.dumps(_fact_record(a), sort_keys=True, default=str) == json.dumps(_fact_record(b), sort_keys=True, default=str)
    assert signature(a) == signature(b)


# ---- 7. the old base is gone, and the bands come from the rule set ---------------------------------
@pytest.mark.parametrize("phase", ["preKickoffWeeksNewLogoHigh", "postGoLiveWeeks", "goLiveWeeks", "discoveryMinWeeks"])   # G-T08 is High and a new logo
def test_a_longer_project_does_not_thin_the_shared_roles(phase):
    """The hours-over-the-span base is removed (PLAN 52.3 'One formula'): with the same build lanes, more weeks
    outside Build leave every shared role's weekly hours where they were and only lengthen the rows."""
    case = GOLDEN_CASES["G-T08"]
    base = run_case(case)
    longer = run_case(case, params=refined_params(**{f"phases__{phase}": PARAMS["phases"][phase] + 6}))
    assert longer.derived["total_weeks"] > base.derived["total_weeks"]
    for r in base.rows:
        if r.role_key in ("projectManager", "businessAnalyst", "solutionArchitect", "offshoreQa", "dataArchitectMulesoft"):
            other = row(longer, r.row_key)
            assert {w for w in other.weekly if w} == {w for w in r.weekly if w}, r.row_key
            assert other.hours >= r.hours                           # a row from Build start does not grow with a longer pre-build phase
    assert row(longer, "pm").hours > row(base, "pm").hours


def test_the_bands_are_read_from_the_rule_set():
    """No band value is written into the engine (CLAUDE.md: no rule constant is hard-coded)."""
    case = HAND_CASES["H1"]                                             # load 60, 25 % = 15
    for bands, want in (([10, 20, 40], 20), ([5, 15, 25], 15), ([4, 12, 100], 12), ([16, 17, 18], 16), ([1, 2, 3], 3), ([14, 16, 99], 16)):
        result = run_case(case, params=refined_params(ratioRoles__bands=bands))
        assert set(row(result, "pm").weekly) == {D(want)}, bands
        assert set(w for w in row(result, "qa").weekly if w) == {D(want)}, bands


def test_the_workbook_band_still_rounds_every_other_row():
    """PLAN 52.3: 'Every other row keeps the workbook's Band (P3-P5)'. Changing the bands moves the shared rows only."""
    case = GOLDEN_CASES["G-T08"]
    base = run_case(case)
    other = run_case(case, params=refined_params(ratioRoles__bands=[5, 15, 25]))
    moved = {r.row_key for r in base.rows if (r.weekly, r.hours) != (row(other, r.row_key).weekly, row(other, r.row_key).hours)}
    assert moved and all(k in ("pm", "ba", "qa", "damule") or k.startswith("sa|") for k in moved), moved
    assert [(p.key, p.weeks) for p in base.phases] == [(p.key, p.weeks) for p in other.phases]


def test_changing_p3_to_p5_does_not_move_a_shared_role_when_the_lanes_do_not_move():
    """The shared roles no longer use Band: with the build lanes unchanged (hand case H3, three full-time builders and
    no part-timer, so no lane figure is banded except the post-build 20), a different minimum leaves them at 40."""
    case = HAND_CASES["H3"]
    result = run_case(case, params=refined_params(rounding__min=20))
    assert set(row(result, "pm").weekly) == {D(40)} and set(row(result, "sa|Agentforce").weekly) == {D(40)}


# ---- 8. added by the builder on adoption (the coordinator's rulings of 2026-11-17) --------------------
def test_a_project_of_no_weeks_staffs_no_scoped_solution_architect():
    """Ruling 4: a rule set whose phases are all 0 weeks is valid, and the engine does not raise on it. A scoped
    Architect line with no build lane then has a span of 0 weeks: the row is not staffed, as every other row with
    a span of 0 is not (the division `scoped ÷ total weeks` used to raise DivisionByZero)."""
    params = refined_params(**{f"phases__{k}": 0 for k in PARAMS["phases"]})
    result = run([{"id": "L1", "line_no": 1, "platform": "Data Cloud", "role": "Architect", "hours": 10}], DEAL, params, RATES)
    assert result.derived["total_weeks"] == 0 and result.rows == []
    assert result.totals["staffed_hours"] == 0 and result.totals["margin"] is None
    assert result.lines[0]["route"] == "excluded" and result.lines[0]["staffed_hours"] == 0      # CHANGED 2026-11-18: excluded, as in the files
    assert result.fact_record["rows"] == []


def test_the_mulesoft_data_architect_row_carries_the_canonical_platform_whatever_the_label():
    """Ruling 3: the engine compares key(canonical platform) with key(label). The row's platform is the
    canonical name, not the label as saved."""
    lines = [{"id": "L1", "line_no": 1, "platform": "mule soft", "role": "Developer", "hours": 200}]
    for label in ("MuleSoft", "Mulesoft ", " MULESOFT"):
        result = run(lines, DEAL, refined_params(platformLabels__mulesoft=label), RATES)
        assert row(result, "damule").platform_scope == "MuleSoft" and row(result, "sa|MuleSoft") is None, label
    # a label that is no canonical platform (validation refuses it) is no platform to the engine either
    other = run(lines, DEAL, refined_params(platformLabels__mulesoft="anypoint"), RATES)
    assert row(other, "damule") is None and row(other, "sa|MuleSoft") is not None


def test_a_fractional_week_setting_is_never_truncated():
    """PLAN 52.10 row 3: refused at validation, and the truncation removed. If one reaches the engine all the
    same it is an error, never a silently shorter phase."""
    with pytest.raises(ValueError, match="whole number"):
        run_case(GOLDEN_CASES["G-T02"], params=refined_params(phases__goLiveWeeks=1.5))
    whole = run_case(GOLDEN_CASES["G-T02"], params=refined_params(phases__goLiveWeeks=1.0, time__sprintLengthWeeks=2.0))
    assert signature(whole) == signature(run_case(GOLDEN_CASES["G-T02"]))


def test_a_fact_entry_has_the_six_fields_and_plain_json_numbers():
    """Ruling 8 (document 11 §11): key, rule, branch, params, inputs, lines; storable as jsonb without a converter."""
    result = run_case(GOLDEN_CASES["G-T02"])
    record = result.fact_record
    assert json.loads(json.dumps(record)) == record                     # no Decimal, nothing that needs default=str
    # "absent" since the review of P8 (D5): the roles the rules could have staffed and did not, each with why
    assert list(record) == ["derived", "rows", "absent"] and record["absent"] == []        # the workbook example staffs them all
    low = run_case(GOLDEN_CASES["G-T03"]).fact_record                    # 320 h, Low: no QA, no Technical Director
    assert [(e["key"], e["branch"]) for e in low["absent"]] == [("qa", "role_tier_low"), ("td", "no_hours_at_this_tier")]
    for entry in record["derived"] + record["rows"] + low["absent"]:
        assert list(entry) == ["key", "rule", "branch", "params", "inputs", "lines"]
        assert all(isinstance(v, (int, float)) or v is None for v in entry["inputs"].values()), entry
    assert [e["key"] for e in record["derived"]] == FACT_DERIVED_KEYS[:5] + FACT_DERIVED_KEYS[7:] + FACT_DERIVED_KEYS[5:7]
    assert [e["key"] for e in record["rows"]] == [r.row_key for r in result.rows]
    pm = _entries(record, "rows")["pm"]                                 # PLAN 52.3's worked example
    assert pm["branch"] == "share" and pm["params"]["ratioRoles.bands"] == [10, 20, 40]
    assert pm["inputs"] == {"weekly_build_load": 60, "pct": 0.25, "share": 15, "from_week": 1, "to_week": 19, "weekly_hours": 20,
                            "hours": 380, "headcount": 1}
    size = _entries(record, "derived")["size"]
    assert size["branch"] == "medium" and size["params"] == {"size.smallBelowHours": 400, "size.mediumUpToHours": 1200}
    assert size["inputs"] == {"build_hours": 480} and size["lines"] == ["L1", "L2"]


def test_a_share_above_the_highest_band_is_named_in_the_fact_record():
    capped = _entries(run_case(GOLDEN_CASES["G-7P"]).fact_record, "rows")["pm"]
    assert capped["branch"] == "share_held_at_the_highest_band" and capped["inputs"]["share"] == 43.75 and capped["inputs"]["weekly_hours"] == 40


def test_architect_scope_lines_staff_no_row_where_there_is_no_share():
    """REPLACES the test of the branch `scoped_only` (2026-11-18, PLAN 53.9 answer 9). MuleSoft has no share by rule and Data Cloud no
    lane: their Architect scope lines staff nothing. Marketing Cloud's row is its share alone."""
    lines = [{"id": "L1", "line_no": 1, "platform": "MuleSoft", "role": "Developer", "hours": 200},
             {"id": "L2", "line_no": 2, "platform": "MuleSoft", "role": "Solution Architect", "hours": 60},
             {"id": "L3", "line_no": 3, "platform": "Data Cloud", "role": "Architect", "hours": 30},
             {"id": "L4", "line_no": 4, "platform": "Marketing Cloud", "role": "Developer", "hours": 200},
             {"id": "L5", "line_no": 5, "platform": "Marketing Cloud", "role": "Architect", "hours": 30}]
    result = run(lines, DEAL, PARAMS, RATES)
    rows = _entries(result.fact_record, "rows")
    assert "sa|MuleSoft" not in rows and "sa|Data Cloud" not in rows
    eligible = rows["sa|Marketing Cloud"]
    assert eligible["branch"] == "share" and {"share", "share_weekly", "weekly_build_load", "pct"} <= set(eligible["inputs"])
    assert "scoped_hours" not in eligible["inputs"] and eligible["lines"] == ["L4"]
    assert [l["route"] for l in result.lines if l["id"] in ("L2", "L3", "L5")] == ["excluded"] * 3
