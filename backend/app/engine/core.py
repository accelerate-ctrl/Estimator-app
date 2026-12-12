"""`run(lines, deal, params, rates)`: the contract of document 11 §1 and the output of §11.

    lines   [{id, line_no, platform, role, hours}] in line_no order (hours = estimate.line_resolved_hours)
    deal    {complexity, risk, newLogo, location}
    params  calculation_rule_version.params of the active rule set (document 10 §4.1)
    rates   {staffing_role: {bill, cost}} of the active rate card

The result carries every figure as Decimal. Checks never block (decision D24).
"""
from dataclasses import dataclass, field
from decimal import Decimal

from .facts import Facts
from .normalise import canon, same_text  # noqa: F401  (canon is re-exported for the API's own use)
from .route import POOL_CM, POOL_DA, KIND_DEVELOPER, KIND_CONSULTANT, route_lines
from .staffing import (PLATFORM_ALL, PLATFORM_ASSESSMENT, TYPE_FIXED, TYPE_FT, TYPE_SHARE, Row,
                       build_rows, lane_staffing, price_rows, shared_weekly, spread_row, totals_of)
from .timeline import (ZERO, COMPLEXITIES, SIZES, adjust, band, builders_and_sprints, ceil, derive_size, ladder_rung, lanes_of,
                       phases_of, sprints_in, tier)
from .trace import trace

# the rule each fact names: the section of document 11 that states it
RULE_ROUTE = "document 11 §4: a role that is none of the four scope roles is excluded"
RULE_BUILD_HOURS = "document 11 §5 step 2: build hours"
RULE_SIZE = "document 11 §5 step 4: size"
RULE_TIER = "document 11 §5 step 5: role tier"
RULE_BUILDERS = "document 11 §6: builders"
RULE_SPRINTS = "document 11 §6: sprints"
RULE_PHASE = "document 11 §6: phase"
RULE_TOTAL_WEEKS = "document 11 §6: total weeks"
RULE_CONTINGENCY = "document 11 §5 step 6: contingency"
RULE_LANE = "document 11 §7.1: build lane"
RULE_SHARED = "document 11 §7.2: shared role on the weekly build load"
RULE_SA = "document 11 §7.3: Solution Architect per platform"
RULE_CM = "document 11 §7.2: Change Management"
RULE_DAA = "document 11 §7.4: Data Architect assessment"
RULE_FIXED = "document 11 §7.5: fixed role"
ROUNDING = ("rounding.step", "rounding.min", "rounding.max")
BANDS = "ratioRoles.bands"
P40 = "platformLabels.mulesoft"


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
    fact_record: dict
    # the calculated timeline beside the adjusted one, when a timeline adjustment was given (PLAN.md §72.3); else None
    timeline: dict | None = None


