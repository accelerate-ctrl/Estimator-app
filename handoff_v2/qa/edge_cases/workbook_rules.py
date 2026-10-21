#!/usr/bin/env python3
"""A cell-by-cell transcription of Estimating_Rule_Model.xlsx (Calc rows 6–31, 37–90; Matrix
BD44/BF45/BF48/BF49) in Decimal, used to compute EXPECTED results for the edge-case catalogue
independently of backend/app/engine (which does not import this file, and this file does not
import the engine). Each function names the workbook cell it reproduces. Where the engine's
documented decisions go beyond the workbook (platform normalisation MS, D12 scoped Solution
Architect, D15 line traceability, 7+ platforms, cost and margin), the extension is marked
"[beyond workbook]" so a parity run can switch it off (`d12=False`).

Usage: workbook_rules.py <cases.json> <params.json> <rates.json> [--no-d12]
"""
import json
import re
import sys
from decimal import Decimal, ROUND_HALF_UP

D = Decimal


def round_half_up(x: Decimal) -> Decimal:           # Excel ROUND(x,0), x >= 0
    return x.quantize(D(1), rounding=ROUND_HALF_UP)


def ceil(x: Decimal) -> int:                        # ROUNDUP(x,0), x >= 0
    i = int(x)
    return i if x == i else i + 1


def floor(x: Decimal) -> int:                       # INT / ROUNDDOWN(x,0), x >= 0
    return int(x)


