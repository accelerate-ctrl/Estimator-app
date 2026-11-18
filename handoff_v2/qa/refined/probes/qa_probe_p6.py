import io, json
from decimal import Decimal as D
import openpyxl, pytest
from conftest import TESTER, grant, make_estimate
from refined_estimates import PLATFORM, SETTINGS, add_line, calculate, worked_estimate, rows_by_key
from test_v2_publish import ADMIN, admin, draft_with  # noqa
DC_ITEM = "Identity Resolution Ruleset - Accounts & Households"  # SI-DC-037, tiers 8/16/40
def say(*a): print("\nQA>", *a)
HDR = ["Platform", "Scope Item", "Role", "Level", "Estimating Factor", "Quantity", "Total Hours", "Assumptions", "Story Name"]
ROWS = [
 ("complete matched", ["Data Cloud", DC_ITEM, "Consultant", 2, "", 3, 48, "", ""]),
 ("matched blank level", ["Data Cloud", DC_ITEM, "Consultant", "", "", 3, 48, "", ""]),
 ("matched blank quantity", ["Data Cloud", DC_ITEM, "Consultant", 2, "", "", 16, "", ""]),
 ("matched hours tbd", ["Data Cloud", DC_ITEM, "Consultant", 2, "", 1, "tbd", "", ""]),
 ("matched blank role", ["Data Cloud", DC_ITEM, "", 2, "", 1, 16, "", ""]),
 ("matched role 'developer' (library says Consultant)", ["Data Cloud", DC_ITEM, "developer", 2, "", 1, 16, "", ""]),
 ("custom complete", ["Data Cloud", "Synthetic custom A", "Developer", 2, "", 2, 20, "", ""]),
 ("custom blank role", ["Data Cloud", "Synthetic custom B", "", 2, "", 2, 20, "", ""]),
 ("custom blank level", ["Data Cloud", "Synthetic custom C", "Developer", "", "", 2, 20, "", ""]),
 ("custom blank quantity", ["Data Cloud", "Synthetic custom D", "Developer", 2, "", "", 20, "", ""]),
 ("custom hours tbd", ["Data Cloud", "Synthetic custom E", "Developer", 2, "", 2, "tbd", "", ""]),
 ("custom role 'developer'", ["Data Cloud", "Synthetic custom F", "developer", 2, "", 1, 10, "", ""]),
 ("custom role ' DEVELOPER '", ["Data Cloud", "Synthetic custom G", " DEVELOPER ", 2, "", 1, 10, "", ""]),
 ("custom role 'Tester' (not a library role)", ["Data Cloud", "Synthetic custom H", "Tester", 2, "", 1, 10, "", ""]),
 ("custom level 'High'", ["Data Cloud", "Synthetic custom I", "Consultant", "High", "", 1, 10, "", ""]),
 ("custom quantity 0", ["Data Cloud", "Synthetic custom J", "Consultant", 2, "", 0, 10, "", ""]),
 ("custom hours 0", ["Data Cloud", "Synthetic custom K", "Consultant", 2, "", 1, 0, "", ""]),
 ("custom no name", ["Data Cloud", "", "Consultant", 2, "", 1, 10, "", ""]),
 ("custom name 'new –'", ["Data Cloud", "new – ", "Consultant", 2, "", 1, 10, "", ""]),
]
def sdw(rows):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Scope"; ws.append(HDR)
    for _l, r in rows: ws.append(r)
    b = io.BytesIO(); wb.save(b); return b.getvalue()

