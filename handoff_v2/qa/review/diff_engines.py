"""Black-box diff: independent_engine.run vs app.engine.run.

Runs the 23 golden cases and 1,000 seeded random cases through both engines
and reports every disagreement. Run with the project venv:

    /home/user/Estimator-app/.venv/bin/python handoff_v2/qa/review/diff_engines.py
"""
import json
import os
import random
import sys
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = "/home/user/Estimator-app"
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "backend"))

from independent_engine import run as run_mine          # noqa: E402
from app.engine import run as run_project               # noqa: E402  (black box)

SEED = json.load(open(os.path.join(ROOT, "handoff_v2/tests/v2_seed_expected.json")))
PARAMS, RATES = SEED["params"], SEED["rates"]
GOLDEN = json.load(open(os.path.join(ROOT, "handoff_v2/tests/v2_golden_cases.json")))

TOL = {"staffedHours": Decimal("0.0001"), "revenue": Decimal("0.01"), "cost": Decimal("0.01"),
       "margin": Decimal("0.000001")}

# ---- random case generator ------------------------------------------------
CANON = PARAMS["platforms"]["canonical"]
PLATFORMS = CANON + ["FSC", "Mulesoft", "mule soft", "MULESOFT", "MuleSoft Anypoint Platform", "mc", "DC ",
                     " Data  Cloud", "financial services cloud", "Service Cloud", "nCino", "Sales Cloud",
                     "agentforce", "Marketing  Cloud Next", "Anypoint"]
ROLES = ["Developer", "Consultant", "Change Management Consultant", "Data Architect",
         "developer", " Consultant ", "DEVELOPER", "change  management consultant", "data architect",
         "Solution Architect", "Architect", "solution architect", "Tester", "QA Engineer", "Dev", "Project Manager"]
DEALS = (["Low", "Medium", "High"], ["Low", "Medium", "High"], [True, False], ["Onshore", "Nearshore", "Offshore"])


def random_case(rng, n):
    k = rng.choice([0, 1, 1, 2, 2, 3, 3, 4, 5, 6, 8, 10, 12]) if n % 50 else 0
    lines = []
    for i in range(k):
        u = rng.random()
        if u < 0.08:
            hours = 0
        elif u < 0.25:
            hours = round(rng.uniform(0, 2500), rng.choice([1, 2]))
        elif u < 0.6:
            hours = rng.randint(1, 400)
        else:
            hours = rng.randint(1, 2500)
        lines.append({"id": f"L{i + 1}", "line_no": i + 1, "platform": rng.choice(PLATFORMS),
                      "role": rng.choice(ROLES), "hours": hours})
    deal = {"complexity": rng.choice(DEALS[0]), "risk": rng.choice(DEALS[1]),
            "newLogo": rng.choice(DEALS[2]), "location": rng.choice(DEALS[3])}
    return lines, deal


# ---- normalisation of both outputs to one shape ---------------------------
def norm_mine(r):
    return {
        "derived": {k: r["derived"][k] for k in ("size", "roleTier", "builders", "sprints", "buildWeeks", "totalWeeks")},
        "phases": [(p["key"], p["weeks"], p["start"], p["end"]) for p in r["phases"]],
        "rows": [((x["role"], x["platform"], x["type"]), dict(hc=x["hc"], weekly=[Decimal(w) for w in x["weeklyHours"]],
                 hours=Decimal(x["hours"]), billRate=Decimal(x["billRate"]), revenue=Decimal(x["revenue"]),
                 costRate=Decimal(x["costRate"]), cost=Decimal(x["cost"]))) for x in r["rows"]],
        "totals": {k: (None if r["totals"][k] is None else Decimal(r["totals"][k])) for k in
                   ("staffedHours", "revenue", "contingency", "revenueWithContingency", "cost", "grossMargin",
                    "marginBeforeContingency")},
        "checks": sorted(set(r["checks"])),
        "lines": [(l["id"], l["route"], Decimal(l["staffedHours"]), Decimal(l["revenue"]), Decimal(l["cost"])) for l in r["lines"]],
    }


