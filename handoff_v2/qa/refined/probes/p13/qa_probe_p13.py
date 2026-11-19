"""QA probe for P13 (the description's paragraphs). Copy into backend/tests/; QA_OUT=<dir>. Builds synthetic estimates covering
the branches, writes each description (as MARGIN_VIEWER and as a plain estimator) to <name>.txt beside the figures of the
independent calculation, and checks that a plain estimator's payload and Description sheet carry no cost. Rolled back."""
import io, json, os, re, sys
from pathlib import Path
import openpyxl
from conftest import TESTER, make_estimate
from refined_estimates import add_line, calculate
from test_v2_api import MARGIN_VIEWER, margin_viewer  # noqa
REPO = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(REPO / "handoff_v2/qa/refined"))
import independent_shared_roles as ind  # noqa: E402
SEED = json.loads((REPO / "handoff_v2/tests/v2_seed_expected.json").read_text())
OUT = Path(os.environ.get("QA_OUT", "/tmp/p13")); OUT.mkdir(parents=True, exist_ok=True)
FSC, MC, MS = "Financial Services Cloud", "Marketing Cloud", "MuleSoft"
M = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}
CASES = {
 "D1_two_builders": (M | {"risk": "Low"}, [(MC, "Developer", 960), (FSC, "Consultant", 160)]),
 "D2_held_share_10": (M, [("Data Cloud", "Developer", 330)]),
 "D3_gap_week": (M, [(FSC, "Developer", 200), (FSC, "Consultant", 20)]),
 "D4_multi_mulesoft_cm_da_excluded_high": ({"complexity": "Medium", "risk": "High", "new_logo": True, "location": "Nearshore"},
     [(FSC, "Developer", 200), (FSC, "Consultant", 100), ("Experience Cloud", "Consultant", 60), (MS, "Developer", 90), (MS, "Consultant", 50),
      ("Change Management", "Change Management Consultant", 28), ("Data Migration", "Data Architect", 80), (MC, "Solution Architect", 16)]),
 "D5_cm_cap_high_new_logo": ({"complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"},
     [(MC, "Developer", 960), ("Change Management", "Change Management Consultant", 2000), ("Data Migration", "Data Architect", 600)]),
 "D6_low_tier": ({"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"}, [("Agentforce", "Developer", 80), ("Experience Cloud", "Developer", 79)]),
 "D8_shares_capped": ({"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"},
     [("Agentforce", "Developer", 2400), ("Data Cloud", "Developer", 2400), (FSC, "Developer", 2400), (FSC, "Consultant", 2400)]),
 "D9_offshore_two_lanes": (M | {"location": "Offshore"}, [(FSC, "Developer", 200), (FSC, "Consultant", 100)]),
}
def ind_text(case):
    deal, lines = case
    d = {"complexity": deal["complexity"], "risk": deal["risk"], "newLogo": deal["new_logo"], "location": deal["location"]}
    ls = [{"id": f"L{i+1}", "line_no": i + 1, "platform": p, "role": r, "hours": h} for i, (p, r, h) in enumerate(lines)]
    for l, (p, r, h, *rest) in zip(ls, [(*x,) for x in lines]): pass
    res = ind.run(ls, d, SEED["params"], SEED["rates"])
    out = [f"INDEPENDENT: derived {res['derived']} | build {res['buildStart']}-{res['buildEnd']} | weekly build load {res['weeklyBuildLoad']} | checks {res['checks']}",
           "phases: " + "; ".join(f"{p['label']} {p['weeks']} ({p['start']}-{p['end']})" for p in res["phases"]),
           "lanes: " + "; ".join(f"{ln['platform']} {ln['kind']} {ln['hours']} h, ft {ln['ft']}x{ln['ftRate']}, pt {ln['pRate']}x{ln['pWeeks']}, tails {ln['ftTail']}/{ln['pTail']}, allocated {ln['allocated']}, variance {ln['variance']}, load {ln['weeklyLoad']}" for ln in res["lanes"]),
           "shared: " + json.dumps({k: {a: str(b) for a, b in v.items()} for k, v in res["sharedFacts"].items()}),
           "rows: " + "; ".join(f"{r['key']} {r['role']}/{r['platform']} hc{r['hc']} {[str(w) for w in r['weeklyHours']]} = {r['hours']} h, {r['revenue']}" for r in res["rows"]),
           f"totals: {({k: str(v) for k, v in res['totals'].items()})}"]
    return "\n".join(out)
