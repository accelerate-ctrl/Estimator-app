"""Shared fixtures of the draft tests: the refined rule set, the expected files, and small readers
that keep the tests independent of naming details the plan does not fix.

Nothing here computes an expected value with the application engine. Expected values come from
`v2_golden_expected.refined.json` and `hand_worked_cases.json` (made by `make_expected.py`) and from
`independent_shared_roles.py`, which imports only decimal, fractions and re.
"""
import copy
import json
import sys
from decimal import Decimal as D
from pathlib import Path

# adopted from handoff_v2/qa/refined/test_drafts/ (PLAN.md §53.5): this copy lives in backend/tests,
# so the QA folder is found from the repository root, and it is put on the path for the
# independent calculation the engine tests compare with
V2 = Path(__file__).resolve().parents[2] / "handoff_v2"
REFINED = V2 / "qa" / "refined"
if str(REFINED) not in sys.path:
    sys.path.insert(0, str(REFINED))
SEED = json.loads((V2 / "tests" / "v2_seed_expected.json").read_text())
RATES = SEED["rates"]
BANDS = [10, 20, 40]                                  # PLAN 52.3; the seed gains it in package P2
GOLDEN_CASES = {c["id"]: c for c in json.loads((V2 / "tests" / "v2_golden_cases.json").read_text())}
# ASSUMPTION E1: until the builder regenerates handoff_v2/tests/v2_golden_expected.json (PLAN 52.3
# "One golden file"), the expected values are read from the QA file beside this folder. After the
# regeneration the two files must be equal, and this path can point at the file of record.
# (adopted) E1 is resolved: the file of record was regenerated from the QA file in package P3, and
# test_refined_engine.py asserts that the two are still the same file
GOLDEN_EXPECTED = json.loads((V2 / "tests" / "v2_golden_expected.json").read_text())
GOLDEN_EXPECTED_QA = json.loads((REFINED / "v2_golden_expected.refined.json").read_text())
HAND_CASES = {c["id"]: c for c in json.loads((REFINED / "hand_worked_cases.json").read_text())}
GOLDEN_BASES = json.loads((REFINED / "refined_bases.json").read_text())

