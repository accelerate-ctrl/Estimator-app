"""Release 2.1.2 QA probe (copy into backend/tests/ beside qa_probe_p10b.py; QA_OUT=<dir>; rolled back):
zero hours complete everywhere; the factors refused by the server without the four; the owner's layout (family A,
synthetic) imported, calculated end to end and exported, against the independent calculation."""
import io, json, os, sys
from pathlib import Path
import openpyxl
from conftest import TESTER, make_estimate
from refined_estimates import add_line, calculate
REPO = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(REPO / "handoff_v2/qa/refined"))
import independent_shared_roles as ind  # noqa: E402
SEED = json.loads((REPO / "handoff_v2/tests/v2_seed_expected.json").read_text())
OUT = Path(os.environ.get("QA_OUT", "/tmp/v212")); OUT.mkdir(parents=True, exist_ok=True)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
M = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}
RES = []


def say(ok, what, detail=""):
    RES.append(ok); print(f"  {'PASS' if ok else 'FAIL'}  {what}" + ("" if ok else f"  [{str(detail)[:400]}]"))


def test_zero_hours(client, conn, writer):
    est, rev = make_estimate(client, name="zero hours")
    add_line(client, rev, "Synthetic development work", "Developer", 200)
    z = add_line(client, rev, "Synthetic zero-hour item", "Consultant", 0)
    j = client.get(f"/api/revisions/{rev}", headers=TESTER).json(); l = next(x for x in j["lines"] if x["line_id"] == z["line_id"])
    say(l["missing"] == [], "a 0-hour custom line lists nothing missing", l["missing"])
    say(next(g for g in j["gates"] if g["id"] == "G1")["ok"], "G1 passes with a 0-hour line", j["gates"][0])
    c = calculate(client, rev, settings=M); say(c.status_code == 200, "it calculates", c.text[:200])
    j = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    inc = next((x for x in j["checks"] if x["code"] == "INCOMPLETE_LINES"), None)
    say(inc is None or inc["ok"], "INCOMPLETE_LINES does not count the 0-hour line", inc)
    tr = next(x for x in j["full_estimate"]["lines"] if str(x["line_id"]) == str(z["line_id"]))
    say(float(tr["scope_hours"]) == 0 and tr["route"] == "none", "the line carries 0 hours into the estimate (route none: the engine routes a line of 0 hours nowhere, doc 11 §4)", tr)
    x = client.post(f"/api/revisions/{rev}/export", headers=TESTER); wb = openpyxl.load_workbook(io.BytesIO(client.get(x.json()["download_url"], headers=TESTER).content), data_only=True)
    ws = wb["Full Estimate"]; hdr = [c.value for c in ws[5]]; rows = [[c.value for c in r] for r in ws.iter_rows(min_row=6, max_row=8)]
    zrow = next(r for r in rows if r[hdr.index("Scope Item")] == "Synthetic zero-hour item")
    say(zrow[hdr.index("Resolved Hours")] in (0, 0.0) or str(zrow[hdr.index("Resolved Hours")]).startswith("="), "the Full Estimate row reads 0 hours (or its formula)",
        dict(zip(hdr, zrow)))
    # a library line set to 0
    item = conn.execute("SELECT si_id FROM gsim.scope_item WHERE si_id = 'SI-FSC-003'").fetchone()
    r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": item["si_id"], "selected_complexity": 2, "quantity": 1})
    p = client.patch(f"/api/lines/{r.json()['line_id']}", headers=TESTER, json={"adjusted_hours": 0})
    l = next(x for x in client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"] if x["line_id"] == r.json()["line_id"])
    say(p.status_code == 200 and l["missing"] == [] and float(l["adjusted_hours"]) == 0, "a library line adjusted to 0 is complete", (p.status_code, l["missing"], l["adjusted_hours"]))
    # a blank hours cell from a worksheet: "hours" listed as information, not blocking
    wbk = openpyxl.Workbook(); ws = wbk.active; ws.title = "Scope"
    ws.append(["Platform", "Scope Item", "Scope Item Label", "Role", "Level", "Quantity", "Total Hours"])
    ws.append(["Financial Services Cloud", "NEW", "Blank hours row", "Developer", 2, 1, None])
    ws.append(["Financial Services Cloud", "NEW", "Zero hours row", "Developer", 2, 1, 0])
    ws.append(["Financial Services Cloud", "NEW", "Some hours row", "Developer", 2, 1, 120])
    b = io.BytesIO(); wbk.save(b)
    e2, r2 = make_estimate(client, name="blank vs zero")
    imp = client.post(f"/api/revisions/{r2}/imports", headers=TESTER, files={"file": ("z.xlsx", b.getvalue(), XLSX)})
    L = {x["name_used"]: x for x in client.get(f"/api/revisions/{r2}", headers=TESTER).json()["lines"]}
    print("   blank/zero import:", {k: (v.get("current_hours"), v.get("resolved_hours"), v.get("snap_level_2_hours"), v["missing"]) for k, v in L.items()})
    say(L["Zero hours row"]["missing"] == [] and L["Blank hours row"]["missing"] == ["hours"], "an explicit 0 is complete; a blank hours cell lists 'hours'", {k: v["missing"] for k, v in L.items()})
    c = calculate(client, r2, settings=M); say(c.status_code == 200, "the blank hours cell does not block Calculate", c.text[:160])
    print(f"\nzero-hours probe: {sum(RES)} of {len(RES)} passed")


def test_factors_server(client, conn, writer):
    g = lambda r: [(x["id"]) for x in ((r.json().get("detail") or {}).get("gates") or []) if not x["ok"]]
    est, rev = make_estimate(client, name="factors"); add_line(client, rev, "Dev", "Developer", 200)
    j = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    print("\n   revision before any calculation: gates", [(x["id"], x["ok"]) for x in j["gates"]], "| to_complete keys", [k for k in j if "complete" in k])
    lst = client.get("/api/estimates", headers=TESTER).json(); lst = lst if isinstance(lst, list) else lst.get("estimates", lst.get("items", []))
    row = next(x for x in lst if x.get("estimate_id") == est)
    print("   My Estimates row:", {k: v for k, v in row.items() if "gate" in k or "complete" in k or "factor" in k})
    say("G5" not in json.dumps({k: v for k, v in row.items() if "gate" in k or "complete" in k}), "My Estimates does not ask for the factors", row)
    for body, what in ((None, "no body"), ({"complexity": "Medium"}, "one of four")):
        r = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER, **({"json": body} if body else {}))
        say(r.status_code == 409 and "G5" in g(r), f"Calculate with {what} is refused (409, G5)", r.text[:200])
    r = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={}); say(r.status_code == 409, "Try changes without the four is refused", r.text[:160])
    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"overall_complexity": "High", "risk_level": "Low", "new_logo": True, "delivery_location": "Offshore"})
    r2 = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER); say(r2.status_code == 409, "PUT settings alone does not let Calculate through", (r.status_code, r2.status_code))
    r = calculate(client, rev, settings=M); say(r.status_code == 200, "Calculate with the four succeeds", r.text[:120])
    print(f"\nfactors probe: {sum(RES)} of {len(RES)} passed")


