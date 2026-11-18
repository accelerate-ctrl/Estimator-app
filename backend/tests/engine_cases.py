"""Shared helpers for the engine tests: the seed's params and rates, the golden and edge-case
files, and the comparison of an EngineResult with an expected case (document 13 §3)."""
import json
from decimal import Decimal as D
from pathlib import Path

from app.engine import run

REPO = Path(__file__).resolve().parents[2]
V2 = REPO / "handoff_v2"
SEED = json.loads((V2 / "tests" / "v2_seed_expected.json").read_text())
PARAMS, RATES = SEED["params"], SEED["rates"]
GOLDEN_CASES = {c["id"]: c for c in json.loads((V2 / "tests" / "v2_golden_cases.json").read_text())}
GOLDEN_EXPECTED = json.loads((V2 / "tests" / "v2_golden_expected.json").read_text())
EDGE_CASES = {c["id"]: c for c in json.loads((V2 / "qa" / "edge_cases" / "cases.json").read_text())}
EDGE_EXPECTED = json.loads((V2 / "qa" / "edge_cases" / "expected.json").read_text())


def lines_of(case):
    return [{"id": l.get("id", f"L{i + 1}"), "line_no": i + 1, "platform": l["platform"],
             # the role in effect, as the application passes it: a case's `chosenRole` for a library line, else its role
             # (PLAN.md §53.9 answer 12; QA's hand-worked H11 to H13)
             "role": l.get("chosenRole") or l["role"], "hours": l["hours"]}
            for i, l in enumerate(case["lines"])]


def run_case(case, params=PARAMS, rates=RATES):
    return run(lines_of(case), case["deal"], params, rates)


def d(x):
    return D(str(x))


def diffs(result, expected) -> list[str]:
    """Every difference between an EngineResult and an expected case, as text; empty when equal."""
    out = []
    e = expected
    der = {"size": result.derived["size"], "roleTier": result.derived["role_tier"], "builders": result.derived["builders"],
           "sprints": result.derived["sprints"], "buildWeeks": result.derived["build_weeks"],
           "totalWeeks": result.derived["total_weeks"], "largestLaneHours": result.derived["largest_lane_hours"]}
    for k, v in e["derived"].items():
        if (der[k] != v) if isinstance(v, str) else (d(der[k]) != d(v)):
            out.append(f"derived.{k}: {der[k]} != {v}")
    for p, x in zip(result.phases, e["phases"]):
        if (p.key, p.weeks, p.start, p.end) != (x["key"], x["weeks"], x["start"], x["end"]):
            out.append(f"phase {x['key']}: ({p.key},{p.weeks},{p.start},{p.end}) != {x}")
    if len(result.phases) != 8 or len(e["phases"]) != 8:
        out.append("phases: not 8")
    if len(result.rows) != len(e["rows"]):
        out.append(f"rows: {len(result.rows)} != {len(e['rows'])}: {[r.row_key for r in result.rows]}")
    for i, (r, x) in enumerate(zip(result.rows, e["rows"])):
        got = {"role": r.staffing_role, "platform": r.platform_scope, "type": r.row_type, "hc": r.headcount}
        for k, v in got.items():
            if v != x[k]:
                out.append(f"row {i} ({x['role']}/{x['platform']}) {k}: {v!r} != {x[k]!r}")
        if [d(w) for w in r.weekly] != [d(w) for w in x["weeklyHours"]]:
            out.append(f"row {i} weekly: {[str(w) for w in r.weekly]} != {x['weeklyHours']}")
        for k, v in (("hours", r.hours), ("billRate", r.bill_rate), ("revenue", r.revenue), ("costRate", r.cost_rate), ("cost", r.cost)):
            if d(v) != d(x[k]):
                out.append(f"row {i} {k}: {v} != {x[k]}")
        if "row_key" in x and r.row_key != x["row_key"]:
            out.append(f"row {i} row_key: {r.row_key} != {x['row_key']}")
    t = result.totals
    got = {"scopeHours": t["scope_hours"], "buildHours": t["build_hours"], "staffedHours": t["staffed_hours"], "revenue": t["revenue"],
           "contingencyPct": t["contingency_pct"], "contingency": t["contingency"], "revenueWithContingency": t["revenue_with_contingency"],
           "cost": t["cost"], "grossMargin": t["margin"], "marginBeforeContingency": t["margin_before_contingency"]}
    for k, v in e["totals"].items():
        if k not in got:
            continue
        g = got[k]
        if v is None or g is None:
            if (v is None) != (g is None):
                out.append(f"totals.{k}: {g} != {v}")
        elif k in ("grossMargin", "marginBeforeContingency"):
            if abs(d(g) - d(v)) > D("0.000001"):
                out.append(f"totals.{k}: {g} != {v}")
        elif d(g) != d(v):
            out.append(f"totals.{k}: {g} != {v}")
    codes = sorted(c.code for c in result.checks)
    want = sorted(c["code"] if isinstance(c, dict) else c for c in e["checks"])
    if codes != want:
        out.append(f"checks: {codes} != {want}")
    for g, x in zip(result.lines, e["lines"]):
        if g["route"] != x["route"]:
            out.append(f"line {x['id']} route: {g['route']} != {x['route']}")
        # exact, at the 6 decimals document 11 §10 produces: the expected files hold each line's figures by
        # that rule (quantised shares, the residual to the driver with the most hours), so no tolerance is needed
        if d(g["staffed_hours"]) != d(x["staffedHours"]):
            out.append(f"line {x['id']} staffed: {g['staffed_hours']} != {x['staffedHours']}")
        if d(g["revenue"]) != d(x["revenue"]):
            out.append(f"line {x['id']} revenue: {g['revenue']} != {x['revenue']}")
        if "cost" in x and d(g["cost"]) != d(x["cost"]):
            out.append(f"line {x['id']} cost: {g['cost']} != {x['cost']}")
    return out


def d15_sums_hold(result) -> bool:
    staffed = sum((l["staffed_hours"] for l in result.lines), D(0))
    revenue = sum((l["revenue"] for l in result.lines), D(0))
    cost = sum((l["cost"] for l in result.lines), D(0))
    return (staffed == result.totals["staffed_hours"] and revenue == result.totals["revenue"]
            and cost == sum((r.cost for r in result.rows), D(0)))
