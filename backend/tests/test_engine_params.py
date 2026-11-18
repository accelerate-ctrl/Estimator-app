"""ENG-004 generalised (Gate 3 §4): every parameter drives the engine, and only the outputs that
depend on it move. For each parameter a change is applied to a golden case and the set of
things that moved (row keys whose weekly vectors changed, rows that appeared or vanished,
derived values, phase weeks) is compared with what document 11 says depends on it.
"""
import copy
from decimal import Decimal as D

import pytest

from app.engine import run
from engine_cases import EDGE_CASES, GOLDEN_CASES, PARAMS, RATES, lines_of

ALL_CASES = {**GOLDEN_CASES, **EDGE_CASES}


def _set(params, path, value):
    p = copy.deepcopy(params)
    node = p
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = value
    return p


def _moved(case_id, path, value, rates=RATES):
    case = ALL_CASES[case_id]
    base = run(lines_of(case), case["deal"], PARAMS, rates)
    changed = run(lines_of(case), case["deal"], _set(PARAMS, path, value), rates)
    rows_a = {r.row_key: (r.staffing_role, r.platform_scope, tuple(r.weekly), r.revenue) for r in base.rows}
    rows_b = {r.row_key: (r.staffing_role, r.platform_scope, tuple(r.weekly), r.revenue) for r in changed.rows}
    rows = {k for k in rows_a.keys() | rows_b.keys() if rows_a.get(k) != rows_b.get(k)}
    derived = {k for k in base.derived if base.derived[k] != changed.derived[k]}
    phases = {p.key for p, q in zip(base.phases, changed.phases) if p.weeks != q.weeks}
    return rows, derived, phases, base, changed


