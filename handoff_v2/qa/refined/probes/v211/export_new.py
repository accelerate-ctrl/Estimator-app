import io, json, sys, openpyxl
from fastapi.testclient import TestClient
from app.main import create_app
T = {"X-Dev-User": "release.estimator1@zennify.com"}; o = json.load(open(sys.argv[1]))
with TestClient(create_app()) as c:
    x = c.post(f"/api/revisions/{o['rev']}/export", headers=T); wb = openpyxl.load_workbook(io.BytesIO(c.get(x.json()["download_url"], headers=T).content))
    ws = wb["Scope"]; h = [x.value for x in ws[5]]
    print("Scope:", [(ws.cell(r, h.index("Scope Item") + 1).value) for r in range(6, 10)])
    lt = wb["Lines traced"]; print("Lines traced:", [lt.cell(r, 3).value for r in range(5, 9)])
    d = " ".join(str(x.value) for row in wb["Description"].iter_rows() for x in row if x.value); print("Description mentions NEW:", " NEW" in d or "'NEW'" in d)
    j = c.get(f"/api/revisions/{o['rev']}", headers=T).json(); print("check texts with NEW:", [x["text"][:160] for x in j.get("checks", []) if "NEW" in x["text"]])
