import sys, json
from fastapi.testclient import TestClient
from app.main import create_app
sys.path.insert(0, "tests")
from conftest import TESTER
o = json.load(open(sys.argv[1]))
with TestClient(create_app()) as c:
    j = c.get(f"/api/revisions/{o['calc']['rev']}", headers=TESTER).json(); fe = j["full_estimate"]
    print("after recalculation on v2.0.0:", fe["rule_version"], fe["totals"]["staffed_hours"], "| checks not ok:", [(x["code"], x["text"][:160]) for x in j["checks"] if not x["ok"]])
    print("lines:", [(l["snap_role"], {k: v for k, v in l.items() if k in ("not_counted", "counted", "excluded", "notice")}) for l in j["lines"]])