GSIM_PLATFORMS = set(SEED["params"]["platforms"]["canonical"])
# the library's six roles: the four the rules count and the two they do not (decision D12 removed 2026-11-18, PLAN 53.9 answer 9)
GSIM_ROLES = set(SEED["params"]["scopeRoleLabels"].values()) | {"Solution Architect", "Architect"}
DEAL = {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"}
SHARED_ROLE_KEYS = ("projectManager", "businessAnalyst", "solutionArchitect", "offshoreQa", "dataArchitectMulesoft")


def refined_params(**changes):
    """The seeded rule set with ratioRoles.bands; `a__b=value` sets params[a][b]."""
    p = copy.deepcopy(SEED["params"])
    p["ratioRoles"].setdefault("bands", list(BANDS))
    for path, value in changes.items():
        node = p
        keys = path.split("__")
        for k in keys[:-1]:
            node = node[int(k) if isinstance(node, list) else k]
        last = keys[-1]
        node[int(last) if isinstance(node, list) else last] = value
    return p


PARAMS = refined_params()


def lines_of(case):
    return [{"id": l.get("id", f"L{i + 1}"), "line_no": i + 1, "platform": l["platform"],
             # the role in effect, as the application passes it: a case's `chosenRole` for a library line, else its role
             # (PLAN.md §53.9 answer 12; QA's hand-worked H11 to H13)
             "role": l.get("chosenRole") or l["role"], "hours": l["hours"]}
            for i, l in enumerate(case["lines"])]


def d(x):
    return D(str(x))


def nearest_band(x, bands):
    """The rule of PLAN 52.3 written a second time, for the tests' own use: the nearest band, a tie
    going to the higher one. Written with midpoints, not with distances as the calculation has it."""
    bands = [d(b) for b in bands]
    chosen = bands[0]
    for lower, upper in zip(bands, bands[1:]):
        if d(x) >= (lower + upper) / 2:
            chosen = upper
    return chosen


def lane_value(lane, *names):
    """A lane's value under whichever of the given names the engine uses (doc 11 section 11 names
    them ft, ftRate, pRate ...; the current engine's summary says full_time, part_time_rate ...)."""
    for n in names:
        if n in lane:
            return lane[n]
    raise AssertionError(f"a lane carries none of {names}: {sorted(lane)}")


def lane_load(lane, params):
    """PLAN 52.3: full-time headcount x full-time weekly rate + part-time weekly rate (Calc F37 x G37 + I37).
    The full-time weekly rate is P1 whenever there is a full-time person (Calc G37)."""
    ft = d(lane_value(lane, "ft", "full_time", "fullTime"))
    p_rate = d(lane_value(lane, "pRate", "part_time_rate", "partTimeRate"))
    return ft * d(params["time"]["hoursPerFteWeek"]) + p_rate


def result_diffs(result, expected) -> list[str]:
    """Every difference between an EngineResult and an expected case (the structure of
    handoff_v2/tests/v2_golden_expected.json), as text. Rows, weekly vectors, hours, rates, revenue,
    cost, totals and check codes exactly; margins to 1e-6; line figures exactly, at 6 decimals."""
    out, e = [], expected
    der = {"size": result.derived["size"], "roleTier": result.derived["role_tier"], "builders": result.derived["builders"],
           "sprints": result.derived["sprints"], "buildWeeks": result.derived["build_weeks"],
           "totalWeeks": result.derived["total_weeks"], "largestLaneHours": result.derived["largest_lane_hours"]}
    for k, v in e["derived"].items():
        if (der[k] != v) if isinstance(v, str) else (d(der[k]) != d(v)):
            out.append(f"derived.{k}: {der[k]} != {v}")
    if len(result.phases) != 8:
        out.append(f"phases: {len(result.phases)} != 8")
    for p, x in zip(result.phases, e["phases"]):
        if (p.key, p.label, p.weeks, p.start, p.end) != (x["key"], x["label"], x["weeks"], x["start"], x["end"]):
            out.append(f"phase {x['key']}: ({p.key},{p.label},{p.weeks},{p.start},{p.end}) != {x}")
    if len(result.rows) != len(e["rows"]):
        out.append(f"rows: {len(result.rows)} != {len(e['rows'])}: {[r.row_key for r in result.rows]}")
    for i, (r, x) in enumerate(zip(result.rows, e["rows"])):
        got = {"role": r.staffing_role, "platform": r.platform_scope, "type": r.row_type, "hc": r.headcount}
        for k, v in got.items():
            if v != x[k]:
                out.append(f"row {i} ({x['role']}/{x['platform']}) {k}: {v!r} != {x[k]!r}")
        if [d(w) for w in r.weekly] != [d(w) for w in x["weeklyHours"]]:
            out.append(f"row {i} ({x['role']}/{x['platform']}) weekly: {[str(w) for w in r.weekly]} != {x['weeklyHours']}")
        for k, v in (("hours", r.hours), ("billRate", r.bill_rate), ("revenue", r.revenue), ("costRate", r.cost_rate), ("cost", r.cost)):
            if k in x and d(v) != d(x[k]):
                out.append(f"row {i} ({x['role']}/{x['platform']}) {k}: {v} != {x[k]}")
        if "row_key" in x and r.row_key != x["row_key"]:
            out.append(f"row {i} row_key: {r.row_key} != {x['row_key']}")
    t = result.totals
    got = {"scopeHours": t["scope_hours"], "buildHours": t["build_hours"], "staffedHours": t["staffed_hours"], "revenue": t["revenue"],
           "contingencyPct": t["contingency_pct"], "contingency": t["contingency"], "revenueWithContingency": t["revenue_with_contingency"],
           "cost": t["cost"], "grossMargin": t["margin"], "marginBeforeContingency": t["margin_before_contingency"]}
    for k, v in e.get("totals", {}).items():
        g = got[k]
        if v is None or g is None:
            if (v is None) != (g is None):
                out.append(f"totals.{k}: {g} != {v}")
        elif k in ("grossMargin", "marginBeforeContingency"):
            if abs(d(g) - d(v)) > D("0.000001"):
                out.append(f"totals.{k}: {g} != {v}")
        elif d(g) != d(v):
            out.append(f"totals.{k}: {g} != {v}")
    if "checks" in e:
        codes = sorted(c.code for c in result.checks)
        if codes != sorted(e["checks"]):
            out.append(f"checks: {codes} != {sorted(e['checks'])}")
    for g, x in zip(result.lines, e.get("lines", [])):
        if g["route"] != x["route"]:
            out.append(f"line {x['id']} route: {g['route']} != {x['route']}")
        if g["normalized_platform"] != x["platform"]:
            out.append(f"line {x['id']} platform: {g['normalized_platform']} != {x['platform']}")
        # (tightened after the QA review, R9) exact at the 6 decimals of document 11 §10
        if d(g["staffed_hours"]) != d(x["staffedHours"]):
            out.append(f"line {x['id']} staffed: {g['staffed_hours']} != {x['staffedHours']}")
        if d(g["revenue"]) != d(x["revenue"]):
            out.append(f"line {x['id']} revenue: {g['revenue']} != {x['revenue']}")
        if d(g["cost"]) != d(x["cost"]):
            out.append(f"line {x['id']} cost: {g['cost']} != {x['cost']}")
    return out


def reconciles(result) -> bool:
    """PLAN 52.12 'Reconciliation': row total = sum of weeks; estimate = sum of rows; line trace = estimate."""
    rows_ok = all(sum(r.weekly, D(0)) == r.hours for r in result.rows)
    staffed = sum((l["staffed_hours"] for l in result.lines), D(0))
    revenue = sum((l["revenue"] for l in result.lines), D(0))
    cost = sum((l["cost"] for l in result.lines), D(0))
    return (rows_ok and sum((r.hours for r in result.rows), D(0)) == result.totals["staffed_hours"]
            and sum((r.revenue for r in result.rows), D(0)) == result.totals["revenue"]
            and staffed == result.totals["staffed_hours"] and revenue == result.totals["revenue"]
            and cost == sum((r.cost for r in result.rows), D(0)))


def signature(result):
    """Everything a caller can see of a run, for 'identical output' comparisons."""
    return {"derived": dict(result.derived),
            "phases": [(p.key, p.weeks, p.start, p.end) for p in result.phases],
            "rows": [(r.row_key, r.staffing_role, r.platform_scope, r.row_type, r.headcount, tuple(r.weekly), r.hours, r.revenue, r.cost)
                     for r in result.rows],
            "totals": dict(result.totals),
            "checks": sorted(c.code for c in result.checks),
            "lines": [(l["id"], l["normalized_platform"], l["route"], l["staffed_hours"], l["revenue"], l["cost"]) for l in result.lines]}