# (case, path, new value, rows that may move, derived keys that may move, phase keys that may move)
# "*" means every row (a timeline change moves every row that spans the project)
CASES = [
    ("G-T02", ("time", "hoursPerFteWeek"), 30, "*", {"builders", "sprints", "build_weeks", "total_weeks"}, "*"),           # P1
    ("G-T02", ("time", "sprintLengthWeeks"), 3, "*", {"sprints", "build_weeks"}, "*"),                                     # P2 (sprints 4 → 3 of 3 weeks; the total stays 19 as training drops to 1 week)
    # P3–P5 now reach the shared roles only through the build lanes (PLAN §52.3: the shared roles are rounded to
    # ratioRoles.bands, not to Band), so each case is one where Band still decides a figure:
    ("G-T01", ("rounding", "step"), 1, {"lane:Data Cloud|consultant|pt"}, set(), set()),                                    # P3 (140 h Consultant: 35 h/wk either way; the post-build 17.5 is 20 at step 5 and 18 at step 1; the load stays 35)
    # P4. CHANGED 2026-11-18 (PLAN §53.9 answer 6): a scoped Architect is on ratioRoles.bands and no longer reads the Band's minimum, so the
    # case that showed it (G-D12b) no longer moves. Change Management still does: 28 h / 14 wk = 2 → 5, and 10 at a minimum of 10
    ("G-LT01", ("rounding", "min"), 10, {"cm"}, set(), set()),
    ("G-T02", ("rounding", "max"), 15, {"lane:Financial Services Cloud|developer|ft", "lane:Financial Services Cloud|consultant|pt",
                                         "pm", "ba", "sa|Financial Services Cloud", "qa"}, set(), set()),                    # P5 (the 20 h/wk partial and the 20 h/wk full-time tail are capped at 15; the weekly build load falls from 60 to 55, 25 % of it from 15 to 13.75, so each shared role from 20 to 10)
    ("G-T02", ("buildRoles", "postBuildPct"), 0, {"lane:Financial Services Cloud|developer|ft", "lane:Financial Services Cloud|consultant|pt"}, set(), set()),   # P6
    ("G-T02", ("ratioRoles", "businessAnalystPct"), 0.5, {"ba"}, set(), set()),                                             # P7
    ("G-T02", ("ratioRoles", "projectManagerPct"), 0.5, {"pm"}, set(), set()),                                              # P8 (load 60: 0.25 → 15 → 20; 0.50 → 30 → 40. Document 13's 0.30 gives 18, still 20, and moves nothing)
    ("G-T02", ("ratioRoles", "solutionArchitectPct"), 0.5, {"sa|Financial Services Cloud"}, set(), set()),                  # P9
    ("G-T07", ("ratioRoles", "solutionArchitectMinPlatformHours"), 5, {"sa|Data Cloud"}, set(), set()),                      # P10 (second platform under the minimum gains an SA)
    ("G-T02", ("ratioRoles", "offshoreQaPct"), 0.5, {"qa"}, set(), set()),                                                  # P11
    ("G-T08", ("ratioRoles", "dataArchitectMulesoftPct"), 1.0, {"damule"}, set(), set()),                                   # P12 (0.25 → 1.0; 0.5 would still band to the 5 h floor)
    ("EC-05a", ("ratioRoles", "changeManagementPct"), 0.5, {"cm"}, set(), set()),                                           # Calc E87 (500 h CM: 40 capped → 25)
    ("G-T01", ("fixedRoles", "principalLowHrsPerWeek"), 10, {"pc"}, set(), set()),                                          # P13 (tier 1 case)
    ("G-T01", ("fixedRoles", "technicalDirectorLowHrsPerWeek"), 5, {"td"}, set(), set()),                                   # Calc I90
    ("G-T02", ("fixedRoles", "mediumHrsPerWeek"), 10, {"pc", "td"}, set(), set()),                                          # P14 (tier 2 case)
    ("G-T08", ("fixedRoles", "highHrsPerWeek"), 20, {"pc", "td"}, set(), set()),                                            # P15 (tier 3 case)
    ("G-T08", ("scopedRoles", "dataArchitectAssessmentHrsPerWeek"), 10, {"daa"}, set(), set()),                             # P16
    ("EC-01-480", ("size", "smallBelowHours"), 500, {"qa", "td"}, {"size", "role_tier"}, set()),                             # P17 (480 h, Low complexity: Medium → Small, tier 2 → 1: no QA, no TD)
    ("G-T05", ("size", "mediumUpToHours"), 900, {"pc", "td"}, {"size", "role_tier"}, set()),                                 # P18 (961 h becomes Large: tier 3)
    ("G-T01", ("contingencyPct", "Low"), 0.2, set(), set(), set()),                                                         # P19 (totals only)
    ("G-LT01", ("contingencyPct", "Medium"), 0.2, set(), set(), set()),                                                     # P20
    ("G-T08", ("contingencyPct", "High"), 0.3, set(), set(), set()),                                                        # P21
    ("G-T02", ("phases", "preKickoffWeeks"), 3, "*", {"total_weeks"}, {"pre"}),                                             # P22
    ("G-T08", ("phases", "preKickoffWeeksNewLogoHigh"), 4, "*", {"total_weeks"}, {"pre"}),                                  # P23
    ("G-T02", ("phases", "discoveryMinWeeks"), 4, "*", {"total_weeks"}, {"disc", "uat"}),                                   # P24
    ("G-T05", ("phases", "sprint0Threshold"), 5, "*", {"total_weeks"}, {"s0"}),                                             # P25 (6 sprints > 5)
    ("G-T02", ("phases", "sprint0Weeks"), 3, "*", {"total_weeks"}, {"s0"}),                                                 # P26
    ("G-T06", ("phases", "sprint0WeeksLarge"), 4, "*", {"total_weeks"}, {"s0"}),                                            # P27 (9 sprints)
    ("G-T08", ("phases", "uatExtraWeeksHigh"), 3, "*", {"total_weeks"}, {"uat"}),                                           # P28
    ("G-T01", ("phases", "trainingSmallMaxSprints"), 1, "*", {"total_weeks"}, {"train"}),                                   # P29 (2 sprints > 1 → mid)
    ("G-T01", ("phases", "trainingSmallWeeks"), 3, "*", {"total_weeks"}, {"train"}),                                        # P30
    ("G-T06", ("phases", "trainingLargeMinSprints"), 20, "*", {"total_weeks"}, {"train"}),                                  # P31 (9 sprints no longer large)
    ("G-T06", ("phases", "trainingLargeWeeks"), 5, "*", {"total_weeks"}, {"train"}),                                        # P32
    ("G-T02", ("phases", "trainingMidWeeks"), 4, "*", {"total_weeks"}, {"train"}),                                          # P33
    ("G-T02", ("phases", "goLiveWeeks"), 2, "*", {"total_weeks"}, {"golive"}),                                              # P34
    ("G-T02", ("phases", "postGoLiveWeeks"), 4, "*", {"total_weeks"}, {"post"}),                                            # P35
    ("G-T02", ("locationMap", "Onshore", "consultantLane"), "Consultant X", {"lane:Financial Services Cloud|consultant|pt"}, set(), set()),   # doc 13
    ("G-T02", ("ratioRoles", "bands"), [10, 30, 40], {"pm", "ba", "sa|Financial Services Cloud", "qa"}, set(), set()),       # the bands (load 60, 25 % = 15: nearest of 10/20/40 is 20, a tie going up; nearest of 10/30/40 is 10)
    ("G-T02", ("ratioRoles", "bands"), [5, 15, 25], {"pm", "ba", "sa|Financial Services Cloud", "qa"}, set(), set()),        # 15 is a band: 15
]


