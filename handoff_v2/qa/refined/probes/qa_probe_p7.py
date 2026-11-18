import io, json, os
os.environ.setdefault("ESTIMATOR_SESSION_SECRET", "test-secret-for-signing-only")
from decimal import Decimal as D
import openpyxl, pytest
from conftest import TESTER, grant, make_estimate
from refined_estimates import PLATFORM, SETTINGS, WORKED, add_line, adjust, calculate, raw_line, worked_estimate, rows_by_key
from test_v2_api import MARGIN_VIEWER, margin_viewer  # noqa
from test_v2_publish import ADMIN, admin, draft_with  # noqa
from test_mcp import bearer, rpc
OUT = ("estimate.calculation_run", "estimate.calculation_result", "estimate.phase_allocation", "estimate.staffing_row", "estimate.role_allocation", "estimate.line_allocation", "estimate.staffing_adjustment", "audit.audit_event", "insight.estimate_event")
def counts(conn): return {t: conn.execute(f"SELECT count(*) n FROM {t}").fetchone()["n"] for t in OUT}
def say(*a): print("\nQA>", *a)
def _keys(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield f"{prefix}{k}"; yield from _keys(v, f"{prefix}{k}.")
    elif isinstance(node, list):
        for v in node: yield from _keys(v, prefix)
def cost_keys(node): return sorted({k for k in _keys(node) if "cost" in k.lower()})
def lst(client, who=TESTER): return {x["estimate_name"]: x for x in client.get("/api/estimates", headers=who).json()["estimates"]}
PUT = lambda client, rev, who=TESTER, **b: client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=who, json=b)

def test_recheck_earlier_findings(client, conn, writer, admin):
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    # B1
    e, r = worked_estimate(client, "b1"); calculate(client, r)
    conn.execute("UPDATE estimate.estimate_line SET snap_role='Tester' WHERE revision_id=%s AND line_no=2", (r,))
    g = client.get(f"/api/revisions/{r}", headers=TESTER).json(); row = lst(client)["b1"]
    say("B1 revision: full_estimate", "None" if g["full_estimate"] is None else "SERVED", "| withdrawn", g.get("full_estimate_withdrawn"), "| S1 latest_run:", {k: (g.get("latest_run") or {}).get(k) for k in ("total_weeks",)}, "overall_size", g.get("overall_size"))
    say("B1 list row:", {k: v for k, v in row.items() if k not in ("estimate_id", "latest_revision_id", "created_at", "updated_at", "owner_user_id", "client_name")})
    x = client.post(f"/api/revisions/{r}/export", headers=TESTER); f = client.get(x.json()["download_url"], headers=TESTER)
    say("B1 export: calculated", x.json().get("calculated"), "sheets", openpyxl.load_workbook(io.BytesIO(f.content)).sheetnames)
    # N3
    e, r = worked_estimate(client, "n3"); c = client.post(f"/api/revisions/{r}/calculate", headers=TESTER, json={"complexity": "High", "risk": "Low", "new_logo": True})
    say("N3 three settings:", c.status_code, "stored after refusal:", conn.execute("SELECT overall_complexity, risk_level, new_logo, delivery_location FROM estimate.estimate_revision WHERE revision_id=%s", (r,)).fetchone(), "| detail keys", sorted(c.json()["detail"]))
    # S2
    e, r = worked_estimate(client, "s2"); calculate(client, r); adjust(conn, r, "td", list(range(1, 20)), 0); c = calculate(client, r).json()
    fr = c["full_estimate"]["fact_record"]; say("S2 zeroed td: entry in fact_record.rows:", [x for x in fr["rows"] if x["key"] == "td"][:1] and {k: ([x for x in fr["rows"] if x["key"] == "td"][0].get(k)) for k in ("branch", "adjusted_out", "inputs")}, "| row in plan:", "td" in rows_by_key(c["full_estimate"]))
    # N4
    try:
        with conn.transaction(): conn.execute("INSERT INTO estimate.staffing_adjustment (revision_id,row_key,week_no,hours,adjusted_by) VALUES (%s,'',1,1,'t')", (r,)); say("N4 empty row_key: accepted")
    except Exception as ex: say("N4 empty row_key:", type(ex).__name__, str(ex)[:90])
    import sys; sys.path.insert(0, "../db"); import check_validation as cv
    good = "NOTICE:  PASS(1) x\nNOTICE:  PASS(2) y\nNOTICE:  PASS(3) z\nNOTICE:  ACCEPTED(4) ok\n"
    say("N4 NOTACCEPTED(4):", cv.section_b_problems(good.replace("ACCEPTED(4)", "NOTACCEPTED(4)")) and "fails" or "passes", "| good:", cv.section_b_problems(good) and "fails" or "passes")
    # B2 the export of a revision withdrawn with unchanged lines
    e9, r9 = worked_estimate(client, "architect line"); add_line(client, r9, "Synthetic architecture", "Architect", 60); calculate(client, r9)
    assert draft_with(client, ADMIN, **{"staffing.solutionArchitectScopeLabels": ["Solution Architect"]}).status_code == 200
    pub = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "QA probe"}); assert pub.status_code == 200, pub.text
    g = client.get(f"/api/revisions/{r9}", headers=TESTER).json()
    x = client.post(f"/api/revisions/{r9}/export", headers=TESTER); f = client.get(x.json()["download_url"], headers=TESTER); wb = openpyxl.load_workbook(io.BytesIO(f.content))
    hits = {n: [str(c.value) for row in wb[n].iter_rows(max_row=60) for c in row if c.value is not None and any(s in str(c.value).lower() for s in ("revenue", "staffed hours", "total weeks", "contingency", "withdrawn", "complete"))][:5] for n in wb.sheetnames}
    say("B2 revision: full_estimate", "None" if g["full_estimate"] is None else "SERVED", (g.get("full_estimate_withdrawn") or {}).get("code"), "| S1 latest_run.total_weeks", (g.get("latest_run") or {}).get("total_weeks"), "overall_size", g.get("overall_size"), "| export calculated:", x.json().get("calculated"), "sheets", wb.sheetnames, hits)
    say("B2 list row:", {k: v for k, v in lst(client)["architect line"].items() if k in ("price", "revenue", "revenue_with_contingency", "full_estimate_withdrawn", "state", "to_complete")})