def run(lines, deal: dict, params: dict, rates: dict, timeline: dict | None = None) -> EngineResult:
    """`timeline` is optional (PLAN.md §72.3): {phase key: {delta_weeks, delta_sprints}}, the estimator's
    adjustment of the calculated timeline. Without one, nothing below runs differently from the rules
    alone. With one, the calculated phases are produced as always, the adjustment is laid over them
    (`timeline.adjust`), and the staffing plan, its prices and the line trace are built on the adjusted
    phases by the same rules. No rule is changed by it."""
    checks = Checks()
    facts = Facts(params)
    mule = params["platformLabels"]["mulesoft"]                                                    # P40, compared on the key (§3)
    names = params["staffing"]["roleNames"]
    rr = params["ratioRoles"]
    bands = [Decimal(str(b)) for b in rr["bands"]]                                                 # the shared roles' weekly values (PLAN §52.3)

    def is_mule(platform: str) -> bool:
        return same_text(platform, mule)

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
        # what the estimator is told (PLAN.md §53.9 answer 9): the hours left out, and the rule values the reason is stated in
        facts.derive("scope_not_counted", RULE_ROUTE, "role_not_counted",
                     ("scopeRoleLabels.developer", "scopeRoleLabels.consultant", "scopeRoleLabels.changeManagement", "scopeRoleLabels.dataArchitect",
                      "staffing.roleNames.solutionArchitect", "ratioRoles.solutionArchitectPct"),
                     {"hours": sum((ln.hours for ln in excluded), ZERO), "lines": len(excluded),
                      # how many of them name the Solution Architect itself: only then is that role's own rule explained
                      "architect_lines": sum(1 for ln in excluded if same_text(ln.role, names["solutionArchitect"]))}, excluded)

    # ---- step C: lanes, pools, size, tier, contingency (§5) ----
    lanes = lanes_of(routed, params)                                                               # Calc rows 37–48
    build_lines = [ln for lane in lanes for ln in lane.lines]
    total_build = sum((lane.hours for lane in lanes), ZERO)                                        # B7
    largest = max((lane.hours for lane in lanes), default=ZERO)                                    # B8
    largest_lines = [ln for lane in lanes if lane.hours == largest for ln in lane.lines]
    cm_lines = [ln for ln in routed if ln.route == POOL_CM]
    da_lines = [ln for ln in routed if ln.route == POOL_DA]
    cm_hours = sum((ln.hours for ln in cm_lines), ZERO)                                           # B9
    da_hours = sum((ln.hours for ln in da_lines), ZERO)                                           # B10
    size = derive_size(total_build, params)                                                        # B12
    role_tier = max(tier(deal["complexity"]), tier(size))                                          # B15
    contingency_pct = Decimal(str(params["contingencyPct"][deal["risk"]]))                         # B16
    facts.derive("build_hours", RULE_BUILD_HOURS, "lanes" if lanes else "none", ("scopeRoleLabels.developer", "scopeRoleLabels.consultant"),
                 {"build_hours": total_build, "lanes": len(lanes), "largest_lane_hours": largest}, build_lines)
    facts.derive("size", RULE_SIZE, size.lower(), ("size.smallBelowHours", "size.mediumUpToHours"), {"build_hours": total_build}, build_lines)
    facts.derive("role_tier", RULE_TIER,
                 "equal" if tier(deal["complexity"]) == tier(size) else "complexity" if tier(deal["complexity"]) > tier(size) else "size",
                 (), {"role_tier": role_tier, "complexity_tier": tier(deal["complexity"]), "size_tier": tier(size)}, build_lines)

    # ---- step D: builders, sprints, timeline (§6) ----
    builders, sprints = builders_and_sprints(largest, params)                                      # B17, B24
    phases = phases_of(sprints, deal, params)                                                      # B21:D28
    calculated = None
    if timeline:                                                                                   # PLAN §72.3: the estimator's adjustment
        calculated = phases
        phases = adjust(calculated, timeline, params)
    total_weeks = phases[-1].pos_end                                                               # B30
    by_key = {p.key: p for p in phases}
    build_weeks = by_key["build"].weeks
    b_start, b_end = by_key["build"].pos_start, by_key["build"].pos_end                            # Build_Start, Build_End
    d_start = by_key["disc"].pos_start                                                             # Disc_Start
    _timeline_facts(facts, deal, params, largest, largest_lines, builders, sprints, calculated or phases,
                    (calculated or phases)[-1].pos_end)
    adjusted_timeline = _adjusted_timeline_facts(facts, calculated, phases, sprints, timeline, params) if calculated else None
    facts.derive("contingency", RULE_CONTINGENCY, f"risk:{deal['risk']}", (f"contingencyPct.{deal['risk']}",),
                 {"contingency_pct": contingency_pct})

    # ---- step E: rows (§7) ----
    rows: list[Row] = []

    def add(row, rule, branch, paths=(), inputs=None):
        rows.append(row)
        seg = row.segments
        facts.row(row.row_key, rule, branch, paths,
                  {**(inputs or {}), "from_week": seg[0][0], "to_week": seg[0][1], "weekly_hours": seg[0][-1]})

    location = deal["location"]
    lane_results = []
    for lane in lanes:                                                                             # §7.1, Calc 37–48, 53–76
        st = lane_staffing(lane, build_weeks, deal, params)
        lane_results.append(st)
        if st.variance < 0:
            checks.add("LANE_SHORTFALL", f"{lane.platform} {lane.kind} lane: {st.allocated} of {lane.hours} h staffed "
                       f"(nearest-{params['rounding']['step']} rounding, workbook behaviour)", [ln.id for ln in lane.lines])
        if is_mule(lane.platform) and lane.kind == KIND_CONSULTANT:
            checks.add("MULESOFT_CONSULTANT", f"{lane.hours} h of MuleSoft Consultant scope are built in their own lane but do not "
                       "drive the MuleSoft Data Architect (Developer hours only)", [ln.id for ln in lane.lines])
        lane_paths = ("time.hoursPerFteWeek", "time.sprintLengthWeeks", "buildRoles.postBuildPct", *ROUNDING,
                      f"locationMap.{location}.{'developerLane' if lane.kind == KIND_DEVELOPER else 'consultantLane'}")
        lane_inputs = {"scoped_hours": lane.hours, "build_weeks": build_weeks, "full_time": st.ft, "full_time_rate": st.ft_rate,
                       "remainder": st.remainder, "part_time_rate": st.p_rate, "part_time_weeks": st.p_weeks,
                       "allocated": st.allocated, "variance": st.variance, "weekly_load": st.weekly_load,
                       # what the description works with, so it states no figure it had to compute (PLAN.md §52.8)
                       "full_time_hours": Decimal(st.ft) * st.ft_rate * Decimal(build_weeks), "part_time_hours": st.p_rate * Decimal(st.p_weeks),
                       "unstaffed_hours": max(-st.variance, ZERO), "overstaffed_hours": max(st.variance, ZERO),
                       "post_build_from_week": b_end + 1, "post_build_to_week": total_weeks, "post_build_weeks": total_weeks - b_end,
                       "builders": builders,
                       # a part-time person who stops before the last sprint and comes back after it: the weeks between
                       **({"part_time_gap_from_week": b_start + st.p_weeks, "part_time_gap_to_week": b_end}
                          if 0 < st.p_weeks < build_weeks and st.p_tail > 0 else {})}
        for row in build_rows(st, b_start, b_end, total_weeks):
            full_time = row.row_type == TYPE_FT
            tail = (Decimal(st.ft) * st.ft_tail) if full_time else st.p_tail
            branch = ("full_time" if full_time else "part_time_additional" if st.ft > 0 else "part_time_only") + ("+post_build" if tail > 0 else "")
            add(row, RULE_LANE, branch, lane_paths, {**lane_inputs, "post_build_hours": tail})
    weekly_build_load = sum((st.weekly_load for st in lane_results), ZERO)                         # PLAN §52.3: Σ lanes (F37 × G37 + I37)

    def shared(row_key, role_key, name_key, platform, load, pct_key, span_from, span_to, drivers, extra_paths=(), extra_inputs=None):
        """One shared role (§7.2): the nearest band of its percentage of the weekly build load of its base."""
        pct = Decimal(str(rr[pct_key]))
        weekly = shared_weekly(names[name_key], platform, load, pct, span_from, span_to, drivers, bands, checks)
        if weekly > 0:
            add(Row(row_key, role_key, names[name_key], platform, TYPE_SHARE, 1, [(span_from, span_to, weekly)], list(drivers)),
                RULE_SHARED, "share_held_at_the_highest_band" if pct * load > bands[-1] else "share",
                (f"ratioRoles.{pct_key}", BANDS, f"staffing.roleNames.{name_key}", *extra_paths),
                {"weekly_build_load": load, "pct": pct, "share": pct * load, **(extra_inputs or {})})

    shared("pm", "projectManager", "projectManager", PLATFORM_ALL, weekly_build_load, "projectManagerPct", 1, total_weeks, build_lines)   # row 78
    shared("ba", "businessAnalyst", "businessAnalyst", PLATFORM_ALL, weekly_build_load, "businessAnalystPct", 1, total_weeks, build_lines)  # row 77
    # §7.3 Solution Architect per platform (rows 79–84): the share only. Decision D12 (a scoped term) was removed on
    # 2026-11-18 (PLAN.md §53.9 answer 9): a scope line with the role Solution Architect or Architect is excluded, as in the files
    sa_pct = Decimal(str(rr["solutionArchitectPct"]))
    sa_min = Decimal(str(rr["solutionArchitectMinPlatformHours"]))
    sa_name = names["solutionArchitect"]
    # eligibility reads P10 and P40; the percentage and the bands are read only when a share is computed
    sa_paths = ("ratioRoles.solutionArchitectMinPlatformHours", P40, "staffing.roleNames.solutionArchitect")
    sa_share_paths = ("ratioRoles.solutionArchitectPct", BANDS)
    seen = set()
    for platform in [lane.platform for lane in lanes]:
        if platform in seen:
            continue
        seen.add(platform)
        if total_weeks <= 0:                                                                       # a project of no weeks staffs no one
            continue
        plat_lanes = [st for st in lane_results if st.lane.platform == platform]
        plat_hours = sum((st.lane.hours for st in plat_lanes), ZERO)
        plat_load = sum((st.weekly_load for st in plat_lanes), ZERO)                               # that platform's weekly build load
        eligible = not is_mule(platform) and plat_hours > 0 and plat_hours >= sa_min               # D79 (0 build hours give no share, as I79 does)
        drivers = [ln for st in plat_lanes for ln in st.lane.lines]
        if not eligible:
            if plat_hours > 0:
                facts.absent(f"sa|{platform}", RULE_SA, "mulesoft" if is_mule(platform) else "below_minimum", sa_paths,
                             {"platform_build_hours": plat_hours}, drivers)
            continue
        w_share = shared_weekly(sa_name, platform, plat_load, sa_pct, 1, total_weeks, drivers, bands, checks)
        if w_share > 0:
            add(Row(f"sa|{platform}", "solutionArchitect", sa_name, platform, TYPE_SHARE, 1, [(1, total_weeks, w_share)], drivers),
                RULE_SA, "share_held_at_the_highest_band" if sa_pct * plat_load > bands[-1] else "share", (*sa_paths, *sa_share_paths),
                {"platform_build_hours": plat_hours, "weekly_build_load": plat_load, "pct": sa_pct, "share": sa_pct * plat_load,
                 "share_weekly": w_share})
    if role_tier >= tier(COMPLEXITIES[1]):                                                          # row 85: Offshore QA, tier ≥ Medium
        shared("qa", "offshoreQa", "offshoreQa", PLATFORM_ALL, weekly_build_load, "offshoreQaPct", b_start, total_weeks, build_lines,
               extra_inputs={"role_tier": role_tier})
    elif weekly_build_load > 0:
        facts.absent("qa", RULE_SHARED, "role_tier_low", ("staffing.roleNames.offshoreQa",), {"role_tier": role_tier}, build_lines)
    mule_dev = [st for st in lane_results if is_mule(st.lane.platform) and st.lane.kind == KIND_DEVELOPER]   # row 86: the Developer lane only
    mule_consultant = [st for st in lane_results if is_mule(st.lane.platform) and st.lane.kind == KIND_CONSULTANT]
    if mule_consultant and not mule_dev:
        facts.absent("damule", RULE_SHARED, "consultant_only", (P40, "scopeRoleLabels.developer", "scopeRoleLabels.consultant",
                                                               "staffing.roleNames.dataArchitect"),
                     {"consultant_hours": sum((st.lane.hours for st in mule_consultant), ZERO)}, [ln for st in mule_consultant for ln in st.lane.lines])
    if mule_dev:
        shared("damule", "dataArchitectMulesoft", "dataArchitect", mule_dev[0].lane.platform, sum((st.weekly_load for st in mule_dev), ZERO),
               "dataArchitectMulesoftPct", b_start, total_weeks, [ln for st in mule_dev for ln in st.lane.lines],
               extra_paths=(P40, "scopeRoleLabels.developer"))
    cm_pct = Decimal(str(rr["changeManagementPct"]))
    cm_row = spread_row("cm", "changeManagement", names["changeManagement"], PLATFORM_ALL, cm_hours, cm_pct,      # row 87
                        1, total_weeks, cm_lines, params, checks=checks)
    if cm_row is not None:
        raw_cm = cm_pct * cm_hours / Decimal(total_weeks)
        add(cm_row, RULE_CM, "capped" if raw_cm > Decimal(str(params["rounding"]["max"])) else "spread",
            ("ratioRoles.changeManagementPct", *ROUNDING, "scopeRoleLabels.changeManagement", "staffing.roleNames.changeManagement"),
            {"scoped_hours": cm_hours, "pct": cm_pct, "total_weeks": total_weeks, "per_week": raw_cm})
    if da_hours > 0:                                                                               # row 88 (§7.4, rule S4)
        rate = Decimal(str(params["scopedRoles"]["dataArchitectAssessmentHrsPerWeek"]))            # P16
        weeks = ceil(da_hours / rate)                                                              # F88
        end = min(total_weeks, d_start + weeks - 1)                                                # H88
        truncated = d_start + weeks - 1 > total_weeks
        if truncated:
            checks.add("SCOPED_TRUNCATED", f"the Data Architect assessment needs {weeks} weeks from week {d_start} and the project "
                       f"ends at week {total_weeks}", [ln.id for ln in da_lines])
        sources = ", ".join(dict.fromkeys(ln.normalized_platform for ln in da_lines))
        add(Row("daa", "dataArchitectAssessment", names["dataArchitect"], PLATFORM_ASSESSMENT,
                f"Scoped hours from Discovery week 1 ({sources})", 1, [(d_start, end, rate)], da_lines),
            RULE_DAA, "truncated" if truncated else "fits",
            ("scopedRoles.dataArchitectAssessmentHrsPerWeek", "scopeRoleLabels.dataArchitect", "staffing.roleNames.dataArchitect"),
            {"scoped_hours": da_hours, "weeks_needed": weeks, "discovery_start": d_start, "total_weeks": total_weeks})
    # §7.5 fixed roles (rows 89–90, rule S3); drivers: build lines → routed lines → all lines (refinement 1 §3)
    fr = params["fixedRoles"]
    routed_lines = [ln for ln in routed if ln.is_routed]
    fixed_drivers = build_lines or routed_lines or list(routed)
    if not routed_lines:                                                                           # an empty line set raises it too (review finding D2)
        checks.add("NO_ROUTED_SCOPE", "no line routes to a build lane or a pool; the fixed roles are traced to every line",
                   [ln.id for ln in routed])
    if role_tier == tier(COMPLEXITIES[-1]):
        pc = td = Decimal(str(fr["highHrsPerWeek"]))                                               # I89/I90: Fixed_High
        fixed_branch, pc_path, td_path = "high", "fixedRoles.highHrsPerWeek", "fixedRoles.highHrsPerWeek"
    elif role_tier == tier(COMPLEXITIES[1]):
        pc = td = Decimal(str(fr["mediumHrsPerWeek"]))                                             # Fixed_Med
        fixed_branch, pc_path, td_path = "medium", "fixedRoles.mediumHrsPerWeek", "fixedRoles.mediumHrsPerWeek"
    else:
        pc = Decimal(str(fr["principalLowHrsPerWeek"]))                                            # Principal_Small
        td = Decimal(str(fr["technicalDirectorLowHrsPerWeek"]))                                    # I90's tier-1 value
        fixed_branch, pc_path, td_path = "low", "fixedRoles.principalLowHrsPerWeek", "fixedRoles.technicalDirectorLowHrsPerWeek"
    if total_weeks > 0:
        if pc <= 0:
            facts.absent("pc", RULE_FIXED, "no_hours_at_this_tier", (pc_path, "staffing.roleNames.principal"), {"role_tier": role_tier})
        if td <= 0:
            facts.absent("td", RULE_FIXED, "no_hours_at_this_tier", (td_path, "staffing.roleNames.technicalDirector"), {"role_tier": role_tier})
    if pc > 0:
        add(Row("pc", "principal", names["principal"], PLATFORM_ALL, TYPE_FIXED, 1, [(1, total_weeks, pc)], fixed_drivers),
            RULE_FIXED, fixed_branch, (pc_path, "staffing.roleNames.principal"), {"role_tier": role_tier})
    if td > 0:
        add(Row("td", "technicalDirector", names["technicalDirector"], PLATFORM_ALL, TYPE_FIXED, 1, [(1, total_weeks, td)], fixed_drivers),
            RULE_FIXED, fixed_branch, (td_path, "staffing.roleNames.technicalDirector"), {"role_tier": role_tier})

    # ---- step F and G: weeks, order, rates, totals (§8, §9) ----
    rows = price_rows(rows, total_weeks, params, rates, checks)
    totals = totals_of(rows, contingency_pct)
    totals["scope_hours"] = sum((ln.hours for ln in routed), ZERO)
    totals["build_hours"] = total_build

    # ---- step H: traceability (§10) ----
    alloc = trace(rows, routed)
    out_lines = [{"id": ln.id, "line_no": ln.line_no, "platform": ln.platform, "role": ln.role, "hours": ln.hours,
                  "normalized_platform": ln.normalized_platform, "route": ln.route, **alloc[ln.id]} for ln in routed]
    derived = {"size": size, "role_tier": role_tier, "builders": builders,
               # on an adjusted timeline: the sprints Build is cut into, so the three agree with the phases (PLAN §72.3)
               "sprints": adjusted_timeline["sprints"] if adjusted_timeline else sprints, "build_weeks": build_weeks,
               "total_weeks": total_weeks, "largest_lane_hours": largest}
    lane_summaries = [{"platform": st.lane.platform, "kind": st.lane.kind, "hours": st.lane.hours, "resource": st.resource,
                       "full_time": st.ft, "full_time_rate": st.ft_rate, "part_time_rate": st.p_rate, "part_time_weeks": st.p_weeks,
                       "ft_tail": st.ft_tail, "pt_tail": st.p_tail, "allocated": st.allocated, "variance": st.variance,
                       "weekly_load": st.weekly_load, "lines": [ln.id for ln in st.lane.lines]} for st in lane_results]
    return EngineResult(derived, phases, rows, out_lines, checks.as_list(), totals, lane_summaries, facts.record(rows), adjusted_timeline)


