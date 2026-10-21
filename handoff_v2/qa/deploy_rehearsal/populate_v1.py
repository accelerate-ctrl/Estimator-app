"""Populate the rehearsal database the way Development holds it: version 1 estimates made through the
v1.37.0 API (its own code, as the API's database identity), with hours-only runs, a frozen revision,
an archived estimate, a cleared revision, an uncalculated one and an override. Run with the v1
worktree's backend on sys.path."""
import json, os, sys
sys.path.insert(0, os.path.join(sys.argv[1], "backend"))
from fastapi.testclient import TestClient
import psycopg
from psycopg.rows import dict_row
from app.main import create_app
from app import config

conn = psycopg.connect(config.conninfo(), row_factory=dict_row, autocommit=True)
print("connected as", conn.execute("SELECT session_user AS u").fetchone()["u"])
items = {p: [r["si_id"] for r in conn.execute("SELECT si_id FROM gsim.scope_item WHERE platform_name = %s ORDER BY si_id LIMIT 8", (p,))]
         for p in ("Financial Services Cloud", "MuleSoft", "Data Cloud", "Marketing Cloud", "Change Management", "Data Migration", "Agentforce")}
USERS = [{"X-Dev-User": f"dev.estimator{i}@zennify.com"} for i in (1, 2, 3)]
J = {"Content-Type": "application/json"}
out = {}
with TestClient(create_app()) as c:
    def make(name, owner, plan, settings=None, calculate=True):
        e = c.post("/api/estimates", headers={**owner, **J}, json={"estimate_name": name, "client_name": "Dev client"})
        assert e.status_code == 201, e.text
        e = e.json(); rev = e["revisions"][0]["revision_id"]; lines = []
        for si, tier, qty in plan:
            r = c.post(f"/api/revisions/{rev}/lines", headers={**owner, **J}, json={"si_id": si, "selected_complexity": tier, "quantity": qty})
            assert r.status_code == 201, r.text
            lines.append(r.json())
        if settings:
            r = c.put(f"/api/revisions/{rev}/settings", headers={**owner, **J}, json=settings)
            assert r.status_code == 200, r.text
        if calculate:
            r = c.post(f"/api/revisions/{rev}/calculate", headers=owner)
            assert r.status_code == 200, r.text
        out[name] = {"estimate_id": e["estimate_id"], "revision_id": rev}
        return e["estimate_id"], rev, lines

    fsc, ms, dc, mc, cm, dm, agf = (items[k] for k in items)
    make("Dev FSC onboarding", USERS[0], [(fsc[0], 2, 1), (fsc[1], 3, 1), (fsc[2], 2, 2), (ms[0], 2, 1), (cm[0], 2, 1)],
         {"overall_complexity": "Medium", "overall_size": "Medium", "risk_level": "Medium", "new_logo": False, "delivery_location": "Onshore"})
    make("Dev data platform", USERS[1], [(dc[0], 2, 1), (dc[1], 2, 1), (dc[2], 1, 1), (dm[0], 3, 1), (mc[0], 2, 1)],
         {"overall_complexity": "High", "overall_size": "Large", "risk_level": "High", "new_logo": True, "delivery_location": "Nearshore"})
    _, rev, lines = make("Dev agentic pilot", USERS[2], [(agf[0], 2, 1), (agf[1], 2, 1), (fsc[3], 1, 1)],
                         {"overall_complexity": "Low", "overall_size": "Small", "risk_level": "Low", "new_logo": False, "delivery_location": "Offshore"}, calculate=False)
    r = c.patch(f"/api/lines/{lines[0]['line_id']}", headers={**USERS[2], **J}, json={"adjusted_hours": 30, "adjustment_reason": "client capped the pilot"})
    assert r.status_code == 200, r.text
    assert c.post(f"/api/revisions/{rev}/calculate", headers=USERS[2]).status_code == 200
    # a frozen revision: revision 1 calculated, then revision 2 opened (1 is superseded), revision 2 calculated
    est, rev1, _ = make("Dev revised deal", USERS[0], [(fsc[4], 2, 1), (ms[1], 2, 2)], {"overall_complexity": "Medium", "overall_size": "Small", "risk_level": "Medium", "new_logo": False, "delivery_location": "Onshore"})
    r = c.post(f"/api/estimates/{est}/revisions", headers=USERS[0]); assert r.status_code == 201, r.text
    rev2 = r.json()["revision_id"]
    assert c.post(f"/api/revisions/{rev2}/calculate", headers=USERS[0]).status_code == 200
    out["Dev revised deal"]["revision_2"] = rev2
    # archived
    est, _, _ = make("Dev archived", USERS[1], [(mc[1], 2, 1)], {"overall_complexity": "Medium", "overall_size": "Small", "risk_level": "Low", "new_logo": False, "delivery_location": "Onshore"})
    assert c.post(f"/api/estimates/{est}/archive", headers=USERS[1]).status_code == 200
    # cleared: calculated, then every line removed (the run stays)
    _, rev, lines = make("Dev cleared", USERS[2], [(dc[3], 2, 1), (dc[4], 2, 1)], {"overall_complexity": "Medium", "overall_size": "Small", "risk_level": "Low", "new_logo": False, "delivery_location": "Onshore"})
    for l in lines:
        assert c.delete(f"/api/lines/{l['line_id']}", headers=USERS[2]).status_code in (200, 204)
    # never calculated
    make("Dev not calculated", USERS[0], [(fsc[5], 2, 1)], calculate=False)

print(json.dumps(out, indent=1))
print(json.dumps(conn.execute("""SELECT (SELECT count(*) FROM estimate.estimate) estimates, (SELECT count(*) FROM estimate.estimate_revision) revisions,
       (SELECT count(*) FROM estimate.estimate_line) lines, (SELECT count(*) FROM estimate.calculation_run) runs,
       (SELECT string_agg(DISTINCT rule_version, ',') FROM estimate.calculation_run) rule_versions,
       (SELECT string_agg(status || ':' || n, ',') FROM (SELECT status, count(*) n FROM estimate.estimate_revision GROUP BY 1) s) revision_status""").fetchone(), default=str))
