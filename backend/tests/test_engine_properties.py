"""Gate 3 §3: the engine's invariants as property-based tests (Hypothesis, ≥ 500 random
estimates each). Random estimates draw platforms (canonical, aliased, duplicate-looking and
unknown), roles (the four scope roles in any spelling, the Solution Architect labels and
unrecognised ones), hours (0 to 2,500, with decimals) and every deal setting.
"""
from decimal import Decimal as D

from hypothesis import given, settings, strategies as st, HealthCheck

from app.engine import run
from app.engine.timeline import PHASE_KEYS
from engine_cases import PARAMS, RATES, d15_sums_hold

PLATFORMS = ["Agentforce", "Data Cloud", "data cloud", "DATA CLOUD", "Marketing Cloud", "MuleSoft", "Mulesoft", "mule soft",
             "Financial Services Cloud", "FSC", "Experience Cloud", "Salesforce Personalization", "Change Management",
             "Data Migration", "Service Cloud", " Marketing Cloud Next "]
ROLES = ["Developer", "developer", " DEVELOPER ", "Consultant", "Change Management Consultant", "Data Architect",
         "Solution Architect", "Architect", "Tester", "QA", "Dev"]
HOURS = st.one_of(st.just(0), st.integers(0, 400), st.integers(0, 2500), st.decimals(min_value=0, max_value=300, places=2))
LINE = st.fixed_dictionaries({"platform": st.sampled_from(PLATFORMS), "role": st.sampled_from(ROLES), "hours": HOURS})
DEAL = st.fixed_dictionaries({"complexity": st.sampled_from(["Low", "Medium", "High"]), "risk": st.sampled_from(["Low", "Medium", "High"]),
                              "newLogo": st.booleans(), "location": st.sampled_from(["Onshore", "Nearshore", "Offshore"])})