def test_routes(client, conn, writer, margin_viewer):
    e, r = worked_estimate(client, "routes"); base = calculate(client, r).json(); runs = lambda: conn.execute("SELECT count(*) n FROM estimate.calculation_run WHERE revision_id=%s", (r,)).fetchone()["n"]
    cells = lambda: [(a["row_key"], a["week_no"], float(a["hours"])) for a in conn.execute("SELECT row_key, week_no, hours FROM estimate.staffing_adjustment WHERE revision_id=%s ORDER BY 1,2", (r,)).fetchall()]
    def go(label, **b):
        n = runs(); x = PUT(client, r, **b); j = x.json()
        if x.status_code == 200:
            row = rows_by_key(j["full_estimate"]).get(b["row_key"])
            say(label, "-> 200 changed", j.get("changed"), "| new run:", runs() - n, "| row weekly:", row["weekly_hours"] if row else "ROW GONE", "| staffed", j["full_estimate"]["totals"]["staffed_hours"], "| cells for row:", len([c for c in cells() if c[0] == b["row_key"]]))
        else: say(label, "->", x.status_code, j["detail"].get("code"), str(j["detail"].get("rule", j["detail"]))[:150])
        client.delete(f"/api/revisions/{r}/staffing-adjustments", headers=TESTER)
    go("row qa (rules staff weeks 5-19)", row_key="qa", hours=30, scope="row")
    go("row pm", row_key="pm", hours=10, scope="row")
    for ph in ("pre", "disc", "s0", "build", "uat", "train", "golive", "post", "after_build"): go(f"phase {ph} pm", row_key="pm", hours=5, scope="phase", phase=ph)
    go("phase build on qa", row_key="qa", hours=7, scope="phase", phase="build"); go("phase pre on qa (rules: empty there)", row_key="qa", hours=7, scope="phase", phase="pre")
    go("weeks 3-6 pm", row_key="pm", hours=12, scope="weeks", from_week=3, to_week=6); go("week 2 on qa (rules: empty)", row_key="qa", hours=8, scope="week", week_no=2)
    go("week 19", row_key="pm", hours=0, scope="week", week_no=19)
    go("unknown row", row_key="sa|Nope", hours=5, scope="row"); go("week 20", row_key="pm", hours=5, scope="week", week_no=20); go("week 0", row_key="pm", hours=5, scope="week", week_no=0)
    go("weeks 6-3", row_key="pm", hours=5, scope="weeks", from_week=6, to_week=3); go("negative", row_key="pm", hours=-1, scope="week", week_no=1); go("bad phase", row_key="pm", hours=1, scope="phase", phase="hypercare")
    go("no scope fields", row_key="pm", hours=1, scope="weeks"); go("hours 45 above max", row_key="pm", hours=45, scope="week", week_no=1); go("hours 5.005", row_key="pm", hours=5.005, scope="week", week_no=1)
    # the rule's figure removes the adjustment
    PUT(client, r, row_key="pm", hours=10, scope="week", week_no=1); n = runs(); x = PUT(client, r, row_key="pm", hours=20, scope="week", week_no=1)
    say("set week 1 back to the rule's 20: cells", cells(), "changed", x.json().get("changed"), "new run", runs() - n, "| totals back to rule:", x.json()["full_estimate"]["totals"] == base["full_estimate"]["totals"], "| adjustments:", x.json()["full_estimate"]["adjustments"])
    n = runs(); x = PUT(client, r, row_key="pm", hours=20, scope="week", week_no=1); say("no-op (already the rule's): changed", x.json().get("changed"), "new run", runs() - n)
    # zero a whole row then bring one week back
    PUT(client, r, row_key="td", hours=0, scope="row"); x = PUT(client, r, row_key="td", hours=5, scope="week", week_no=3)
    say("row td zeroed then week 3 = rule's 5:", x.status_code, "td weekly", (rows_by_key(x.json()["full_estimate"]).get("td") or {}).get("weekly_hours"), "| scope=row on a zeroed row sets which weeks: (next line)")
    x = PUT(client, r, row_key="td", hours=7, scope="row"); say("  ", (rows_by_key(x.json()["full_estimate"]).get("td") or {}).get("weekly_hours"))
    L = client.get(f"/api/revisions/{r}/staffing-adjustments", headers=TESTER).json(); say("GET list keys", sorted(L), "rows", len(L["rows"]), "adjustments", len(L["adjustments"]), "cost keys", cost_keys(L))
    # delete scopes
    PUT(client, r, row_key="pm", hours=1, scope="row"); 
    for q in ("row_key=pm&week_no=1", "row_key=pm&from_week=2&to_week=4", "week_no=3", "row_key=pm&from_week=2", "row_key=td", ""):
        n = runs(); x = client.delete(f"/api/revisions/{r}/staffing-adjustments?{q}", headers=TESTER); say("DELETE", q or "(all)", "->", x.status_code, x.json().get("cleared", x.json().get("detail", {}).get("code") if isinstance(x.json().get("detail"), dict) else ""), "new run", runs() - n, "cells left", len(cells()))
    # frozen
    PUT(client, r, row_key="pm", hours=1, scope="week", week_no=1)
    r2 = client.post(f"/api/estimates/{e}/revisions", headers=TESTER).json()["revision_id"]
    say("frozen (superseded) revision: PUT", PUT(client, r, row_key="pm", hours=3, scope="week", week_no=2).status_code, "DELETE", client.delete(f"/api/revisions/{r}/staffing-adjustments", headers=TESTER).status_code,
        "preview", client.post(f"/api/revisions/{r}/staffing-adjustments/preview", headers=TESTER, json={"adjustments": []}).status_code,
        "| adjustments copied to the new revision:", conn.execute("SELECT count(*) n FROM estimate.staffing_adjustment WHERE revision_id=%s", (r2,)).fetchone()["n"])
    say("someone else's revision: PUT", PUT(client, r2, who=MARGIN_VIEWER, row_key="pm", hours=3, scope="week", week_no=2).status_code)

