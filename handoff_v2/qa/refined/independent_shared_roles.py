"""Independent calculation of the REFINED estimating model (PLAN.md section 52.3).

Written from the wording of PLAN section 52.3 and handoff_v2/docs/11_V2_ENGINE_SPEC.md. It shares
no code with backend/app/engine and imports nothing from the application: the only imports are
`decimal`, `fractions` and `re`. The parts the refinement does not change (normalisation, routing, lanes,
timeline, build rows, Change Management, the Data Architect assessment, the fixed roles, pricing,
totals, traceability) are adapted, by copying, from handoff_v2/qa/review/independent_engine.py,
which itself imports only `decimal` and `re`.

    run(lines, deal, params, rates, model="refined", shared_cap_check=True) -> dict

      lines  : [{id, line_no, platform, role, hours}]
      deal   : {complexity, risk, newLogo, location}
      params : the rule set; for model="refined" it must carry ratioRoles.bands (ascending, > 0)
      rates  : {staffing_role: {bill, cost}}

    model="refined"   the shared roles on the weekly build load, nearest of ratioRoles.bands
                      (PLAN 52.3). This is the model the expected file is made from.
    model="workbook"  the shared roles as Calc rows 77-86 have them today:
                      Band(pct x base hours / span weeks). Kept ONLY so that this file can be shown
                      to reproduce the current handoff_v2/tests/v2_golden_expected.json, which
                      proves the unchanged parts and the output formatting. Not a rule of record.

THE FIVE SHARED ROLES (PLAN 52.3), the only thing that differs between the two models

  weekly build load of a lane  = F37 x G37 + I37
                               = full-time headcount x full-time weekly rate + part-time weekly rate
                               = the hours staffed on that lane's build rows in the first Build week

  role                          base (weekly build load of ...)     span              condition
  Project Manager               all lanes                           week 1 -> end     base > 0
  Business Analyst Consultant   all lanes                           week 1 -> end     base > 0
  Solution Architect, per p     the lanes of platform p             week 1 -> end     p != P40 and platform
                                                                                      build HOURS >= P10 (and > 0)
  Offshore QA                   all lanes                           Build start->end  role tier >= Medium
  Data Architect, MuleSoft      the MuleSoft Developer lane only    Build start->end  that lane exists

  weekly hours = nearest_band(pct x base), flat across the span; a role whose base or pct is 0 is
  not staffed.

  nearest_band(x), x > 0, for ascending bands b1 < b2 < ... < bn:
      the band with the smallest |x - b|; on an exact tie the HIGHER band;
      below b1 the answer is b1; above bn the answer is bn.
  With (10, 20, 40):  x < 15 -> 10;  15 <= x < 30 -> 20;  x >= 30 -> 40.

  Scope lines whose role is "Solution Architect" or "Architect" (owner, 2026-11-18, superseding
  decision D12 and PLAN 53.9 point 6: "Follow the files"): like every role outside Developer /
  Consultant / Change Management Consultant / Data Architect they are EXCLUDED from every
  calculation and reported (check UNMAPPED_ROLE, the lines listed with their hours under
  `excluded`); they never block. The Solution Architect row comes only from the share.
  (model="workbook" keeps the former D12, only so that check 1 can reproduce the old golden file.)

  The role in effect (owner, 2026-11-18, package P12: "The estimator cannot change the role in the
  library line but during the estimation upfront it can"): a line may carry `chosenRole`; when it is
  set (not None, not blank) every rule reads it instead of `role` (the library snapshot role); when it
  is None the line is back on its library role. The output line then carries `role` = the role in
  effect, `libraryRole` and `chosenRole`.

DECISIONS TAKEN HERE WHERE THE PLAN IS SILENT (each is listed in REVIEW_NOTES.md)

  A1  RATIO_CAPPED for a shared role is raised when pct x base is strictly above the highest
      band: the share asks for more than the one person the rule staffs. (`shared_cap_check=False`
      gives the other reading, "it never arises for these rows".) It is still raised, as today,
      for Change Management (cm hours / total weeks > P5).
  A2  The row type of a shared row stays 'Share of build hours' (the plan renames nothing).
  A3  Solution Architect eligibility is still judged on the platform's build HOURS against P10
      (PLAN 52.3 table, "Condition (unchanged)"); only the base of the percentage is the weekly load.
  A4  Row revenue and cost are hours x rate, exact (document 11 section 2); totals are quantised to
      the cent. The application engine quantises each row to the cent first; with whole-hour grids
      and rates in cents the two are the same number.
"""
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
import re