def _adjusted_timeline_facts(facts: Facts, calculated, phases, sprints, timeline: dict, params: dict) -> dict:
    """What a timeline adjustment did (PLAN.md §72.3), for the result and the fact record. The phase
    facts keep the weeks the rules gave (so each rule's sentence stays true) and take the adjusted first
    and last week, and the adjusted weeks where they differ; the total is the adjusted one, with the
    calculated one beside it."""
    was = {p.key: p for p in calculated}
    now = {p.key: p for p in phases}
    for p in phases:
        facts.amend(f"phase:{p.key}", {"start_week": p.start, "end_week": p.end,
                                       **({"adjusted_weeks": p.weeks} if p.weeks != was[p.key].weeks else {})})
    facts.amend("total_weeks", {"calculated_total_weeks": calculated[-1].pos_end, "total_weeks": phases[-1].pos_end,
                                **{f"{k}_weeks": p.weeks for k, p in now.items()}})
    return {"calculated_total_weeks": calculated[-1].pos_end, "total_weeks": phases[-1].pos_end,
            "calculated_build_weeks": was["build"].weeks, "build_weeks": now["build"].weeks,
            "calculated_sprints": sprints, "sprints": sprints_in(now["build"].weeks, params),
            "phases": [{"key": p.key, "label": p.label, "calculated_weeks": was[p.key].weeks, "weeks": p.weeks,
                        "delta_weeks": int((timeline.get(p.key) or {}).get("delta_weeks") or 0),
                        "delta_sprints": int((timeline.get(p.key) or {}).get("delta_sprints") or 0)}
                       for p in phases if p.weeks != was[p.key].weeks]}


