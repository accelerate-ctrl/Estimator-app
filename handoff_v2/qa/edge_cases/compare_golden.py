#!/usr/bin/env python3
"""Diff workbook_rules.py against tests/v2_golden_expected.json, case by case (row order, weekly vectors, totals to the cent, checks, line traces)."""
import json, sys
from decimal import Decimal as D
sys.path.insert(0, __import__("os").path.dirname(__file__))
from workbook_rules import run

cases = json.load(open("tests/v2_golden_cases.json")); exp = json.load(open("tests/v2_golden_expected.json")); seed = json.load(open("tests/v2_seed_expected.json"))
bad = 0
for c in cases:
    lines = [{"id": l.get("id", f"L{i+1}"), "line_no": i + 1, **l} for i, l in enumerate(c["lines"])]
    got = run(lines, c["deal"], seed["params"], seed["rates"]); e = exp[c["id"]]; diffs = []
    for k, v in e["derived"].items():
        if D(str(got["derived"][k])) != D(str(v)) if not isinstance(v, str) else got["derived"][k] != v: diffs.append(f"derived.{k}: {got['derived'][k]} != {v}")
    for g, x in zip(got["phases"], e["phases"]):
        if (g["key"], g["weeks"], g["start"], g["end"]) != (x["key"], x["weeks"], x["start"], x["end"]): diffs.append(f"phase {x['key']}: {g} != {x}")
    if len(got["rows"]) != len(e["rows"]): diffs.append(f"rows: {len(got['rows'])} != {len(e['rows'])} {[r['role']+'/'+r['platform'] for r in got['rows']]} vs {[r['role']+'/'+r['platform'] for r in e['rows']]}")
    for i, (g, x) in enumerate(zip(got["rows"], e["rows"])):
        for k in ("role", "platform", "type", "hc"):
            if g[k] != x[k]: diffs.append(f"row {i} {k}: {g[k]} != {x[k]}")
        if [D(str(w)) for w in g["weeklyHours"]] != [D(str(w)) for w in x["weeklyHours"]]: diffs.append(f"row {i} weekly: {g['weeklyHours']} != {x['weeklyHours']}")
        for k in ("hours", "billRate", "revenue", "costRate", "cost"):
            if D(str(g[k])) != D(str(x[k])): diffs.append(f"row {i} {k}: {g[k]} != {x[k]}")
    for k, v in e["totals"].items():
        g = got["totals"][k]
        if v is None or g is None:
            if (v is None) != (g is None): diffs.append(f"totals.{k}: {g} != {v}")
        elif k in ("grossMargin", "marginBeforeContingency"):
            if abs(D(str(g)) - D(str(v))) > D("0.000001"): diffs.append(f"totals.{k}: {g} != {v}")
        elif D(str(g)) != D(str(v)): diffs.append(f"totals.{k}: {g} != {v}")
    if sorted(x["code"] for x in got["checks"]) != sorted(x["code"] if isinstance(x, dict) else x for x in e["checks"]): diffs.append(f"checks: {[x['code'] for x in got['checks']]} != {e['checks']}")
    for g, x in zip(got["lines"], e["lines"]):
        if g["route"] != x["route"]: diffs.append(f"line {x['id']} route {g['route']} != {x['route']}")
        if abs(D(str(g["staffedHours"])) - D(str(x["staffedHours"]))) > D("0.0001"): diffs.append(f"line {x['id']} staffed {g['staffedHours']} != {x['staffedHours']}")
        if abs(D(str(g["revenue"])) - D(str(x["revenue"]))) > D("0.01"): diffs.append(f"line {x['id']} revenue {g['revenue']} != {x['revenue']}")
        if "cost" in x and abs(D(str(g["cost"])) - D(str(x["cost"]))) > D("0.01"): diffs.append(f"line {x['id']} cost {g['cost']} != {x['cost']}")
    s = sum((D(str(l["staffedHours"])) for l in got["lines"]), D(0)); r = sum((D(str(l["revenue"])) for l in got["lines"]), D(0)); k = sum((D(str(l["cost"])) for l in got["lines"]), D(0))
    if s != D(str(got["totals"]["staffedHours"])) or r != D(str(got["totals"]["revenue"])) or k != sum((D(str(x["cost"])) for x in got["rows"]), D(0)): diffs.append(f"D15 sums: {s} {r} {k}")
    print(("OK   " if not diffs else "DIFF ") + c["id"], f"weeks={got['derived']['totalWeeks']} staffed={got['totals']['staffedHours']} price={got['totals']['revenueWithContingency']}")
    for d in diffs[:12]: print("     ", d)
    bad += bool(diffs)
print(f"{len(cases)-bad}/{len(cases)} match"); sys.exit(1 if bad else 0)
