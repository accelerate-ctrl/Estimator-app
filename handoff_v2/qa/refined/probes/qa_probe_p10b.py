"""QA probe for P10b: the engine through the API against the files of record; gate G2; the notice; migration 0027. Rolled back."""
import json, os
from decimal import Decimal as D
from pathlib import Path
import pytest
from conftest import TESTER, make_estimate
from refined_estimates import PLATFORM, add_line, calculate, raw_line
from test_v2_api import MARGIN_VIEWER, margin_viewer  # noqa
import test_incomplete_lines as til
REPO = Path(__file__).resolve().parents[2]
GOLD = json.loads((REPO / "handoff_v2/tests/v2_golden_expected.json").read_text()); GCASES = json.loads((REPO / "handoff_v2/tests/v2_golden_cases.json").read_text())
EDGE = json.loads((REPO / "handoff_v2/qa/edge_cases/expected.json").read_text()); ECASES = json.loads((REPO / "handoff_v2/qa/edge_cases/cases.json").read_text())
HAND = json.loads((REPO / "handoff_v2/qa/refined/hand_worked_cases.json").read_text())
S = lambda d: {"complexity": d["complexity"], "risk": d["risk"], "new_logo": d["newLogo"], "location": d["location"]}
def near(a, b, tol=0.005): return abs(float(a) - float(b)) <= tol

def run_case(client, case, who):
    est, rev = make_estimate(client, name=case["id"], headers=who)
    for i, l in enumerate(case["lines"]):
        r = client.post(f"/api/revisions/{rev}/lines/custom", headers=who, json={"template_name": f"Item {i+1}", "platform": l["platform"], "role": l["role"], "level_1_hours": l["hours"], "level_2_hours": l["hours"],
                        "level_3_hours": l["hours"], "selected_complexity": 2, "quantity": 1, "estimating_factor": "Fixed Estimate"})
        if r.status_code != 201: return None, f"line refused {r.status_code} {r.text[:120]}"
    c = calculate(client, rev, headers=who, settings=S(case["deal"]))
    if c.status_code != 200: return None, f"calculate {c.status_code} {c.text[:160]}"
    return client.get(f"/api/revisions/{rev}", headers=who).json(), None

def compare(fe, exp):
    out = []
    a = sorted((r["staffing_role"], r["platform_scope"], r["row_type"], tuple(float(x) for x in r["weekly_hours"]), float(r["hours"]), float(r["revenue"]), float(r["cost"])) for r in fe["rows"])
    b = sorted((r["role"], r["platform"], r["type"], tuple(float(x) for x in r["weeklyHours"]), float(r["hours"]), float(r["revenue"]), float(r["cost"])) for r in exp["rows"])
    if a != b: out.append(f"rows differ: app {[(x[0], x[1], x[4]) for x in a]} != record {[(x[0], x[1], x[4]) for x in b]}" if [x[:2] for x in a] != [x[:2] for x in b] else f"row figures differ: {[ (x, y) for x, y in zip(a, b) if x != y][:1]}")
    t, e = fe["totals"], exp["totals"]
    for k, ek in (("scope_hours", "scopeHours"), ("build_hours", "buildHours"), ("staffed_hours", "staffedHours"), ("revenue", "revenue"), ("contingency", "contingency"), ("revenue_with_contingency", "revenueWithContingency"), ("cost", "cost")):
        if not near(t[k], e[ek]): out.append(f"{k}: app {t[k]} != record {e[ek]}")
    if not near(t["margin"], e["grossMargin"], 0.00006) or not near(t["margin_before_contingency"], e["marginBeforeContingency"], 0.00006): out.append("margins differ")
    ac = sorted({c["code"] for c in fe["checks"]}); ec = sorted({(c["code"] if isinstance(c, dict) else c) for c in exp.get("checks", [])})
    if ac != ec: out.append(f"check codes: app {ac} != record {ec}")
    d = fe["derived"]; ed = exp["derived"]
    if (d["size"], d["role_tier"], d["total_weeks"], d["build_weeks"]) != (ed["size"], ed["roleTier"], ed["totalWeeks"], ed["buildWeeks"]): out.append(f"derived differ {d} {ed}")
    al = sorted((l["line_no"], l["route"], round(float(l["staffed_hours"]), 4), round(float(l["revenue"]), 2)) for l in fe["lines"]); el = sorted((int(l["id"][1:]), l["route"], round(float(l["staffedHours"]), 4), round(float(l["revenue"]), 2)) for l in exp["lines"])
    if al != el: out.append(f"line trace differs: {[(x, y) for x, y in zip(al, el) if x != y][:2]}")
    return out

