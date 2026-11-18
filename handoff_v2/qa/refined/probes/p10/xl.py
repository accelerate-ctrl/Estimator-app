"""QA helpers for the exported workbook: recalculate in LibreOffice, read sheets, compare."""
import copy, json, os, shutil, subprocess, sys
from decimal import Decimal as D
from pathlib import Path
import openpyxl
REPO = Path("/home/user/Estimator-app")
sys.path.insert(0, str(REPO / "handoff_v2/qa/refined"))
import independent_shared_roles as ind
SEED = json.loads((REPO / "handoff_v2/tests/v2_seed_expected.json").read_text())
SCRATCH = Path(os.environ.get("QA_SCRATCH", "/tmp/claude-0/-home-user-Estimator-app/2d47641a-4c66-5175-8b49-f8e0c97b49d1/scratchpad/qa"))

def recalc(files, outdir):
    outdir = Path(outdir); shutil.rmtree(outdir, ignore_errors=True); outdir.mkdir(parents=True)
    subprocess.run(["soffice", "--headless", "--norestore", "--calc", "--convert-to", "xlsx", "--outdir", str(outdir)] + [str(f) for f in files],
                   check=True, capture_output=True, env={**os.environ, "HOME": str(SCRATCH)}, timeout=1200)
    return {Path(f).name: outdir / Path(f).name for f in files}

def num(v):
    if isinstance(v, bool) or v is None: return v
    if isinstance(v, (int, float)): return round(float(v), 6)
    return v

def formulas(path):
    wb = openpyxl.load_workbook(path)
    return {(ws.title, c.coordinate): c.value for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")}

def values(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    return {(ws.title, c.coordinate): c.value for ws in wb for row in ws.iter_rows() for c in row if c.value is not None}

def staffing(path):
    """The Staffing sheet as rows: {role, platform, hc, weekly[], total, bill, revenue, cost_rate?, cost?} plus the totals row."""
    wb = openpyxl.load_workbook(path, data_only=True); ws = wb["Staffing"]
    hdr = {c.value: c.column for c in ws[5] if c.value is not None}
    weeks = sorted((v, k) for v, k in ((c.value, c.column) for c in ws[5]) if isinstance(v, (int, float)))
    rows, total = [], None
    for r in range(6, ws.max_row + 1):
        a = ws.cell(r, 1).value
        get = lambda name: ws.cell(r, hdr[name]).value if name in hdr else None
        rec = {"row": r, "role": a, "platform": ws.cell(r, 2).value, "hc": ws.cell(r, 3).value, "weekly": [ws.cell(r, col).value or 0 for _w, col in weeks],
               "total": get("Total"), "bill": get("Bill rate"), "revenue": get("Revenue"), "cost_rate": get("Cost rate"), "cost": get("Cost")}
        if a == "Total hours": total = rec; break
        if a not in (None, "") and (rec["total"] or 0) != 0: rows.append(rec)
    return rows, total, hdr, [c for _w, c in weeks]

def summary(path):
    wb = openpyxl.load_workbook(path, data_only=True); ws = wb["Summary"]
    return {ws.cell(r, 1).value: ws.cell(r, 2).value for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value is not None}

def phases(path):
    wb = openpyxl.load_workbook(path, data_only=True); ws = wb["Phases"]
    return [(ws.cell(r, 1).value, ws.cell(r, 2).value, ws.cell(r, 3).value, ws.cell(r, 4).value) for r in range(4, 13)]

def independent(case, params=None, rates=None):
    p = copy.deepcopy(params or SEED["params"]); p["ratioRoles"].setdefault("bands", [10, 20, 40])
    lines = [{"id": f"L{i+1}", "line_no": i + 1, **l} for i, l in enumerate(case["lines"])]
    return ind.run(lines, case["deal"], p, rates or SEED["rates"])

def cmp_rows(xrows, irows, tol=1e-6):
    """Staffing rows of a workbook against the independent calculation's rows, by (role, platform)."""
    out = []
    a = sorted((r["role"], r["platform"], tuple(round(float(w), 4) for w in r["weekly"]), round(float(r["total"]), 4), round(float(r["revenue"]), 2)) for r in xrows)
    b = sorted((r["role"], r["platform"], tuple(round(float(w), 4) for w in r["weeklyHours"]), round(float(r["hours"]), 4), round(float(r["revenue"]), 2)) for r in irows)
    n = max(len(a[0][2]) if a else 0, len(b[0][2]) if b else 0)
    pad = lambda t: (t[0], t[1], tuple(list(t[2]) + [0.0] * (n - len(t[2]))), t[3], t[4])
    trim = lambda t: (t[0], t[1], tuple(t[2][:max((i + 1 for i, w in enumerate(t[2]) if w), default=0)]), t[3], t[4])
    a, b = [trim(pad(x)) for x in a], [trim(pad(x)) for x in b]
    if a != b:
        ka, kb = [(x[0], x[1]) for x in a], [(x[0], x[1]) for x in b]
        if ka != kb: out.append(f"rows differ: workbook {ka} != expected {kb}")
        else: out += [f"{x[0]}/{x[1]}: workbook {x[2]} h={x[3]} rev={x[4]} != expected {y[2]} h={y[3]} rev={y[4]}" for x, y in zip(a, b) if x != y]
    return out