def test_preview(client, conn, writer, margin_viewer):
    for who, name in ((TESTER, "plain"), (MARGIN_VIEWER, "margin viewer")):
        e, r = worked_estimate(client, "preview " + name, headers=who); calculate(client, r, headers=who); PUT(client, r, who=who, row_key="ba", hours=15, scope="week", week_no=4)
        prop = [{"row_key": "pm", "week_no": w, "hours": 10} for w in (1, 2, 3)] + [{"row_key": "qa", "week_no": 5, "hours": 45}, {"row_key": "td", "week_no": 7, "hours": 0}, {"row_key": "ba", "week_no": 4, "hours": 20}]
        before = counts(conn); p = client.post(f"/api/revisions/{r}/staffing-adjustments/preview", headers=who, json={"adjustments": prop}); same = counts(conn) == before; pj = p.json()
        for c in prop: x = PUT(client, r, who=who, row_key=c["row_key"], hours=c["hours"], scope="week", week_no=c["week_no"])
        saved = x.json()["full_estimate"]
        say(name, "preview", p.status_code, "wrote nothing:", same, "| keys", sorted(pj), "| totals", pj["totals"], "| saved totals", saved["totals"], "| EQUAL:", pj["totals"] == saved["totals"],
            "| rows equal:", {r_["row_key"]: (r_["hours"], r_["revenue"]) for r_ in pj["rows"]} == {r_["row_key"]: (r_["hours"], r_["revenue"]) for r_ in saved["rows"]}, "| cost keys in preview:", cost_keys(pj), "| difference", pj["difference"], "checks", [c["code"] for c in pj["checks"]], "cells", pj["cells"])
    bad = client.post(f"/api/revisions/{r}/staffing-adjustments/preview", headers=MARGIN_VIEWER, json={"adjustments": [{"row_key": "nope", "week_no": 1, "hours": 1}]}); say("preview unknown row:", bad.status_code, "week 99:", client.post(f"/api/revisions/{r}/staffing-adjustments/preview", headers=MARGIN_VIEWER, json={"adjustments": [{"row_key": "pm", "week_no": 99, "hours": 1}]}).status_code)