def test_engine_against_the_files_of_record(client, conn, writer, margin_viewer):
    n = bad = skipped = 0
    for cases, record in ((GCASES, GOLD), (ECASES if isinstance(ECASES, list) else ECASES["cases"], EDGE), ([{"id": k, **v} for k, v in HAND.items()] if isinstance(HAND, dict) else HAND, None)):
        for case in cases:
            exp = (record or {}).get(case["id"]) if record is not None else case.get("expected")
            if not exp or "rows" not in exp or not exp["rows"]: skipped += 1; continue
            if any("chosenRole" in l for l in case["lines"]): skipped += 1; continue      # a role chosen on a library line: qa_probe_p12.py (P12)
            j, err = run_case(client, case, MARGIN_VIEWER)
            if err: skipped += 1; print("  not through the API:", case["id"], err[:150]); continue
            n += 1; d = compare(j["full_estimate"], exp)
            if d: bad += 1; print("DIFF", case["id"], d[:3])
    print(f"\nENGINE: {n} cases compared through the API, {bad} with differences, {skipped} not comparable this way")

def test_gate_g2_and_the_notice(client, conn, writer):
    def est(name, lines, raw=()):
        e, rev = make_estimate(client, name=name)
        for i, (p, role, h) in enumerate(lines): add_line(client, rev, f"Item {i+1}", role, h, platform=p)
        for i, (p, role, h) in enumerate(raw): raw_line(conn, rev, len(lines) + i + 1, platform=p, role=role, hours=h)
        c = calculate(client, rev); return rev, c, client.get(f"/api/revisions/{rev}").json() if False else client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    show = lambda c: (c.status_code, (c.json().get("detail") or {}).get("code") if c.status_code != 200 else "", [(g["id"], g["ok"]) for g in ((c.json().get("detail") or {}).get("gates") or [])] if c.status_code != 200 else "")
    rev, c, j = est("P1 custom SA", [(PLATFORM, "Developer", 320), (PLATFORM, "Solution Architect", 60), ("Marketing Cloud", "Solution Architect", 100)])
    fe = j["full_estimate"]; print("\nP1 custom SA + a platform with only excluded lines:", show(c), "| rows", [(r["row_key"], r["hours"]) for r in fe["rows"]], "| scope/build", fe["totals"]["scope_hours"], fe["totals"]["build_hours"])
    print("  check:", [c2["text"] for c2 in j["checks"] if c2["code"] == "UNMAPPED_ROLE"])
    print("  line fields:", [{k: v for k, v in l.items() if k in ("line_no", "snap_role", "counted", "not_counted", "missing", "notice", "in_estimate")} for l in j["lines"]])
    print("  revision keys:", sorted(k for k in j if "count" in k or "notice" in k or "scope" in k or "total" in k), "| not_counted:", json.dumps(j.get("not_counted") or j.get("scope_not_counted"), default=str)[:700])
    print("  description:", [json.dumps(e, default=str)[:1200] for e in (fe.get("description") or []) if "scope_not_counted" in json.dumps(e) or "not in the estimate" in json.dumps(e)][:1] or str(fe.get("description"))[:200])
    print("  hours_by_role etc:", {k: j.get(k) for k in ("scope_hours", "total_hours", "hours_by_role")})
    it = conn.execute("SELECT si_id, template_name, level_2_hours FROM gsim.scope_item WHERE role_name = 'Solution Architect' ORDER BY si_id LIMIT 1").fetchone()
    e, rev = make_estimate(client, name="P2 library SA"); add_line(client, rev, "Dev", "Developer", 200)
    r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": it["si_id"], "selected_complexity": 2, "quantity": 1}); c = calculate(client, rev); j = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    print("P2 library SA item", it["si_id"], "add", r.status_code, "calc", show(c), "| check:", [c2["text"][:200] for c2 in (j.get("checks") or []) if c2["code"] == "UNMAPPED_ROLE"], "| MC rows:", [r2["row_key"] for r2 in (j.get("full_estimate") or {}).get("rows", []) if "Marketing" in r2["row_key"]])
    rev, c, j = est("P3 only excluded", [(PLATFORM, "Solution Architect", 60), ("Agentforce", "Architect", 30)]); print("P3 only excluded lines:", show(c), c.text[:400], "| full_estimate:", bool(j.get("full_estimate")))
    rev, c, j = est("P4 other text", [(PLATFORM, "Developer", 100)], raw=[(PLATFORM, "Wizard", 40)]); print("P4 role 'Wizard':", show(c), c.text[:300])
    r = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={"template_name": "x", "platform": PLATFORM, "role": "Wizard", "level_1_hours": 5, "level_2_hours": 5, "level_3_hours": 5, "selected_complexity": 2, "quantity": 1, "estimating_factor": "Fixed Estimate"}); print("   custom line with role Wizard:", r.status_code, r.text[:160])
    rev, c, j = est("P5 CM + excluded", [("Change Management", "Change Management Consultant", 40), (PLATFORM, "Solution Architect", 60)]); print("P5 CM + SA, no build:", show(c), c.text[:200])
    print("gsim.role:", [r["role_name"] if "role_name" in r else r for r in conn.execute("SELECT * FROM gsim.role").fetchall()][:12])

