"""Upgrade probe for P12, step 1: run on release 2.0.0 (13948ec) with PYTHONPATH=<its backend>. As upg200_seed.py, plus "LIB": a
Marketing Cloud Developer 160 h custom line and a library Solution Architect item adjusted to 400 h (2.0.0 asks a reason)."""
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
    make("LIB", [("Marketing Cloud", "Developer", 160)], calc=False)
    rev = out["LIB"]["rev"]
    import psycopg
    from app import config
    si = psycopg.connect(config.conninfo()).execute("SELECT si_id FROM gsim.scope_item WHERE role_name = 'Solution Architect' AND platform_name = 'Marketing Cloud' ORDER BY si_id LIMIT 1").fetchone()[0]
    r = c.post(f"/api/revisions/{rev}/lines", headers=T, json={"si_id": si}); assert r.status_code == 201, r.text
    r = c.patch(f"/api/lines/{r.json()['line_id']}", headers=T, json={"adjusted_hours": 400, "adjustment_reason": "synthetic"}); assert r.status_code == 200, r.text
    r = c.post(f"/api/revisions/{rev}/calculate", headers=T); assert r.status_code == 200, r.text
    out["LIB"]["si_id"] = si; out["LIB"]["totals_2_0_0"] = (c.get(f"/api/revisions/{rev}", headers=T).json().get("full_estimate") or {}).get("totals")
json.dump(out, open(sys.argv[1], "w"), indent=1); print(json.dumps(out)[:700])
