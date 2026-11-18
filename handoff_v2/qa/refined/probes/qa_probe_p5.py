"""QA probes for P5 (scratch worktree only). Run with -s; each test prints what it found."""
import copy, json, hashlib
from decimal import Decimal as D
from fractions import Fraction
import pytest
from conftest import TESTER, grant, make_estimate
from refined_estimates import PLATFORM, SETTINGS, WORKED, add_line, adjust, calculate, raw_line, worked_estimate, rows_by_key
from test_v2_api import MARGIN_VIEWER, margin_viewer  # noqa
from test_v2_publish import ADMIN, admin, draft_with  # noqa

OUT = ("estimate.calculation_run", "estimate.calculation_result", "estimate.phase_allocation", "estimate.staffing_row",
       "estimate.role_allocation", "estimate.line_allocation")
def counts(conn): return {t: conn.execute(f"SELECT count(*) n FROM {t}").fetchone()["n"] for t in OUT}
def checksum(conn):
    return {t: conn.execute(f"SELECT md5(coalesce(string_agg(md5(x::text), '' ORDER BY md5(x::text)), '')) h FROM {t} x").fetchone()["h"] for t in OUT}
def say(*a): print("\nQA>", *a)
def codes(r):
    d = r.json()["detail"]; return d["code"], [g["id"] for g in d["gates"] if not g["ok"]], [(p["code"], p["lines"]) for g in d["gates"] for p in g["problems"]]

def refused(client, conn, rev, label, expect):
    before = counts(conn)
    r = calculate(client, rev)
    ok409 = r.status_code == 409 and r.json()["detail"].get("code") == "ESTIMATE_GATES_FAILED"
    c, failing, problems = codes(r) if ok409 else (r.status_code, r.text[:200], None)
    t = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"risk": "High"})
    v = client.post(f"/api/revisions/{rev}/validate", headers=TESTER)
    g = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    say(label, "| calculate", r.status_code, failing, problems, "| try", t.status_code, t.json().get("detail", {}).get("code") if t.status_code != 200 else "200",
        "| validate", v.status_code, v.json().get("blocking"), "| nothing written:", counts(conn) == before,
        "| GET full_estimate None:", g["full_estimate"] is None, "| expected", expect)
    return r

