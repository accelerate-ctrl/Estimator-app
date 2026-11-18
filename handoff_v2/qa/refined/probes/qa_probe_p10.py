import json, os
from decimal import Decimal as D
import pytest
from conftest import TESTER, grant, make_estimate
from refined_estimates import PLATFORM, add_line, adjust, calculate
from test_v2_api import MARGIN_VIEWER, margin_viewer  # noqa
OUT = os.environ["QA_OUT"]
FSC = PLATFORM
CASES = {
 "E1_workbook": ({"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}, [(FSC, "Developer", 320), (FSC, "Consultant", 160)]),
 "E2_multi": ({"complexity": "Medium", "risk": "High", "new_logo": True, "location": "Nearshore"}, [(FSC, "Developer", 200), (FSC, "Consultant", 100), ("Experience Cloud", "Consultant", 60), ("MuleSoft", "Developer", 90), ("MuleSoft", "Consultant", 50), ("Change Management", "Change Management Consultant", 28), ("Data Migration", "Data Architect", 80), ("Marketing Cloud", "Solution Architect", 16)]),
 "E3_d12_caps": ({"complexity": "High", "risk": "Low", "new_logo": True, "location": "Offshore"}, [("Marketing Cloud", "Developer", 960), ("Marketing Cloud", "Solution Architect", 375), ("Data Cloud", "Architect", 100), ("Change Management", "Change Management Consultant", 2000), ("Data Migration", "Data Architect", 600)]),
 "E4_large": ({"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"}, [("Agentforce", "Developer", 1440), ("Data Cloud", "Developer", 1380), ("Data Cloud", "Consultant", 79)]),
 "E5_d12_scoped": ({"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}, [("Marketing Cloud", "Developer", 160), ("Marketing Cloud", "Solution Architect", 400)]),
 "E8_seven_platforms": ({"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"}, [(p, "Developer", 100) for p in ("Agentforce", "Data Cloud", "Experience Cloud", FSC, "Marketing Cloud", "Marketing Cloud Next", "Salesforce Personalization")]),
}
def export(client, rev, who, name):
    x = client.post(f"/api/revisions/{rev}/export", headers=who); assert x.status_code == 201, x.text
    f = client.get(x.json()["download_url"], headers=who); assert f.status_code == 200
    open(os.path.join(OUT, name + ".xlsx"), "wb").write(f.content)
    return x.json()
def dump(name, obj): json.dump(obj, open(os.path.join(OUT, name + ".json"), "w"), default=str, indent=1)
def build(client, name, settings, lines, who):
    est, rev = make_estimate(client, name=name, headers=who)
    for i, (p, role, h) in enumerate(lines): add_line(client, rev, f"Synthetic item {i+1}", role, h, platform=p, headers=who)
    return est, rev

def test_exports(client, conn, writer, margin_viewer):
    for name, (settings, lines) in CASES.items():
        for who, tag in ((TESTER, "plain"), (MARGIN_VIEWER, "mv")):
            est, rev = build(client, name, settings, lines, who)
            c = calculate(client, rev, headers=who, settings=settings); assert c.status_code == 200, c.text
            dump(f"{name}_{tag}", {"case": {"deal": {"complexity": settings["complexity"], "risk": settings["risk"], "newLogo": settings["new_logo"], "location": settings["location"]}, "lines": [{"platform": p, "role": r, "hours": h} for p, r, h in lines]}, "full_estimate": c.json()["full_estimate"]})
            export(client, rev, who, f"{name}_{tag}")
    # adjusted, ticked, library lines adjusted
    for who, tag in ((TESTER, "plain"), (MARGIN_VIEWER, "mv")):
        settings, lines = CASES["E1_workbook"]
        est, rev = build(client, "E6_adjusted", settings, lines, who); calculate(client, rev, headers=who, settings=settings)
        P = lambda **b: client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=who, json=b)
        assert P(row_key="pm", hours=30, scope="row").status_code == 200; P(row_key="qa", hours=0, scope="week", week_no=5); P(row_key="qa", hours=12.5, scope="week", week_no=2); P(row_key="td", hours=0, scope="row")
        client.put(f"/api/revisions/{rev}/settings", headers=who, json={"include_contingency": True})
        g = client.get(f"/api/revisions/{rev}", headers=who).json()
        dump(f"E6_adjusted_{tag}", {"case": {"deal": {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}, "lines": [{"platform": p, "role": r, "hours": h} for p, r, h in lines]}, "full_estimate": g["full_estimate"]})
        export(client, rev, who, f"E6_adjusted_{tag}")
    # not calculated; failing a gate
    est, rev = build(client, "E7_saved_only", *CASES["E1_workbook"], TESTER); print("\nQA> saved only:", export(client, rev, TESTER, "E7_saved_only_plain").get("calculated"))
    est, rev = build(client, "E9_gate", *CASES["E1_workbook"], TESTER); calculate(client, rev, settings=CASES["E1_workbook"][0])
    conn.execute("UPDATE estimate.estimate_line SET snap_role='' WHERE revision_id=%s AND line_no=2", (rev,)); print("\nQA> gate failing:", export(client, rev, TESTER, "E9_gate_plain").get("calculated"))
    # library lines, one adjusted with and one without a reason
    est, rev = make_estimate(client, name="E10_library")
    si = conn.execute("SELECT si_id FROM gsim.scope_item WHERE lifecycle_status='PUBLISHED' AND role_name IN ('Developer','Consultant') AND level_2_hours >= 16 ORDER BY si_id LIMIT 3").fetchall()
    ids = []
    for s in si:
        j = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": s["si_id"]}).json(); ids.append(j.get("line_id") or j["lines"][-1]["line_id"])
    client.patch(f"/api/lines/{ids[0]}", headers=TESTER, json={"adjusted_hours": 77}); client.patch(f"/api/lines/{ids[1]}", headers=TESTER, json={"quantity": 2.5, "selected_complexity": 3})
    c = calculate(client, rev, settings={"complexity": "Low", "risk": "High", "new_logo": False, "location": "Onshore"}); assert c.status_code == 200, c.text
    dump("E10_library_plain", {"full_estimate": c.json()["full_estimate"]}); export(client, rev, TESTER, "E10_library_plain")
    import inspect, app.modules.exports as ex
    print("\nQA> openpyxl still imported by exports.py:", "openpyxl" in inspect.getsource(ex), "| workbook builders left in exports.py:", [n for n in dir(ex) if "workbook" in n.lower() or n.startswith("_build")])
