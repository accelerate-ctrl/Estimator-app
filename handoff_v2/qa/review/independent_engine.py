"""Independent estimating engine, written from 11_V2_ENGINE_SPEC.md and the
workbook Estimating_Rule_Model.xlsx only (no project engine code was read).

run(lines, deal, params, rates) -> dict
  lines : [{id, line_no, platform, role, hours}]
  deal  : {complexity, risk, newLogo, location}
  params: calculation_rule_version.params (document 10 section 4.1)
  rates : {staffing_role: {bill, cost}}

Workbook cells are cited next to each rule as  # WB <sheet>!<cell>.
"""
from decimal import Decimal, ROUND_HALF_UP
import re

ZERO = Decimal(0)
ONE = Decimal(1)
Q6 = Decimal("0.000001")
Q2 = Decimal("0.01")


def D(x):
    """Exact Decimal from any JSON number (no binary float noise)."""
    if isinstance(x, Decimal):
        return x
    if isinstance(x, bool):
        return Decimal(int(x))
    return Decimal(str(x))


def round_half_up(x):  # WB Excel ROUND(x,0), x >= 0
    return x.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def ceil(x):
    n = int(x)
    return n + 1 if Decimal(n) < x else n


def floor(x):
    return int(x)  # all values are >= 0


def key(s):  # WB SUMIFS matches text case-insensitively; whitespace collapsed
    return re.sub(r"\s+", " ", str(s).strip()).lower()


