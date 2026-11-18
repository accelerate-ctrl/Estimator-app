"""P12: the exported workbook of H11 (written by qa_probe_p12.py into QA_OUT). Recalculated in LibreOffice and compared with
hand-worked H11; the Scope sheet's library role and role used; the plain estimator's file has no cost.

    QA_SCRATCH=<scratch> python p12_export_check.py <QA_OUT>      (needs ../p10/xl.py and soffice)
"""
import json, sys, zipfile, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "p10"))
from xl import *          # noqa
D_ = Path(sys.argv[1]); H11 = next(c for c in json.loads((REPO / "handoff_v2/qa/refined/hand_worked_cases.json").read_text()) if c["id"] == "H11")["expected"]
files = [f for f in (D_ / "H11_mv.xlsx", D_ / "H11_plain.xlsx", D_ / "H12_mv.xlsx", D_ / "H13_mv.xlsx") if f.exists()]
CASES = {c["id"]: c["expected"] for c in json.loads((REPO / "handoff_v2/qa/refined/hand_worked_cases.json").read_text())}
out = recalc(files, SCRATCH / "p12_recalc"); bad = 0
for f in files:
    p = out[f.name]; fm, cached, rec = formulas(f), values(f), values(p)
    diff = [k for k in fm if num(cached.get(k)) != num(rec.get(k)) and not (cached.get(k) in (None, "") and rec.get(k) in (None, ""))]
    errs = [k for k, v in rec.items() if isinstance(v, str) and v.startswith(("#", "Err:"))]
    rows, tot, hdr, wk = staffing(p); s = summary(p); H = CASES[f.name[:3]]
    exp = [{"role": r["role"], "platform": r["platform"], "weeklyHours": r["weeklyHours"], "hours": r["hours"], "revenue": r["revenue"]} for r in H["rows"]]
    rd = cmp_rows(rows, exp)
    t = H["totals"]; sd = [k for k, v in (("Staffed hours", t["staffedHours"]), ("Revenue", t["revenue"]), ("Build hours", t["buildHours"])) if abs(float(s.get(k) or 0) - float(v)) > 0.005]
    wb = openpyxl.load_workbook(f); ws = wb["Scope"]; head = [c.value for c in ws[5]]
    r7 = {h: ws.cell(7, i + 1).value for i, h in enumerate(head) if h}
    print(f"{f.name}: formulas {len(fm)}, cached != recalculated {len(diff)}, errors {len(errs)}, rows vs {f.name[:3]} {len(rd)}, Summary vs {f.name[:3]} {sd}")
    print("   Scope header:", head)
    print("   Scope line 2:", {k: v for k, v in r7.items() if k and ("ole" in k or k in ("Counts as", "Resolved Hours", "Platform (rules)", "In the estimate"))})
    print("   Summary 'Scope hours not in the estimate':", s.get("Scope hours not in the estimate"), "| Total hours:", s.get("Total hours"))
    # an edit of the role used in the workbook: Consultant, recalculated, against hand-worked H12
    col = next((i + 1 for i, h in enumerate(head) if h == "Counts as"), None)
    if col and f.name.startswith("H11"):
        ws.cell(7, col).value = "Consultant"
        # a platform and role the estimate did not have needs a spare lane on Calc, as Scope says: the first blank lane row
        cw = wb["Calc"]; spare = next(r for r in range(44, 70) if isinstance(cw.cell(r, 1).value, int) and cw.cell(r, 2).value in (None, ""))
        cw.cell(spare, 2).value, cw.cell(spare, 3).value = "Marketing Cloud", "Consultant"
        e = SCRATCH / "p12_edit"; e.mkdir(exist_ok=True); wb.save(e / f"edit_{f.name}")
        q = recalc([e / f"edit_{f.name}"], SCRATCH / "p12_edit_recalc")[f"edit_{f.name}"]
        H12 = next(c for c in json.loads((REPO / "handoff_v2/qa/refined/hand_worked_cases.json").read_text()) if c["id"] == "H12")["expected"]
        r2, _, _, _ = staffing(q); s2 = summary(q)
        d2 = cmp_rows(r2, [{"role": r["role"], "platform": r["platform"], "weeklyHours": r["weeklyHours"], "hours": r["hours"], "revenue": r["revenue"]} for r in H12["rows"]])
        print(f"   'Counts as' of line 2 typed as Consultant and the lane typed in spare row {spare} of Calc: rows vs H12 {len(d2)}, staffed {s2.get('Staffed hours')} (H12 2,200), revenue {s2.get('Revenue')} (H12 502,800); flags {[v for k, v in s2.items() if isinstance(v, str) and v.startswith('Check:')][:2]}")
        bad += bool(d2)
    bad += bool(diff or errs or rd or sd)
    if "plain" in f.name:
        z = zipfile.ZipFile(f); hits = [n for n in z.namelist() if re.search(rb"cost", z.read(n), re.I)]
        print("   plain estimator: parts containing 'cost':", hits); bad += bool(hits)
print("P12 export:", "OK" if not bad else f"{bad} problem(s)")