def test_gates_each_alone(client, conn, writer):
    # G1 no role
    est, rev = worked_estimate(client, "g1a"); lid = raw_line(conn, rev, 3, role=""); refused(client, conn, rev, "G1 blank role", "G1 only")
    conn.execute("UPDATE estimate.estimate_line SET snap_role='Developer' WHERE line_id=%s", (lid,)); say("corrected ->", calculate(client, rev).status_code)
    # G1 hours 0
    est, rev = worked_estimate(client, "g1b"); lid = raw_line(conn, rev, 3, hours=0); refused(client, conn, rev, "G1 zero hours", "G1 only")
    conn.execute("UPDATE estimate.estimate_line SET snap_level_1_hours=8,snap_level_2_hours=8,snap_level_3_hours=8 WHERE line_id=%s", (lid,)); say("corrected ->", calculate(client, rev).status_code)
    # G1 hours 0.004
    est, rev = worked_estimate(client, "g1c"); lid = raw_line(conn, rev, 3, hours=D("0.004")); refused(client, conn, rev, "G1 hours 0.004", "G1 (rounds to 0.00)")
    say("stored level hours:", conn.execute("SELECT snap_level_2_hours, estimate.line_resolved_hours(l) rh FROM estimate.estimate_line l WHERE line_id=%s", (lid,)).fetchone())
    # G1 placeholder names
    for nm in (" new ", "Unnamed Item", "NEW", "unnamed  item", "", "New feature"):
        est, rev = worked_estimate(client, "g1n"); raw_line(conn, rev, 3, name=nm)
        r = calculate(client, rev); say(f"custom name {nm!r}:", r.status_code, codes(r)[1:] if r.status_code == 409 else "")
    # G1 custom blank platform, Change Management role (not a build line)
    est, rev = worked_estimate(client, "g1p"); raw_line(conn, rev, 3, platform="", role="Change Management Consultant"); refused(client, conn, rev, "custom CM line, blank platform", "G1 NO_PLATFORM, not G3")
    # library-kind CM line with blank platform
    est, rev = worked_estimate(client, "g3cm")
    try:
        with conn.transaction():
            raw_line(conn, rev, 3, platform="", role="Change Management Consultant", kind="LIBRARY")
        r = calculate(client, rev); say("LIBRARY CM line, blank platform:", r.status_code, codes(r)[1:] if r.status_code == 409 else "passes")
    except Exception as e: say("LIBRARY line raw insert refused:", type(e).__name__, str(e)[:120])
    # G2
    est, rev = worked_estimate(client, "g2"); lid = raw_line(conn, rev, 3, role="Tester"); refused(client, conn, rev, "G2 role Tester", "G2 only")
    conn.execute("UPDATE estimate.estimate_line SET snap_role='developer ' WHERE line_id=%s", (lid,)); r = calculate(client, rev); say("role 'developer ' (case/space) ->", r.status_code)
    est, rev = worked_estimate(client, "g2sa"); raw_line(conn, rev, 3, role="Solution Architect"); raw_line(conn, rev, 4, role="architect", platform="Data Cloud")
    r = calculate(client, rev); say("Solution Architect + 'architect' scope lines ->", r.status_code, [k for k in rows_by_key(r.json()["full_estimate"]) if k.startswith("sa|")] if r.status_code == 200 else codes(r))
    # G3
    est, rev = worked_estimate(client, "g3"); lid = raw_line(conn, rev, 3, platform="nCino"); refused(client, conn, rev, "G3 unknown platform", "G3 only")
    conn.execute("UPDATE estimate.estimate_line SET snap_platform='fsc' WHERE line_id=%s", (lid,)); say("alias fsc ->", calculate(client, rev).status_code)
    est, rev = worked_estimate(client, "g3b"); raw_line(conn, rev, 3, platform="  ", kind="CUSTOM"); refused(client, conn, rev, "build line blank platform (custom)", "G1 NO_PLATFORM + G3 BLANK_PLATFORM")
    # G4
    est, rev = make_estimate(client, name="g4"); add_line(client, rev, "Synthetic change work", "Change Management Consultant", 80, platform="Change Management")
    refused(client, conn, rev, "G4 Change Management only", "G4 only"); add_line(client, rev, "Synthetic build", "Consultant", 8); say("corrected ->", calculate(client, rev).status_code)
    # G5
    est, rev = worked_estimate(client, "g5"); before = counts(conn)
    r = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER, json={"complexity": "Medium", "risk": "Low", "new_logo": False})
    say("G5 three settings:", r.status_code, codes(r)[1:], "nothing written", counts(conn) == before,
        "| settings kept after refusal:", conn.execute("SELECT risk_level FROM estimate.estimate_revision WHERE revision_id=%s", (rev,)).fetchone())
    r = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER); say("G5 no body:", r.status_code)
    r = calculate(client, rev); say("four settings ->", r.status_code); r = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER); say("second Calculate, no body ->", r.status_code)
    r = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER, json={"overall_size": "Large"}); say("size sent to calculate ->", r.status_code)
    # new revision copied from a calculated one: G5?
    r5 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()["revision_id"]
    r = client.post(f"/api/revisions/{r5}/calculate", headers=TESTER); say("new revision of a calculated estimate, Calculate with no settings ->", r.status_code, codes(r)[1] if r.status_code == 409 else "")

def test_one_hours_figure(client, conn, writer, admin):
    est, rev = make_estimate(client, name="hours")
    add_line(client, rev, "Synthetic fractional work", "Developer", 97.56, quantity=4.10)
    add_line(client, rev, "Synthetic thirds", "Consultant", 33.33, quantity=1.37)
    say("resolved:", conn.execute("SELECT line_no, estimate.line_resolved_hours(l) raw, (estimate.line_resolved_hours(l))::numeric(10,2) stored FROM estimate.estimate_line l WHERE revision_id=%s ORDER BY 1", (rev,)).fetchall())
    c = calculate(client, rev).json()["full_estimate"]
    t = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={}).json()["tried"]
    v = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    r = draft_with(client, ADMIN, **{"phases.goLiveWeeks": 1}); assert r.status_code == 200, r.text
    # a draft equal to active: impact shows after == before when the hours figure is the same
    imp = client.post("/api/admin/estimating/rules/draft/impact", headers=ADMIN, json={"change_note": "x"}).json()
    mine = [x for x in imp["impact"]["revisions"] if x["revision_id"] == rev]
    say("calculate:", c["derived"]["size"], c["totals"]["build_hours"], c["totals"]["staffed_hours"], c["totals"]["revenue_with_contingency"],
        "| try:", t["derived"]["size"], t["totals"]["build_hours"], t["totals"]["staffed_hours"], t["totals"]["revenue_with_contingency"],
        "| validate blocking:", v["blocking"], [x["code"] for x in v["engine_checks"]], "| preview after:", mine[0]["after"] if mine else imp.keys(), "delta", mine[0]["delta"] if mine else None)