def q2(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def q6(x: Decimal) -> Decimal:
    return x.quantize(D("0.000001"), rounding=ROUND_HALF_UP)


def band(x: Decimal, p) -> Decimal:                 # MIN(BandMax,MAX(BandMin,ROUND(x/BandStep,0)*BandStep))
    step, mn, mx = D(str(p["rounding"]["step"])), D(str(p["rounding"]["min"])), D(str(p["rounding"]["max"]))
    return min(mx, max(mn, round_half_up(x / step) * step))


def key(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).lower()


def canon(platform: str, p) -> str:                 # document 11 §3 (Excel SUMIFS is case-insensitive)
    k = key(platform)
    aliases = p["platforms"]["aliases"]
    if k in aliases:
        return aliases[k]
    for c in p["platforms"]["canonical"]:
        if c.lower() == k:
            return c
    return platform.strip()


def tier_of(level: str) -> int:                     # Calc B13 / B14
    return {"High": 3, "Large": 3, "Medium": 2}.get(level, 1)


def run(lines, deal, p, rates, d12=True):
    P1 = D(str(p["time"]["hoursPerFteWeek"])); P2 = int(p["time"]["sprintLengthWeeks"])
    labels = {k: key(v) for k, v in p["scopeRoleLabels"].items()}                 # refinement 1 §5: roles matched by key(), as Excel's SUMIFS matches case-insensitively
    sa_labels = {key(v) for v in p["staffing"]["solutionArchitectScopeLabels"]}
    mule = p["platformLabels"]["mulesoft"]
    checks = {}

    def check(code, text, line_ids):
        c = checks.setdefault(code, {"code": code, "text": text, "lines": []})
        c["lines"].extend(i for i in line_ids if i not in c["lines"])

    # ---- Step A/B: normalise and route (Calc C37/C38, B9, B10, B11) ----
    routed = []
    for ln in lines:
        hours = D(str(ln["hours"]))
        plat = canon(ln["platform"], p)
        role = ln["role"]                                                   # never rewritten (snap_role stays as it is)
        rk = key(role)
        if hours <= 0:
            route = "none"
        elif rk == labels["developer"]:
            route = f"lane:{plat}|developer"
        elif rk == labels["consultant"]:
            route = f"lane:{plat}|consultant"
        elif rk == labels["changeManagement"]:
            route = "pool:cm"
        elif rk == labels["dataArchitect"]:
            route = "pool:da"
        elif d12 and rk in sa_labels:
            route = f"pool:sa|{plat}"                                   # [beyond workbook] D12
        else:
            route = "excluded"
        routed.append({**ln, "hours": hours, "platform_n": plat, "role": role, "route": route})
    unknown = [l for l in routed if l["hours"] > 0 and l["platform_n"] not in p["platforms"]["canonical"]]
    if unknown:
        check("UNKNOWN_PLATFORM", "unknown platform: " + ", ".join(sorted({l["platform_n"] for l in unknown})), [l["id"] for l in unknown])
    excluded = [l for l in routed if l["route"] == "excluded"]
    if excluded:
        check("UNMAPPED_ROLE", "unmapped role hours: " + ", ".join(sorted({l["role"] for l in excluded})), [l["id"] for l in excluded])

    # ---- Step C: lanes (Calc B37:E48), pools, size, tier, contingency ----
    platforms = []
    for l in routed:
        if l["route"].startswith("lane:") and l["platform_n"] not in platforms:
            platforms.append(l["platform_n"])
    lanes = []
    for plat in platforms:
        for kind in ("developer", "consultant"):
            ls = [l for l in routed if l["route"] == f"lane:{plat}|{kind}"]
            h = sum((l["hours"] for l in ls), D(0))
            if h > 0:
                lanes.append({"platform": plat, "kind": kind, "hours": h, "lines": ls})
    total_build = sum((l["hours"] for l in lanes), D(0))                       # B7
    h_max = max((l["hours"] for l in lanes), default=D(0))                     # B8
    cm_lines = [l for l in routed if l["route"] == "pool:cm"]; cm_hours = sum((l["hours"] for l in cm_lines), D(0))   # B9
    da_lines = [l for l in routed if l["route"] == "pool:da"]; da_hours = sum((l["hours"] for l in da_lines), D(0))   # B10
    small_below, med_upto = D(str(p["size"]["smallBelowHours"])), D(str(p["size"]["mediumUpToHours"]))
    size = "Small" if total_build < small_below else ("Medium" if total_build <= med_upto else "Large")   # B12
    role_tier = max(tier_of(deal["complexity"]), tier_of(size))               # B15
    cont_pct = D(str(p["contingencyPct"][deal["risk"]]))                     # B16

    # ---- Step D: builders (B17), sprints and build weeks (B24), phases (B21:B28) ----
    cap = P1 * P2
    if h_max == 0:
        builders, sprints = 0, 0
    else:
        rung = None
        for r in p["builderLadder"]:
            if r["maxSprints"] is None or h_max <= D(r["builders"]) * cap * D(r["maxSprints"]):
                rung = r; break
        rung = rung or p["builderLadder"][-1]
        builders = int(rung["builders"])
        sprints = max(int(rung["minSprints"]), ceil(h_max / (D(builders) * cap)))
    build_weeks = sprints * P2
    ph = p["phases"]
    pre = ph["preKickoffWeeksNewLogoHigh"] if (deal["newLogo"] and deal["complexity"] == "High") else ph["preKickoffWeeks"]
    disc = max(int(ph["discoveryMinWeeks"]), floor(D(sprints) / D(2)))
    s0 = ph["sprint0Weeks"] if sprints <= ph["sprint0Threshold"] else ph["sprint0WeeksLarge"]
    uat = disc + (ph["uatExtraWeeksHigh"] if deal["complexity"] == "High" else 0)
    train = ph["trainingSmallWeeks"] if sprints <= ph["trainingSmallMaxSprints"] else (
        ph["trainingLargeWeeks"] if sprints > ph["trainingLargeMinSprints"] else ph["trainingMidWeeks"])
    weeks = [("pre", "Pre-Kick Off", int(pre)), ("disc", "Discovery & Refinement", int(disc)), ("s0", "Sprint 0", int(s0)),
             ("build", "Build", int(build_weeks)), ("uat", "UAT", int(uat)), ("train", "Training & Prep", int(train)),
             ("golive", "Go Live", int(ph["goLiveWeeks"])), ("post", "Post Go-Live", int(ph["postGoLiveWeeks"]))]
    phases, pos, start = [], {}, 1
    for k, label, w in weeks:                                                  # Calc C21:D28: Cn = D(n-1)+1, Dn = Cn+Bn-1
        end = start + w - 1
        pos[k] = (start, end)                                                  # the workbook's arithmetic, kept for spans (Build_Start = C24 even when B24 = 0)
        phases.append({"key": k, "label": label, "weeks": w, "start": start if w else None, "end": end if w else None})   # stored NULL at 0 weeks (doc 10 §4.8)
        start = end + 1
    total_weeks = start - 1                                                    # B30
    bS, bE = pos["build"]                                                      # Build_Start, Build_End
    dS = pos["disc"][0]                                                        # Disc_Start

    # ---- Step E: rows as segments ----
    rows = []   # (role_key, role, platform, type, hc, segments, drivers)
    names = p["staffing"]["roleNames"]; loc = p["locationMap"][deal["location"]]
    P6 = D(str(p["buildRoles"]["postBuildPct"]))
    for lane in lanes:                                                          # Calc rows 37–48, 53–76
        resource = loc["developerLane"] if lane["kind"] == "developer" else loc["consultantLane"]
        E = lane["hours"]
        ft = floor(E / (P1 * build_weeks)) if build_weeks > 0 else 0           # F37
        ft_rate = P1 if ft > 0 else D(0)                                        # G37
        rem = E - D(ft) * ft_rate * D(build_weeks)                              # H37
        p_rate = band(rem / D(build_weeks), p) if (rem > 0 and build_weeks > 0) else D(0)   # I37
        p_weeks = min(build_weeks, max(1, int(round_half_up(rem / p_rate)))) if p_rate > 0 else 0   # J37
        ft_tail = band(ft_rate * P6, p) if (ft > 0 and P6 > 0) else D(0)       # K37
        p_tail = band(p_rate * P6, p) if (p_rate > 0 and P6 > 0 and p_weeks >= build_weeks - P2 + 1) else D(0)   # L37
        allocated = D(ft) * ft_rate * D(build_weeks) + p_rate * D(p_weeks)      # M37
        if allocated - E < 0:
            check("LANE_SHORTFALL", f"lane {lane['platform']} {lane['kind']}: allocated {allocated} of {E} h", [l["id"] for l in lane["lines"]])
        if lane["platform"] == mule and lane["kind"] == "consultant":
            check("MULESOFT_CONSULTANT", "MuleSoft Consultant hours do not drive the Data Architect", [l["id"] for l in lane["lines"]])
        if ft > 0:
            rows.append(("build", f"lane:{lane['platform']}|{lane['kind']}|ft", resource, lane["platform"], "Build, full-time", ft,
                         [(bS, bE, D(ft) * ft_rate), (bE + 1, total_weeks, D(ft) * ft_tail)], lane["lines"]))
        if p_rate > 0:
            rows.append(("build", f"lane:{lane['platform']}|{lane['kind']}|pt", resource,
                         f"{lane['platform']} (additional)" if ft > 0 else lane["platform"], "Build, part-time", 1,
                         [(bS, bS + p_weeks - 1, p_rate), (bE + 1, total_weeks, p_tail)], lane["lines"]))

    def ratio(role_key, rk, role, platform, base, pct, span_from, span_to, drivers, rtype="Share of build hours"):
        span = D(span_to - span_from + 1)
        if base <= 0 or span <= 0 or pct <= 0:
            return
        raw = pct * base / span
        if raw > D(str(p["rounding"]["max"])):
            check("RATIO_CAPPED", f"{role} {platform}: {raw} h/wk capped", [l["id"] for l in drivers])
        rows.append((role_key, rk, role, platform, rtype, 1, [(span_from, span_to, band(raw, p))], drivers))

    build_lines = [l for lane in lanes for l in lane["lines"]]
    rr = p["ratioRoles"]
    ratio("projectManager", "pm", names["projectManager"], "All", total_build, D(str(rr["projectManagerPct"])), 1, total_weeks, build_lines)       # row 78
    ratio("businessAnalyst", "ba", names["businessAnalyst"], "All", total_build, D(str(rr["businessAnalystPct"])), 1, total_weeks, build_lines)   # row 77
    # Solution Architect per platform (rows 79–84, + D12)
    sa_candidates = list(platforms) + [l["platform_n"] for l in routed if l["route"].startswith("pool:sa|") and l["platform_n"] not in platforms]
    seen = []
    for plat in sa_candidates:
        if plat in seen: continue
        seen.append(plat)
        plat_hours = sum((l["hours"] for l in lanes if l["platform"] == plat), D(0))
        eligible = plat != mule and plat_hours > 0 and plat_hours >= D(str(rr["solutionArchitectMinPlatformHours"]))      # D79 (I79 gives 0 at 0 build hours)
        scoped_lines = [l for l in routed if l["route"] == f"pool:sa|{plat}"]
        scoped = sum((l["hours"] for l in scoped_lines), D(0))
        drivers = [l for lane in lanes if lane["platform"] == plat for l in lane["lines"]] + scoped_lines
        if scoped == 0:
            if eligible:
                ratio("solutionArchitect", f"sa|{plat}", names["solutionArchitect"], plat, plat_hours, D(str(rr["solutionArchitectPct"])), 1, total_weeks, drivers)
        else:                                                                                      # [beyond workbook] D12
            raw = D(str(rr["solutionArchitectPct"])) * plat_hours / D(total_weeks) if eligible else D(0)
            wR = band(raw, p) if eligible else D(0)
            if eligible and raw > D(str(p["rounding"]["max"])):
                check("RATIO_CAPPED", f"Solution Architect {plat}: {raw} h/wk capped", [l["id"] for l in drivers])
            if scoped / D(total_weeks) > D(str(p["rounding"]["max"])):                                  # review finding D1
                check("RATIO_CAPPED", f"Solution Architect {plat}: {scoped / D(total_weeks)} h/wk of scoped hours capped", [l["id"] for l in scoped_lines])
            wS = band(scoped / D(total_weeks), p)
            rows.append(("solutionArchitect", f"sa|{plat}", names["solutionArchitect"], plat,
                         "Scoped hours" if wS >= wR else "Share of build hours", 1, [(1, total_weeks, max(wR, wS))], drivers))
    if role_tier >= 2:                                                                             # row 85
        ratio("offshoreQa", "qa", names["offshoreQa"], "All", total_build, D(str(rr["offshoreQaPct"])), bS, total_weeks, build_lines)
    mule_dev = [lane for lane in lanes if lane["platform"] == mule and lane["kind"] == "developer"]   # row 86
    ratio("dataArchitectMulesoft", "damule", names["dataArchitect"], mule, sum((l["hours"] for l in mule_dev), D(0)),
          D(str(rr["dataArchitectMulesoftPct"])), bS, total_weeks, [l for lane in mule_dev for l in lane["lines"]])
    ratio("changeManagement", "cm", names["changeManagement"], "All", cm_hours, D(str(rr["changeManagementPct"])), 1, total_weeks, cm_lines,
          "Scoped hours, spread evenly")                                                       # row 87, Calc O87 (refinement 1 §4)
    if da_hours > 0:                                                                               # row 88
        rate = D(str(p["scopedRoles"]["dataArchitectAssessmentHrsPerWeek"]))
        wks = ceil(da_hours / rate); end = min(total_weeks, dS + wks - 1)
        if dS + wks - 1 > total_weeks:
            check("SCOPED_TRUNCATED", f"Data Architect assessment needs {wks} weeks from week {dS}; the project ends at week {total_weeks}", [l["id"] for l in da_lines])
        src = ", ".join(dict.fromkeys(l["platform_n"] for l in da_lines))
        rows.append(("dataArchitectAssessment", "daa", names["dataArchitect"], "Migration Assessment",
                     f"Scoped hours from Discovery week 1 ({src})", 1, [(dS, end, rate)], da_lines))
    fr = p["fixedRoles"]                                                                           # rows 89–90
    # refinement 1 §3: the fixed rows' drivers are the first non-empty set of build lines -> routed lines
    # (a route other than excluded/none) -> all lines; NO_ROUTED_SCOPE when no line routes anywhere
    routed_lines = [l for l in routed if l["route"] not in ("excluded", "none")]
    fixed_drivers = build_lines or routed_lines or list(routed)
    if not routed_lines:
        check("NO_ROUTED_SCOPE", "no line routes to a lane or a pool; the fixed roles are traced to every line", [l["id"] for l in routed])
    pc = D(str(fr["highHrsPerWeek"] if role_tier == 3 else fr["mediumHrsPerWeek"] if role_tier == 2 else fr["principalLowHrsPerWeek"]))
    td = D(str(fr["highHrsPerWeek"] if role_tier == 3 else fr["mediumHrsPerWeek"] if role_tier == 2 else fr["technicalDirectorLowHrsPerWeek"]))
    if pc > 0: rows.append(("principal", "pc", names["principal"], "All", "Fixed weekly", 1, [(1, total_weeks, pc)], fixed_drivers))
    if td > 0: rows.append(("technicalDirector", "td", names["technicalDirector"], "All", "Fixed weekly", 1, [(1, total_weeks, td)], fixed_drivers))

    # ---- Step F: weeks, order, rates (Matrix D6:BC43, BE, BF) ----
    order = ["principal", "technicalDirector", "projectManager", "businessAnalyst", "solutionArchitect", "build",
             "offshoreQa", "dataArchitectMulesoft", "dataArchitectAssessment", "changeManagement"]
    rows.sort(key=lambda r: order.index(r[0]))
    out_rows = []
    for role_key, rk, role, platform, rtype, hc, segs, drivers in rows:
        weekly = [sum((h for (a, b, h) in segs if a <= w <= b), D(0)) for w in range(1, total_weeks + 1)]
        hours = sum(weekly, D(0))
        if hours <= 0:
            continue
        priced_as = p["staffing"]["pricedAs"].get(role, role)
        r = rates.get(priced_as)
        if r is None:
            check("MISSING_RATE", f"no bill rate for {priced_as}", []); check("MISSING_COST_RATE", f"no cost rate for {priced_as}", [])
        bill = D(str(r["bill"])) if r else D(0); cost_rate = D(str(r["cost"])) if r else D(0)
        out_rows.append({"row_key": rk, "role_key": role_key, "role": role, "platform": platform, "type": rtype, "hc": hc,
                         "weeklyHours": weekly, "hours": hours, "billRate": bill, "revenue": hours * bill,
                         "costRate": cost_rate, "cost": hours * cost_rate, "drivers": drivers})
    for i, r in enumerate(out_rows, 1):
        r["seq"] = i

    # ---- Step G: totals (Matrix BD44, BF45, BF48, BF49) ----
    staffed = sum((r["hours"] for r in out_rows), D(0))
    revenue = sum((r["revenue"] for r in out_rows), D(0))
    contingency = q2(revenue * cont_pct)
    price = q2(revenue * (1 + cont_pct))
    cost = q2(sum((r["cost"] for r in out_rows), D(0)))
    margin = ((price - cost) / price) if price > 0 else None
    margin_bc = ((revenue - cost) / revenue) if revenue > 0 else None

    # ---- Step H: D15 [beyond workbook] ----
    alloc = {l["id"]: {"staffed": D(0), "revenue": D(0), "cost": D(0)} for l in routed}
    for r in out_rows:
        drivers = [l for l in r["drivers"] if l["hours"] > 0] or list(r["drivers"])
        base = sum((l["hours"] for l in drivers), D(0))
        if not drivers:
            continue
        weights = {l["id"]: (l["hours"] / base if base > 0 else D(1) / D(len(drivers))) for l in drivers}   # 1/n when the drivers total 0 h
        for amount_key, field in (("hours", "staffed"), ("revenue", "revenue"), ("cost", "cost")):
            shares = [(l, q6(r[amount_key] * weights[l["id"]])) for l in drivers]
            residual = r[amount_key] - sum((s for _, s in shares), D(0))
            top = max(drivers, key=lambda l: (l["hours"], -l["line_no"]))
            for l, s in shares:
                alloc[l["id"]][field] += s + (residual if l is top else D(0))
    out_lines = [{"id": l["id"], "platform": l["platform"], "normalized_platform": l["platform_n"], "role": l["role"], "hours": l["hours"],
                  "route": l["route"], "staffedHours": alloc[l["id"]]["staffed"], "revenue": alloc[l["id"]]["revenue"], "cost": alloc[l["id"]]["cost"]}
                 for l in routed]
    return {
        "derived": {"size": size, "roleTier": role_tier, "builders": builders, "sprints": sprints, "buildWeeks": build_weeks,
                    "totalWeeks": total_weeks, "largestLaneHours": h_max},
        "phases": phases,
        "rows": [{k: v for k, v in r.items() if k != "drivers"} for r in out_rows],
        "totals": {"scopeHours": sum((l["hours"] for l in routed), D(0)), "buildHours": total_build, "staffedHours": staffed,
                   "revenue": revenue, "contingencyPct": cont_pct, "contingency": contingency, "revenueWithContingency": price,
                   "cost": cost, "grossMargin": margin, "marginBeforeContingency": margin_bc,
                   "cmHours": cm_hours, "daHours": da_hours, "excludedHours": sum((l["hours"] for l in excluded), D(0))},
        "lines": out_lines,
        "checks": sorted(checks.values(), key=lambda c: c["code"]),
    }


def _dec(o):
    if isinstance(o, Decimal):
        return float(o) if o != o.to_integral_value() else int(o)
    raise TypeError


if __name__ == "__main__":
    cases = json.load(open(sys.argv[1])); seed = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else None
    params = seed["params"] if seed and "params" in seed else json.load(open(sys.argv[2]))
    rates = seed["rates"] if seed and "rates" in seed else json.load(open(sys.argv[3]))
    d12 = "--no-d12" not in sys.argv
    results = {}
    for c in cases:
        lines = [{"id": l.get("id", f"L{i+1}"), "line_no": i + 1, **l} for i, l in enumerate(c["lines"])]
        results[c["id"]] = run(lines, c["deal"], params, rates, d12=d12)
    print(json.dumps(results, default=_dec, indent=1))
