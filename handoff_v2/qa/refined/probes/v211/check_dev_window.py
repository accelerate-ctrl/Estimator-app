"""On 2.1.0 code with v2.0.0 still active (Development's state), or after 2.1.1: the NEW-row estimate's names, gates and figures."""
import json, sys
from fastapi.testclient import TestClient
from app.main import create_app
T = {"X-Dev-User": "release.estimator1@zennify.com"}
o = json.load(open(sys.argv[1]))
with TestClient(create_app()) as c:
    print("version:", c.get("/api/healthz").json().get("version"))
    j = c.get(f"/api/revisions/{o['rev']}", headers=T).json()
    print("lines:", [(l["line_no"], l.get("name"), l["snap_template_name"], l.get("story_name"), l.get("missing")) for l in j["lines"]])
    print("gates failing:", [(g["id"], g.get("blocks"), g["text"][:120]) for g in j.get("gates", []) if not g["ok"]])
    print("withdrawn:", (j.get("full_estimate_withdrawn") or {}).get("code"), "| full estimate shown:", bool(j.get("full_estimate")))
    r = c.post(f"/api/revisions/{o['rev']}/calculate", headers=T, json={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"})
    print("calculate:", r.status_code, (r.json().get("detail") or {}).get("code") if r.status_code != 200 else "")
    if r.status_code == 200:
        fe = c.get(f"/api/revisions/{o['rev']}", headers=T).json()["full_estimate"]
        print("figures:", fe["rule_version"], fe["totals"]["staffed_hours"], fe["totals"]["revenue"], [x["code"] for x in fe["checks"]])
