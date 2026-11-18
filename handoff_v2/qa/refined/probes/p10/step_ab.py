import glob, json, sys
from pathlib import Path
from xl import *
X = SCRATCH / "x"
files = sorted(X.glob("*.xlsx"))
out = recalc(files, SCRATCH / "x_recalc")
ERR = ("#NAME?", "#REF!", "#VALUE!", "#DIV/0!", "#N/A", "#NUM!", "Err:")
for f in files:
    name = f.stem
    fm, cached, rec = formulas(f), values(f), values(out[f.name])
    diff = [(k, cached.get(k), rec.get(k)) for k in fm if num(cached.get(k)) != num(rec.get(k)) and not (cached.get(k) in (None, "") and rec.get(k) in (None, ""))]
    errs = [(k, v) for k, v in rec.items() if isinstance(v, str) and v.startswith(ERR)] + [(k, v) for k, v in cached.items() if isinstance(v, str) and v.startswith(ERR)]
    nocache = [k for k in fm if k not in cached]
    line = f"{name:28} formulas {len(fm):5} | cached != recalculated: {len(diff)} | error values: {len(errs)} | formulas with no cached value: {len(nocache)}"
    j = X / (name + ".json")
    if j.exists():
        data = json.loads(j.read_text()); fe = data["full_estimate"]
        rows, total, hdr, _ = staffing(out[f.name]); s = summary(out[f.name])
        app = [{"role": r["staffing_role"], "platform": r["platform_scope"], "weeklyHours": r["weekly_hours"], "hours": r["hours"], "revenue": r["revenue"]} for r in fe["rows"]]
        p1 = cmp_rows(rows, app)
        t = fe["totals"]
        chk = {"Staffed hours": t["staffed_hours"], "Revenue": t["revenue"], "Total weeks": fe["derived"]["total_weeks"], "Build hours": t["build_hours"]}
        if fe.get("include_contingency"): chk["Revenue with contingency"] = t["revenue_with_contingency"]; chk["Contingency"] = t["contingency"]
        if "cost" in t: chk["Cost"] = t["cost"]
        p2 = [f"Summary {k}: {s.get(k)} != app {v}" for k, v in chk.items() if s.get(k) is None or abs(float(s.get(k)) - float(v)) > 0.005]
        if "cost" in t:
            for lab, key in (("Margin without contingency", "margin_before_contingency"), ("Margin with contingency", "margin")):
                if abs(float(s[lab]) - float(t[key])) > 0.00006: p2.append(f"Summary {lab}: {s[lab]} != {t[key]}")
            crow = {(r["role"], r["platform"]): r for r in rows}
            for r in fe["rows"]:
                x = crow.get((r["staffing_role"], r["platform_scope"]))
                if x is None or abs(float(x["cost"] or 0) - float(r["cost"])) > 0.005: p2.append(f"cost of {r['staffing_role']}/{r['platform_scope']}: {x and x['cost']} != {r['cost']}")
        ph = [(p["label"], p["weeks"], p["start_week"], p["end_week"]) for p in fe["phases"]]
        xp = phases(out[f.name])[:8]
        p3 = [f"phase {a} != {b}" for a, b in zip(xp, ph) if (a[0], a[1]) != (b[0], b[1]) or (b[1] and (a[2], a[3]) != (b[2], b[3]))]
        p4 = []
        if "case" in data and "adjusted" not in name:
            ir = independent(data["case"]); p4 = cmp_rows(rows, ir["rows"])
            if abs(float(s["Revenue"]) - float(ir["totals"]["revenue"])) > 0.005: p4.append(f"revenue {s['Revenue']} != independent {ir['totals']['revenue']}")
        line += f" | vs app rows: {len(p1)} summary: {len(p2)} phases: {len(p3)} | vs independent: {len(p4) if 'case' in data and 'adjusted' not in name else 'n/a'}"
        for p in (p1 + p2 + p3 + p4)[:6]: line += "\n      " + str(p)[:300]
    print(line)
    for d in diff[:5]: print("      DIFF", d)
    for e in errs[:5]: print("      ERR", e)