def test_adjustments_by_hand(client, conn, writer):
    est, rev = worked_estimate(client, "adj")
    base = calculate(client, rev).json()
    h0 = base["input_hash"]; fe0 = base["full_estimate"]
    assert D(str(fe0["totals"]["staffed_hours"])) == 2320
    adjust(conn, rev, "pm", [1, 2, 3], 10)       # 3 x (10 - 20) = -30 h
    adjust(conn, rev, "qa", 5, 45)               # 45 - 20 = +25 h, above the weekly maximum
    adjust(conn, rev, "td", list(range(1, 20)), 0)   # the whole row to zero: -95 h
    adjust(conn, rev, "pm", 25, 12)              # week outside the 19-week project
    adjust(conn, rev, "sa|Nope", 2, 7)           # a row the rules did not produce
    stale = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    say("after writing adjustments, before recalculating: stale =", stale["full_estimate"]["stale"] if stale["full_estimate"] else None)
    r = calculate(client, rev, headers=MARGIN_VIEWER if False else TESTER); body = r.json(); fe = body["full_estimate"]
    rows = rows_by_key(fe)
    # BY HAND: pm 380-30=350 h, revenue 350x255=89,250; qa 300+25=325 h, 325x85=27,625; td gone (-95 h, -28,025)
    hand = {"hours": D(2320 - 30 + 25 - 95), "revenue": D(527625 - 7650 + 2125 - 28025)}
    hand_cost = D(199635 - 30 * 90 + 25 * 30 - 95 * 130)
    cont = (hand["revenue"] * D("0.05")).quantize(D("0.01")); price = hand["revenue"] + cont
    say("hash changed:", body["input_hash"] != h0, "| dropped:", body["dropped_adjustments"],
        "| rows left in table:", conn.execute("SELECT row_key, count(*) n FROM estimate.staffing_adjustment WHERE revision_id=%s GROUP BY 1 ORDER BY 1", (rev,)).fetchall())
    say("pm", rows["pm"]["hours"], rows["pm"]["revenue"], rows["pm"]["weekly_hours"][:4], "| qa", rows["qa"]["hours"], rows["qa"]["revenue"], rows["qa"]["weekly_hours"][3:6], "| td present:", "td" in rows)
    t = fe["totals"]
    say("totals", t, "| HAND hours", hand["hours"], "revenue", hand["revenue"], "contingency", cont, "price", price,
        "margin", float(Fraction(price - hand_cost) / Fraction(price)), "margin_bc", float(Fraction(hand["revenue"] - hand_cost) / Fraction(hand["revenue"])), "cost", hand_cost)
    assert D(str(t["staffed_hours"])) == hand["hours"] and D(str(t["revenue"])) == hand["revenue"] and D(str(t["contingency"])) == cont and D(str(t["revenue_with_contingency"])) == price
    run = body["run_id"]
    c = conn.execute("SELECT allocated_hours, revenue, cost, margin, margin_before_contingency, contingency, revenue_with_contingency FROM estimate.calculation_result WHERE run_id=%s", (run,)).fetchone()
    say("stored result:", dict(c), "| stored cost == hand:", c["cost"] == hand_cost)
    s = conn.execute("SELECT sum(staffed_hours) s, sum(revenue) r, sum(cost) k FROM estimate.line_allocation WHERE run_id=%s", (run,)).fetchone()
    g = conn.execute("SELECT sum(hours) h FROM estimate.role_allocation WHERE run_id=%s", (run,)).fetchone()
    sr = conn.execute("SELECT sum(hours) h, sum(revenue) r, sum(cost) k FROM estimate.staffing_row WHERE run_id=%s", (run,)).fetchone()
    say("line trace sums", dict(s), "| grid", g["h"], "| rows", dict(sr))
    fr = conn.execute("SELECT fact_record FROM estimate.calculation_result WHERE run_id=%s", (run,)).fetchone()["fact_record"]
    frr = {e["key"]: e for e in fr["rows"]}
    say("fact record: pm entry hours", frr["pm"]["inputs"]["hours"], "weekly", frr["pm"]["inputs"]["weekly_hours"], "| td entry present:", "td" in frr,
        "| adjustments.rows keys", list(fr["adjustments"]["rows"]), "| td rule figures", fr["adjustments"]["rows"]["td"]["rule"]["hours"], fr["adjustments"]["rows"]["td"]["rule"]["revenue"],
        "| rule_totals", fr["adjustments"]["rule_totals"], "| checks", [w["code"] for w in body["warnings"] if w.get("source") == "adjustment"])
    say("plain estimator sees in adjustments:", json.dumps(fe["adjustments"])[:0] or sorted({k for k in _keys(fe["adjustments"])}))
    # clear and recalculate
    conn.execute("DELETE FROM estimate.staffing_adjustment WHERE revision_id=%s", (rev,))
    back = calculate(client, rev).json()
    same = all(back["full_estimate"][k] == fe0[k] for k in ("rows", "totals", "lines", "phases", "derived"))
    say("cleared: figures equal the first run exactly:", same, "| hash back to the first:", back["input_hash"] == h0, "| adjustments key:", back["full_estimate"]["adjustments"])