@pytest.mark.parametrize("case_id,path,value,rows,derived,phases", CASES, ids=[f"{'/'.join(c[1])}={c[2]}" if c[1][-1] == "bands" else "/".join(c[1]) for c in CASES])
def test_a_parameter_moves_only_what_depends_on_it(case_id, path, value, rows, derived, phases):
    moved_rows, moved_derived, moved_phases, base, changed = _moved(case_id, path, value)
    assert moved_rows or moved_derived or moved_phases or base.totals != changed.totals, "the change moved nothing"
    if rows != "*":
        assert moved_rows == set(rows), (moved_rows, rows)
    if phases != "*":
        assert moved_phases == set(phases), (moved_phases, phases)
    assert moved_derived == set(derived), (moved_derived, derived)


def test_contingency_moves_only_the_totals():
    for case_id, risk, path in (("G-T01", "Low", ("contingencyPct", "Low")), ("G-LT01", "Medium", ("contingencyPct", "Medium"))):
        moved_rows, moved_derived, moved_phases, base, changed = _moved(case_id, path, 0.5)
        assert not moved_rows and not moved_derived and not moved_phases
        assert changed.totals["revenue"] == base.totals["revenue"] and changed.totals["cost"] == base.totals["cost"]
        assert changed.totals["revenue_with_contingency"] == (base.totals["revenue"] * D("1.5")).quantize(D("0.01"))
        assert changed.totals["staffed_hours"] == base.totals["staffed_hours"]


def test_scope_role_labels_drive_routing():
    case = GOLDEN_CASES["G-T02"]
    swapped = _set(PARAMS, ("scopeRoleLabels", "developer"), "Builder")
    result = run(lines_of(case), case["deal"], swapped, RATES)
    assert [l["route"] for l in result.lines if l["role"] == "Developer"] == ["excluded"]
    assert "UNMAPPED_ROLE" in {c.code for c in result.checks}


def test_renaming_the_mulesoft_label_removes_the_special_treatment():
    case = GOLDEN_CASES["G-MS01"]
    base = run(lines_of(case), case["deal"], PARAMS, RATES)
    assert any(r.row_key == "damule" for r in base.rows) and not any(r.row_key == "sa|MuleSoft" for r in base.rows)
    renamed = run(lines_of(case), case["deal"], _set(PARAMS, ("platformLabels", "mulesoft"), "Mule"), RATES)
    assert not any(r.row_key == "damule" for r in renamed.rows)
    assert any(r.row_key == "sa|MuleSoft" for r in renamed.rows)       # MuleSoft is now an ordinary platform with an SA


def test_the_location_map_drives_the_lane_resource_only():
    case = GOLDEN_CASES["G-LT01-OFF"]
    base = run(lines_of(case), case["deal"], PARAMS, RATES)
    changed = run(lines_of(case), case["deal"], _set(PARAMS, ("locationMap", "Offshore", "consultantLane"), "Nearshore Config Specialist"), RATES)
    for a, b in zip(base.rows, changed.rows):
        assert a.row_key == b.row_key and a.weekly == b.weekly
        if a.row_key.startswith("lane:") and a.row_key.endswith(("consultant|ft", "consultant|pt")):
            assert a.staffing_role == "Offshore Developer" and b.staffing_role == "Nearshore Config Specialist"
        else:
            assert a.staffing_role == b.staffing_role and a.revenue == b.revenue
