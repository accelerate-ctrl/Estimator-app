"""Upgrade-path probe, step 2 (run on the NEW commit after `make migrate`): the old published rule set still carries solutionArchitectScopeLabels."""
import sys, json
from fastapi.testclient import TestClient
from app.main import create_app
sys.path.insert(0, "tests")
from conftest import TESTER
from refined_estimates import calculate
o = json.load(open(sys.argv[1]))
with TestClient(create_app()) as c:
    print("health/list", c.get("/api/estimates", headers=TESTER).status_code)
    for k in ("calc", "saved"):
        rev = o[k]["rev"]; g = c.get(f"/api/revisions/{rev}", headers=TESTER); j = g.json(); fe = j.get("full_estimate") or {}
        print(k, "GET", g.status_code, "| rules_outdated", j.get("rules_outdated"), "| withdrawn", j.get("full_estimate_withdrawn"), "| stored totals", (fe.get("totals") or {}).get("staffed_hours"), (fe.get("totals") or {}).get("revenue"),
              "| rows", [(x["row_key"], x["hours"]) for x in fe.get("rows", []) if x["row_key"].startswith("sa")], "| checks", [(x.get("code"), x.get("ok")) for x in (j.get("checks") or []) if not x.get("ok")])
        print("   lines:", [(l.get("snap_role"), l.get("to_confirm"), l.get("missing"), l.get("not_counted")) for l in j.get("lines", [])])
        r = calculate(c, rev, headers=TESTER, settings={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"})
        print("   calculate", r.status_code, r.text[:500])
        if r.status_code == 200:
            fe = c.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"]; print("   new totals", fe["totals"]["staffed_hours"], fe["totals"]["revenue"], [(x["row_key"], x["hours"]) for x in fe["rows"] if x["row_key"].startswith("sa")], fe.get("rule_version"))
        x = c.post(f"/api/revisions/{rev}/export", headers=TESTER); print("   export", x.status_code, x.text[:150])