ZERO = Decimal(0)
ONE = Decimal(1)
Q2 = Decimal("0.01")
Q6 = Decimal("0.000001")

PHASE_LABELS = {"pre": "Pre-Kick Off", "disc": "Discovery & Refinement", "s0": "Sprint 0", "build": "Build",
                "uat": "UAT", "train": "Training & Prep", "golive": "Go Live", "post": "Post Go-Live"}
SHARED_KEYS = ("pm", "ba", "qa", "damule")          # plus every key starting "sa|"


def D(x):
    """Exact Decimal from any JSON number (no binary float noise)."""
    if isinstance(x, Decimal):
        return x
    if isinstance(x, bool):
        return Decimal(int(x))
    return Decimal(str(x))


def round_half_up(x):                 # Excel ROUND(x,0), x >= 0
    return x.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def ceil(x):                          # Excel ROUNDUP(x,0), x >= 0
    n = int(x)
    return n + 1 if Decimal(n) < x else n


def floor(x):                         # Excel INT, x >= 0
    return int(x)


def key(s):                           # SUMIFS matches text without regard to case; spaces collapsed
    return re.sub(r"\s+", " ", str(s if s is not None else "").strip()).lower()


def nearest_band(x, bands):
    """PLAN 52.3: 'the nearest of the three values, a tie going up'. `bands` ascending, x > 0.
    Walking the bands upwards and accepting an equal distance moves a tie to the higher band."""
    best = bands[0]
    for b in bands:
        if abs(x - b) <= abs(x - best):
            best = b
    return best


def is_shared_row(row_key):
    return row_key in SHARED_KEYS or row_key.startswith("sa|")