def _timeline_facts(facts: Facts, deal: dict, params: dict, largest, largest_lines, builders, sprints, phases, total_weeks):
    """The facts of §6: which rung, why that many sprints, and which branch each phase took."""
    ph = params["phases"]
    high = deal["complexity"] == COMPLEXITIES[-1]
    ladder = ("time.hoursPerFteWeek", "time.sprintLengthWeeks", "builderLadder")
    rung = ladder_rung(largest, params)
    cap = Decimal(str(params["time"]["hoursPerFteWeek"])) * Decimal(str(params["time"]["sprintLengthWeeks"]))
    chosen = params["builderLadder"][rung - 1] if rung else None
    reach = Decimal(str(chosen["builders"])) * cap * Decimal(str(chosen["maxSprints"])) if chosen and chosen["maxSprints"] is not None else None
    # the team one step smaller and the most it finishes within its sprints: why it was not enough (PLAN.md §53.9 answer 13)
    at = rung - 1 if rung else None                                                    # the chosen rung's index in the ladder
    smaller = params["builderLadder"][at - 1] if at else None
    smaller_reach = (Decimal(str(smaller["builders"])) * cap * Decimal(str(smaller["maxSprints"]))
                     if smaller and smaller["maxSprints"] is not None else None)
    facts.derive("builders", RULE_BUILDERS, f"rung:{rung}" if rung else "none", ladder,
                 {"builders": builders, "largest_lane_hours": largest,
                  # the most hours this team finishes within its sprints (none for the largest team), and what one builder does in a sprint
                  "team_reach_hours": reach, "hours_per_builder_sprint": cap,
                  **({"smaller_team_builders": smaller["builders"], "smaller_team_reach_hours": smaller_reach,
                      "smaller_team_max_sprints": smaller["maxSprints"]} if smaller_reach is not None else {})}, largest_lines)
    by_hours = ceil(largest / (Decimal(builders) * Decimal(str(params["time"]["hoursPerFteWeek"]))
                               * Decimal(str(params["time"]["sprintLengthWeeks"])))) if builders else 0
    facts.derive("sprints", RULE_SPRINTS, "none" if not builders else "rung_minimum" if sprints > by_hours else "hours", ladder,
                 {"sprints": sprints, "sprints_by_hours": by_hours, "builders": builders, "largest_lane_hours": largest}, largest_lines)
    weeks = {p.key: p.weeks for p in phases}
    half = sprints >> 1
    small = sprints <= Decimal(str(ph["trainingSmallMaxSprints"]))
    large = not small and sprints > Decimal(str(ph["trainingLargeMinSprints"]))
    branches = {
        "pre": ("new_logo_high", ("phases.preKickoffWeeksNewLogoHigh",)) if (deal["newLogo"] and high) else ("standard", ("phases.preKickoffWeeks",)),
        "disc": ("half_the_sprints" if half > Decimal(str(ph["discoveryMinWeeks"])) else "minimum", ("phases.discoveryMinWeeks",)),
        "s0": ("standard", ("phases.sprint0Threshold", "phases.sprint0Weeks")) if sprints <= Decimal(str(ph["sprint0Threshold"]))
              else ("large", ("phases.sprint0Threshold", "phases.sprint0WeeksLarge")),
        "build": ("sprints" if sprints else "none", ("time.sprintLengthWeeks",)),
        "uat": ("discovery_plus_high", ("phases.uatExtraWeeksHigh",)) if high else ("discovery", ()),
        "train": ("small", ("phases.trainingSmallMaxSprints", "phases.trainingSmallWeeks")) if small
                 else ("large", ("phases.trainingSmallMaxSprints", "phases.trainingLargeMinSprints", "phases.trainingLargeWeeks")) if large
                 else ("mid", ("phases.trainingSmallMaxSprints", "phases.trainingLargeMinSprints", "phases.trainingMidWeeks")),
        "golive": ("fixed", ("phases.goLiveWeeks",)),
        "post": ("fixed", ("phases.postGoLiveWeeks",)),
    }
    depends_on_sprints = ("disc", "s0", "build", "uat", "train")
    for p in phases:
        branch, paths = branches[p.key]
        facts.derive(f"phase:{p.key}", RULE_PHASE, branch, paths,
                     {"weeks": weeks[p.key], "start_week": p.start, "end_week": p.end, "sprints": sprints,
                      # UAT follows the length Discovery actually has (Calc B25), and Discovery half the sprints, rounded down
                      **({"discovery_weeks": weeks["disc"]} if p.key == "uat" else {}), **({"half_the_sprints": half} if p.key == "disc" else {})},
                     largest_lines if p.key in depends_on_sprints else ())
    facts.derive("total_weeks", RULE_TOTAL_WEEKS, "sum_of_the_phases", (), {"total_weeks": total_weeks, **{f"{k}_weeks": w for k, w in weeks.items()}})