def _keys(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield f"{prefix}{k}"
            yield from _keys(v, f"{prefix}{k}.")
    elif isinstance(node, list):
        for v in node: yield from _keys(v, prefix)

def cost_keys(node): return sorted({k for k in _keys(node) if "cost" in k.lower()})
def margin_keys(node): return sorted({k for k in _keys(node) if "margin" in k.lower()})

def test_visibility(client, conn, writer, margin_viewer, admin):
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    for who, name in ((TESTER, "plain estimator"), (MARGIN_VIEWER, "MARGIN_VIEWER"), (ADMIN, "ADMIN")):
        est, rev = worked_estimate(client, "vis " + name, headers=who)
        calculate(client, rev, headers=who)
        adjust(conn, rev, "pm", 1, 10)
        c = calculate(client, rev, headers=who).json()
        g = client.get(f"/api/revisions/{rev}", headers=who).json()
        t = client.post(f"/api/revisions/{rev}/try", headers=who, json={"risk": "High"}).json()
        l = client.get("/api/estimates", headers=who).json()
        e = client.get(f"/api/estimates/{est}", headers=who).json()
        v = client.post(f"/api/revisions/{rev}/validate", headers=who).json()
        say(name, "| calculate cost keys:", cost_keys(c), "| revision:", cost_keys(g), "| try:", cost_keys(t), "| list:", cost_keys(l), "| estimate:", cost_keys(e), "| validate:", cost_keys(v))
        say(name, "| margin keys calculate:", margin_keys(c), "| try:", margin_keys(t), "| list row keys:", sorted(l["estimates"][0]))
        if who is TESTER:
            blob = json.dumps([c, g, t, l, e, v])
            say("plain estimator: any cost-rate value 123/130/90-as-cost_rate appears under another name? 'rate' keys:", sorted({k for k in _keys([c, g, t]) if "rate" in k.lower()}))
            tot = c["full_estimate"]["totals"]; say("derivable cost from margins: revenue x (1 - margin_bc) =", D(str(tot["revenue"])) * (1 - D(str(tot["margin_before_contingency"]))), "(true cost is restricted)")

def test_withdrawal_and_publish(client, conn, writer, admin):
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    e1, r1 = worked_estimate(client, "passes"); calculate(client, r1); adjust(conn, r1, "pm", 2, 30); adjust(conn, r1, "pm", 19, 5); calculate(client, r1)
    e2, r2 = worked_estimate(client, "fails later"); calculate(client, r2)
    lid = conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id=%s AND line_no=2", (r2,)).fetchone()["line_id"]
    conn.execute("UPDATE estimate.estimate_line SET snap_role='Tester' WHERE line_id=%s", (lid,))
    g = client.get(f"/api/revisions/{r2}", headers=TESTER).json()
    say("DECISION 2: calculated on current rules, now fails G2 -> full_estimate served:", g["full_estimate"] is not None, "stale:", (g["full_estimate"] or {}).get("stale"),
        "withdrawn:", g["full_estimate_withdrawn"], "gates failing:", [x["id"] for x in g["gates"] if not x["ok"]])
    lst = {x["estimate_name"]: x for x in client.get("/api/estimates", headers=TESTER).json()["estimates"]}
    say("  list row:", {k: lst["fails later"][k] for k in ("revenue_with_contingency", "full_estimate_withdrawn", "calculation_stale")})
    e3, r3 = worked_estimate(client, "frozen"); calculate(client, r3); r3b = client.post(f"/api/estimates/{e3}/revisions", headers=TESTER).json()["revision_id"]
    frozen_before = client.get(f"/api/revisions/{r3}", headers=TESTER).json()
    before_n, before_h = counts(conn), checksum(conn)
    old_runs = [str(x["run_id"]) for x in conn.execute("SELECT run_id FROM estimate.calculation_run").fetchall()]
    r = draft_with(client, ADMIN, **{"phases.postGoLiveWeeks": 1}); assert r.status_code == 200, r.text   # 18 weeks: week 19 no longer exists
    imp = client.post("/api/admin/estimating/rules/draft/impact", headers=ADMIN, json={"change_note": "x"})
    say("preview wrote nothing:", counts(conn) == before_n and checksum(conn) == before_h, "| preview skipped_gates:", imp.json()["impact"]["skipped_gates"],
        [(f["estimate_name"], f["failing"]) for f in imp.json()["impact"]["gate_failures"]], "| dropped:", imp.json()["impact"]["dropped_adjustments"])
    pub = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "QA probe: one week less after go-live"})
    assert pub.status_code == 200, pub.text
    pj = pub.json()
    say("publish: recalculated", pj["recalculated"], "skipped_gates", pj.get("skipped_gates"), [(f["estimate_name"], f["failing"]) for f in pj.get("gate_failures", [])], "dropped", pj.get("dropped_adjustments"))
    after_n = counts(conn)
    say("row counts before/after:", {t: (before_n[t], after_n[t]) for t in OUT})
    # old run rows untouched: checksum restricted to old runs
    def cs(runs):
        return {t: conn.execute(f"SELECT md5(coalesce(string_agg(md5(x::text), '' ORDER BY md5(x::text)), '')) h FROM {t} x WHERE x.run_id::text = ANY(%s)", (runs,)).fetchone()["h"] for t in OUT}
    say("old runs' rows byte-identical after publish:", cs(old_runs) == before_h)
    g1 = client.get(f"/api/revisions/{r1}", headers=TESTER).json(); g2 = client.get(f"/api/revisions/{r2}", headers=TESTER).json(); g3 = client.get(f"/api/revisions/{r3}", headers=TESTER).json()
    say("passing rev: rule", g1["full_estimate"]["rule_version"], "weeks", g1["full_estimate"]["derived"]["total_weeks"], "pm weekly[0:3]", rows_by_key(g1["full_estimate"])["pm"]["weekly_hours"][:3],
        "| adjustments left:", conn.execute("SELECT row_key, week_no, hours FROM estimate.staffing_adjustment WHERE revision_id=%s ORDER BY 2", (r1,)).fetchall())
    say("failing rev: full_estimate", g2["full_estimate"], "| withdrawn", (g2["full_estimate_withdrawn"] or {}).get("code"), "| runs on new version:",
        conn.execute("SELECT count(*) n FROM estimate.calculation_run WHERE revision_id=%s AND rule_version=%s", (r2, pj["version"])).fetchone()["n"])
    lst = {x["estimate_name"]: x for x in client.get("/api/estimates", headers=TESTER).json()["estimates"]}
    say("list: failing", {k: lst["fails later"][k] for k in ("revenue_with_contingency", "full_estimate_withdrawn")}, "| passing", lst["passes"]["revenue_with_contingency"], "| frozen estimate row", {k: lst["frozen"][k] for k in ("revenue_with_contingency", "full_estimate_withdrawn", "latest_revision_status")})
    say("frozen revision unchanged:", g3["status"], g3["full_estimate"] is not None and g3["full_estimate"]["totals"] == frozen_before["full_estimate"]["totals"], "rule", g3["full_estimate"]["rule_version"] if g3["full_estimate"] else None)
    # other surfaces for the withdrawn revision
    ex = client.post(f"/api/revisions/{r2}/export", headers=TESTER) if False else None