def test_tick_and_my_estimates(client, conn, writer, admin):
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    show = lambda row: {k: v for k, v in row.items() if k not in ("estimate_id", "latest_revision_id", "created_at", "updated_at", "owner_user_id", "client_name", "estimate_name", "status", "latest_revision_no")}
    e, r = worked_estimate(client, "as the rules"); c = calculate(client, r).json(); n = conn.execute("SELECT count(*) n FROM estimate.calculation_run WHERE revision_id=%s", (r,)).fetchone()["n"]
    e2, r2 = worked_estimate(client, "ticked"); calculate(client, r2)
    t = client.put(f"/api/revisions/{r2}/settings", headers=TESTER, json={"include_contingency": True})
    g = client.get(f"/api/revisions/{r2}", headers=TESTER).json()
    say("tick: PUT", t.status_code, t.json(), "| new runs:", conn.execute("SELECT count(*) n FROM estimate.calculation_run WHERE revision_id=%s", (r2,)).fetchone()["n"] - 1, "| stale after tick:", g["full_estimate"]["stale"], "calculation_stale", g.get("calculation_stale"), "| fe.include_contingency", g["full_estimate"]["include_contingency"], "| status", g["status"])
    e3, r3 = worked_estimate(client, "adjusted"); calculate(client, r3); PUT(client, r3, row_key="pm", hours=10, scope="week", week_no=1)
    e4, r4 = worked_estimate(client, "failing a gate"); calculate(client, r4); conn.execute("UPDATE estimate.estimate_line SET snap_role='' WHERE revision_id=%s AND line_no=2", (r4,))
    e5, r5 = worked_estimate(client, "never calculated")
    e6, r6 = worked_estimate(client, "frozen ticked"); calculate(client, r6); client.put(f"/api/revisions/{r6}/settings", headers=TESTER, json={"include_contingency": True}); r6b = client.post(f"/api/estimates/{e6}/revisions", headers=TESTER).json()["revision_id"]
    say("tick on a frozen revision:", client.put(f"/api/revisions/{r6}/settings", headers=TESTER, json={"include_contingency": False}).status_code, "| new revision inherits tick:", conn.execute("SELECT include_contingency FROM estimate.estimate_revision WHERE revision_id=%s", (r6b,)).fetchone())
    L = lst(client)
    for nm in ("as the rules", "ticked", "adjusted", "failing a gate", "never calculated", "frozen ticked"): say("LIST", nm, show(L[nm]))
    # superseded rules: publish, with one revision that then fails
    e7, r7 = worked_estimate(client, "superseded rules"); add_line(client, r7, "Synthetic architecture", "Architect", 60); calculate(client, r7)
    assert draft_with(client, ADMIN, **{"staffing.solutionArchitectScopeLabels": ["Solution Architect"]}).status_code == 200
    assert client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "QA"}).status_code == 200
    L = lst(client)
    for nm in ("superseded rules", "as the rules", "ticked", "adjusted"): say("LIST after publish", nm, show(L[nm]))

