"""Upgrade probe, step 1: run on release 2.0.0 (13948ec) with PYTHONPATH=<its backend>. Committed synthetic estimates."""
import sys, json
from fastapi.testclient import TestClient
from app.main import create_app
T = {"X-Dev-User": "tester@zennify.com"}; M = {"overall_complexity": "Medium", "risk_level": "Medium", "new_logo": False, "delivery_location": "Onshore"}
out = {}
with TestClient(create_app()) as c:
    def make(name, lines, calc=True):
        e = c.post("/api/estimates", headers=T, json={"estimate_name": name, "client_name": "Synthetic"}).json(); rev = e["revisions"][0]["revision_id"]
        for i, (p, role, h) in enumerate(lines):
            r = c.post(f"/api/revisions/{rev}/lines/custom", headers=T, json={"template_name": f"Item {i+1}", "platform": p, "role": role, "level_1_hours": h, "level_2_hours": h, "level_3_hours": h, "selected_complexity": 2, "quantity": 1, "estimating_factor": "Fixed Estimate"}); assert r.status_code == 201, r.text
        assert c.put(f"/api/revisions/{rev}/settings", headers=T, json=M).status_code == 200
        t = None
        if calc:
            r = c.post(f"/api/revisions/{rev}/calculate", headers=T); assert r.status_code == 200, r.text
            t = (c.get(f"/api/revisions/{rev}", headers=T).json().get("full_estimate") or {}).get("totals")
        out[name] = {"est": e["estimate_id"], "rev": rev, "totals_2_0_0": t}
    make("H7", [("Marketing Cloud", "Developer", 160), ("Marketing Cloud", "Solution Architect", 400)])
    make("E1", [("Financial Services Cloud", "Developer", 320), ("Financial Services Cloud", "Consultant", 160)])
    make("NEVER", [("Financial Services Cloud", "Developer", 100)], calc=False)
json.dump(out, open(sys.argv[1], "w"), indent=1); print(json.dumps(out)[:700])
