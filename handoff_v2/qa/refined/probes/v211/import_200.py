"""On release 2.0.0 (PYTHONPATH=<its backend>): import a worksheet whose new-scope rows carry only "NEW" in the item column,
as Development's estimate did, then calculate. Writes {est, rev} to argv[1]."""
import io, json, sys
import openpyxl
from fastapi.testclient import TestClient
from app.main import create_app
T = {"X-Dev-User": "release.estimator1@zennify.com"}
HEADER = ["Platform", "Scope Item", "Role", "Level", "Estimating Factor", "Quantity", "Total Hours", "Assumptions", "Story Name"]
ROWS = [("Financial Services Cloud", "NEW", "Developer", "", "", 1, 200, "", "Loan origination flow"),
        ("Financial Services Cloud", "NEW", "Consultant", "", "", 1, 100, "", "Branch configuration"),
        ("Financial Services Cloud", "NEW", "Developer", "", "", 1, 40, "", ""),
        ("Marketing Cloud", "NEW", "Solution Architect", "", "", 1, 16, "", "Journey design")]
wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Scope Definition"; ws.append(HEADER)
for r in ROWS: ws.append(list(r))
b = io.BytesIO(); wb.save(b)
with TestClient(create_app()) as c:
    e = c.post("/api/estimates", headers=T, json={"estimate_name": "SDW with NEW rows", "client_name": "Synthetic"}).json(); rev = e["revisions"][0]["revision_id"]
    r = c.post(f"/api/revisions/{rev}/imports", headers=T, files={"file": ("sdw.xlsx", b.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}); assert r.status_code == 201, r.text
    assert c.put(f"/api/revisions/{rev}/settings", headers=T, json={"overall_complexity": "Medium", "risk_level": "Medium", "new_logo": False, "delivery_location": "Onshore"}).status_code == 200
    cal = c.post(f"/api/revisions/{rev}/calculate", headers=T)
    lines = c.get(f"/api/revisions/{rev}", headers=T).json()["lines"]
    print("2.0.0 import:", [(l["snap_template_name"], l.get("story_name"), l["snap_role"]) for l in lines], "| calculate", cal.status_code)
    json.dump({"est": e["estimate_id"], "rev": rev}, open(sys.argv[1], "w"))