def test_import(client, conn, writer):
    est, rev = make_estimate(client, name="import probe")
    r = client.post(f"/api/revisions/{rev}/imports", headers=TESTER, files={"file": ("sdw.xlsx", sdw(ROWS), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r.status_code == 201, r.text
    out = r.json()
    say("import:", {k: out[k] for k in ("matched_count", "unmatched_count", "lines_created", "incomplete_count")}, "| rows parsed", len(out["rows"]), "of", len(ROWS))
    lines = {l["line_no"]: l for l in conn.execute("SELECT l.*, estimate.line_resolved_hours(l) rh FROM estimate.estimate_line l WHERE revision_id=%s ORDER BY line_no", (rev,)).fetchall()}
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    pl = {l["line_no"]: l for l in payload["lines"]}
    by_row = {x["row_no"]: x for x in out["rows"]}
    labels = [l for l, _ in ROWS]
    for row_no, x in by_row.items():
        l = lines.get(x.get("line_no")); p = pl.get(x.get("line_no"), {})
        say(f"row {row_no} [{labels[row_no-1] if row_no <= len(labels) else '?'}] match={x['match_method']} blank={x['blank']} missing={x['missing']} | line {x.get('line_no')}: kind={l['line_kind']} role={l['snap_role']!r} name={l['snap_template_name']!r} tier={l['selected_complexity']} qty={l['quantity']} levels={l['snap_level_1_hours']}/{l['snap_level_2_hours']}/{l['snap_level_3_hours']} adjusted={l['adjusted_hours']} resolved={l['rh']} | payload missing={p.get('missing')} incomplete={p.get('incomplete')} | reason={(l['adjustment_reason'] or '')[:70]!r}")
    say("rows dropped by the parser:", [labels[i] for i in range(len(ROWS)) if (i + 1) not in by_row] if len(by_row) != len(ROWS) else "none (row numbers are the parsed rows')")
    c = calculate(client, rev)
    say("calculate:", c.status_code, [(p["code"], p["lines"]) for g in c.json()["detail"]["gates"] for p in g["problems"]] if c.status_code == 409 else "")
    say("payload line keys (sample):", sorted(k for k in payload["lines"][0] if k in ("missing", "incomplete", "current_hours", "adjusted_hours", "adjustment_reason")), "| hours_by_role in payload:", payload.get("hours_by_role") or (payload.get("working_result") or {}).get("hours_by_role"))
    # the estimator "completes" a matched row with a blank level by clearing the adjustment: what happens?
    target = next(x for x in out["rows"] if x["row_no"] == 2)
    lid = conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id=%s AND line_no=%s", (rev, target["line_no"])).fetchone()["line_id"]
    u = client.patch(f"/api/lines/{lid}", headers=TESTER, json={"adjusted_hours": None})
    after = conn.execute("SELECT selected_complexity, quantity, adjusted_hours, estimate.line_resolved_hours(l) rh FROM estimate.estimate_line l WHERE line_id=%s", (lid,)).fetchone()
    p2 = {l["line_no"]: l for l in client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]}[target["line_no"]]
    say("row 2 (matched, BLANK LEVEL): clear the adjustment ->", u.status_code, dict(after), "| payload missing now:", p2.get("missing"), "| any marker that the level was never chosen:", {k: v for k, v in p2.items() if "level" in k.lower() or "blank" in k.lower() or "import" in k.lower()})

def test_custom_lines_api(client, conn, writer):
    est, rev = make_estimate(client, name="custom probe")
    def post(label, **over):
        body = {"template_name": "Synthetic thing", "platform": PLATFORM, "role": "Developer", "level_1_hours": 10, "level_2_hours": 10, "level_3_hours": 10, "selected_complexity": 2, "quantity": 1, "estimating_factor": "Fixed Estimate"}
        body.update(over); body = {k: v for k, v in body.items() if v is not ...}
        r = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json=body)
        j = r.json()
        say(label, "->", r.status_code, {k: j.get(k) for k in ("snap_role", "snap_template_name", "missing", "current_hours")} if r.status_code == 201 else json.dumps(j)[:260])
    post("complete"); post("no role key", role=...); post("role ''", role=""); post("role None", role=None); post("role 'developer'", role="developer"); post("role ' DEVELOPER '", role=" DEVELOPER ")
    post("role 'Tester'", role="Tester"); post("0 hours", level_1_hours=0, level_2_hours=0, level_3_hours=0); post("name 'NEW'", template_name="NEW"); post("name 'Unnamed item'", template_name="Unnamed item"); post("name ''", template_name="")
    post("blank platform", platform=""); post("no selected_complexity", selected_complexity=...); post("no quantity", quantity=...)
    g = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    say("revision lines:", [(l["line_no"], l["snap_role"], l.get("missing")) for l in g["lines"]], "| gates failing:", [(x["id"], [(p["code"], p["lines"]) for p in x["problems"]]) for x in g["gates"] if not x["ok"]])
    say("hours by role:", {k: g.get(k) for k in g if "role" in k and "hours" in k} or (g.get("working_result") or {}))

def test_reason_optional_and_hours_by_role(client, conn, writer):
    est, rev = make_estimate(client, name="reason probe")
    si = conn.execute("SELECT si_id, role_name, level_2_hours FROM gsim.scope_item WHERE lifecycle_status='PUBLISHED' AND role_name IN ('Developer','Consultant') ORDER BY si_id LIMIT 2").fetchall()
    ids = []
    for s in si:
        r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": s["si_id"]}); assert r.status_code == 201, r.text
        ids.append(r.json()["line_id"] if "line_id" in r.json() else r.json()["lines"][-1]["line_id"])
    a = client.patch(f"/api/lines/{ids[0]}", headers=TESTER, json={"adjusted_hours": 77}); b = client.patch(f"/api/lines/{ids[1]}", headers=TESTER, json={"adjusted_hours": 55, "adjustment_reason": "client asked"})
    say("adjust without reason:", a.status_code, "| with reason:", b.status_code, "| blank reason '  ':", client.patch(f"/api/lines/{ids[0]}", headers=TESTER, json={"adjusted_hours": 78, "adjustment_reason": "   "}).status_code,
        conn.execute("SELECT adjusted_hours, adjustment_reason FROM estimate.estimate_line WHERE line_id = ANY(%s) ORDER BY line_no", (ids,)).fetchall())
    v = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    say("validate adjusted_without_reason:", v.get("adjusted_without_reason"), "| OVERRIDE warnings:", [(w["line_no"], w.get("has_reason")) for w in v["warnings"] if w["warning"] == "OVERRIDE_PRESENT"])
    # spelling: custom lines with role variants; do totals split?
    for role in ("developer", "DEVELOPER ", "Developer"):
        add_line(client, rev, f"Synthetic {role.strip()}", role, 10)
    c = calculate(client, rev).json()
    say("hours_by_role after variants:", c.get("hours_by_role"), "| stored roles:", [x["snap_role"] for x in conn.execute("SELECT snap_role FROM estimate.estimate_line WHERE revision_id=%s ORDER BY line_no", (rev,)).fetchall()])
    say("calculate warnings / checks on reasons:", [w for w in c["warnings"] if w.get("warning") == "OVERRIDE_PRESENT"], [c2 for c2 in c["full_estimate"]["checks"] if "REASON" in c2.get("code", "")], {k: c.get(k) for k in c if "reason" in k})

def test_completing_a_blank_level_row(client, conn, writer):
    rows = [("matched blank level", ["Data Cloud", DC_ITEM, "Consultant", "", "", 3, 48, "", ""]), ("matched blank quantity", ["Data Cloud", DC_ITEM, "Consultant", 3, "", "", 40, "", ""]),
            ("custom blank level, hours and quantity given", ["Data Cloud", "Synthetic custom C", "Developer", "", "", 2, 20, "", ""])]
    est, rev = make_estimate(client, name="complete probe")
    out = client.post(f"/api/revisions/{rev}/imports", headers=TESTER, files={"file": ("sdw.xlsx", sdw(rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}).json()
    ids = [x["line_id"] for x in conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id=%s ORDER BY line_no", (rev,)).fetchall()]
    for i, lid in enumerate(ids[:2]):
        u = client.patch(f"/api/lines/{lid}", headers=TESTER, json={"clear_override": True})
        l = conn.execute("SELECT selected_complexity, quantity, adjusted_hours, adjustment_reason, estimate.line_resolved_hours(l) rh FROM estimate.estimate_line l WHERE line_id=%s", (lid,)).fetchone()
        p = {x["line_id"]: x for x in client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]}[str(lid)]
        say(rows[i][0], ": clear_override ->", u.status_code, dict(l), "| payload missing:", p.get("missing"))
    g = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    say("gates after clearing the two adjustments:", [(x["id"], [(pp["code"], pp["lines"]) for pp in x["problems"]]) for x in g["gates"] if not x["ok"]])
    say("import_row keeps the cells as written:", conn.execute("SELECT row_no, raw_level, raw_quantity, raw_hours, raw_role FROM estimate.import_row r JOIN estimate.import_job j USING (import_id) WHERE j.revision_id=%s ORDER BY 1", (rev,)).fetchall())

def _imp(client, rev, rows):
    r = client.post(f"/api/revisions/{rev}/imports", headers=TESTER, files={"file": ("sdw.xlsx", sdw(rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}); assert r.status_code == 201, r.text; return r.json()
def _g1(client, rev):
    g = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    return [(p["code"], p["lines"]) for x in g["gates"] if x["id"] == "G1" for p in x["problems"]], {l["line_no"]: l["missing"] for l in g["lines"]}

def test_i1_event_marker(client, conn, writer):
    rows = [("blank level", ["Data Cloud", DC_ITEM, "Consultant", "", "", 3, 48, "", ""]), ("blank quantity", ["Data Cloud", DC_ITEM, "developer", 3, "", "", 40, "", ""]),
            ("blank both", ["Data Cloud", DC_ITEM, "Consultant", "", "", "", 16, "", ""]), ("custom blank level", ["Data Cloud", "Synthetic custom C", "Developer", "", "", 2, 20, "", ""]),
            ("complete build", ["Data Cloud", "Synthetic build", "Developer", 2, "", 1, 100, "", ""])]
    est, rev = make_estimate(client, name="i1")
    out = _imp(client, rev, rows)
    say("import: incomplete", out["incomplete_rows"], "| role_differences", out.get("role_differences"))
    ids = [x["line_id"] for x in conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id=%s ORDER BY line_no", (rev,)).fetchall()]
    say("after import:", _g1(client, rev), "| line 4 (custom, blank level) hours:", conn.execute("SELECT estimate.line_resolved_hours(l) rh, quantity FROM estimate.estimate_line l WHERE line_id=%s", (ids[3],)).fetchone())
    for lid in ids[:3]: client.patch(f"/api/lines/{lid}", headers=TESTER, json={"clear_override": True})
    say("after clear_override on the three:", _g1(client, rev))
    say("events so far for line 1:", [(e["event_type"], e["before_value"], e["after_value"]) for e in conn.execute("SELECT event_type, before_value, after_value FROM insight.estimate_event WHERE line_id=%s ORDER BY event_id", (ids[0],)).fetchall()])
    # confirm at the same value
    u = client.patch(f"/api/lines/{ids[0]}", headers=TESTER, json={"selected_complexity": 2}); say("line 1: PATCH selected_complexity=2 (the value it holds) ->", u.status_code, u.json().get("missing"))
    say("   events:", [(e["event_type"], e["before_value"], e["after_value"]) for e in conn.execute("SELECT event_type, before_value, after_value FROM insight.estimate_event WHERE line_id=%s ORDER BY event_id", (ids[0],)).fetchall()][-1:])
    u = client.patch(f"/api/lines/{ids[2]}", headers=TESTER, json={"quantity": 1}); say("line 3 (both blank): PATCH quantity only ->", u.json().get("missing"))
    # the revision copy
    r2 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()["revision_id"]
    say("revision copy:", _g1(client, r2))
    ids2 = [x["line_id"] for x in conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id=%s ORDER BY line_no", (r2,)).fetchall()]
    r3 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()["revision_id"]
    say("copy of the copy:", _g1(client, r3)[0])
    ids3 = [x["line_id"] for x in conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id=%s ORDER BY line_no", (r3,)).fetchall()]
    # the marker lives in the event log: what if the log loses the row (retention, a database copied without schema insight)?
    conn.execute("RESET ROLE")
    try:
        with conn.transaction():
            n = conn.execute("DELETE FROM insight.estimate_event WHERE line_id = ANY(%s) AND event_type='LINE_ADDED'", (ids3,)).rowcount
            conn.execute("SET ROLE estimator_app")
            say(f"with the {n} LINE_ADDED events of revision 3 removed from the log:", _g1(client, r3), "<- G1 now")
            raise RuntimeError("rollback")
    except RuntimeError: pass
    conn.execute("SET ROLE estimator_app")
    say("app role may delete or update events itself:", [conn.execute("SELECT has_table_privilege('estimator_app','insight.estimate_event',%s) p", (p,)).fetchone()["p"] for p in ("DELETE", "UPDATE", "INSERT")])
    # a tier change written without the route (the column moved, no event): still pending?
    conn.execute("UPDATE estimate.estimate_line SET selected_complexity = 3 WHERE line_id=%s", (ids3[2],)); say("level set by SQL without an event (line 3 of rev 3):", _g1(client, r3)[1].get(3))
    # remove the line and add the library item again from the catalogue: not pending
    say("indexes on insight.estimate_event:", [x["indexdef"].split(" USING ")[1] for x in conn.execute("SELECT indexdef FROM pg_indexes WHERE schemaname='insight' AND tablename='estimate_event'").fetchall()])
    c = client.post(f"/api/revisions/{r3}/calculate", headers=TESTER, json={"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"}); say("calculate rev 3:", c.status_code, [(p["code"], p["lines"]) for g in c.json()["detail"]["gates"] for p in g["problems"]] if c.status_code == 409 else "")

def test_a1_a3(client, conn, writer):
    e, r = worked_estimate(client, "a1"); calculate(client, r)
    x = client.put(f"/api/revisions/{r}/staffing-adjustments", headers=TESTER, json={"row_key": "pm", "hours": 5.005, "scope": "week", "week_no": 1}).json()
    client.put(f"/api/revisions/{r}/staffing-adjustments", headers=TESTER, json={"row_key": "td", "hours": 0, "scope": "row"})
    client.put(f"/api/revisions/{r}/settings", headers=TESTER, json={"include_contingency": True})
    say("A3 5.005 ->", rows_by_key(x["full_estimate"])["pm"]["weekly_hours"][0], conn.execute("SELECT hours FROM estimate.staffing_adjustment WHERE revision_id=%s AND row_key='pm'", (r,)).fetchone())
    r2 = client.post(f"/api/estimates/{e}/revisions", headers=TESTER).json()["revision_id"]
    g = client.get(f"/api/revisions/{r2}", headers=TESTER).json()
    say("A1 new revision: tick", g["include_contingency"], "| adjustments copied:", conn.execute("SELECT count(*) n FROM estimate.staffing_adjustment WHERE revision_id=%s", (r2,)).fetchone()["n"], "| payload staffing_adjustments:", len(g.get("staffing_adjustments") or []), "| full_estimate:", g["full_estimate"] is not None, "| gates failing:", [x["id"] for x in g["gates"] if not x["ok"]])
    c = calculate(client, r2).json(); say("   calculate the new revision: pm wk1", rows_by_key(c["full_estimate"])["pm"]["weekly_hours"][0], "td present", "td" in rows_by_key(c["full_estimate"]), "dropped", c["dropped_adjustments"])
