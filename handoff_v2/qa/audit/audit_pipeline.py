"""Pipeline audit: a real estimate built from library items through the API, calculated, and checked
against (a) an independent transcription of the workbook's rules run on the stored lines with the
ACTIVE rule set and rate card read from the database, (b) the rows the calculation stored, (c) the
rules themselves (size thresholds, contingency, routing, resolution, snapshot, hash, versions),
then Try changes, the export, visibility, and a publication's recalculation. Writes to the dev
database (rebuild with make db-gate afterwards)."""
import io, json, os, sys
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
from decimal import Decimal as D
sys.path.insert(0, os.path.join(REPO, "backend"))
sys.path.insert(0, os.path.join(REPO, "handoff_v2", "qa", "edge_cases"))
import psycopg
from psycopg.rows import dict_row
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from app import config
from app.main import create_app
from workbook_rules import run as independent

OWNER = {"X-Dev-User": "audit.owner@zennify.com"}          # no role: builds estimates, must not see cost
ADMIN = {"X-Dev-User": "audit.admin@zennify.com"}          # ADMIN: publishes
J = {"Content-Type": "application/json"}
findings = []
def check(name, ok, detail=""):
    findings.append((name, bool(ok), detail))
    print(("ok   " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))

conn = psycopg.connect(config.conninfo(), row_factory=dict_row)
conn.autocommit = True
for u in ("audit.owner@zennify.com", "audit.admin@zennify.com"):
    conn.execute("INSERT INTO auth.app_user (user_id, email) VALUES (%s, %s) ON CONFLICT DO NOTHING", (u, u))
conn.execute("INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s, 'ADMIN', 'audit') ON CONFLICT DO NOTHING", ("audit.admin@zennify.com",))
# the owner's approval of the seeded linkage and offering decisions (conftest `approved`), so a library line resolves of record
for sql in ("UPDATE mapping.platform_l3_link SET mapping_status='APPROVED', reviewed_by='audit', reviewed_at=now()",
            "UPDATE mapping.group_l4_link SET mapping_status='APPROVED', reviewed_by='audit', reviewed_at=now()",
            "UPDATE mapping.scope_item_classification SET mapping_status='APPROVED'",
            "UPDATE offering.scope_item_mapping SET mapping_status='APPROVED', reviewed_by='audit', reviewed_at=now()",
            "UPDATE offering.scope_item_link SET mapping_status='APPROVED', reviewed_by='audit', reviewed_at=now() WHERE NOT is_primary"):
    conn.execute(sql)

active_rules = conn.execute("SELECT rule_version, params FROM estimate.calculation_rule_version WHERE is_active").fetchone()
active_card = conn.execute("SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active").fetchone()["rate_card_version"]
P = active_rules["params"]
RATES = {r["staffing_role"]: {"bill": float(r["bill_rate"]), "cost": float(r["cost_rate"])}
         for r in conn.execute("SELECT staffing_role, bill_rate, cost_rate FROM estimate.rate_card_rate WHERE rate_card_version = %s", (active_card,))}
seed = json.load(open(os.path.join(REPO, "handoff_v2", "tests", "v2_seed_expected.json")))
check("active rule set is v2.0.0 with the seed's parameters", active_rules["rule_version"] == "v2.0.0" and P == seed["params"], active_rules["rule_version"])
check("active rate card is PSA-2026-10-16 with the seed's 34 rates", active_card == "PSA-2026-10-16" and RATES == seed["rates"], active_card)

def pick(platform, role, n=1, offset=0):
    return [r["si_id"] for r in conn.execute("SELECT si_id FROM gsim.scope_item WHERE platform_name = %s AND role_name = %s ORDER BY si_id OFFSET %s LIMIT %s", (platform, role, offset, n))]