def test_export_of_a_withdrawn_revision(client, conn, writer, admin):
    import io, openpyxl
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    e2, r2 = worked_estimate(client, "fails later"); calculate(client, r2)
    lid = conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id=%s AND line_no=2", (r2,)).fetchone()["line_id"]
    e9, r9 = worked_estimate(client, "never recalculated because gate"); calculate(client, r9)
    conn.execute("UPDATE estimate.estimate_line SET snap_template_name='NEW' WHERE revision_id=%s AND line_no=2", (r9,))
    r = draft_with(client, ADMIN, **{"phases.postGoLiveWeeks": 1}); assert r.status_code == 200
    pub = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "QA probe"}); assert pub.status_code == 200, pub.text
    say("publish skipped:", [(f["estimate_name"], f["failing"]) for f in pub.json()["gate_failures"]])
    g = client.get(f"/api/revisions/{r9}", headers=TESTER).json()
    say("revision payload: full_estimate", g["full_estimate"], "withdrawn", (g["full_estimate_withdrawn"] or {}).get("code"), "| keys with figures left:", {k: g[k] for k in ("overall_size", "calculation_stale") if k in g}, "latest_run keys", sorted(g["latest_run"]) if g.get("latest_run") else None)
    x = client.post(f"/api/revisions/{r9}/export", headers=TESTER)
    say("export status", x.status_code, {k: x.json().get(k) for k in ("run_id", "file_name")} if x.status_code == 201 else x.text[:200])
    if x.status_code == 201:
        f = client.get(f"/api/exports/{x.json()['export_id']}/file", headers=TESTER)
        wb = openpyxl.load_workbook(io.BytesIO(f.content))
        say("export sheets:", wb.sheetnames)
        for name in wb.sheetnames:
            ws = wb[name]
            txt = [str(c.value) for row in ws.iter_rows(min_row=1, max_row=40) for c in row if c.value is not None]
            hits = [t for t in txt if any(s in t for s in ("554006", "554,006", "527625", "527,625", "2320", "Revenue with contingency"))]
            if hits: say("  sheet", name, "carries:", hits[:6])

