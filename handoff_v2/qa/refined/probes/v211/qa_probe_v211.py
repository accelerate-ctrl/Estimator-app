"""Release 2.1.1 QA probe (copy into backend/tests/, QA_OUT=<dir>; rolled back): a synthetic Scope Definition Worksheet with
odd headers, NEW rows, a blank-hours row, total and subtotal rows, an empty row, an unknown role and an unknown platform;
what the import makes of every row; the estimate's figures against the independent calculation; G4 and G5 still block."""
import io, json, os, sys
from pathlib import Path
import openpyxl
from conftest import TESTER, make_estimate
from refined_estimates import add_line, calculate
REPO = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(REPO / "handoff_v2/qa/refined"))
import independent_shared_roles as ind  # noqa: E402
SEED = json.loads((REPO / "handoff_v2/tests/v2_seed_expected.json").read_text())
OUT = Path(os.environ.get("QA_OUT", "/tmp/v211")); OUT.mkdir(parents=True, exist_ok=True)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FSC = "Financial Services Cloud"
HEADER = ["Platform", "Scope Item Name", "Resource Role", "Complexity", "Factor", "Qty", "Hours per unit", "Total Hrs", "Story", "Item Description", "Assumptions"]
RES = []


def say(ok, what, detail=""):
    RES.append(ok); print(f"  {'PASS' if ok else 'FAIL'}  {what}" + ("" if ok else f"  [{str(detail)[:400]}]"))


def sheet(lib_name):
    rows = [
        # (platform, item, role, level, factor, qty, per unit, total, story, description, assumptions)   expectation
        (FSC, "NEW", "Developer", "", "", 1, 99, 120, "Loan origination flow", "", ""),                    # 1 name = story, 120 h
        (FSC, "NEW – Payment hub", "Consultant", "", "", 1, "", 60, "", "", ""),                            # 2 name = Payment hub
        (FSC, "", "Developer", "", "", "", "", 40, "", "Data load scripts", ""),                            # 3 name = description, qty blank
        (FSC, lib_name, "", "Low", "", 2, "", "", "", "", ""),                                              # 4 a library item, Low, qty 2, no total
        ("Data Cloud", "NEW", "Consultant", "", "", 1, "", "", "Segment design", "", ""),                   # 5 blank hours
        (FSC, "Total", "", "", "", "", "", 240, "", "", ""),                                                 # 6 total row: skipped
        (FSC, "Subtotal - build", "", "", "", "", "", 220, "", "", ""),                                      # 7 subtotal: skipped
        (FSC, "", "", "", "", "", "", "", "", "", ""),                                                      # 8 empty: skipped silently
        ("nCino", "NEW", "Developer", "", "", 1, "", 30, "Loan sync", "", ""),                              # 9 unknown platform
        (FSC, "NEW", "Tester", "", "", 1, "", 25, "UAT scripts", "", ""),                                   # 10 unknown role
        ("Marketing Cloud", "NEW", "Solution Architect", "", "", 1, "", 16, "MC design", "", ""),           # 11 a library role not counted
        ("Change Management", "NEW", "Change Management Consultant", "", "", 1, "", 28, "Comms plan", "", ""),  # 12 CM
        (FSC, "Grand total", "", "", "", "", "", 999, "", "", ""),                                           # 13 grand total: skipped
        (FSC, "NEW", "Developer", "", "", 1, "", 10, "", "", ""),                                            # 14 NEW with nothing else: name "NEW"
    ]
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Scope Definition"
    ws.append(["Synthetic SDW for QA"]); ws.append([]); ws.append(HEADER)
    for r in rows: ws.append(list(r))
    b = io.BytesIO(); wb.save(b); return b.getvalue()