def test_owner_layout_end_to_end(client, conn, writer):
    src = REPO / "handoff_v2/qa/sdw_corpus/sheets/A01_base_formulas_no_cache.xlsx"
    exp = json.loads((REPO / "handoff_v2/qa/sdw_corpus/expected/A01_base_formulas_no_cache.json").read_text())
    est, rev = make_estimate(client, name="owner layout A01")
    imp = client.post(f"/api/revisions/{rev}/imports", headers=TESTER, files={"file": (src.name, src.read_bytes(), XLSX)})
    say(imp.status_code == 201, "the owner's layout (A01, synthetic, formulas without cached values) imports", imp.text[:200])
    c = calculate(client, rev, settings=M); say(c.status_code == 200, "it calculates", c.text[:200])
    j = client.get(f"/api/revisions/{rev}", headers=TESTER).json(); fe = j["full_estimate"]
    L = sorted(j["lines"], key=lambda l: l["line_no"])
    lines = [{"id": str(l["line_id"]), "line_no": l["line_no"], "platform": l["snap_platform"], "role": l.get("role_used") or l["snap_role"],
              "hours": l["current_hours"] if l.get("current_hours") is not None else l["resolved_hours"]} for l in L]
    hrs_ok = all(abs(float(a["hours"]) - float(e["hours"])) < 1e-6 for a, e in zip(lines, exp["lines"]))
    say(len(L) == 14 and hrs_ok, "14 lines, each with the worksheet's hours (quantity x N, 0 as 0)", [(a["hours"], e["hours"]) for a, e in zip(lines, exp["lines"])])
    ir = ind.run(lines, {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}, SEED["params"], SEED["rates"])
    a = sorted((x["staffing_role"], x["platform_scope"], tuple(float(w) for w in x["weekly_hours"]), float(x["revenue"])) for x in fe["rows"])
    b = sorted((x["role"], x["platform"], tuple(float(w) for w in x["weeklyHours"]), float(x["revenue"])) for x in ir["rows"])
    say(a == b, f"the full estimate equals the independent calculation ({fe['totals']['staffed_hours']} h, {fe['totals']['revenue']}; independent "
        f"{ir['totals']['staffedHours']} h, {ir['totals']['revenue']})", (len(a), len(b)))
    x = client.post(f"/api/revisions/{rev}/export", headers=TESTER); say(x.status_code == 201, "it exports")
    (OUT / "A01_estimate.xlsx").write_bytes(client.get(x.json()["download_url"], headers=TESTER).content)
    json.dump(j, open(OUT / "A01_estimate.json", "w"), default=str)
    print(f"\nowner-layout probe: {sum(RES)} of {len(RES)} passed")