def run(lines, deal, params, rates):
    P = params
    P1 = D(P["time"]["hoursPerFteWeek"])             # WB Parameters!D5
    P2 = D(P["time"]["sprintLengthWeeks"])           # WB Parameters!D6
    step, bmin, bmax = (D(P["rounding"][k]) for k in ("step", "min", "max"))  # D7:D9
    P6 = D(P["buildRoles"]["postBuildPct"])          # D10
    R = P["ratioRoles"]
    P7, P8, P9 = D(R["businessAnalystPct"]), D(R["projectManagerPct"]), D(R["solutionArchitectPct"])
    P10, P11, P12 = D(R["solutionArchitectMinPlatformHours"]), D(R["offshoreQaPct"]), D(R["dataArchitectMulesoftPct"])
    cm_pct = D(R["changeManagementPct"])             # WB Calc!E87 = 1
    F = P["fixedRoles"]
    P13, td_low, P14, P15 = (D(F[k]) for k in ("principalLowHrsPerWeek", "technicalDirectorLowHrsPerWeek", "mediumHrsPerWeek", "highHrsPerWeek"))
    P16 = D(P["scopedRoles"]["dataArchitectAssessmentHrsPerWeek"])  # D20
    P17, P18 = D(P["size"]["smallBelowHours"]), D(P["size"]["mediumUpToHours"])  # D21, D22
    PH = {k: int(v) for k, v in P["phases"].items()}
    L = P["scopeRoleLabels"]
    P40 = P["platformLabels"]["mulesoft"]            # D44 Lbl_Mule
    names = P["staffing"]["roleNames"]
    priced_as = P["staffing"]["pricedAs"]
    sa_labels = {key(x) for x in P["staffing"]["solutionArchitectScopeLabels"]}
    canonical = list(P["platforms"]["canonical"])
    canon_by_key = {key(c): c for c in canonical}
    aliases = P["platforms"]["aliases"]
    loc = P["locationMap"][deal["location"]]         # WB Parameters!A55:C57

    def band(x):  # WB MIN(BandMax,MAX(BandMin,ROUND(x/BandStep,0)*BandStep))
        return min(bmax, max(bmin, round_half_up(x / step) * step))

    def tier(v):  # WB Calc!B13, B14
        return 3 if v in ("High", "Large") else 2 if v == "Medium" else 1

    checks = {}

    def check(code, line_ids=()):
        checks.setdefault(code, set()).update(line_ids)

    # ---- Step A: normalisation ------------------------------------------------
    def canon(p):
        k = key(p)
        if k in aliases:
            return aliases[k]
        if k in canon_by_key:
            return canon_by_key[k]
        return str(p).strip()

    # ---- Step B: routing ------------------------------------------------------
    L_dev, L_cons, L_cm, L_da = (key(L[k]) for k in ("developer", "consultant", "changeManagement", "dataArchitect"))
    LS = []
    for ln in lines:
        h = D(ln["hours"])
        plat = canon(ln["platform"])
        rk = key(ln["role"])
        if h <= 0:
            route = "none"
        elif rk == L_dev:          # WB Calc!C37 = Lbl_Dev
            route = f"lane:{plat}|developer"
        elif rk == L_cons:         # WB Calc!C38 = Lbl_Cons
            route = f"lane:{plat}|consultant"
        elif rk == L_cm:           # WB Calc!B9
            route = "pool:cm"
        elif rk == L_da:           # WB Calc!B10 (any platform)
            route = "pool:da"
        elif rk in sa_labels:      # D12, not in the workbook
            route = f"pool:sa|{plat}"
        else:
            route = "excluded"     # WB Calc!B11 unmapped
        LS.append({"id": ln["id"], "line_no": ln["line_no"], "platform": plat, "hours": h, "route": route})

    unknown = [l for l in LS if l["hours"] > 0 and l["platform"] not in canonical]
    if unknown:
        check("UNKNOWN_PLATFORM", [l["id"] for l in unknown])
    excluded = [l for l in LS if l["route"] == "excluded"]
    if excluded:
        check("UNMAPPED_ROLE", [l["id"] for l in excluded])

    # ---- Step C: lanes, pools, size, tier, contingency -------------------------
    plat_order = []
    for l in LS:
        if l["route"].startswith("lane:") and l["platform"] not in plat_order:
            plat_order.append(l["platform"])
    lanes = []  # WB Calc rows 37-48: In_Platforms order x (Dev, Cons)
    for p in plat_order:
        for kind in ("developer", "consultant"):
            ls = [l for l in LS if l["route"] == f"lane:{p}|{kind}"]
            hrs = sum((l["hours"] for l in ls), ZERO)
            if hrs > 0:
                lanes.append({"platform": p, "kind": kind, "hours": hrs, "lines": ls})
    total_build = sum((ln["hours"] for ln in lanes), ZERO)                     # WB Calc!B7
    largest = max((ln["hours"] for ln in lanes), default=ZERO)                 # WB Calc!B8
    cm_lines = [l for l in LS if l["route"] == "pool:cm"]
    da_lines = [l for l in LS if l["route"] == "pool:da"]
    cm_hours = sum((l["hours"] for l in cm_lines), ZERO)                        # WB Calc!B9
    da_hours = sum((l["hours"] for l in da_lines), ZERO)                        # WB Calc!B10
    size = "Small" if total_build < P17 else "Medium" if total_build <= P18 else "Large"  # WB Calc!B12
    role_tier = max(tier(deal["complexity"]), tier(size))                       # WB Calc!B15
    cont_pct = D(P["contingencyPct"][deal["risk"]])                             # WB Calc!B16

    # ---- Step D: builders, sprints, timeline -----------------------------------
    cap = P1 * P2
    if largest == 0:
        builders, sprints = 0, 0
    else:
        ladder = P["builderLadder"]
        rung = ladder[-1]
        for r in ladder:                                                        # WB Calc!B17
            if r["maxSprints"] is None or largest <= D(r["builders"]) * cap * D(r["maxSprints"]):
                rung = r
                break
        builders = int(rung["builders"])
        sprints = max(int(rung["minSprints"]), ceil(largest / (D(builders) * cap)))  # WB Calc!B24
    build_weeks = sprints * int(P2)                                             # WB Calc!B24
    high = deal["complexity"] == "High"
    disc = max(PH["discoveryMinWeeks"], sprints // 2)                           # WB Calc!B22
    weeks = [
        ("pre", PH["preKickoffWeeksNewLogoHigh"] if (deal["newLogo"] and high) else PH["preKickoffWeeks"]),  # B21
        ("disc", disc),
        ("s0", PH["sprint0Weeks"] if sprints <= PH["sprint0Threshold"] else PH["sprint0WeeksLarge"]),  # B23
        ("build", build_weeks),
        ("uat", disc + (PH["uatExtraWeeksHigh"] if high else 0)),              # B25
        ("train", PH["trainingSmallWeeks"] if sprints <= PH["trainingSmallMaxSprints"]
                  else PH["trainingLargeWeeks"] if sprints > PH["trainingLargeMinSprints"]
                  else PH["trainingMidWeeks"]),                                  # B26
        ("golive", PH["goLiveWeeks"]),                                           # B27
        ("post", PH["postGoLiveWeeks"]),                                         # B28
    ]
    phases, cursor, bounds = [], 1, {}
    for k, w in weeks:                                                           # WB Calc!C21:D28
        start, end = (cursor, cursor + w - 1) if w > 0 else (None, None)
        bounds[k] = (cursor, cursor + w - 1)   # workbook arithmetic (end = start-1 when 0 weeks)
        phases.append({"key": k, "weeks": w, "start": start, "end": end})
        cursor += w
    total_weeks = cursor - 1                                                     # WB Calc!B30
    bS, bE = bounds["build"]
    dS = bounds["disc"][0]
    TW = D(total_weeks)

    # ---- Step E: rows (each row = segments (from, to, hrs/wk)) ----------------
    rows = []  # dicts: order, key, role, platform, type, hc, segs, drivers

    def add(order, rkey, role, platform, rtype, hc, segs, drivers):
        rows.append(dict(order=order, key=rkey, role=role, platform=platform, type=rtype,
                         hc=hc, segs=segs, drivers=drivers))

    def ratio(x):  # banded weekly value, and the RATIO_CAPPED check
        if x > bmax:
            check("RATIO_CAPPED")
        return band(x)

    build_lines = [l for l in LS if l["route"].startswith("lane:")]
    routed = [l for l in LS if l["route"] not in ("none", "excluded")]
    fixed_drivers = build_lines or routed or list(LS)
    if not routed:
        check("NO_ROUTED_SCOPE")

    # 7.5 fixed roles                                                            # WB Calc!I89, I90
    pc_w = P15 if role_tier == 3 else P14 if role_tier == 2 else P13
    td_w = P15 if role_tier == 3 else P14 if role_tier == 2 else td_low
    if pc_w > 0:
        add(0, "pc", names["principal"], "All", "Fixed weekly", 1, [(1, total_weeks, pc_w)], fixed_drivers)
    if td_w > 0:
        add(1, "td", names["technicalDirector"], "All", "Fixed weekly", 1, [(1, total_weeks, td_w)], fixed_drivers)

    # 7.2 PM, BA                                                                 # WB Calc!I78, I77
    if total_build > 0 and total_weeks > 0:
        add(2, "pm", names["projectManager"], "All", "Share of build hours", 1,
            [(1, total_weeks, ratio(P8 * total_build / TW))], build_lines)
        add(3, "ba", names["businessAnalyst"], "All", "Share of build hours", 1,
            [(1, total_weeks, ratio(P7 * total_build / TW))], build_lines)

    # 7.3 Solution Architect per platform                                         # WB Calc!D79:I84 + D12
    sa_plats = list(plat_order)
    for l in LS:
        if l["route"].startswith("pool:sa|") and l["platform"] not in sa_plats:
            sa_plats.append(l["platform"])
    for p in sa_plats:
        p_lanes = [ln for ln in lanes if ln["platform"] == p]
        plat_hours = sum((ln["hours"] for ln in p_lanes), ZERO)
        eligible = key(p) != key(P40) and plat_hours >= P10 and plat_hours > 0   # WB Calc!D79
        sa_lines = [l for l in LS if l["route"] == f"pool:sa|{p}"]
        scoped = sum((l["hours"] for l in sa_lines), ZERO)
        if total_weeks <= 0:
            continue
        wR = ratio(P9 * plat_hours / TW) if eligible else ZERO
        drivers = [l for ln in p_lanes for l in ln["lines"]] + sa_lines
        if scoped == 0:
            if eligible:
                add(4, f"sa|{p}", names["solutionArchitect"], p, "Share of build hours", 1,
                    [(1, total_weeks, wR)], drivers)
        else:
            wS = ratio(scoped / TW)
            rtype = "Scoped hours" if wS >= wR else "Share of build hours"
            add(4, f"sa|{p}", names["solutionArchitect"], p, rtype, 1, [(1, total_weeks, max(wR, wS))], drivers)

    # 7.1 build lanes                                                            # WB Calc rows 37-48, 53-76
    BW = D(build_weeks)
    for ln in lanes:
        p, kind, H = ln["platform"], ln["kind"], ln["hours"]
        resource = loc["developerLane"] if kind == "developer" else loc["consultantLane"]  # D37/D38
        ft = floor(H / (P1 * BW)) if build_weeks > 0 else 0                     # F37
        ft_rate = P1 if ft > 0 else ZERO                                         # G37
        rem = H - D(ft) * ft_rate * BW                                           # H37
        p_rate = band(rem / BW) if (rem > 0 and build_weeks > 0) else ZERO        # I37
        p_weeks = min(build_weeks, max(1, int(round_half_up(rem / p_rate)))) if p_rate > 0 else 0  # J37
        ft_tail = band(ft_rate * P6) if (ft > 0 and P6 > 0) else ZERO            # K37
        p_tail = band(p_rate * P6) if (p_rate > 0 and P6 > 0 and p_weeks >= build_weeks - int(P2) + 1) else ZERO  # L37
        allocated = D(ft) * ft_rate * BW + p_rate * D(p_weeks)                   # M37
        if allocated - H < 0:                                                    # N37
            check("LANE_SHORTFALL", [l["id"] for l in ln["lines"]])
        if kind == "consultant" and key(p) == key(P40):
            check("MULESOFT_CONSULTANT", [l["id"] for l in ln["lines"]])
        base_key = f"lane:{p}|{kind}"
        if ft > 0:                                                               # Calc row 53
            add(5, base_key + "|ft", resource, p, "Build, full-time", ft,
                [(bS, bE, D(ft) * ft_rate), (bE + 1, total_weeks, D(ft) * ft_tail)], ln["lines"])
        if p_rate > 0:                                                           # Calc row 54
            add(5, base_key + "|pt", resource, f"{p} (additional)" if ft > 0 else p, "Build, part-time", 1,
                [(bS, bS + p_weeks - 1, p_rate), (bE + 1, total_weeks, p_tail)], ln["lines"])

    # 7.2 QA, DA MuleSoft, CM                                                    # WB Calc rows 85-87
    span = total_weeks - bS + 1
    if role_tier >= 2 and total_build > 0 and span > 0:                          # I85
        add(6, "qa", names["offshoreQa"], "All", "Share of build hours", 1,
            [(bS, total_weeks, ratio(P11 * total_build / D(span)))], build_lines)
    mule_dev = [ln for ln in lanes if key(ln["platform"]) == key(P40) and ln["kind"] == "developer"]  # D86
    mule_hours = sum((ln["hours"] for ln in mule_dev), ZERO)
    if mule_hours > 0 and span > 0:
        add(7, "damule", names["dataArchitect"], P40, "Share of build hours", 1,
            [(bS, total_weeks, ratio(P12 * mule_hours / D(span)))], [l for ln in mule_dev for l in ln["lines"]])

    # 7.4 scoped Data Architect                                                  # WB Calc row 88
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

    if cm_hours > 0 and total_weeks > 0:                                         # I87
        add(9, "cm", names["changeManagement"], "All", "Scoped hours, spread evenly", 1,
            [(1, total_weeks, ratio(cm_pct * cm_hours / TW))], cm_lines)

    # ---- Step F: weeks, ordering, rates ---------------------------------------
    rows.sort(key=lambda r: r["order"])  # stable: creation order within a role key
    out_rows = []
    for r in rows:
        weekly = [sum((h for (a, b, h) in r["segs"] if a <= w <= b), ZERO) for w in range(1, total_weeks + 1)]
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
                             costRate=cost_rate, cost=hours * cost_rate, drivers=r["drivers"]))

    # ---- Step G: totals -------------------------------------------------------
    staffed = sum((r["hours"] for r in out_rows), ZERO)
    revenue = sum((r["revenue"] for r in out_rows), ZERO).quantize(Q2, ROUND_HALF_UP)
    contingency = (revenue * cont_pct).quantize(Q2, ROUND_HALF_UP)
    rwc = (revenue * (ONE + cont_pct)).quantize(Q2, ROUND_HALF_UP)
    cost = sum((r["cost"] for r in out_rows), ZERO).quantize(Q2, ROUND_HALF_UP)
    totals = {
        "staffedHours": staffed, "revenue": revenue, "contingency": contingency,
        "revenueWithContingency": rwc, "cost": cost,
        "grossMargin": (rwc - cost) / rwc if rwc > 0 else None,
        "marginBeforeContingency": (revenue - cost) / revenue if revenue > 0 else None,
    }

    # ---- Step H: traceability -------------------------------------------------
    alloc = {l["id"]: {"staffedHours": ZERO, "revenue": ZERO, "cost": ZERO} for l in LS}

    def spread(amount, drivers, field, q):
        ds = [l for l in drivers if l["hours"] > 0]
        base = sum((l["hours"] for l in ds), ZERO)
        if base == 0:
            ds = list(drivers)
            shares = [amount / D(len(ds)) for _ in ds]
        else:
            shares = [amount * l["hours"] / base for l in ds]
        if not ds:
            return
        qs = [s.quantize(q, ROUND_HALF_UP) for s in shares]
        residual = amount - sum(qs, ZERO)
        top = min(range(len(ds)), key=lambda i: (-ds[i]["hours"], ds[i]["line_no"]))
        qs[top] += residual
        for l, s in zip(ds, qs):
            alloc[l["id"]][field] += s

    for r in out_rows:  # spec section 10: every share quantised to 6 dp, residual to the largest driver
        spread(r["hours"], r["drivers"], "staffedHours", Q6)
        spread(r["revenue"], r["drivers"], "revenue", Q6)
        spread(r["cost"], r["drivers"], "cost", Q6)

    return {
        "derived": {"size": size, "roleTier": role_tier, "builders": builders, "sprints": sprints,
                    "buildWeeks": build_weeks, "totalWeeks": total_weeks},
        "phases": phases,
        "rows": [{k: v for k, v in r.items() if k != "drivers"} for r in out_rows],
        "totals": totals,
        "lines": [{"id": l["id"], "route": l["route"], **alloc[l["id"]]} for l in LS],
        "checks": sorted(checks),
        "checkLines": {k: sorted(v) for k, v in checks.items()},
    }