def dump(name, j, extra=""):
    fe = j["full_estimate"]; lines = [f"== {name}", extra]
    for e in fe["description"]:
        lines.append(f"\n[{e['group']}] {e['key']} | {e['title']} | {e['value']}\n  TEXT: {e['text']}")
        for w in e.get("working") or []: lines.append(f"  {w[0]}: {w[1]}")
        for n in e.get("notes") or []: lines.append(f"  NOTE: {n}")
    (OUT / f"{name}.txt").write_text("\n".join(lines)); json.dump(j, open(OUT / f"{name}.json", "w"), default=str)
def no_cost(client, rev, j, name):
    txt = json.dumps(j, default=str)
    keys = sorted(set(re.findall(r'"([a-z_]*cost[a-z_]*)"\s*:', txt))); words = [m.group(0) for m in re.finditer(r"[^.\"]{0,40}\bcost\b[^.\"]{0,40}", txt, re.I)][:5]
    x = client.post(f"/api/revisions/{rev}/export", headers=TESTER); wb = openpyxl.load_workbook(io.BytesIO(client.get(x.json()["download_url"], headers=TESTER).content))
    # the export is release 2.0.0's five sheets since 2.1.2 (no Description sheet): every sheet's text is read
    desc = " ".join(str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None)
    print(f"  plain {name}: payload cost keys {keys}, cost words {words}, export 'cost' {len(re.findall(r'cost', desc, re.I))}, margin words {len(re.findall(r'margin', desc, re.I))}")
def test_p13(client, conn, writer, margin_viewer):
    for name, case in CASES.items():
        for who, tag in ((MARGIN_VIEWER, "mv"), (TESTER, "plain")):
            est, rev = make_estimate(client, name=name, headers=who)
            for i, (p, r, h) in enumerate(case[1]): add_line(client, rev, f"Synthetic item {i+1}", r, h, platform=p, headers=who)
            c = calculate(client, rev, headers=who, settings=case[0]); assert c.status_code == 200, c.text
            j = client.get(f"/api/revisions/{rev}", headers=who).json()
            dump(f"{name}_{tag}", j, ind_text(case))
            if tag == "plain": no_cost(client, rev, j, name)
    # a role chosen on a library line (H11) and a hand adjustment with the box ticked
    si = conn.execute("SELECT si_id FROM gsim.scope_item WHERE role_name='Solution Architect' AND platform_name=%s ORDER BY si_id LIMIT 1", (MC,)).fetchone()["si_id"]
    for who, tag in ((MARGIN_VIEWER, "mv"), (TESTER, "plain")):
        est, rev = make_estimate(client, name="D7_chosen_role_adjusted", headers=who)
        add_line(client, rev, "Synthetic development work", "Developer", 160, platform=MC, headers=who)
        r = client.post(f"/api/revisions/{rev}/lines", headers=who, json={"si_id": si, "role": "Developer"}); lid = r.json()["line_id"]
        client.patch(f"/api/lines/{lid}", headers=who, json={"adjusted_hours": 400})
        assert calculate(client, rev, headers=who, settings=M).status_code == 200
        P = lambda **b: client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=who, json=b)
        assert P(row_key="pm", hours=30, scope="row").status_code == 200; P(row_key="qa", hours=0, scope="week", week_no=6)
        client.put(f"/api/revisions/{rev}/settings", headers=who, json={"include_contingency": True})
        j = client.get(f"/api/revisions/{rev}", headers=who).json()
        dump(f"D7_chosen_role_adjusted_{tag}", j, "INDEPENDENT: hand-worked H11 (2,435 h, 554,075, 581,778.75 with contingency) before the adjustments; PM row set to 30 a week, QA week 6 set to 0")
        if tag == "plain": no_cost(client, rev, j, "D7")
