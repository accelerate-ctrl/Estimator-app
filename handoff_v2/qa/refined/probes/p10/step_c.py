"""P10 item 3: edit a copy of an exported workbook, recalculate in LibreOffice, compare with the independent calculation run on the edited input."""
import copy, json, random, sys
from xl import *
X = SCRATCH / "x"; ED = SCRATCH / "e"; ED.mkdir(exist_ok=True)
CASES = {}

def setp(p, path, v):
    ks = path.split("."); d = p
    for k in ks[:-1]: d = d[k]
    d[ks[-1]] = v

def base_params():
    p = copy.deepcopy(SEED["params"]); p["ratioRoles"].setdefault("bands", [10, 20, 40]); return p

def make(name, base, ops, lines=None, deal=None, params=None, rates=None, expect="independent", note=""):
    """ops: list of (sheet, cell, value). lines/deal/params/rates: functions that mutate the independent input."""
    wb = openpyxl.load_workbook(X / f"{base}.xlsx")
    for sh, cell, v in ops: wb[sh][cell] = v
    wb.save(ED / f"{name}.xlsx")
    case = copy.deepcopy(json.loads((X / f"{base}.json").read_text())["case"]); p = base_params(); r = copy.deepcopy(SEED["rates"])
    if lines: lines(case["lines"])
    if deal: deal(case["deal"])
    if params: params(p)
    if rates: rates(r)
    CASES[name] = dict(base=base, case=case, params=p, rates=r, expect=expect, note=note, ops=ops)

def scope_row(r, n, platform, role, hours, counts=None):
    return [("Scope", f"A{r}", n), ("Scope", f"C{r}", platform), ("Scope", f"E{r}", f"QA item {n}"), ("Scope", f"G{r}", role), ("Scope", f"J{r}", 1), ("Scope", f"Q{r}", 2),
            ("Scope", f"R{r}", hours), ("Scope", f"S{r}", hours), ("Scope", f"T{r}", hours), ("Scope", f"U{r}", platform), ("Scope", f"V{r}", counts or role)]

def evaluate(name, path):
    c = CASES[name]; rows, total, hdr, wk = staffing(path); s = summary(path); out = []
    vals = values(path); errs = [(k, v) for k, v in vals.items() if isinstance(v, str) and v.startswith(("#", "Err:"))]
    if errs: out.append(f"error values: {errs[:4]}")
    if c["expect"] == "independent":
        try: ir = ind.run([{"id": f"L{i+1}", "line_no": i + 1, **l} for i, l in enumerate(c["case"]["lines"])], c["case"]["deal"], c["params"], c["rates"])
        except Exception as e: return [f"independent calculation raised {type(e).__name__}: {e}"]
        out += cmp_rows(rows, ir["rows"])
        t = ir["totals"]
        for lab, v in (("Staffed hours", t["staffedHours"]), ("Revenue", t["revenue"]), ("Total weeks", ir["derived"]["totalWeeks"]), ("Build hours", t["buildHours"]), ("Cost", t.get("cost"))):
            if lab in s and v is not None and (not isinstance(s[lab], (int, float)) or abs(float(s[lab]) - float(v)) > 0.005): out.append(f"Summary {lab}: workbook {s[lab]} != expected {v}")
        if s.get("Overall size") != ir["derived"]["size"]: out.append(f"size {s.get('Overall size')} != {ir['derived']['size']}")
        xp = phases(path)[:8]
        for a, b in zip(xp, ir["phases"]):
            if a[1] != b["weeks"] or (b["weeks"] and (a[2], a[3]) != (b["start"], b["end"])): out.append(f"phase {a} != {b['label']} {b['weeks']} {b['start']}-{b['end']}")
        if "Margin without contingency" in s and isinstance(s["Margin without contingency"], (int, float)) and "=" in str(formulas(path).get(("Summary", "B25"), "")):
            if abs(s["Margin without contingency"] - float(t["marginBeforeContingency"])) > 1e-9: out.append(f"margin w/o {s['Margin without contingency']} != {t['marginBeforeContingency']}")
            if abs(s["Margin with contingency"] - float(t["grossMargin"])) > 1e-9: out.append(f"margin with {s['Margin with contingency']} != {t['grossMargin']}")
        if s.get("Include contingency") == "Yes":
            if abs(float(s["Contingency"]) - float(t["contingency"])) > 0.005: out.append(f"contingency {s['Contingency']} != {t['contingency']}")
            if abs(float(s["Revenue with contingency"]) - float(t["revenueWithContingency"])) > 0.005: out.append(f"RWC {s['Revenue with contingency']} != {t['revenueWithContingency']}")
        c["ir"] = ir
    return out

if __name__ == "__main__":
    import cases_c
    cases_c.build(make, scope_row, setp)
    out = recalc([ED / f"{n}.xlsx" for n in CASES], SCRATCH / "e_recalc")
    bad = 0
    for n in CASES:
        res = evaluate(n, out[f"{n}.xlsx"])
        if hasattr(cases_c, "extra"): res += cases_c.extra(n, out[f"{n}.xlsx"], CASES[n]) or []
        bad += bool(res)
        fl = CASES[n].get("flags") or {}
        silent = bool(res) and not any(k in fl for k in ("Check_Weeks", "Check_Lanes", "Check_ScopeRows"))
        bad_silent = globals().get("bad_silent", 0) + silent; globals()["bad_silent"] = bad_silent
        print(f"{'DIFF' if res else 'ok  '} {'SILENT ' if silent else ''}{n:34} {CASES[n]['note']} | flags: {fl}")
        for r in res[:8]: print("       ", str(r)[:420])
    print(f"{len(CASES)} edited workbooks, {bad} with differences, of which not flagged by the workbook: {globals().get('bad_silent', 0)}")
