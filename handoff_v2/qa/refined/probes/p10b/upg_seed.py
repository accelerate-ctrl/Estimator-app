"""Upgrade-path probe, step 1 (run on the OLD commit): committed estimates on a database at migration 0026."""
import sys, json
from fastapi.testclient import TestClient
from app.main import create_app
sys.path.insert(0, "tests")
from conftest import TESTER, make_estimate
from refined_estimates import PLATFORM, add_line, calculate
out = {}
with TestClient(create_app()) as c:
    est, rev = make_estimate(c, name="UPG calculated", headers=TESTER)
    add_line(c, rev, "Dev work", "Developer", 320, platform=PLATFORM, headers=TESTER); add_line(c, rev, "Cfg work", "Consultant", 160, platform=PLATFORM, headers=TESTER)
    add_line(c, rev, "Architect work", "Solution Architect", 60, platform=PLATFORM, headers=TESTER)
    r = calculate(c, rev, headers=TESTER, settings={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}); print("calculate", r.status_code, r.text[:200])
    g = c.get(f"/api/revisions/{rev}", headers=TESTER).json(); fe = g.get("full_estimate") or {}
    out["calc"] = {"est": est, "rev": rev, "totals": fe.get("totals"), "rows": [(x["row_key"], x["hours"]) for x in fe.get("rows", [])]}
    est2, rev2 = make_estimate(c, name="UPG saved only", headers=TESTER)
    add_line(c, rev2, "Dev work", "Developer", 100, platform=PLATFORM, headers=TESTER)
    out["saved"] = {"est": est2, "rev": rev2}
json.dump(out, open(sys.argv[1], "w"), default=str, indent=1); print(json.dumps(out, default=str)[:600])