def run(lines, deal, params, rates, model="refined", shared_cap_check=True):
    if model not in ("refined", "workbook"):
        raise ValueError(model)
    P = params
    P1 = D(P["time"]["hoursPerFteWeek"])                     # Parameters P1
    P2 = D(P["time"]["sprintLengthWeeks"])                   # P2
    step, bmin, bmax = (D(P["rounding"][k]) for k in ("step", "min", "max"))   # P3, P4, P5
    P6 = D(P["buildRoles"]["postBuildPct"])
    R = P["ratioRoles"]
    P7, P8, P9 = D(R["businessAnalystPct"]), D(R["projectManagerPct"]), D(R["solutionArchitectPct"])
    P10, P11, P12 = D(R["solutionArchitectMinPlatformHours"]), D(R["offshoreQaPct"]), D(R["dataArchitectMulesoftPct"])
    cm_pct = D(R["changeManagementPct"])                     # Calc E87
    bands = [D(b) for b in R["bands"]] if model == "refined" else None
    F = P["fixedRoles"]
    P13, td_low, P14, P15 = (D(F[k]) for k in ("principalLowHrsPerWeek", "technicalDirectorLowHrsPerWeek",
                                                "mediumHrsPerWeek", "highHrsPerWeek"))
    P16 = D(P["scopedRoles"]["dataArchitectAssessmentHrsPerWeek"])
    P17, P18 = D(P["size"]["smallBelowHours"]), D(P["size"]["mediumUpToHours"])
    PH = {k: int(v) for k, v in P["phases"].items()}
    L = P["scopeRoleLabels"]
    P40 = P["platformLabels"]["mulesoft"]
    names = P["staffing"]["roleNames"]
    priced_as = P["staffing"]["pricedAs"]
    # the labels decision D12 read; the rule set no longer carries them (owner, 2026-11-18), so the former values are
    # stated here for model="workbook" (check 1, the old golden file) only
    sa_labels = {key(x) for x in P["staffing"].get("solutionArchitectScopeLabels", ["Solution Architect", "Architect"])}
    canonical = list(P["platforms"]["canonical"])
    canon_by_key = {key(c): c for c in canonical}
    aliases = P["platforms"]["aliases"]
    loc = P["locationMap"][deal["location"]]

    def band(x):                      # MIN(BandMax, MAX(BandMin, ROUND(x / BandStep, 0) * BandStep))
        return min(bmax, max(bmin, round_half_up(x / step) * step))

    def tier(v):                      # Calc B13, B14
        return 3 if v in ("High", "Large") else 2 if v == "Medium" else 1

    checks = {}                       # code -> ordered list of line ids (insertion order = order raised)

    def check(code, line_ids=()):
        got = checks.setdefault(code, [])
        for i in line_ids:
            if i not in got:
                got.append(i)

    # ---- A: platform normalisation (document 11 section 3) ---------------------------------------
    def canon(p):
        k = key(p)
        if k in aliases:
            return aliases[k]
        if k in canon_by_key:
            return canon_by_key[k]
        return str(p if p is not None else "").strip()

    mule_key = key(canon(P40))        # PLAN 52.6 row 1: the MuleSoft label is compared through the key

    def is_mule(platform):
        return key(platform) == mule_key

    # ---- B: routing (document 11 section 4) ------------------------------------------------------
    L_dev, L_cons, L_cm, L_da = (key(L[k]) for k in ("developer", "consultant", "changeManagement", "dataArchitect"))
    LS = []
    for ln in lines:
        h = D(ln["hours"])
        plat = canon(ln["platform"])
        # the role in effect (owner, 2026-11-18, package P12): the role chosen on the estimate line when one is
        # chosen, else the line's own (library snapshot) role. The library item itself is never changed.
        chosen = ln.get("chosenRole")
        role = chosen if (chosen is not None and str(chosen).strip() != "") else ln["role"]
        rk = key(role)
        if h <= 0:
            route = "none"
        elif rk == L_dev:
            route = f"lane:{plat}|developer"
        elif rk == L_cons:
            route = f"lane:{plat}|consultant"
        elif rk == L_cm:
            route = "pool:cm"
        elif rk == L_da:
            route = "pool:da"
        elif rk in sa_labels and model == "workbook":
            route = f"pool:sa|{plat}"          # the rule the application had before PLAN 52/53 (decision D12), kept for check 1 only
        else:
            route = "excluded"
        LS.append({"id": ln["id"], "line_no": ln["line_no"], "platform": plat, "raw": ln["platform"], "role": role, "hours": h, "route": route,
                   **({"libraryRole": ln["role"], "chosenRole": chosen} if "chosenRole" in ln else {})})

    unknown = [l for l in LS if l["hours"] > 0 and l["platform"] not in canonical]
    if unknown:
        check("UNKNOWN_PLATFORM", [l["id"] for l in unknown])
    excluded = [l for l in LS if l["route"] == "excluded"]
    if excluded:
        check("UNMAPPED_ROLE", [l["id"] for l in excluded])

    # ---- C: lanes, pools, size, tier, contingency (section 5) ------------------------------------
    plat_order = []
    for l in LS:
        if l["route"].startswith("lane:") and l["platform"] not in plat_order:
            plat_order.append(l["platform"])
    lanes = []
    for p in plat_order:
        for kind in ("developer", "consultant"):
            ls = [l for l in LS if l["route"] == f"lane:{p}|{kind}"]
            hrs = sum((l["hours"] for l in ls), ZERO)
            if hrs > 0:
                lanes.append({"platform": p, "kind": kind, "hours": hrs, "lines": ls})
    total_build = sum((ln["hours"] for ln in lanes), ZERO)          # Calc B7
    largest = max((ln["hours"] for ln in lanes), default=ZERO)      # Calc B8
    cm_lines = [l for l in LS if l["route"] == "pool:cm"]
    da_lines = [l for l in LS if l["route"] == "pool:da"]
    cm_hours = sum((l["hours"] for l in cm_lines), ZERO)            # Calc B9
    da_hours = sum((l["hours"] for l in da_lines), ZERO)            # Calc B10
    size = "Small" if total_build < P17 else "Medium" if total_build <= P18 else "Large"   # Calc B12
    role_tier = max(tier(deal["complexity"]), tier(size))           # Calc B15
    cont_pct = D(P["contingencyPct"][deal["risk"]])                 # Calc B16

    # ---- D: builders, sprints, timeline (section 6) ----------------------------------------------
    cap = P1 * P2
    if largest == 0:
        builders, sprints = 0, 0
    else:
        ladder = P["builderLadder"]
        rung = ladder[-1]
        for r in ladder:                                            # Calc B17
            if r["maxSprints"] is None or largest <= D(r["builders"]) * cap * D(r["maxSprints"]):
                rung = r
                break
        builders = int(rung["builders"])
        sprints = max(int(rung["minSprints"]), ceil(largest / (D(builders) * cap)))   # Calc B24
    build_weeks = sprints * int(P2)
    high = deal["complexity"] == "High"
    disc = max(PH["discoveryMinWeeks"], sprints // 2)               # Calc B22
    weeks = [
        ("pre", PH["preKickoffWeeksNewLogoHigh"] if (deal["newLogo"] and high) else PH["preKickoffWeeks"]),
        ("disc", disc),
        ("s0", PH["sprint0Weeks"] if sprints <= PH["sprint0Threshold"] else PH["sprint0WeeksLarge"]),
        ("build", build_weeks),
        ("uat", disc + (PH["uatExtraWeeksHigh"] if high else 0)),
        ("train", PH["trainingSmallWeeks"] if sprints <= PH["trainingSmallMaxSprints"]
                  else PH["trainingLargeWeeks"] if sprints > PH["trainingLargeMinSprints"]
                  else PH["trainingMidWeeks"]),
        ("golive", PH["goLiveWeeks"]),
        ("post", PH["postGoLiveWeeks"]),
    ]
    phases, cursor, bounds = [], 1, {}
    for k, w in weeks:                                              # Calc C21:D28
        start, end = (cursor, cursor + w - 1) if w > 0 else (None, None)
        bounds[k] = (cursor, cursor + w - 1)
        phases.append({"key": k, "label": PHASE_LABELS[k], "weeks": w, "start": start, "end": end})
        cursor += w
    total_weeks = cursor - 1                                        # Calc B30
    bS, bE = bounds["build"]
    dS = bounds["disc"][0]
    TW = D(total_weeks)
    BW = D(build_weeks)

    # ---- E.1: the build lanes (section 7.1; Calc rows 37-48). Computed FIRST: the refined shared
    #           roles are a share of what these lanes staff in the first Build week. ----------------
    for ln in lanes:
        H = ln["hours"]
        ft = floor(H / (P1 * BW)) if build_weeks > 0 else 0                           # F37
        ft_rate = P1 if ft > 0 else ZERO                                              # G37
        rem = H - D(ft) * ft_rate * BW                                                # H37
        p_rate = band(rem / BW) if (rem > 0 and build_weeks > 0) else ZERO            # I37
        p_weeks = min(build_weeks, max(1, int(round_half_up(rem / p_rate)))) if p_rate > 0 else 0   # J37
        ft_tail = band(ft_rate * P6) if (ft > 0 and P6 > 0) else ZERO                 # K37
        p_tail = band(p_rate * P6) if (p_rate > 0 and P6 > 0 and p_weeks >= build_weeks - int(P2) + 1) else ZERO   # L37
        allocated = D(ft) * ft_rate * BW + p_rate * D(p_weeks)                        # M37
        ln.update(resource=loc["developerLane"] if ln["kind"] == "developer" else loc["consultantLane"],
                  ft=ft, ftRate=ft_rate, remainder=rem, pRate=p_rate, pWeeks=p_weeks, ftTail=ft_tail, pTail=p_tail,
                  allocated=allocated, variance=allocated - H,
                  weeklyLoad=D(ft) * ft_rate + p_rate)                                # PLAN 52.3: F37 x G37 + I37

    def load_of(selected):
        return sum((ln["weeklyLoad"] for ln in selected), ZERO)

    weekly_build_load = load_of(lanes)

    # ---- E.2: rows --------------------------------------------------------------------------------
    rows = []
    shared_facts = {}                 # row key -> how the shared figure was reached

    def add(order, rkey, role, platform, rtype, hc, segs, drivers):
        rows.append(dict(order=order, key=rkey, role=role, platform=platform, type=rtype, hc=hc, segs=segs, drivers=drivers))

    def workbook_ratio(x, line_ids=()):          # Band with the RATIO_CAPPED check, as document 11 section 7.2
        if x > bmax:
            check("RATIO_CAPPED", line_ids)
        return band(x)

    def shared_weekly(rkey, pct, base_hours, span_weeks, base_load, line_ids):
        """Weekly hours of one shared role, or 0 when it is not staffed.
        workbook model: Band(pct x base hours / span weeks)      (Calc rows 77-86)
        refined model : nearest_band(pct x base weekly load)     (PLAN 52.3)"""
        if model == "workbook":
            if base_hours <= 0 or span_weeks <= 0 or pct <= 0:
                return ZERO
            return workbook_ratio(pct * base_hours / D(span_weeks), line_ids)
        if base_load <= 0 or pct <= 0 or span_weeks <= 0:
            return ZERO                           # 'a role whose base or pct is 0 is not staffed'
        x = pct * base_load
        if shared_cap_check and x > bands[-1]:    # decision A1
            check("RATIO_CAPPED", line_ids)
        w = nearest_band(x, bands)
        shared_facts[rkey] = {"base": base_load, "pct": pct, "raw": x, "weekly": w}
        return w

    build_lines = [l for l in LS if l["route"].startswith("lane:")]
    build_ids = [l["id"] for l in build_lines]
    routed = [l for l in LS if l["route"] not in ("none", "excluded")]
    fixed_drivers = build_lines or routed or list(LS)
    if not routed:
        check("NO_ROUTED_SCOPE", [l["id"] for l in LS])

    # fixed roles (section 7.5; Calc I89, I90): unchanged
    pc_w = P15 if role_tier == 3 else P14 if role_tier == 2 else P13
    td_w = P15 if role_tier == 3 else P14 if role_tier == 2 else td_low
    if pc_w > 0:
        add(0, "pc", names["principal"], "All", "Fixed weekly", 1, [(1, total_weeks, pc_w)], fixed_drivers)
    if td_w > 0:
        add(1, "td", names["technicalDirector"], "All", "Fixed weekly", 1, [(1, total_weeks, td_w)], fixed_drivers)

    # Project Manager (row 78), Business Analyst (row 77): all lanes, week 1 -> end
    w = shared_weekly("pm", P8, total_build, total_weeks, weekly_build_load, build_ids)
    if w > 0:
        add(2, "pm", names["projectManager"], "All", "Share of build hours", 1, [(1, total_weeks, w)], build_lines)
    w = shared_weekly("ba", P7, total_build, total_weeks, weekly_build_load, build_ids)
    if w > 0:
        add(3, "ba", names["businessAnalyst"], "All", "Share of build hours", 1, [(1, total_weeks, w)], build_lines)

    # Solution Architect per platform (rows 79-84) and decision D12
    sa_plats = list(plat_order)
    for l in LS:
        if l["route"].startswith("pool:sa|") and l["platform"] not in sa_plats:
            sa_plats.append(l["platform"])
    for p in sa_plats:
        p_lanes = [ln for ln in lanes if ln["platform"] == p]
        plat_hours = sum((ln["hours"] for ln in p_lanes), ZERO)
        eligible = (not is_mule(p)) and plat_hours > 0 and plat_hours >= P10          # Calc D79 (decision A3)
        sa_lines = [l for l in LS if l["route"] == f"pool:sa|{p}"]
        scoped = sum((l["hours"] for l in sa_lines), ZERO)
        if total_weeks <= 0:
            continue
        drivers = [l for ln in p_lanes for l in ln["lines"]] + sa_lines
        wR = shared_weekly(f"sa|{p}", P9, plat_hours, total_weeks, load_of(p_lanes), [l["id"] for l in drivers]) if eligible else ZERO
        if scoped == 0:
            if wR > 0:
                add(4, f"sa|{p}", names["solutionArchitect"], p, "Share of build hours", 1, [(1, total_weeks, wR)], drivers)
        else:                                                                         # D12
            wS = workbook_ratio(scoped / TW, [l["id"] for l in sa_lines])              # model="workbook" only: the former D12
            rtype = "Scoped hours" if wS >= wR else "Share of build hours"
            add(4, f"sa|{p}", names["solutionArchitect"], p, rtype, 1, [(1, total_weeks, max(wR, wS))], drivers)
            shared_facts.setdefault(f"sa|{p}", {}).update(scoped=scoped, scopedWeekly=wS, shareWeekly=wR, weekly=max(wR, wS))

    # build rows (section 7.1; Calc rows 53-76): unchanged
    for ln in lanes:
        p, kind = ln["platform"], ln["kind"]
        ids = [l["id"] for l in ln["lines"]]
        if ln["variance"] < 0:
            check("LANE_SHORTFALL", ids)
        if kind == "consultant" and is_mule(p):
            check("MULESOFT_CONSULTANT", ids)
        base_key = f"lane:{p}|{kind}"
        if ln["ft"] > 0:
            add(5, base_key + "|ft", ln["resource"], p, "Build, full-time", ln["ft"],
                [(bS, bE, D(ln["ft"]) * ln["ftRate"]), (bE + 1, total_weeks, D(ln["ft"]) * ln["ftTail"])], ln["lines"])
        if ln["pRate"] > 0:
            add(5, base_key + "|pt", ln["resource"], f"{p} (additional)" if ln["ft"] > 0 else p, "Build, part-time", 1,
                [(bS, bS + ln["pWeeks"] - 1, ln["pRate"]), (bE + 1, total_weeks, ln["pTail"])], ln["lines"])

    # Offshore QA (row 85): all lanes, Build start -> end, role tier >= Medium
    span = total_weeks - bS + 1
    if role_tier >= 2:
        w = shared_weekly("qa", P11, total_build, span, weekly_build_load, build_ids)
        if w > 0:
            add(6, "qa", names["offshoreQa"], "All", "Share of build hours", 1, [(bS, total_weeks, w)], build_lines)

    # Data Architect for MuleSoft (row 86): the MuleSoft Developer lane only, Build start -> end
    mule_dev = [ln for ln in lanes if is_mule(ln["platform"]) and ln["kind"] == "developer"]
    mule_lines = [l for ln in mule_dev for l in ln["lines"]]
    w = shared_weekly("damule", P12, sum((ln["hours"] for ln in mule_dev), ZERO), span, load_of(mule_dev), [l["id"] for l in mule_lines])
    if w > 0:
        add(7, "damule", names["dataArchitect"], canon(P40), "Share of build hours", 1, [(bS, total_weeks, w)], mule_lines)

    # Data Architect, Migration Assessment (section 7.4; Calc row 88): unchanged
    if da_hours > 0:
        n_weeks = ceil(da_hours / P16)
        end = min(total_weeks, dS + n_weeks - 1)
        if dS + n_weeks - 1 > total_weeks:
            check("SCOPED_TRUNCATED", [l["id"] for l in da_lines])
        srcs = []
        for l in da_lines:
            if l["platform"] not in srcs:
                srcs.append(l["platform"])
        add(8, "daa", names["dataArchitect"], "Migration Assessment",
            f"Scoped hours from Discovery week 1 ({', '.join(srcs)})", 1, [(dS, end, P16)], da_lines)

    # Change Management (Calc row 87): NOT a shared role (PLAN 52.3); workbook Band, unchanged
    if cm_hours > 0 and total_weeks > 0 and cm_pct > 0:
        add(9, "cm", names["changeManagement"], "All", "Scoped hours, spread evenly", 1,
            [(1, total_weeks, workbook_ratio(cm_pct * cm_hours / TW, [l["id"] for l in cm_lines]))], cm_lines)

    # ---- F: weeks, order, rates (section 8) ------------------------------------------------------
    rows.sort(key=lambda r: r["order"])           # stable: creation order within a role
    out_rows = []
    for r in rows:
        weekly = [sum((h for (a, b, h) in r["segs"] if a <= wk <= b), ZERO) for wk in range(1, total_weeks + 1)]
        hours = sum(weekly, ZERO)
        if hours == 0:
            continue
        pa = priced_as.get(r["role"], r["role"])
        rate = rates.get(pa)
        bill = D(rate["bill"]) if rate and rate.get("bill") is not None else ZERO
        cost_rate = D(rate["cost"]) if rate and rate.get("cost") is not None else ZERO
        if not rate or rate.get("bill") is None:
            check("MISSING_RATE")
        if not rate or rate.get("cost") is None:
            check("MISSING_COST_RATE")
        out_rows.append(dict(key=r["key"], role=r["role"], platform=r["platform"], type=r["type"], hc=r["hc"],
                             weeklyHours=weekly, hours=hours, billRate=bill, revenue=hours * bill,
                             costRate=cost_rate, cost=hours * cost_rate, shared=is_shared_row(r["key"]),
                             drivers=r["drivers"]))

    # ---- G: totals (section 9) -------------------------------------------------------------------
    staffed = sum((r["hours"] for r in out_rows), ZERO)
    revenue = sum((r["revenue"] for r in out_rows), ZERO).quantize(Q2, ROUND_HALF_UP)
    contingency = (revenue * cont_pct).quantize(Q2, ROUND_HALF_UP)
    rwc = (revenue * (ONE + cont_pct)).quantize(Q2, ROUND_HALF_UP)
    cost = sum((r["cost"] for r in out_rows), ZERO).quantize(Q2, ROUND_HALF_UP)
    totals = {
        "scopeHours": sum((l["hours"] for l in LS), ZERO), "buildHours": total_build,
        "staffedHours": staffed, "revenue": revenue, "contingencyPct": cont_pct, "contingency": contingency,
        "revenueWithContingency": rwc, "cost": cost,
        "grossMargin": (rwc - cost) / rwc if rwc > 0 else None,
        "marginBeforeContingency": (revenue - cost) / revenue if revenue > 0 else None,
    }

    # ---- H: traceability, document 11 section 10 as written -------------------------------------
    #   For each row: its driver lines with hours > 0; base = the sum of their hours. Each driver
    #   receives row amount x line hours / base (hours, revenue and cost alike). If the drivers carry
    #   0 hours in total, each of the n drivers receives 1/n. Each share is quantised to 6 decimals,
    #   half up, and the residual (row amount - sum of the quantised shares) goes to the driver with
    #   the most hours (ties: the lowest line_no). Each line sums what it receives from all rows.
    alloc = {l["id"]: {"staffedHours": ZERO, "revenue": ZERO, "cost": ZERO} for l in LS}
    for r in out_rows:
        ds = [l for l in r["drivers"] if l["hours"] > 0]
        base = sum((l["hours"] for l in ds), ZERO)
        if base == 0:
            ds = list(r["drivers"])
        if not ds:
            continue
        most = ds[0]
        for l in ds[1:]:
            if l["hours"] > most["hours"] or (l["hours"] == most["hours"] and l["line_no"] < most["line_no"]):
                most = l
        for field, amount in (("staffedHours", r["hours"]), ("revenue", r["revenue"]), ("cost", r["cost"])):
            given = ZERO
            for l in ds:
                exact = Fraction(amount) * (Fraction(l["hours"]) / Fraction(base) if base > 0 else Fraction(1, len(ds)))
                share = (Decimal(exact.numerator) / Decimal(exact.denominator)).quantize(Q6, rounding=ROUND_HALF_UP)
                alloc[l["id"]][field] += share
                given += share
            alloc[most["id"]][field] += amount - given
    reconciled = (sum((a["staffedHours"] for a in alloc.values()), ZERO) == staffed
                  and sum((a["revenue"] for a in alloc.values()), ZERO) == sum((r["revenue"] for r in out_rows), ZERO)
                  and sum((a["cost"] for a in alloc.values()), ZERO) == sum((r["cost"] for r in out_rows), ZERO))

    def dec(x):
        return x

    totals["cmHours"], totals["daHours"] = cm_hours, da_hours
    totals["excludedHours"] = sum((l["hours"] for l in excluded), ZERO)
    excluded_list = [{"id": l["id"], "line_no": l["line_no"], "platform": l["platform"], "role": l["role"], "hours": l["hours"]} for l in excluded]

    return {
        "derived": {"size": size, "roleTier": role_tier, "builders": builders, "sprints": sprints,
                    "buildWeeks": build_weeks, "totalWeeks": total_weeks, "largestLaneHours": largest},
        "phases": phases,
        "excluded": excluded_list,
        "rows": [{k: v for k, v in r.items() if k != "drivers"} for r in out_rows],
        "rowDrivers": {r["key"]: [l["id"] for l in r["drivers"]] for r in out_rows},
        "totals": totals,
        "lines": [{"id": l["id"], "platform": l["platform"], "rawPlatform": l["raw"], "role": l["role"], "hours": l["hours"], "route": l["route"],
                   **({"libraryRole": l["libraryRole"], "chosenRole": l["chosenRole"]} if "libraryRole" in l else {}),
                   **{k: dec(v) for k, v in alloc[l["id"]].items()}} for l in LS],
        "reconciled": reconciled,
        "checks": list(checks),
        "checkLines": checks,
        "lanes": [{k: v for k, v in ln.items() if k != "lines"} | {"lines": [l["id"] for l in ln["lines"]]} for ln in lanes],
        "weeklyBuildLoad": weekly_build_load,
        "sharedFacts": shared_facts,
        "buildStart": bS, "buildEnd": bE,
    }
