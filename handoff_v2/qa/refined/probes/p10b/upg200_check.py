"""Upgrade probe, step 2: run on the new release after the gate-job steps, PYTHONPATH=<its backend>. The window, then the publish (RUNBOOK 2b steps 2 to 8)."""
import sys, json, io, psycopg, openpyxl
from fastapi.testclient import TestClient
from app.main import create_app
from app import config
T = {"X-Dev-User": "tester@zennify.com"}; A = {"X-Dev-User": "qa.admin@zennify.com"}
S4 = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}
o = json.load(open(sys.argv[1])); con = psycopg.connect(config.conninfo(), autocommit=True)
con.execute("INSERT INTO auth.app_user (user_id, email) VALUES (%s, %s) ON CONFLICT (user_id) DO NOTHING", (A["X-Dev-User"],) * 2)
con.execute("INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s, 'ADMIN', 'qa probe') ON CONFLICT DO NOTHING", (A["X-Dev-User"],))
runs = lambda: con.execute("SELECT count(*) FROM estimate.calculation_run").fetchone()[0]
def summary_of(c, rev):
    x = c.post(f"/api/revisions/{rev}/export", headers=T)
    if x.status_code != 201: return f"export {x.status_code} {x.text[:150]}"
    wb = openpyxl.load_workbook(io.BytesIO(c.get(x.json()["download_url"], headers=T).content), data_only=True); ws = wb["Summary"]
    d = {str(ws.cell(r, 1).value): ws.cell(r, 2).value for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value}
    return {"calculated": x.json().get("calculated"), "withdrawn": x.json().get("full_estimate_withdrawn"), "sheets": len(wb.sheetnames), "Revenue": d.get("Revenue"), "Staffed hours": d.get("Staffed hours"), "Not produced": str(d.get("Not produced"))[:160]}
with TestClient(create_app()) as c:
    print("healthz", c.get("/api/healthz").json())
    n0 = runs(); print("== the window")
    lst = c.get("/api/estimates", headers=T).json(); lst = lst if isinstance(lst, list) else lst.get("estimates", lst.get("items", []))
    print("My Estimates:", [(e.get("estimate_name"), {k: v for k, v in e.items() if k in ("revenue", "saved_estimate", "price", "full_estimate_withdrawn", "revenue_with_contingency", "total_weeks")}) for e in lst])
    for k in ("H7", "E1", "NEVER"):
        rev = o[k]["rev"]; j = c.get(f"/api/revisions/{rev}", headers=T).json()
        print(k, "| full_estimate shown:", bool(j.get("full_estimate")), "| withdrawn:", json.dumps(j.get("full_estimate_withdrawn"))[:260])
        r = c.post(f"/api/revisions/{rev}/calculate", headers=T, json=S4); print("   calculate", r.status_code, (r.json().get("detail") or {}).get("code"), str((r.json().get("detail") or {}).get("rule"))[:230])
        r = c.post(f"/api/revisions/{rev}/try", headers=T, json=S4); print("   try", r.status_code, (r.json().get("detail") or {}).get("code") if r.status_code != 200 else r.text[:100])
        print("   export:", summary_of(c, rev))
    print("runs written in the window:", runs() - n0)
    print("== steps 3 to 5")
    r = c.post("/api/admin/estimating/rules/draft", headers=A); d = r.json().get("draft", {}); print("draft", r.status_code, "| labels in draft:", "solutionArchitectScopeLabels" in d.get("params", {}).get("staffing", {}), "| failures:", d.get("failures"), "| changes:", json.dumps(d.get("changes") or r.json().get("changes"))[:300])
    r = c.post("/api/admin/estimating/rules/draft/publish", headers=A, json={"change_note": "x"}); print("publish before the bands:", r.status_code, (r.json().get("detail") or {}).get("code"))
    p = d["params"]; p["ratioRoles"]["bands"] = [10, 20, 40]
    r = c.put("/api/admin/estimating/rules/draft", headers=A, json={"params": p}); dd = r.json().get("draft", {}); print("save draft", r.status_code, "failures:", dd.get("failures"), "| changes:", json.dumps(dd.get("changes") or r.json().get("changes"))[:400])
    r = c.post("/api/admin/estimating/rules/draft/impact", headers=A); imp = r.json(); print("impact", r.status_code, {k: v for k, v in imp.items() if k.startswith(("recalc", "skipped"))}, "| runs written:", runs() - n0)
    r = c.post("/api/admin/estimating/rules/draft/publish", headers=A, json={"change_note": "Release 2.1.0: QA probe"}); pub = r.json(); print("publish", r.status_code, {k: v for k, v in pub.items() if k in ("version", "previous") or k.startswith(("recalc", "skipped"))}, [(g.get("estimate_name"), g.get("failing")) for g in pub.get("gate_failures", [])])
    print("== steps 6 to 8")
    for k in ("H7", "E1", "NEVER"):
        rev = o[k]["rev"]; j = c.get(f"/api/revisions/{rev}", headers=T).json(); fe = j.get("full_estimate") or {}
        print(k, "| rule", fe.get("rule_version"), "| totals", {x: (fe.get("totals") or {}).get(x) for x in ("staffed_hours", "revenue", "revenue_with_contingency")}, "| shared:", [(r2["row_key"], r2["weekly_hours"][0] or max(r2["weekly_hours"])) for r2 in fe.get("rows", []) if r2["row_key"] in ("pm", "ba", "qa") or r2["row_key"].startswith("sa")],
              "| checks:", len(j.get("checks") or []), [x["code"] for x in (j.get("checks") or []) if not x["ok"]], "| withdrawn:", j.get("full_estimate_withdrawn"), "| was:", o[k]["totals_2_0_0"] and (o[k]["totals_2_0_0"]["staffed_hours"], o[k]["totals_2_0_0"]["revenue"]))
        if k == "NEVER": r = c.post(f"/api/revisions/{rev}/calculate", headers=T, json=S4); print("   calculate works again:", r.status_code)
    print("   export H7:", summary_of(c, o["H7"]["rev"]))
    con2 = c.get("/api/admin/estimating/rules", headers=A).json(); print("console:", {k: v for k, v in con2.items() if "outdated" in k or "older" in k or k in ("active_version",)}, str({k: (v if not isinstance(v, (dict, list)) else "...") for k, v in con2.items()})[:400])
    print("run counts by rule/trigger:", con.execute("SELECT rule_version, triggered_by, count(*) FROM estimate.calculation_run GROUP BY 1,2 ORDER BY 1,2").fetchall())
