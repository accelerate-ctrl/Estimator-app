"""After the rehearsal's gate and backfill: the version 2 API reads every backfilled estimate as a
current full estimate, its figures equal the independent workbook transcription on the stored
lines, and the owner's own recalculation reproduces the backfilled run exactly."""
import os, sys
from decimal import Decimal as D
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "backend"))
sys.path.insert(0, os.path.join(REPO, "handoff_v2", "qa", "edge_cases"))
import psycopg
from psycopg.rows import dict_row
from fastapi.testclient import TestClient
from app import config
from app.main import create_app
from workbook_rules import run as independent

conn = psycopg.connect(config.conninfo(), row_factory=dict_row, autocommit=True)
P = conn.execute("SELECT params FROM estimate.calculation_rule_version WHERE is_active").fetchone()["params"]
card = conn.execute("SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active").fetchone()["rate_card_version"]
RATES = {r["staffing_role"]: {"bill": float(r["bill_rate"]), "cost": float(r["cost_rate"])} for r in conn.execute("SELECT * FROM estimate.rate_card_rate WHERE rate_card_version = %s", (card,))}
rows = conn.execute("""SELECT e.estimate_name, e.owner_user_id, r.revision_id, c.run_id, cr.* FROM analytics.v_estimate_basis b JOIN estimate.estimate e USING (estimate_id)
                         JOIN estimate.estimate_revision r ON r.revision_id = b.revision_id JOIN estimate.calculation_run c ON c.run_id = b.run_id
                         JOIN estimate.calculation_result cr ON cr.run_id = c.run_id ORDER BY e.estimate_name""").fetchall()
ok = True
with TestClient(create_app()) as client:
    for r in rows:
        owner = {"X-Dev-User": r["owner_user_id"]}
        lines = conn.execute("SELECT line_id, line_no, snap_platform, snap_role, estimate.line_resolved_hours(l) AS h FROM estimate.estimate_line l WHERE revision_id = %s ORDER BY line_no", (r["revision_id"],)).fetchall()
        ind = independent([{"id": str(l["line_id"]), "line_no": l["line_no"], "platform": l["snap_platform"], "role": l["snap_role"], "hours": float(l["h"])} for l in lines],
                          {"complexity": r["calc_complexity"], "risk": r["calc_risk_level"], "newLogo": r["calc_new_logo"], "location": r["calc_delivery_location"]}, P, RATES)
        same_ind = (r["total_weeks"] == ind["derived"]["totalWeeks"] and D(r["allocated_hours"]) == D(str(ind["totals"]["staffedHours"]))
                    and D(r["revenue_with_contingency"]) == D(str(ind["totals"]["revenueWithContingency"])) and D(r["cost"]) == D(str(ind["totals"]["cost"])))
        pay = client.get(f"/api/revisions/{r['revision_id']}", headers=owner).json()
        fe = pay.get("full_estimate") or {}
        api_ok = fe.get("derived", {}).get("total_weeks") == r["total_weeks"] and pay.get("rules_outdated") is False and pay.get("rate_card_outdated") is False and "cost_rate" not in str(pay)
        again = client.post(f"/api/revisions/{r['revision_id']}/calculate", headers=owner)
        new = conn.execute("SELECT c.input_hash, cr.revenue_with_contingency, cr.allocated_hours, cr.total_weeks FROM estimate.calculation_run c JOIN estimate.calculation_result cr USING (run_id) WHERE c.revision_id = %s ORDER BY c.run_at DESC, c.run_id DESC LIMIT 1", (r["revision_id"],)).fetchone()
        old_hash = conn.execute("SELECT input_hash FROM estimate.calculation_run WHERE run_id = %s", (r["run_id"],)).fetchone()["input_hash"]
        recalc_ok = again.status_code == 200 and new["input_hash"] == old_hash and (new["revenue_with_contingency"], new["allocated_hours"], new["total_weeks"]) == (r["revenue_with_contingency"], r["allocated_hours"], r["total_weeks"])
        print(f"{'ok  ' if same_ind and api_ok and recalc_ok else 'FAIL'} {r['estimate_name']:<20} {r['total_weeks']:>3} wk {r['allocated_hours']:>8} h  ${r['revenue_with_contingency']:>11}  "
              f"independent={same_ind} api={api_ok} owner-recalc-identical={recalc_ok}")
        ok &= same_ind and api_ok and recalc_ok
    # the list: the estimator sees hours and price, nothing flagged as on older rules
    lst = client.get("/api/estimates", headers={"X-Dev-User": "dev.estimator1@zennify.com"}).json()
    items = lst if isinstance(lst, list) else lst.get("estimates", lst.get("items", []))
    print("My estimates (dev.estimator1):", [(i.get("estimate_name"), i.get("rules_outdated"), str(i.get("revenue_with_contingency"))) for i in items])
print("ALL OK" if ok else "DIFFERENCES")
