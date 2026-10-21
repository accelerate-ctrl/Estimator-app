"""`run(lines, deal, params, rates)`: the contract of document 11 §1 and the output of §11.

    lines   [{id, line_no, platform, role, hours}] in line_no order (hours = estimate.line_resolved_hours)
    deal    {complexity, risk, newLogo, location}
    params  calculation_rule_version.params of the active rule set (document 10 §4.1)
    rates   {staffing_role: {bill, cost}} of the active rate card

The result carries every figure as Decimal. Checks never block (decision D24).
"""
from dataclasses import dataclass, field
from decimal import Decimal

from .normalise import canon  # noqa: F401  (re-exported for the API's own use)
from .route import POOL_CM, POOL_DA, KIND_DEVELOPER, KIND_CONSULTANT, route_lines
from .staffing import (PLATFORM_ALL, PLATFORM_ASSESSMENT, TYPE_FIXED, TYPE_SCOPED, TYPE_SCOPED_EVEN, TYPE_SHARE, Row,
                       build_rows, lane_staffing, price_rows, ratio_row, totals_of)
from .timeline import ZERO, COMPLEXITIES, SIZES, band, builders_and_sprints, ceil, derive_size, lanes_of, phases_of, tier
from .trace import trace


@dataclass
class Check:
    code: str
    text: str
    lines: list = field(default_factory=list)


class Checks:
    def __init__(self):
        self._by_code: dict[str, Check] = {}

    def add(self, code: str, text: str, line_ids):
        c = self._by_code.get(code)
        if c is None:
            c = self._by_code[code] = Check(code, text, [])
        elif text not in c.text:
            c.text = f"{c.text}; {text}"
        for i in line_ids:
            if i not in c.lines:
                c.lines.append(i)

    def as_list(self) -> list[Check]:
        return sorted(self._by_code.values(), key=lambda c: c.code)


@dataclass
class EngineResult:
    derived: dict
    phases: list
    rows: list
    lines: list
    checks: list
    totals: dict
    lanes: list


