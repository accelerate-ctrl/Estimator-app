"""P10 item 3: a Staffing week cell typed over; the hand-adjusted export; the plain export's margins after an edit."""
from xl import *
import json
X = SCRATCH / "x"; ED = SCRATCH / "d"; ED.mkdir(exist_ok=True)
def edit(base, name, ops):
    wb = openpyxl.load_workbook(X / f"{base}.xlsx")
    for sh, c, v in ops: wb[sh][c] = v
    wb.save(ED / f"{name}.xlsx"); return ED / f"{name}.xlsx"
f = [edit("E2_multi_mv", "d1_week_cell", [("Staffing", "H10", 25), ("Staffing", "T6", 5), ("Parameters", "B9", "Yes")]),
     edit("E6_adjusted_mv", "d2_adjusted_scope", [("Scope", "L6", 600)]),
     edit("E6_adjusted_plain", "d3_adjusted_plain_scope", [("Scope", "L6", 600)]),
     edit("E2_multi_plain", "d4_plain_rate", [("Rates", "B31", 400), ("Parameters", "B9", "Yes")]),
     edit("E1_workbook_mv", "d5_e1_add_mulesoft", [("Scope", "A8", 3), ("Scope", "C8", "MuleSoft"), ("Scope", "G8", "Developer"), ("Scope", "J8", 1), ("Scope", "Q8", 1), ("Scope", "R8", 90), ("Scope", "S8", 0), ("Scope", "T8", 0), ("Scope", "U8", "MuleSoft"), ("Scope", "V8", "Developer"), ("Calc", "B47", "MuleSoft"), ("Calc", "C47", "Developer")])]
out = recalc(f, SCRATCH / "d_recalc")
# d1
b_rows, b_tot, hdr, wk = staffing(SCRATCH / "x_recalc" / "E2_multi_mv.xlsx"); rows, tot, _, _ = staffing(out["d1_week_cell.xlsx"]); s0 = summary(SCRATCH / "x_recalc" / "E2_multi_mv.xlsx"); s = summary(out["d1_week_cell.xlsx"])
sa0 = next(r for r in b_rows if r["row"] == 10); sa = next(r for r in rows if r["row"] == 10); pc0 = next(r for r in b_rows if r["row"] == 6); pc = next(r for r in rows if r["row"] == 6)
exp_rev = s0["Revenue"] + 15 * sa0["bill"] + 5 * pc0["bill"]; exp_cost = s0["Cost"] + 15 * sa0["cost_rate"] + 5 * pc0["cost_rate"]; cont = round(exp_rev * 0.1, 2)
print("d1 SA row total", sa["total"], "exp", sa0["total"] + 15, "| rev", sa["revenue"], "exp", sa0["revenue"] + 15 * sa0["bill"], "| cost", sa["cost"], "exp", sa0["cost"] + 15 * sa0["cost_rate"])
print("d1 PC row total", pc["total"], "exp", pc0["total"] + 5, "(week 17 typed past the end of a 16-week project)")
print("d1 week totals", tot["weekly"][4], "exp", b_tot["weekly"][4] + 15, "| staffed", s["Staffed hours"], "exp", s0["Staffed hours"] + 20, "| revenue", s["Revenue"], "exp", exp_rev, "| contingency", s["Contingency"], "exp", cont, "| RWC", s["Revenue with contingency"], "exp", exp_rev + cont)
print("d1 cost", s["Cost"], "exp", exp_cost, "| margin w/o", s["Margin without contingency"], "exp", (exp_rev - exp_cost) / exp_rev, "| margin with", s["Margin with contingency"], "exp", (exp_rev + cont - exp_cost) / (exp_rev + cont))
# d2/d3: adjusted
for n in ("d2_adjusted_scope", "d3_adjusted_plain_scope"):
    base = "E6_adjusted_mv" if "d2" in n else "E6_adjusted_plain"
    fe = json.loads((X / f"{base}.json").read_text()); case = fe["case"]; case["lines"][0]["hours"] = 600
    ir = independent(case); rows, tot, _, _ = staffing(out[n + ".xlsx"]); s = summary(out[n + ".xlsx"])
    d = cmp_rows(rows, ir["rows"]); print(n, "vs engine on the edited scope WITHOUT adjustments:", len(d), "row differences; staffed", s["Staffed hours"], "engine", ir["totals"]["staffedHours"])
    for x in d[:6]: print("    ", x[:330])
    print("    margins shown:", s.get("Margin without contingency"), s.get("Margin with contingency"), "| revenue", s["Revenue"], "| adjustments in app:", fe["full_estimate"]["adjustments"] if isinstance(fe["full_estimate"].get("adjustments"), list) else str(fe["full_estimate"].get("adjustments"))[:300])
    fm = formulas(ED / f"{n}.xlsx"); ws = openpyxl.load_workbook(ED / f"{n}.xlsx")["Staffing"]
    typed = [(c.coordinate, c.value) for row in ws.iter_rows(min_row=6, max_row=20, min_col=3, max_col=20) for c in row if c.value is not None and not str(c.value).startswith("=")]
    print("    typed (non-formula) cells on Staffing:", typed[:30])
s = summary(out["d4_plain_rate.xlsx"]); s0 = summary(SCRATCH / "x_recalc" / "E2_multi_plain.xlsx")
print("d4 plain after a rate edit: revenue", s0["Revenue"], "->", s["Revenue"], "| margins", s.get("Margin without contingency"), s.get("Margin with contingency"), "(typed)", "| RWC", s["Revenue with contingency"])
case = json.loads((X / "E1_workbook_mv.json").read_text())["case"]; case["lines"].append({"platform": "MuleSoft", "role": "Developer", "hours": 90}); ir = independent(case)
rows, tot, _, _ = staffing(out["d5_e1_add_mulesoft.xlsx"]); print("d5 E1 + MuleSoft Developer 90 in spare row/lane:", cmp_rows(rows, ir["rows"])[:3], summary(out["d5_e1_add_mulesoft.xlsx"])["Revenue"], ir["totals"]["revenue"])