def test_export_leak(client, conn, writer, admin):
    import io, openpyxl
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    e9, r9 = worked_estimate(client, "architect line"); add_line(client, r9, "Synthetic architecture", "Architect", 60); calculate(client, r9)
    r = draft_with(client, ADMIN, **{"staffing.solutionArchitectScopeLabels": ["Solution Architect"]}); assert r.status_code == 200, r.text
    pub = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "QA probe"}); assert pub.status_code == 200, pub.text
    say("publish skipped:", [(f["estimate_name"], f["failing"]) for f in pub.json()["gate_failures"]])
    g = client.get(f"/api/revisions/{r9}", headers=TESTER).json()
    say("revision: full_estimate", g["full_estimate"], "withdrawn", (g["full_estimate_withdrawn"] or {}).get("code"), "calculation_stale", g.get("calculation_stale"), "latest_run.total_weeks", g["latest_run"]["total_weeks"], "overall_size", g["overall_size"])
    x = client.post(f"/api/revisions/{r9}/export", headers=TESTER)
    say("export", x.status_code, "run_id", x.json().get("run_id"), sorted(x.json()))
    say("export says calculated:", x.json()["calculated"], x.json()["download_url"][:60])
    f = client.get(x.json()["download_url"], headers=TESTER)
    say("file", f.status_code, f.headers.get("content-type"), len(f.content), f.content[:60])
    try:
        wb = openpyxl.load_workbook(io.BytesIO(f.content)); say("sheets", wb.sheetnames)
        for name in wb.sheetnames:
            txt = [str(c.value) for row in wb[name].iter_rows(min_row=1, max_row=60) for c in row if c.value is not None]
            hits = [t for t in txt if any(s in t.lower() for s in ("revenue", "staffed hours", "total weeks", "contingency"))]
            if hits: say("  sheet", name, "->", hits[:8])
    except Exception as e: say("not a workbook:", e)