def norm_project(r):
    d = r.derived
    t = r.totals
    return {
        "derived": {"size": d["size"], "roleTier": d["role_tier"], "builders": d["builders"], "sprints": d["sprints"],
                    "buildWeeks": d["build_weeks"], "totalWeeks": d["total_weeks"]},
        "phases": [(p.key, p.weeks, p.start, p.end) for p in r.phases],
        "rows": [((x.staffing_role, x.platform_scope, x.row_type), dict(hc=x.headcount, weekly=[Decimal(w) for w in x.weekly],
                 hours=Decimal(x.hours), billRate=Decimal(str(x.bill_rate)), revenue=Decimal(str(x.revenue)),
                 costRate=Decimal(str(x.cost_rate)), cost=Decimal(str(x.cost)))) for x in r.rows],
        "totals": {"staffedHours": Decimal(t["staffed_hours"]), "revenue": Decimal(t["revenue"]),
                   "contingency": Decimal(t["contingency"]), "revenueWithContingency": Decimal(t["revenue_with_contingency"]),
                   "cost": Decimal(t["cost"]),
                   "grossMargin": None if t["margin"] is None else Decimal(t["margin"]),
                   "marginBeforeContingency": None if t["margin_before_contingency"] is None else Decimal(t["margin_before_contingency"])},
        "checks": sorted({c.code for c in r.checks}),
        "lines": [(l["id"], l["route"], Decimal(l["staffed_hours"]), Decimal(l["revenue"]), Decimal(l["cost"])) for l in r.lines],
    }


def with_ordinal(rows):
    """(role, platform, type) is not unique (Offshore maps both lanes to Offshore Developer),
    so the n-th occurrence of a triple is matched with the n-th occurrence in the other engine."""
    seen, out = {}, []
    for k, v in rows:
        n = seen.get(k, 0)
        seen[k] = n + 1
        out.append((k + (n,), v))
    return out


def close(a, b, tol):
    if a is None or b is None:
        return a is None and b is None
    return abs(Decimal(a) - Decimal(b)) <= tol


def compare(mine, proj):
    diffs = []
    for k in mine["derived"]:
        if mine["derived"][k] != proj["derived"][k]:
            diffs.append((f"derived.{k}", mine["derived"][k], proj["derived"][k]))
    for a, b in zip(mine["phases"], proj["phases"]):
        if a != b:
            diffs.append((f"phase.{a[0]}", a[1:], b[1:]))
    # rows matched by (role, platform, type, occurrence); order compared too
    mine["rows"], proj["rows"] = with_ordinal(mine["rows"]), with_ordinal(proj["rows"])
    mk = [k for k, _ in mine["rows"]]
    pk = [k for k, _ in proj["rows"]]
    if mk != pk:
        if sorted(mk) != sorted(pk):
            diffs.append(("rows.set", sorted(set(mk) - set(pk)), sorted(set(pk) - set(mk))))
        else:
            diffs.append(("rows.order", mk, pk))
    pm = dict(proj["rows"])
    for k, a in mine["rows"]:
        b = pm.get(k)
        if b is None:
            continue
        if a["hc"] != b["hc"]:
            diffs.append((f"row{k}.hc", a["hc"], b["hc"]))
        if a["weekly"] != b["weekly"]:
            diffs.append((f"row{k}.weekly", [str(x) for x in a["weekly"]], [str(x) for x in b["weekly"]]))
        for f in ("hours", "billRate", "revenue", "costRate", "cost"):
            if a[f] != b[f]:
                diffs.append((f"row{k}.{f}", str(a[f]), str(b[f])))
    for k in ("staffedHours", "revenue", "contingency", "revenueWithContingency", "cost"):
        if mine["totals"][k] != proj["totals"][k]:
            diffs.append((f"totals.{k}", str(mine["totals"][k]), str(proj["totals"][k])))
    for k in ("grossMargin", "marginBeforeContingency"):
        if not close(mine["totals"][k], proj["totals"][k], TOL["margin"]):
            diffs.append((f"totals.{k}", str(mine["totals"][k]), str(proj["totals"][k])))
    if mine["checks"] != proj["checks"]:
        diffs.append(("checks", mine["checks"], proj["checks"]))
    pl = {l[0]: l for l in proj["lines"]}
    for lid, route, sh, rev, cost in mine["lines"]:
        b = pl.get(lid)
        if b is None:
            diffs.append((f"line.{lid}", "present", "missing"))
            continue
        if route != b[1]:
            diffs.append((f"line.{lid}.route", route, b[1]))
        if not close(sh, b[2], TOL["staffedHours"]):
            diffs.append((f"line.{lid}.staffedHours", str(sh), str(b[2])))
        if not close(rev, b[3], TOL["revenue"]):
            diffs.append((f"line.{lid}.revenue", str(rev), str(b[3])))
        if not close(cost, b[4], TOL["cost"]):
            diffs.append((f"line.{lid}.cost", str(cost), str(b[4])))
    return diffs