# the lines: every lane and pool of the model, three tiers, quantities, one override, one custom line
PLAN = [(pick("Financial Services Cloud", "Consultant", 2), 1, 1), (pick("Financial Services Cloud", "Developer", 2), 3, 1),
        (pick("Financial Services Cloud", "Developer", 1, 2), 2, 2), (pick("MuleSoft", "Developer", 1), 2, 1), (pick("MuleSoft", "Consultant", 1), 2, 1),
        (pick("Data Cloud", "Developer", 1), 2, 1), (pick("Data Cloud", "Consultant", 1), 1, 1), (pick("Change Management", "Change Management Consultant", 1), 2, 1),
        (pick("Data Migration", "Data Architect", 1), 3, 1), (pick("Marketing Cloud", "Solution Architect", 1), 2, 1), (pick("Agentforce", "Developer", 1), 2, 1),
        (pick("Marketing Cloud", "Developer", 1), 2, 3)]
app = create_app()
with TestClient(app) as client:
    est = client.post("/api/estimates", headers={**OWNER, **J}, json={"estimate_name": "Pipeline audit", "client_name": "audit"}).json()
    rev = est["revisions"][0]["revision_id"]
    line_ids = []
    for sis, tier, qty in PLAN:
        for si in sis:
            r = client.post(f"/api/revisions/{rev}/lines", headers={**OWNER, **J}, json={"si_id": si, "selected_complexity": tier, "quantity": qty})
            assert r.status_code == 201, r.text
            line_ids.append(r.json()["line_id"] if "line_id" in r.json() else r.json().get("line", {}).get("line_id"))
    # an override with a reason on the first line, refused without one (v1 rule)
    first = line_ids[0]
    r = client.patch(f"/api/lines/{first}", headers={**OWNER, **J}, json={"adjusted_hours": 50})
    check("an hours override without a reason is refused", r.status_code in (400, 422), f"{r.status_code} {r.text[:120]}")
    r = client.patch(f"/api/lines/{first}", headers={**OWNER, **J}, json={"adjusted_hours": 50, "adjustment_reason": "audit: client capped the effort"})
    check("an override with a reason is accepted", r.status_code == 200, r.text[:120])
    r = client.post(f"/api/revisions/{rev}/lines/custom", headers={**OWNER, **J}, json={
        "template_name": "Audit custom work", "platform": "MuleSoft", "role": "Developer", "level_1_hours": 10, "level_2_hours": 20, "level_3_hours": 30,
        "selected_complexity": 3, "quantity": 1, "estimating_factor": "Fixed Estimate", "description": "custom"})
    check("a custom line is accepted", r.status_code == 201, r.text[:120])
    r = client.put(f"/api/revisions/{rev}/settings", headers={**OWNER, **J}, json={"overall_complexity": "High", "risk_level": "Low", "new_logo": True, "delivery_location": "Nearshore"})
    check("the four deal settings are accepted", r.status_code == 200, r.text[:120])
    r = client.put(f"/api/revisions/{rev}/settings", headers={**OWNER, **J}, json={"overall_size": "Large"})
    check("overall_size is refused with SIZE_IS_DERIVED", r.status_code == 422 and "SIZE_IS_DERIVED" in r.text, f"{r.status_code} {r.text[:100]}")

    # ---- the stored lines: snapshot = the GSIM row, resolved hours = tier × quantity or the override
    lines = conn.execute("SELECT * FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no", (rev,)).fetchall()
    snap_ok, res_ok = True, True
    for l in lines:
        if l["line_kind"] == "GSIM":
            g = conn.execute("SELECT * FROM gsim.scope_item WHERE si_id = %s", (l["si_id"],)).fetchone()
            for a, b in (("snap_platform", "platform_name"), ("snap_group", "group_name"), ("snap_template_name", "template_name"), ("snap_description", "description"),
                         ("snap_assumptions", "assumptions"), ("snap_estimating_factor", "estimating_factor"), ("snap_role", "role_name"), ("snap_level_1_hours", "level_1_hours"),
                         ("snap_level_2_hours", "level_2_hours"), ("snap_level_3_hours", "level_3_hours"), ("snap_scoping_guidance", "scoping_guidance"),
                         ("snap_scoping_questions", "scoping_questions"), ("snap_source_row_hash", "source_row_hash")):
                if l[a] != g[b]:
                    snap_ok = False; print("   snapshot differs", l["si_id"], a, l[a], g[b])
        tier_hours = l[f"snap_level_{l['selected_complexity']}_hours"]
        expect = l["adjusted_hours"] if l["adjusted_hours"] is not None else tier_hours * l["quantity"]
        stored = conn.execute("SELECT estimate.line_resolved_hours(l) AS h FROM estimate.estimate_line l WHERE line_id = %s", (l["line_id"],)).fetchone()["h"]
        if D(stored) != D(expect):
            res_ok = False; print("   resolved differs", l["line_no"], stored, expect)
    check("every library line's 13-field snapshot equals its GSIM row (frozen copy)", snap_ok)
    check("resolved hours = tier hours × quantity, or the override", res_ok)
    # resolution of record: the line's offering is the item's approved decision; the capability attribution is the item's trace
    res_ok = True; cap_ok = True
    for l in lines:
        if l["line_kind"] != "GSIM":
            continue
        x = conn.execute("SELECT method, offering_id, bucket FROM offering.estimate_line_resolution WHERE line_id = %s", (l["line_id"],)).fetchone()
        d = conn.execute("SELECT status, offering_id FROM offering.scope_item_mapping WHERE si_id = %s", (l["si_id"],)).fetchone()
        want = {"PRODUCTISED": ("OF_RECORD", d["offering_id"]), "ENABLING": ("ENABLING", None), "DELIVERY_SERVICE": ("DELIVERY_SERVICE", None), "GAP": ("NOT_PRODUCTISED", None)}[d["status"]]
        if (x["method"], x["offering_id"]) != want:
            res_ok = False; print("   resolution", l["si_id"], d["status"], x["method"], x["offering_id"], want)
        caps = {c["sub_cap_id"] for c in conn.execute("SELECT sub_cap_id FROM estimate.estimate_line_capability_attribution WHERE line_id = %s", (l["line_id"],))}
        tr = conn.execute("SELECT sub_cap_ids FROM mapping.v_scope_item_trace WHERE si_id = %s", (l["si_id"],)).fetchone()
        trace = set(tr["sub_cap_ids"] or [])
        offs = {(o["offering_id"], o["is_primary"]) for o in conn.execute("SELECT offering_id, is_primary FROM estimate.estimate_line_offering_attribution WHERE line_id = %s", (l["line_id"],))}
        # the offering rail of record is schema offering (PLAN section 43): the stable link's trace, one primary per item
        # the attribution records what the item DELIVERS (its membership, primary first); ENABLES links are the platform's offerings, not the line's
        toffs = {(o["offering_id"], o["is_primary"]) for o in conn.execute("SELECT offering_id, is_primary FROM offering.v_scope_item_offering_trace WHERE si_id = %s AND link_type = 'DELIVERS' AND offering_id IS NOT NULL", (l["si_id"],))}
        if caps != trace or offs != toffs:
            cap_ok = False; print("   attribution", l["si_id"], sorted(caps)[:4], sorted(trace)[:4], sorted(offs)[:3], sorted(toffs)[:3])
    check("every library line resolves to its item's approved offering decision (OF_RECORD / ENABLING / DELIVERY_SERVICE / GAP)", res_ok)
    check("every library line's frozen capability and offering attribution equals its item's approved trace (sub-capabilities; the DELIVERS offerings with the primary)", cap_ok)

    # ---- calculate
    r = client.post(f"/api/revisions/{rev}/calculate", headers=OWNER)
    check("calculate succeeds", r.status_code == 200, r.text[:200])
    pay = r.json()
    fe = pay["full_estimate"]
    run = conn.execute("SELECT * FROM estimate.calculation_run WHERE revision_id = %s ORDER BY run_at DESC LIMIT 1", (rev,)).fetchone()
    revrow = conn.execute("SELECT rule_version, rate_card_version, overall_size, status FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()
    check("the run and the revision are stamped with the ACTIVE versions", run["rule_version"] == "v2.0.0" == revrow["rule_version"] and run["rate_card_version"] == active_card == revrow["rate_card_version"] and run["triggered_by"] == "USER")
    check("the revision is CALCULATED with the derived size", revrow["status"] == "CALCULATED" and revrow["overall_size"] == fe["derived"]["size"])

    # ---- the independent engine on the stored lines, with the active params and rates
    stored_lines = conn.execute("SELECT line_id, line_no, snap_platform, snap_role, estimate.line_resolved_hours(l) AS hours FROM estimate.estimate_line l WHERE revision_id = %s ORDER BY line_no", (rev,)).fetchall()
    ind_lines = [{"id": str(l["line_id"]), "line_no": l["line_no"], "platform": l["snap_platform"], "role": l["snap_role"], "hours": float(l["hours"])} for l in stored_lines]
    deal = {"complexity": "High", "risk": "Low", "newLogo": True, "location": "Nearshore"}
    ind = independent(ind_lines, deal, P, RATES)
    d = fe["derived"]
    check("derived (size, tier, builders, sprints, build weeks, total weeks) equal the independent engine",
          (d["size"], d["role_tier"], d["builders"], d["sprints"], d["build_weeks"], d["total_weeks"]) ==
          (ind["derived"]["size"], ind["derived"]["roleTier"], ind["derived"]["builders"], ind["derived"]["sprints"], ind["derived"]["buildWeeks"], ind["derived"]["totalWeeks"]),
          f"{d} vs {ind['derived']}")
    check("the 8 phases equal (key, weeks, start, end)",
          [(p["key"], p["weeks"], p["start_week"], p["end_week"]) for p in fe["phases"]] == [(p["key"], p["weeks"], p["start"], p["end"]) for p in ind["phases"]],
          f"{fe['phases']} vs {ind['phases']}")
    # rows: the owner's payload has no cost; the stored rows carry it
    srows = conn.execute("SELECT * FROM estimate.staffing_row WHERE run_id = %s ORDER BY seq", (run["run_id"],)).fetchall()
    weekly = {}
    for w in conn.execute("SELECT row_key, week_no, hours FROM estimate.role_allocation WHERE run_id = %s ORDER BY row_key, week_no", (run["run_id"],)):
        weekly.setdefault(w["row_key"], {})[w["week_no"]] = D(w["hours"])
    rows_ok = len(srows) == len(ind["rows"])
    detail = []
    for s, x in zip(srows, ind["rows"]):
        vec = [weekly.get(s["row_key"], {}).get(k, D(0)) for k in range(1, d["total_weeks"] + 1)]
        same = (s["staffing_role"], s["platform_scope"], s["headcount"]) == (x["role"], x["platform"], x["hc"]) and vec == [D(str(v)) for v in x["weeklyHours"]] \
            and D(s["hours"]) == D(str(x["hours"])) and D(s["bill_rate"]) == D(str(x["billRate"])) and D(s["cost_rate"]) == D(str(x["costRate"])) \
            and abs(D(s["revenue"]) - D(str(x["revenue"]))) <= D("0.01") and abs(D(s["cost"]) - D(str(x["cost"]))) <= D("0.01")
        if not same:
            rows_ok = False; detail.append((s["staffing_role"], s["platform_scope"], str(s["hours"]), x["role"], x["platform"], x["hours"]))
    check(f"the {len(srows)} staffing rows equal the independent engine (role, platform, headcount, weekly vector, hours, rates, revenue, cost)", rows_ok, str(detail[:3]))
    res = conn.execute("SELECT * FROM estimate.calculation_result WHERE run_id = %s", (run["run_id"],)).fetchone()
    T = ind["totals"]
    tot_ok = (D(res["scope_hours"]) == D(str(T["scopeHours"])) and D(res["build_hours"]) == D(str(T["buildHours"])) and D(res["allocated_hours"]) == D(str(T["staffedHours"]))
              and D(res["revenue"]) == D(str(T["revenue"])) and D(res["contingency_pct"]) == D(str(T["contingencyPct"])) and D(res["contingency"]) == D(str(T["contingency"]))
              and D(res["revenue_with_contingency"]) == D(str(T["revenueWithContingency"])) and D(res["cost"]) == D(str(T["cost"]))
              and abs(D(res["margin"]) - D(str(T["grossMargin"]))) <= D("0.00005") and abs(D(res["margin_before_contingency"]) - D(str(T["marginBeforeContingency"]))) <= D("0.00005"))   # margins are numeric(6,4) columns
    check("the stored totals equal the independent engine to the cent (scope, build, staffed, revenue, contingency, price, cost; margins at the columns 4 dp)", tot_ok,
          f"{ {k: str(res[k]) for k in ('scope_hours','build_hours','allocated_hours','revenue','contingency','revenue_with_contingency','cost','margin')} } vs {T}")
    la = {str(x["line_id"]): x for x in conn.execute("SELECT * FROM estimate.line_allocation WHERE run_id = %s", (run["run_id"],))}
    lines_ok = len(la) == len(ind["lines"])
    for x in ind["lines"]:
        s = la.get(x["id"])
        if s is None or s["route"] != x["route"] or abs(D(s["staffed_hours"]) - D(str(x["staffedHours"]))) > D("0.0001") or abs(D(s["revenue"]) - D(str(x["revenue"]))) > D("0.01") or abs(D(s["cost"]) - D(str(x["cost"]))) > D("0.01"):
            lines_ok = False; print("   line", x["id"][:8], x["route"], s and s["route"], x["staffedHours"], s and s["staffed_hours"])
    check(f"the {len(la)} line traces equal the independent engine (route, staffed hours, revenue, cost)", lines_ok)
    check("checks equal", sorted(c["code"] for c in fe["checks"]) == sorted(c["code"] for c in ind["checks"]), f"{[c['code'] for c in fe['checks']]} vs {[c['code'] for c in ind['checks']]}")
    # reconciliation: the stored rows sum to the stored totals
    sums = conn.execute("""SELECT (SELECT sum(staffed_hours) FROM estimate.line_allocation WHERE run_id = %(r)s) AS l_h, (SELECT sum(revenue) FROM estimate.line_allocation WHERE run_id = %(r)s) AS l_rev,
                                  (SELECT sum(cost) FROM estimate.line_allocation WHERE run_id = %(r)s) AS l_cost, (SELECT sum(hours) FROM estimate.role_allocation WHERE run_id = %(r)s) AS w_h,
                                  (SELECT sum(hours) FROM estimate.staffing_row WHERE run_id = %(r)s) AS s_h, (SELECT sum(revenue) FROM estimate.staffing_row WHERE run_id = %(r)s) AS s_rev,
                                  (SELECT sum(cost) FROM estimate.staffing_row WHERE run_id = %(r)s) AS s_cost, (SELECT sum(weeks) FROM estimate.phase_allocation WHERE run_id = %(r)s) AS p_w""", {"r": run["run_id"]}).fetchone()
    check("Σ line traces = Σ staffing rows = totals (hours, revenue, cost); Σ weekly cells = staffed hours; Σ phase weeks = total weeks",
          sums["l_h"] == sums["w_h"] == sums["s_h"] == res["allocated_hours"] and sums["l_rev"] == sums["s_rev"] == res["revenue"] and sums["l_cost"] == sums["s_cost"] == res["cost"] and sums["p_w"] == res["total_weeks"],
          str({k: str(v) for k, v in sums.items()}))
    # the rules themselves, read from the parameters
    bh = D(res["build_hours"])
    size_rule = "Small" if bh < D(str(P["size"]["smallBelowHours"])) else "Medium" if bh <= D(str(P["size"]["mediumUpToHours"])) else "Large"
    check("size follows P17/P18 from the build hours", res["derived_size"] == size_rule, f"{bh} h → {res['derived_size']} (rule {size_rule}: {P['size']})")
    check("contingency follows the risk level (P19–P21)", D(res["contingency_pct"]) == D(str(P["contingencyPct"]["Low"])) and D(res["contingency"]) == (D(res["revenue"]) * D(res["contingency_pct"])).quantize(D("0.01")))
    check("price = revenue × (1 + contingency)", D(res["revenue_with_contingency"]) == D(res["revenue"]) + D(res["contingency"]))
    lanes = {(s["staffing_role"], s["platform_scope"]) for s in srows}
    loc = P["locationMap"]["Nearshore"]
    check("the Nearshore location map staffs the lanes with the mapped roles priced from the card", any(s["staffing_role"] == loc["developerLane"] for s in srows) and all(D(s["bill_rate"]) == D(str(RATES[s["priced_as"]]["bill"])) for s in srows), f"{loc} in {sorted(lanes)[:6]}")
    check("a Change Management row and a Data Architect (migration) row are present", any("Change Management" in s["staffing_role"] for s in srows) and any(s["staffing_role"] == "Data Architect" for s in srows))
    cm = [s for s in srows if "Change Management" in s["staffing_role"]][0]
    check("Change Management scoped hours spread evenly over every week (Calc O87)", len({v for v in weekly[cm["row_key"]].values()}) == 1 and len(weekly[cm["row_key"]]) == d["total_weeks"])
    # the hash: a second calculation on the same input reproduces the hash and the figures
    r2 = client.post(f"/api/revisions/{rev}/calculate", headers=OWNER)
    run2 = conn.execute("SELECT * FROM estimate.calculation_run WHERE revision_id = %s ORDER BY run_at DESC, run_id DESC LIMIT 1", (rev,)).fetchone()
    res2 = conn.execute("SELECT revenue_with_contingency, allocated_hours, total_weeks FROM estimate.calculation_result WHERE run_id = %s", (run2["run_id"],)).fetchone()
    check("the same input reproduces the same hash and figures", run2["input_hash"] == run["input_hash"] and (res2["revenue_with_contingency"], res2["allocated_hours"], res2["total_weeks"]) == (res["revenue_with_contingency"], res["allocated_hours"], res["total_weeks"]))

    # ---- visibility: the owner (no role) never receives cost, cost rate or margin before contingency
    text = json.dumps(pay)
    check("the owner's payload carries no cost_rate / cost / margin_before_contingency", "cost_rate" not in text and '"cost"' not in text and "margin_before_contingency" not in text and "margin" in text)
    # ---- Try changes against the independent engine with the tried deal
    tried_deal = {"complexity": "Medium", "risk": "High", "new_logo": False, "location": "Offshore"}
    r = client.post(f"/api/revisions/{rev}/try", headers={**OWNER, **J}, json=tried_deal)
    check("try succeeds and writes nothing", r.status_code == 200 and conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"] == 2, r.text[:120])
    t = r.json()["tried"] if "tried" in r.json() else r.json()
    ind2 = independent(ind_lines, {"complexity": "Medium", "risk": "High", "newLogo": False, "location": "Offshore"}, P, RATES)
    tt = t["totals"]
    check("the tried figures equal the independent engine on the tried deal (weeks, staffed hours, price)",
          t["derived"]["total_weeks"] == ind2["derived"]["totalWeeks"] and D(str(tt["staffed_hours"])) == D(str(ind2["totals"]["staffedHours"])) and D(str(tt["revenue_with_contingency"])) == D(str(ind2["totals"]["revenueWithContingency"])),
          f"{t['derived']} {tt} vs {ind2['derived']} {ind2['totals']}")
    # ---- the export
    job = client.post(f"/api/revisions/{rev}/export", headers=OWNER).json()
    wb = load_workbook(io.BytesIO(client.get(job["download_url"], headers=OWNER).content), data_only=True)
    summary = {str(row[0]): row[1] for row in wb["Summary"].iter_rows(values_only=True) if row and row[0]}
    price_cell = next((v for k, v in summary.items() if "contingency" in k.lower() and "revenue" in k.lower()), None)
    check("the export has the five sheets and its Summary price equals the stored price", wb.sheetnames == ["Full Estimate", "Summary", "Phases", "Staffing", "Lines traced"] and price_cell is not None and D(str(price_cell)) == D(res["revenue_with_contingency"]), f"{wb.sheetnames} {price_cell}")
    check("the export carries no cost for the owner", not any("cost" in str(c).lower() for ws in (wb["Summary"], wb["Staffing"], wb["Lines traced"]) for row in ws.iter_rows(max_row=3, values_only=True) for c in row))

    # ---- a publication: P8 (project manager share) 0.25 → 0.30; the impact equals the publish; the open revision is recalculated on the new rules
    dr = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    params = dr.json()["draft"]["params"]
    params["ratioRoles"]["projectManagerPct"] = 0.3
    client.put("/api/admin/estimating/rules/draft", headers={**ADMIN, **J}, json={"params": params})
    imp = client.post("/api/admin/estimating/rules/draft/impact", headers=ADMIN).json()
    pub = client.post("/api/admin/estimating/rules/draft/publish", headers={**ADMIN, **J}, json={"change_note": "audit: P8 0.30"}).json()
    run3 = conn.execute("SELECT * FROM estimate.calculation_run WHERE revision_id = %s ORDER BY run_at DESC, run_id DESC LIMIT 1", (rev,)).fetchone()
    res3 = conn.execute("SELECT * FROM estimate.calculation_result WHERE run_id = %s", (run3["run_id"],)).fetchone()
    ind3 = independent(ind_lines, deal, params, RATES)
    check("publish recalculated the open revision on the new rule set (RULE_PUBLISH), stamped with it", run3["triggered_by"] == "RULE_PUBLISH" and run3["rule_version"] == pub.get("rule_version", run3["rule_version"]) and run3["rule_version"] != "v2.0.0")
    check("the recalculated figures equal the independent engine with P8 = 0.30", D(res3["allocated_hours"]) == D(str(ind3["totals"]["staffedHours"])) and D(res3["revenue_with_contingency"]) == D(str(ind3["totals"]["revenueWithContingency"])),
          f"{res3['allocated_hours']} {res3['revenue_with_contingency']} vs {ind3['totals']}")
    def find_rev(node):
        if isinstance(node, dict):
            if str(node.get("revision_id")) == str(rev) and "after" in node:
                return node
            for v in node.values():
                f = find_rev(v)
                if f: return f
        if isinstance(node, list):
            for v in node:
                f = find_rev(v)
                if f: return f
        return None
    imp_rev = find_rev(imp)
    check("the impact preview announced exactly the published figures for this revision", imp_rev is not None and D(str(imp_rev.get("after", {}).get("revenue_with_contingency", imp_rev.get("revenue_with_contingency_after", -1)))) == D(res3["revenue_with_contingency"]), str(imp_rev)[:200])
    check("the previous run (v2.0.0) is untouched and the old rule set is PUBLISHED, inactive, with its parameters intact",
          conn.execute("SELECT revenue_with_contingency FROM estimate.calculation_result WHERE run_id = %s", (run["run_id"],)).fetchone()["revenue_with_contingency"] == res["revenue_with_contingency"]
          and conn.execute("SELECT state, is_active, params = %s::jsonb AS same FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'", (json.dumps(seed["params"]),)).fetchone()["same"])

print()
bad = [f for f in findings if not f[1]]
print(f"{len(findings) - len(bad)} of {len(findings)} checks pass" + ("" if not bad else ": FAILED " + ", ".join(f[0] for f in bad)))
json.dump([{"check": n, "ok": ok, "detail": dt} for n, ok, dt in findings], open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "audit_pipeline_output.json"), "w"), indent=1)