def test_v211(client, conn, writer):
    lib = conn.execute("SELECT si_id, template_name, level_1_hours FROM gsim.scope_item WHERE platform_name = %s AND role_name = 'Developer' ORDER BY si_id LIMIT 1", (FSC,)).fetchone()
    est, rev = make_estimate(client, name="2.1.1 SDW")
    r = client.post(f"/api/revisions/{rev}/imports", headers=TESTER, files={"file": ("sdw.xlsx", sheet(lib["template_name"]), XLSX)})
    say(r.status_code == 201, "the worksheet imports", r.text[:300]); imp = r.json()
    print("   import:", {k: v for k, v in imp.items() if k in ("matched_count", "unmatched_count", "lines_created", "incomplete_count")})
    j = client.get(f"/api/revisions/{rev}", headers=TESTER).json(); L = j["lines"]
    for l in L:
        print(f"   line {l['line_no']}: {l['line_kind']} name={l.get('name') or l['snap_template_name']!r} snap={l['snap_template_name']!r} story={l.get('story_name')!r} desc={l.get('snap_description')!r} "
              f"platform={l['snap_platform']!r} role={l.get('role_used') or l['snap_role']!r} hours={l.get('current_hours', l.get('resolved_hours'))} missing={l.get('missing')}")
    names = [l.get("name") or l["snap_template_name"] for l in L]
    want = ["Loan origination flow", "Payment hub", "Data load scripts", lib["template_name"], "Segment design", "Loan sync", "UAT scripts", "MC design", "Comms plan", "NEW"]
    say(names == want, "every scope row is one line, named by its item (without NEW), else story, else description; nothing invented", names)
    skipped = imp.get("rows_skipped") or []; print("   rows_skipped:", skipped); print("   incomplete_rows:", imp.get("incomplete_rows"))
    say(len(skipped) == 3 and all("total" in (s.get("reason") or "") for s in skipped), "Total, Subtotal and Grand total rows are skipped and listed; the empty row is not listed", skipped)
    hrs = [float(l.get("current_hours") if l.get("current_hours") is not None else l["resolved_hours"]) for l in L]
    want_h = [120, 60, 0, 0, 0, 30, 25, 16, 28, 10]   # rows 3 (quantity blank) and 4 (total blank) are incomplete by the P6 rule: 0, reported
    say(hrs == want_h, "hours come from the total column (not 'Hours per unit'); a row missing its quantity or total carries 0 and is reported, nothing guessed", list(zip(hrs, want_h)))
    c = calculate(client, rev); say(c.status_code == 200, "the estimate calculates (G1-G3 inform)", c.text[:300])
    j = client.get(f"/api/revisions/{rev}", headers=TESTER).json(); fe = j["full_estimate"]
    print("   gates:", [(g["id"], g["ok"], g.get("blocks")) for g in j["gates"]])
    print("   checks not ok:", [(x["code"], x["text"][:140]) for x in j.get("checks", []) if not x["ok"]], "| count", len(j.get("checks", [])))
    codes = sorted({x["code"] for x in fe["checks"]})
    lines = [{"id": str(l["line_id"]), "line_no": l["line_no"], "platform": l["snap_platform"], "role": l.get("role_used") or l["snap_role"], "hours": h} for l, h in zip(L, hrs)]
    deal = {"complexity": j["overall_complexity"], "risk": j["risk_level"], "newLogo": bool(j["new_logo"]), "location": j["delivery_location"]}
    ir = ind.run(lines, deal, SEED["params"], SEED["rates"])
    a = sorted((x["staffing_role"], x["platform_scope"], tuple(float(w) for w in x["weekly_hours"]), float(x["revenue"])) for x in fe["rows"])
    b = sorted((x["role"], x["platform"], tuple(float(w) for w in x["weeklyHours"]), float(x["revenue"])) for x in ir["rows"])
    say(a == b and abs(float(fe["totals"]["revenue"]) - float(ir["totals"]["revenue"])) < 0.005, f"figures equal the independent calculation ({fe['totals']['staffed_hours']} h, {fe['totals']['revenue']})",
        (fe["totals"]["staffed_hours"], ir["totals"]["staffedHours"], fe["totals"]["revenue"], ir["totals"]["revenue"]))
    print("   engine checks app", codes, "independent", sorted(ir["checks"]))
    say({"UNMAPPED_ROLE", "UNKNOWN_PLATFORM"} <= set(codes) or "UNKNOWN_PLATFORM" in [x["code"] for x in j.get("checks", []) if not x["ok"]], "UNMAPPED_ROLE and UNKNOWN_PLATFORM reported", codes)
    say(any(x["code"] == "INCOMPLETE_LINES" and not x["ok"] for x in j.get("checks", [])), "INCOMPLETE_LINES reported", [x["code"] for x in j.get("checks", [])])
    json.dump(j, open(OUT / "sdw.json", "w"), default=str)
    x = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    if x.status_code == 201: (OUT / "sdw_plain.xlsx").write_bytes(client.get(x.json()["download_url"], headers=TESTER).content)
    # G4 and G5 still block
    e2, r2 = make_estimate(client, name="only CM and excluded"); add_line(client, r2, "Comms", "Change Management Consultant", 40, platform="Change Management"); add_line(client, r2, "Arch", "Solution Architect", 40)
    c = calculate(client, r2); say(c.status_code == 409 and "G4" in c.text, "G4 blocks (no build hours)", c.text[:200])
    e3, r3 = make_estimate(client, name="no factors"); add_line(client, r3, "Dev", "Developer", 100)
    c = client.post(f"/api/revisions/{r3}/calculate", headers=TESTER); say(c.status_code == 409 and "G5" in c.text, "G5 blocks (no factors)", c.text[:200])
    c = client.post(f"/api/revisions/{r3}/try", headers=TESTER, json={}); say(c.status_code == 409, "G5 blocks Try changes too", c.text[:160])
    print(f"\n2.1.1 probe: {sum(RES)} of {len(RES)} passed")