def test_migration_0027(client, conn, writer):
    item = conn.execute("SELECT si_id, template_name, role_name FROM gsim.scope_item WHERE role_name = 'Developer' ORDER BY si_id LIMIT 1").fetchone()
    print("\nHEADER", til.HEADER)
    est, rev = make_estimate(client, name="0027")
    it = conn.execute("SELECT template_name FROM gsim.scope_item WHERE si_id = %s", (til.ITEM,)).fetchone()
    imp = til._import(client, rev, ["Data Cloud", it["template_name"], "Consultant", "", "", "", 48, "", ""]); print("import:", {k: v for k, v in imp.items() if k not in ("rows", "lines")})
    stored = lambda: conn.execute("SELECT line_id, to_confirm, selected_complexity, quantity, adjusted_hours FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no", (rev,)).fetchall()
    st = stored(); print("stored:", [(r["to_confirm"], r["selected_complexity"], r["quantity"]) for r in st]); assert st, "no line imported"
    lid = st[0]["line_id"]; g1 = lambda r=rev: client.get(f"/api/revisions/{r}", headers=TESTER).json()["gates"][0]
    print("G1 before:", g1().get("ok", g1().get("passed")), str(g1())[:200])
    conn.execute("SAVEPOINT s"); n = conn.execute("DELETE FROM insight.estimate_event WHERE estimate_id = %s", (est,)).rowcount if False else None
    try:
        conn.execute("SET LOCAL ROLE postgres"); n = conn.execute("DELETE FROM insight.estimate_event WHERE estimate_id = %s", (est,)).rowcount; conn.execute("SET LOCAL ROLE estimator_app")
    except Exception as e: n = f"could not delete events: {type(e).__name__} {str(e)[:80]}"; conn.execute("ROLLBACK TO SAVEPOINT s")
    print("events deleted:", n, "| G1 after:", g1().get("ok", g1().get("passed")))
    ev = lambda: conn.execute("SELECT event_type, count(*) AS n FROM insight.estimate_event WHERE line_id = %s GROUP BY 1 ORDER BY 1", (lid,)).fetchall()
    r = client.patch(f"/api/lines/{lid}", headers=TESTER, json={"clear_override": True}); print("clear_override:", r.status_code, r.json().get("missing"), stored()[0]["to_confirm"])
    copy = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json(); rev2 = copy["revision_id"] if "revision_id" in copy else copy["revisions"][-1]["revision_id"]
    print("copy:", [(r["to_confirm"]) for r in conn.execute("SELECT to_confirm FROM estimate.estimate_line WHERE revision_id = %s", (rev2,)).fetchall()], "| G1 of the copy:", g1(rev2).get("ok", g1(rev2).get("passed")))
    lid2 = conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id = %s", (rev2,)).fetchone()["line_id"]
    before = [(e["event_type"], e["n"]) for e in conn.execute("SELECT event_type, count(*) AS n FROM insight.estimate_event WHERE line_id = %s GROUP BY 1 ORDER BY 1", (lid2,)).fetchall()]
    cur = conn.execute("SELECT selected_complexity, quantity FROM estimate.estimate_line WHERE line_id = %s", (lid2,)).fetchone()
    r = client.patch(f"/api/lines/{lid2}", headers=TESTER, json={"selected_complexity": cur["selected_complexity"]}); a1 = conn.execute("SELECT to_confirm FROM estimate.estimate_line WHERE line_id = %s", (lid2,)).fetchone()["to_confirm"]
    r2 = client.patch(f"/api/lines/{lid2}", headers=TESTER, json={"quantity": float(cur["quantity"])}); a2 = conn.execute("SELECT to_confirm FROM estimate.estimate_line WHERE line_id = %s", (lid2,)).fetchone()["to_confirm"]
    after = [(e["event_type"], e["n"]) for e in conn.execute("SELECT event_type, count(*) AS n FROM insight.estimate_event WHERE line_id = %s GROUP BY 1 ORDER BY 1", (lid2,)).fetchall()]
    print("same-value confirm:", r.status_code, a1, r2.status_code, a2, "| events before", before, "after", after, "| G1:", g1(rev2).get("ok", g1(rev2).get("passed")))
    try:
        with conn.transaction(): conn.execute("UPDATE estimate.estimate_line SET to_confirm = ARRAY['size'] WHERE line_id = %s", (lid2,)); print("constraint: accepted 'size' (WRONG)")
    except Exception as e: print("constraint refuses 'size':", type(e).__name__)
    try:
        with conn.transaction(): conn.execute("UPDATE estimate.estimate_line SET to_confirm = ARRAY[]::text[] WHERE line_id = %s", (lid2,)); print("constraint: accepted an empty list (WRONG)")
    except Exception as e: print("constraint refuses an empty list:", type(e).__name__)
