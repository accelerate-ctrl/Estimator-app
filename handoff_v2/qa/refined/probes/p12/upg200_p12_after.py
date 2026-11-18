"""Upgrade probe for P12, step 3: on the new release, after `make migrate` (0026, 0027, 0028), the gate-job steps and
upg200_check.py (the publish). PYTHONPATH=<its backend>. The 2.0.0 library line has chosen_role NULL; choosing Developer
on it gives hand-worked H11; choosing back gives H13; the library item is untouched.

    python upg200_p12_after.py <upg200.json written by upg200_seed_p12.py>
"""
import sys, json, psycopg
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app
from app import config
REPO = Path(__file__).resolve().parents[5] if len(Path(__file__).resolve().parents) > 5 else Path(".")
T = {"X-Dev-User": "tester@zennify.com"}; S4 = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}
o = json.load(open(sys.argv[1]))["LIB"]; con = psycopg.connect(config.conninfo(), autocommit=True)
H = {c["id"]: c["expected"] for c in json.loads((Path(config.__file__).resolve().parents[2] / "handoff_v2/qa/refined/hand_worked_cases.json").read_text())}
cs = lambda: con.execute("SELECT md5(string_agg(row_to_json(s)::text, '|' ORDER BY si_id)) FROM gsim.scope_item s").fetchone()[0]
before = cs()
print("0028 applied:", con.execute("SELECT count(*) FROM public.schema_migrations WHERE filename LIKE '0028%'").fetchone()[0])
print("existing lines' chosen_role:", con.execute("SELECT chosen_role, count(*) FROM estimate.estimate_line GROUP BY 1").fetchall())
with TestClient(create_app()) as c:
    rev = o["rev"]; lines = c.get(f"/api/revisions/{rev}", headers=T).json()["lines"]; lib = next(l for l in lines if l.get("si_id"))
    def run(role, case):
        r = c.patch(f"/api/lines/{lib['line_id']}", headers=T, json={"role": role}); cal = c.post(f"/api/revisions/{rev}/calculate", headers=T, json=S4)
        t = (c.get(f"/api/revisions/{rev}", headers=T).json().get("full_estimate") or {}).get("totals") or {}; e = H[case]["totals"]
        ok = cal.status_code == 200 and (t.get("staffed_hours"), t.get("revenue")) == (e["staffedHours"], e["revenue"])
        print(f"  {'PASS' if ok else 'FAIL'}  role {role} -> PATCH {r.status_code}, calculate {cal.status_code}: {t.get('staffed_hours')} h, {t.get('revenue')} (hand-worked {case}: {e['staffedHours']} h, {e['revenue']})")
    print("2.0.0 figures of LIB (D12):", o.get("totals_2_0_0") and (o["totals_2_0_0"]["staffed_hours"], o["totals_2_0_0"]["revenue"]))
    run("Developer", "H11"); run("Consultant", "H12"); run("Solution Architect", "H13")
print("gsim.scope_item unchanged:", cs() == before)