def test_visibility_and_connector(client, conn, writer, margin_viewer):
    e, r = worked_estimate(client, "vis"); calculate(client, r); x = PUT(client, r, row_key="pm", hours=10, scope="week", week_no=1).json()
    g = client.get(f"/api/revisions/{r}", headers=TESTER).json(); L = client.get(f"/api/revisions/{r}/staffing-adjustments", headers=TESTER).json()
    p = client.post(f"/api/revisions/{r}/staffing-adjustments/preview", headers=TESTER, json={"adjustments": [{"row_key": "qa", "week_no": 6, "hours": 1}]}).json()
    d = client.delete(f"/api/revisions/{r}/staffing-adjustments?row_key=pm&week_no=1", headers=TESTER).json()
    say("plain estimator cost keys: PUT", cost_keys(x), "| GET revision", cost_keys(g), "| list adj", cost_keys(L), "| preview", cost_keys(p), "| DELETE", cost_keys(d), "| My Estimates", cost_keys(client.get("/api/estimates", headers=TESTER).json()), "| settings PUT", cost_keys(client.put(f"/api/revisions/{r}/settings", headers=TESTER, json={"include_contingency": True}).json()))
    blob = json.dumps([x, g, L, p, d])
    say("  the word 'cost' anywhere in the plain payloads (values too):", sorted({blob[i-25:i+30] for i in range(len(blob)) if blob.startswith("cost", i)})[:6])
    say("  description present:", "description" in g["full_estimate"], "| 'margin' in description text:", "margin" in json.dumps(g["full_estimate"].get("description", "")).lower())
    grant(conn, "plain.mcp@zennify.com"); headers = bearer(client, email="plain.mcp@zennify.com")
    def call(name, **a):
        body = rpc(client, headers, "tools/call", {"name": name, "arguments": a}).json(); res = body.get("result", {})
        return res.get("structuredContent") or {}, res.get("isError"), (res.get("content") or [{}])[0].get("text", "")[:160]
    est, _, _ = call("create_estimate", estimate_name="mcp probe", client_name="Synthetic")
    rev = est["revisions"][0]["revision_id"]
    for nm, role, h in (("Synthetic dev", "Developer", 320), ("Synthetic cfg", "Consultant", 160)):
        o, err, txt = call("add_custom_line", revision_id=rev, template_name=nm, platform=PLATFORM, role=role, level_1_hours=h, level_2_hours=h, level_3_hours=h, selected_complexity=2, quantity=1)
        if err: say("add_custom_line error", txt)
    outs = {}
    outs["calculate_revision"] = call("calculate_revision", revision_id=rev, complexity="Medium", risk="Medium", new_logo=False, location="Onshore")
    outs["set_staffing_adjustment"] = call("set_staffing_adjustment", revision_id=rev, row_key="pm", hours=10, scope="week", week_no=1)
    outs["list_staffing_adjustments"] = call("list_staffing_adjustments", revision_id=rev)
    outs["set_include_contingency"] = call("set_include_contingency", revision_id=rev, include_contingency=True)
    outs["get_revision"] = call("get_revision", revision_id=rev)
    outs["try_revision_settings"] = call("try_revision_settings", revision_id=rev, risk="High")
    outs["validate_revision"] = call("validate_revision", revision_id=rev)
    outs["list_estimates"] = call("list_estimates")
    outs["get_estimate"] = call("get_estimate", estimate_id=est["estimate_id"])
    outs["clear_staffing_adjustments"] = call("clear_staffing_adjustments", revision_id=rev)
    for k, (o, err, txt) in outs.items(): say("MCP", k, "error" if err else "ok", txt if err else "", "| cost keys:", cost_keys(o), "| top keys", sorted(o)[:8])