ESTIMATE = st.tuples(st.lists(LINE, min_size=1, max_size=25), DEAL)
MANY = settings(max_examples=500, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _run(lines, deal):
    numbered = [{"id": f"L{i + 1}", "line_no": i + 1, **ln} for i, ln in enumerate(lines)]
    return run(numbered, deal, PARAMS, RATES)


def _codes(result):
    return {c.code for c in result.checks}


@MANY
@given(ESTIMATE)
def test_d15_sums_are_exact(est):
    result = _run(*est)
    assert d15_sums_hold(result)


@MANY
@given(ESTIMATE)
def test_resolved_hours_add_up_and_routed_plus_excluded_is_scope(est):
    result = _run(*est)
    scope = sum((l["hours"] for l in result.lines), D(0))
    assert scope == result.totals["scope_hours"]
    routed = sum((l["hours"] for l in result.lines if l["route"] not in ("excluded", "none")), D(0))
    excluded = sum((l["hours"] for l in result.lines if l["route"] == "excluded"), D(0))
    zero = sum((l["hours"] for l in result.lines if l["route"] == "none"), D(0))
    assert zero == 0 and routed + excluded == scope


@MANY
@given(ESTIMATE)
def test_phases_are_contiguous_and_build_sits_between_sprint_0_and_uat(est):
    result = _run(*est)
    phases = result.phases
    assert [p.key for p in phases] == list(PHASE_KEYS)
    assert sum(p.weeks for p in phases) == result.derived["total_weeks"]
    expected_start = 1
    for p in phases:
        if p.weeks:
            assert p.start == expected_start and p.end == p.start + p.weeks - 1
            expected_start = p.end + 1
        else:
            assert p.start is None and p.end is None
    s0, build, uat = phases[2], phases[3], phases[4]
    assert build.pos_start == s0.pos_end + 1 and uat.pos_start == build.pos_end + 1
    assert build.weeks == result.derived["sprints"] * PARAMS["time"]["sprintLengthWeeks"]


@MANY
@given(ESTIMATE)
def test_weekly_allocations_are_banded_or_full_time(est):
    result = _run(*est)
    step, lo, hi = D(str(PARAMS["rounding"]["step"])), D(str(PARAMS["rounding"]["min"])), D(str(PARAMS["rounding"]["max"]))
    fte = D(str(PARAMS["time"]["hoursPerFteWeek"]))
    for row in result.rows:
        assert len(row.weekly) == result.derived["total_weeks"]
        for w in row.weekly:
            if w == 0:
                continue
            full_time = row.row_type == "Build, full-time" and w == fte * row.headcount
            tail_of_full_time = row.row_type == "Build, full-time" and (w / row.headcount) % step == 0 and lo <= w / row.headcount <= hi
            banded = w % step == 0 and lo <= w <= hi
            scoped_rate = row.row_key == "daa" and w == D(str(PARAMS["scopedRoles"]["dataArchitectAssessmentHrsPerWeek"]))
            fixed = row.row_type == "Fixed weekly" and w in {D(str(PARAMS["fixedRoles"][k])) for k in PARAMS["fixedRoles"]}
            assert full_time or tail_of_full_time or banded or scoped_rate or fixed, (row.row_key, w)


@MANY
@given(ESTIMATE)
def test_lane_capacity_covers_the_lane_or_shortfall_is_raised(est):
    result = _run(*est)
    fte = D(str(PARAMS["time"]["hoursPerFteWeek"]))
    bw = D(result.derived["build_weeks"])
    for lane in result.lanes:
        covered = D(lane["full_time"]) * fte * bw + lane["part_time_rate"] * D(lane["part_time_weeks"])
        assert covered == lane["allocated"]
        if covered < lane["hours"]:
            assert "LANE_SHORTFALL" in _codes(result)
            assert lane["variance"] < 0
        else:
            assert lane["variance"] >= 0


@MANY
@given(ESTIMATE)
def test_price_and_margin(est):
    result = _run(*est)
    t = result.totals
    pct = t["contingency_pct"]
    assert t["revenue_with_contingency"] == (t["revenue"] * (1 + pct)).quantize(D("0.01"))
    assert t["contingency"] == (t["revenue"] * pct).quantize(D("0.01"))
    if t["revenue_with_contingency"] == 0:
        assert t["margin"] is None
    else:
        assert t["margin"] <= 1
    if t["revenue"] == 0:
        assert t["margin_before_contingency"] is None
    assert t["revenue"] == sum((r.revenue for r in result.rows), D(0))
    assert t["staffed_hours"] == sum((r.hours for r in result.rows), D(0)) == sum((sum(r.weekly, D(0)) for r in result.rows), D(0))


@MANY
@given(ESTIMATE, st.randoms())
def test_same_input_same_output_and_line_order_changes_no_total(est, rnd):
    lines, deal = est
    a, b = _run(lines, deal), _run(lines, deal)
    assert a.totals == b.totals and a.lines == b.lines and [(r.row_key, r.weekly) for r in a.rows] == [(r.row_key, r.weekly) for r in b.rows]
    shuffled = list(lines)
    rnd.shuffle(shuffled)
    c = _run(shuffled, deal)
    assert c.totals == a.totals and c.derived == a.derived
    # the rows compare by role, platform and weekly vector: the Data Architect assessment row's type names its
    # source platforms in first-appearance order, which is the one label that follows the line order
    assert sorted((r.staffing_role, r.platform_scope, tuple(r.weekly), r.revenue) for r in c.rows) == \
        sorted((r.staffing_role, r.platform_scope, tuple(r.weekly), r.revenue) for r in a.rows)
    assert _codes(c) == _codes(a)


@MANY
@given(ESTIMATE, st.integers(1, 500))
def test_adding_lane_hours_never_reduces_total_weeks_at_the_same_builder_count(est, extra):
    """Monotonicity holds within a rung of the builder ladder. Across a rung boundary the
    workbook itself shortens the build when a builder is added (Calc B17/B24: 320 h → 1 builder,
    4 sprints, 19 weeks; 321 h → 2 builders, 3 sprints, 16 weeks — golden cases G-T03 and
    G-T04), so the claim is stated and tested per builder count."""
    lines, deal = est
    before = _run(lines, deal)
    more = [dict(ln) for ln in lines]
    lane_lines = [ln for ln in more if ln["role"].strip().lower() in ("developer", "consultant")]
    target = lane_lines[0] if lane_lines else more[0]
    if not lane_lines:
        target["role"] = "Developer"
    target["hours"] = D(str(target["hours"])) + extra
    after = _run(more, deal)
    if after.derived["builders"] == before.derived["builders"]:
        assert after.derived["total_weeks"] >= before.derived["total_weeks"]
        assert after.derived["sprints"] >= before.derived["sprints"]
    else:
        assert after.derived["builders"] > before.derived["builders"]
        assert after.derived["largest_lane_hours"] > before.derived["largest_lane_hours"]


@MANY
@given(ESTIMATE)
def test_raising_risk_never_reduces_the_price(est):
    lines, deal = est
    order = ["Low", "Medium", "High"]
    prices = [_run(lines, {**deal, "risk": r}).totals["revenue_with_contingency"] for r in order]
    assert prices == sorted(prices)


@MANY
@given(ESTIMATE)
def test_every_row_has_a_driver_and_every_line_is_reported(est):
    result = _run(*est)
    lines, _ = est
    assert len(result.lines) == len(lines)
    assert all(r.drivers for r in result.rows)
    if lines and all(l["route"] in ("excluded", "none") for l in result.lines):
        assert "NO_ROUTED_SCOPE" in _codes(result)