def run_both(case_id, lines, deal):
    try:
        mine = norm_mine(run_mine(lines, deal, PARAMS, RATES))
    except Exception as e:  # noqa: BLE001
        return [("independent.exception", repr(e), "")]
    try:
        proj = norm_project(run_project(lines, deal, PARAMS, RATES))
    except Exception as e:  # noqa: BLE001
        return [("project.exception", "", repr(e))]
    return compare(mine, proj)


def main():
    results = {}
    cases = []
    for c in GOLDEN:
        lines = [{"id": f"L{i + 1}", "line_no": i + 1, **l} for i, l in enumerate(c["lines"])]
        cases.append(("golden", c["id"], lines, c["deal"]))
    rng = random.Random(20261020)
    for n in range(1000):
        lines, deal = random_case(rng, n)
        cases.append(("random", f"R{n:04d}", lines, deal))

    agree = {"golden": 0, "random": 0}
    total = {"golden": 0, "random": 0}
    disagreements = []
    for group, cid, lines, deal in cases:
        total[group] += 1
        diffs = run_both(cid, lines, deal)
        if diffs:
            disagreements.append((group, cid, lines, deal, diffs))
        else:
            agree[group] += 1
        results[cid] = diffs

    print(f"golden cases compared: {total['golden']}, agreeing: {agree['golden']}")
    print(f"random cases compared: {total['random']}, agreeing: {agree['random']}")
    print(f"disagreements: {len(disagreements)}")
    for group, cid, lines, deal, diffs in disagreements:
        print(f"\n[{group}] {cid} deal={deal}")
        for l in lines:
            print(f"    line {l['id']}: platform={l['platform']!r} role={l['role']!r} hours={l['hours']}")
        for field, a, b in diffs:
            print(f"  {field}: independent={a!r} project={b!r}")

    # field-level tally for the report
    tally = {}
    for _, _, _, _, diffs in disagreements:
        for field, _, _ in diffs:
            f = field.split(".")[0] if not field.startswith("row") else "row"
            tally[f] = tally.get(f, 0) + 1
    if tally:
        print("\nfield tally:", tally)

    # classify disagreements whose only difference is one of the two known check policies
    only_nrs = only_rc = 0
    for _, _, lines, _, diffs in disagreements:
        if len(diffs) == 1 and diffs[0][0] == "checks":
            extra = set(diffs[0][1]) - set(diffs[0][2])
            missing = set(diffs[0][2]) - set(diffs[0][1])
            if not missing and extra == {"NO_ROUTED_SCOPE"} and not lines:
                only_nrs += 1
            elif not missing and extra == {"RATIO_CAPPED"}:
                only_rc += 1
    print(f"  of which: NO_ROUTED_SCOPE on an empty line set (independent raises, project does not): {only_nrs}")
    print(f"            RATIO_CAPPED on a scoped Solution Architect over BandMax (independent raises, project does not): {only_rc}")
    print(f"            other: {len(disagreements) - only_nrs - only_rc}")
    with open(os.path.join(HERE, "diff_results.json"), "w") as fh:
        json.dump({"agree": agree, "total": total,
                   "disagreements": [{"group": g, "id": c, "lines": l, "deal": d, "diffs": [[f, str(a), str(b)] for f, a, b in x]}
                                     for g, c, l, d, x in disagreements]}, fh, indent=1, default=str)


if __name__ == "__main__":
    main()