def run(lines, deal: dict, params: dict, rates: dict) -> EngineResult:
    checks = Checks()
    mule = params["platformLabels"]["mulesoft"]                                                    # P40
    names = params["staffing"]["roleNames"]
    rr = params["ratioRoles"]

    # ---- step A and B: normalise and route (document 11 §3, §4) ----
    routed = route_lines(lines, params)
    canonical = set(params["platforms"]["canonical"])
    unknown = [ln for ln in routed if ln.hours > 0 and ln.normalized_platform not in canonical]
    if unknown:
        checks.add("UNKNOWN_PLATFORM", "platform not in the rule set: " + ", ".join(sorted({ln.normalized_platform for ln in unknown})),
                   [ln.id for ln in unknown])
    excluded = [ln for ln in routed if ln.route == "excluded"]
    if excluded:
        checks.add("UNMAPPED_ROLE", "hours in scope that drive no staffing, role: " + ", ".join(sorted({ln.role.strip() for ln in excluded})),
                   [ln.id for ln in excluded])

    # ---- step C: lanes, pools, size, tier, contingency (§5) ----
    lanes = lanes_of(routed, params)                                                               # Calc rows 37–48
    total_build = sum((lane.hours for lane in lanes), ZERO)                                        # B7
    largest = max((lane.hours for lane in lanes), default=ZERO)                                    # B8
    cm_lines = [ln for ln in routed if ln.route == POOL_CM]
    da_lines = [ln for ln in routed if ln.route == POOL_DA]
    cm_hours = sum((ln.hours for ln in cm_lines), ZERO)                                           # B9
    da_hours = sum((ln.hours for ln in da_lines), ZERO)                                           # B10
    size = derive_size(total_build, params)                                                        # B12
    role_tier = max(tier(deal["complexity"]), tier(size))                                          # B15
    contingency_pct = Decimal(str(params["contingencyPct"][deal["risk"]]))                         # B16

    # ---- step D: builders, sprints, timeline (§6) ----
    builders, sprints = builders_and_sprints(largest, params)                                      # B17, B24
    phases = phases_of(sprints, deal, params)                                                      # B21:D28
    total_weeks = phases[-1].pos_end                                                               # B30
    by_key = {p.key: p for p in phases}
    build_weeks = by_key["build"].weeks
    b_start, b_end = by_key["build"].pos_start, by_key["build"].pos_end                            # Build_Start, Build_End
    d_start = by_key["disc"].pos_start                                                             # Disc_Start

    # ---- step E: rows (§7) ----
    rows: list[Row] = []
    lane_results = []
    for lane in lanes:                                                                             # §7.1, Calc 37–48, 53–76
        st = lane_staffing(lane, build_weeks, deal, params)
        lane_results.append(st)
        if st.variance < 0:
            checks.add("LANE_SHORTFALL", f"{lane.platform} {lane.kind} lane: {st.allocated} of {lane.hours} h staffed "
                       f"(nearest-{params['rounding']['step']} rounding, workbook behaviour)", [ln.id for ln in lane.lines])
        if lane.platform == mule and lane.kind == KIND_CONSULTANT:
            checks.add("MULESOFT_CONSULTANT", f"{lane.hours} h of MuleSoft Consultant scope are built in their own lane but do not "
                       "drive the MuleSoft Data Architect (Developer hours only)", [ln.id for ln in lane.lines])
        rows.extend(build_rows(st, b_start, b_end, total_weeks))
    build_lines = [ln for lane in lanes for ln in lane.lines]

    def add(row):
        if row is not None:
            rows.append(row)

    add(ratio_row("pm", "projectManager", names["projectManager"], PLATFORM_ALL, total_build,                 # row 78
                  Decimal(str(rr["projectManagerPct"])), 1, total_weeks, build_lines, params, checks=checks))
    add(ratio_row("ba", "businessAnalyst", names["businessAnalyst"], PLATFORM_ALL, total_build,                # row 77
                  Decimal(str(rr["businessAnalystPct"])), 1, total_weeks, build_lines, params, checks=checks))
    # §7.3 Solution Architect per platform (rows 79–84) plus D12
    sa_pct = Decimal(str(rr["solutionArchitectPct"]))
    sa_min = Decimal(str(rr["solutionArchitectMinPlatformHours"]))
    candidates = [lane.platform for lane in lanes]
    for ln in routed:
        if ln.route.startswith("pool:sa|") and ln.normalized_platform not in candidates:
            candidates.append(ln.normalized_platform)
    seen = set()
    for platform in candidates:
        if platform in seen:
            continue
        seen.add(platform)
        plat_hours = sum((lane.hours for lane in lanes if lane.platform == platform), ZERO)
        eligible = platform != mule and plat_hours > 0 and plat_hours >= sa_min                     # D79 (0 build hours give no share, as I79 does)
        scoped_lines = [ln for ln in routed if ln.route == f"pool:sa|{platform}"]
        scoped = sum((ln.hours for ln in scoped_lines), ZERO)
        drivers = [ln for lane in lanes if lane.platform == platform for ln in lane.lines] + scoped_lines
        if scoped == 0:
            if eligible:
                add(ratio_row(f"sa|{platform}", "solutionArchitect", names["solutionArchitect"], platform, plat_hours,
                              sa_pct, 1, total_weeks, drivers, params, checks=checks))
        else:                                                                                      # D12
            w_share = ZERO
            if eligible:
                raw = sa_pct * plat_hours / Decimal(total_weeks)
                if raw > Decimal(str(params["rounding"]["max"])):
                    checks.add("RATIO_CAPPED", f"{names['solutionArchitect']} ({platform}): {raw} h/wk capped", [ln.id for ln in drivers])
                w_share = band(raw, params)
            raw_scoped = scoped / Decimal(total_weeks)
            if raw_scoped > Decimal(str(params["rounding"]["max"])):                               # the scoped hours cannot fit the band either (review finding D1)
                checks.add("RATIO_CAPPED", f"{names['solutionArchitect']} ({platform}): {raw_scoped} h/wk of scoped hours capped",
                           [ln.id for ln in scoped_lines])
            w_scoped = band(raw_scoped, params)
            add(Row(f"sa|{platform}", "solutionArchitect", names["solutionArchitect"], platform,
                    TYPE_SCOPED if w_scoped >= w_share else TYPE_SHARE, 1, [(1, total_weeks, max(w_share, w_scoped))], drivers))
    if role_tier >= tier(COMPLEXITIES[1]):                                                          # row 85: Offshore QA, tier ≥ Medium
        add(ratio_row("qa", "offshoreQa", names["offshoreQa"], PLATFORM_ALL, total_build, Decimal(str(rr["offshoreQaPct"])),
                      b_start, total_weeks, build_lines, params, checks=checks))
    mule_dev = [lane for lane in lanes if lane.platform == mule and lane.kind == KIND_DEVELOPER]   # row 86
    add(ratio_row("damule", "dataArchitectMulesoft", names["dataArchitect"], mule, sum((lane.hours for lane in mule_dev), ZERO),
                  Decimal(str(rr["dataArchitectMulesoftPct"])), b_start, total_weeks, [ln for lane in mule_dev for ln in lane.lines],
                  params, checks=checks))
    add(ratio_row("cm", "changeManagement", names["changeManagement"], PLATFORM_ALL, cm_hours,                 # row 87
                  Decimal(str(rr["changeManagementPct"])), 1, total_weeks, cm_lines, params, TYPE_SCOPED_EVEN, checks=checks))
    if da_hours > 0:                                                                               # row 88 (§7.4, rule S4)
        rate = Decimal(str(params["scopedRoles"]["dataArchitectAssessmentHrsPerWeek"]))            # P16
        weeks = ceil(da_hours / rate)                                                              # F88
        end = min(total_weeks, d_start + weeks - 1)                                                # H88
        if d_start + weeks - 1 > total_weeks:
            checks.add("SCOPED_TRUNCATED", f"the Data Architect assessment needs {weeks} weeks from week {d_start} and the project "
                       f"ends at week {total_weeks}", [ln.id for ln in da_lines])
        sources = ", ".join(dict.fromkeys(ln.normalized_platform for ln in da_lines))
        add(Row("daa", "dataArchitectAssessment", names["dataArchitect"], PLATFORM_ASSESSMENT,
                f"Scoped hours from Discovery week 1 ({sources})", 1, [(d_start, end, rate)], da_lines))
    # §7.5 fixed roles (rows 89–90, rule S3); drivers: build lines → routed lines → all lines (refinement 1 §3)
    fr = params["fixedRoles"]
    routed_lines = [ln for ln in routed if ln.is_routed]
    fixed_drivers = build_lines or routed_lines or list(routed)
    if not routed_lines:                                                                           # an empty line set raises it too (review finding D2)
        checks.add("NO_ROUTED_SCOPE", "no line routes to a build lane or a pool; the fixed roles are traced to every line",
                   [ln.id for ln in routed])
    if role_tier == tier(COMPLEXITIES[-1]):
        pc = td = Decimal(str(fr["highHrsPerWeek"]))                                               # I89/I90: Fixed_High
    elif role_tier == tier(COMPLEXITIES[1]):
        pc = td = Decimal(str(fr["mediumHrsPerWeek"]))                                             # Fixed_Med
    else:
        pc = Decimal(str(fr["principalLowHrsPerWeek"]))                                            # Principal_Small
        td = Decimal(str(fr["technicalDirectorLowHrsPerWeek"]))                                    # I90's tier-1 value
    if pc > 0:
        add(Row("pc", "principal", names["principal"], PLATFORM_ALL, TYPE_FIXED, 1, [(1, total_weeks, pc)], fixed_drivers))
    if td > 0:
        add(Row("td", "technicalDirector", names["technicalDirector"], PLATFORM_ALL, TYPE_FIXED, 1, [(1, total_weeks, td)], fixed_drivers))

    # ---- step F and G: weeks, order, rates, totals (§8, §9) ----
    rows = price_rows(rows, total_weeks, params, rates, checks)
    totals = totals_of(rows, contingency_pct)
    totals["scope_hours"] = sum((ln.hours for ln in routed), ZERO)
    totals["build_hours"] = total_build

    # ---- step H: traceability (§10) ----
    alloc = trace(rows, routed)
    out_lines = [{"id": ln.id, "line_no": ln.line_no, "platform": ln.platform, "role": ln.role, "hours": ln.hours,
                  "normalized_platform": ln.normalized_platform, "route": ln.route, **alloc[ln.id]} for ln in routed]
    derived = {"size": size, "role_tier": role_tier, "builders": builders, "sprints": sprints, "build_weeks": build_weeks,
               "total_weeks": total_weeks, "largest_lane_hours": largest}
    lane_summaries = [{"platform": st.lane.platform, "kind": st.lane.kind, "hours": st.lane.hours, "resource": st.resource,
                       "full_time": st.ft, "part_time_rate": st.p_rate, "part_time_weeks": st.p_weeks,
                       "ft_tail": st.ft_tail, "pt_tail": st.p_tail, "allocated": st.allocated, "variance": st.variance,
                       "lines": [ln.id for ln in st.lane.lines]} for st in lane_results]
    return EngineResult(derived, phases, rows, out_lines, checks.as_list(), totals, lane_summaries)
