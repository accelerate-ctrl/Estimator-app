"""Recalculate an exported workbook in LibreOffice and compare it with the application's figures (PLAN.md §53.9
answer 18: release 2.0.0's workbook, with formulas).

What it proves, for each workbook:

  1  every formula cell, recalculated by LibreOffice from the workbook's own inputs, equals the value the application
     wrote beside the formula (so the file reads the same before and after recalculation);
  2  a staffing week typed over moves its row total, its row revenue (and cost), the week's total, the plan's totals,
     and the Summary's staffed hours, revenue, contingency, price and margins, by amounts worked here from the change;
  3  a line's hours typed over (its Adjusted Hours on the Full Estimate) move its resolved hours, the total hours, and
     the Summary's total hours and its hours by role and by platform, by the change;
  4  a plain estimator's workbook holds no cost: no cost column, no cost row, no cost formula.

Run with no argument it builds its own workbooks from SYNTHETIC scopes (no database, no client data), for an estimator
and for a Margin Viewer, with and without the contingency ticked and with a hand adjustment:

    .venv/bin/python handoff_v2/qa/export/recalc.py            # the synthetic set
    .venv/bin/python handoff_v2/qa/export/recalc.py file.xlsx  # one exported file: check 1

LibreOffice (`soffice`) must be installed. It keeps the values stored in a file it did not write unless told to
recalculate on load, so the script runs it on a profile of its own with that set.
"""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from decimal import Decimal
from pathlib import Path

import openpyxl

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "backend"))

from app.engine import run as run_engine  # noqa: E402
from app.modules import adjustments, exports, full_estimate  # noqa: E402

SEED = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())
BANDS = json.loads((REPO / "handoff" / "sources" / "estimating" / "shared_role_bands.json").read_text())
TOLERANCE = 0.005
PROFILE = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="ODFRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""


def seeded_params() -> dict:
    params = copy.deepcopy(SEED["params"])
    bands = BANDS["bands"] if isinstance(BANDS, dict) and "bands" in BANDS else BANDS
    params["ratioRoles"].setdefault("bands", list(bands))
    return params


# ---------------- LibreOffice ----------------

def recalculated(path: Path, work: Path) -> Path:
    """The workbook as LibreOffice recalculates and saves it."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise SystemExit("LibreOffice (soffice) is not installed: the export cannot be recalculated here.")
    profile = work / "profile"
    (profile / "user").mkdir(parents=True, exist_ok=True)
    (profile / "user" / "registrymodifications.xcu").write_text(PROFILE)
    out = work / "recalculated"
    out.mkdir(exist_ok=True)
    done = subprocess.run([soffice, f"-env:UserInstallation=file://{profile}", "--headless", "--norestore", "--convert-to",
                           "xlsx:Calc MS Excel 2007 XML", "--outdir", str(out), str(path)], capture_output=True, text=True, timeout=180)
    result = out / path.name
    if not result.exists():
        raise SystemExit(f"LibreOffice did not write {result}: {done.stdout} {done.stderr}")
    return result


def same(a, b) -> bool:
    if a in (None, "") and b in (None, ""):
        return True
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= TOLERANCE
    return a == b


def compare_formula_cells(original: Path, recalc: Path) -> list[str]:
    """Check 1: every formula's recalculated value equals the value written beside it."""
    formulas = openpyxl.load_workbook(original)
    written = openpyxl.load_workbook(original, data_only=True)
    again = openpyxl.load_workbook(recalc, data_only=True)
    out = []
    for ws in formulas.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    a, b = written[ws.title][c.coordinate].value, again[ws.title][c.coordinate].value
                    if not same(a, b):
                        out.append(f"{ws.title}!{c.coordinate} {c.value}: written {a!r}, recalculated {b!r}")
    return out


# ---------------- reading the workbook ----------------

def summary(wb) -> dict:
    """The Summary as {label: (row, value)}."""
    return {r[0].value: (r[0].row, r[1].value) for r in wb["Summary"].iter_rows(min_row=1) if r[0].value}


def staffing(wb) -> dict:
    """Where things are on the Staffing sheet: its header row 4, its row and week columns, the Total hours row."""
    ws = wb["Staffing"]
    head = [c.value for c in ws[3]]
    cols = {v: i + 1 for i, v in enumerate(head) if isinstance(v, str)}
    weeks = {c.value: c.column for c in ws[4] if isinstance(c.value, int)}
    rows, r = [], 5
    while ws.cell(r, 1).value not in (None, "Total hours"):
        rows.append(r)
        r += 1
    return {"ws": ws, "cols": cols, "weeks": weeks, "rows": rows, "total_row": r}


def full_estimate_sheet(wb) -> dict:
    ws = wb["Full Estimate"]
    cols = {c.value: c.column for c in ws[5] if c.value}
    rows, r = [], 6
    while ws.cell(r, 1).value not in (None, "Total hours"):
        rows.append(r)
        r += 1
    return {"ws": ws, "cols": cols, "rows": rows, "total_row": r}


def _n(v) -> float:
    return float(v) if isinstance(v, (int, float)) else 0.0


# ---------------- synthetic workbooks ----------------

def line(n: int, platform: str, role: str, hours: float, *, adjusted: float | None = None, quantity: float = 1) -> dict:
    resolved = adjusted if adjusted is not None else hours * quantity
    return {"line_id": str(uuid.uuid5(uuid.NAMESPACE_OID, f"synthetic-{n}")), "line_no": n, "line_kind": "CUSTOM", "si_id": None,
            "snap_platform": platform, "snap_group": "Synthetic", "snap_template_name": f"Synthetic scope {n}",
            "snap_description": "Synthetic line for the export check", "snap_assumptions": None, "snap_estimating_factor": "Fixed Estimate",
            "snap_role": role, "chosen_role": None, "snap_level_1_hours": hours, "snap_level_2_hours": hours, "snap_level_3_hours": hours,
            "selected_complexity": 2, "quantity": quantity, "adjusted_hours": adjusted, "story_name": None,
            "adjustment_reason": "synthetic reason" if adjusted is not None else None, "resolved_hours": resolved, "current_hours": resolved,
            "deal_assumptions": None, "capability_attribution": [], "offering_resolution": None}


def workbook(lines: list[dict], deal: dict, *, cells=(), show_cost: bool = False, include_contingency: bool = False) -> tuple[bytes, dict]:
    """A workbook of a synthetic estimate, built by the application's own builder, and the full estimate it holds."""
    params, rates = seeded_params(), SEED["rates"]
    result = run_engine([{"id": l["line_id"], "line_no": l["line_no"], "platform": l["snap_platform"], "role": l["snap_role"],
                          "hours": l["current_hours"]} for l in lines], deal, params, rates)
    adjusted, _dropped, _checks = adjustments.apply(result, [dict(c) for c in cells], params)
    settings = {"complexity": deal["complexity"], "risk": deal["risk"], "new_logo": deal["newLogo"], "location": deal["location"]}
    fe = full_estimate.plain(full_estimate.from_engine(result, rule_version="synthetic-rules", rate_card_version="synthetic-card",
                                                       settings=settings, params=params, adjustments=adjusted,
                                                       include_contingency=include_contingency))
    by_id = {l["line_id"]: l for l in lines}
    for traced in fe["lines"]:
        traced["line_no"] = by_id[traced["line_id"]]["line_no"]
    rev = {"revision_no": 1, "overall_complexity": deal["complexity"], "overall_size": fe["derived"]["size"], "risk_level": deal["risk"],
           "new_logo": deal["newLogo"], "delivery_location": deal["location"]}
    content = exports._build_workbook({"estimate_name": "Synthetic estimate", "client_name": "Synthetic client"}, rev, lines, None,
                                      "synthetic@example.com", None, calculated=True, fe=fe, show_cost=show_cost,
                                      include_contingency=include_contingency)
    return content, fe


MEDIUM = {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}
WORKED = [("Financial Services Cloud", "Developer", 320), ("Financial Services Cloud", "Consultant", 160)]
MIXED = [("Financial Services Cloud", "Developer", 410), ("Financial Services Cloud", "Consultant", 95), ("MuleSoft", "Developer", 130),
         ("Experience Cloud", "Consultant", 60), ("Change Management", "Change Management Consultant", 28), ("Data Migration", "Data Architect", 50)]


def lines_of(rows) -> list[dict]:
    return [line(i, *row) for i, row in enumerate(rows, 1)]


def cell(row_key: str, week: int, hours: float) -> dict:
    return {"row_key": row_key, "week_no": week, "hours": Decimal(str(hours)), "adjusted_by": "synthetic@example.com", "adjusted_at": None}


# ---------------- the checks ----------------

def type_over_a_week(original: Path, work: Path, add: float = 15.0, show_cost: bool = False) -> list[str]:
    """Check 2: a week typed over moves its row, the week, the totals and the Summary by what the change says."""
    before = openpyxl.load_workbook(original, data_only=True)
    s0, plan = summary(before), staffing(before)
    ws = plan["ws"]
    r, w = plan["rows"][0], plan["weeks"][min(plan["weeks"])]
    rate = _n(ws.cell(r, plan["cols"]["Bill rate"]).value)
    cost_rate = _n(ws.cell(r, plan["cols"]["Cost rate"]).value) if show_cost else 0.0
    edited = openpyxl.load_workbook(original)
    edited["Staffing"].cell(r, w).value = _n(ws.cell(r, w).value) + add
    path = work / f"edited-week-{original.name}"
    edited.save(path)
    after = openpyxl.load_workbook(recalculated(path, work), data_only=True)
    s1, p1 = summary(after), staffing(after)
    out = []

    def moved(what, a, b, by):
        if not same(_n(b) - _n(a), by):
            out.append(f"{original.name}: {what} moved by {_n(b) - _n(a)}, expected {by}")

    moved("the row total", ws.cell(r, plan["cols"]["Total"]).value, p1["ws"].cell(r, plan["cols"]["Total"]).value, add)
    moved("the row revenue", ws.cell(r, plan["cols"]["Revenue"]).value, p1["ws"].cell(r, plan["cols"]["Revenue"]).value, add * rate)
    moved("the week total", ws.cell(plan["total_row"], w).value, p1["ws"].cell(plan["total_row"], w).value, add)
    moved("the plan's hours", ws.cell(plan["total_row"], plan["cols"]["Total"]).value, p1["ws"].cell(plan["total_row"], plan["cols"]["Total"]).value, add)
    moved("Summary staffed hours", s0["Staffed hours"][1], s1["Staffed hours"][1], add)
    moved("Summary revenue", s0["Revenue"][1], s1["Revenue"][1], add * rate)
    pct = _n(s0[next(k for k in s0 if str(k).startswith("Contingency %"))][1])
    moved("Summary contingency", s0["Contingency"][1], s1["Contingency"][1], add * rate * pct)
    moved("Summary revenue with contingency", s0["Revenue with contingency"][1], s1["Revenue with contingency"][1], add * rate * (1 + pct))
    if show_cost:
        moved("the row cost", ws.cell(r, plan["cols"]["Cost"]).value, p1["ws"].cell(r, plan["cols"]["Cost"]).value, add * cost_rate)
        moved("Summary cost", s0["Cost"][1], s1["Cost"][1], add * cost_rate)
        rev1, cost1 = _n(s1["Revenue"][1]), _n(s1["Cost"][1])
        if not same(_n(s1["Margin without contingency"][1]), (rev1 - cost1) / rev1):
            out.append(f"{original.name}: the margin without contingency does not follow the edited revenue and cost")
    return out


def type_over_a_line(original: Path, work: Path, add: float = 7.0) -> list[str]:
    """Check 3: a line's hours typed over move its resolved hours, the total and the Summary's hours."""
    before = openpyxl.load_workbook(original, data_only=True)
    fe0, s0 = full_estimate_sheet(before), summary(before)
    ws, r = fe0["ws"], fe0["rows"][0]
    resolved = _n(ws.cell(r, fe0["cols"]["Resolved Hours"]).value)
    role = ws.cell(r, fe0["cols"]["Role used"]).value
    platform = ws.cell(r, fe0["cols"]["Platform"]).value
    edited = openpyxl.load_workbook(original)
    edited["Full Estimate"].cell(r, fe0["cols"]["Adjusted Hours"]).value = resolved + add
    path = work / f"edited-line-{original.name}"
    edited.save(path)
    after = openpyxl.load_workbook(recalculated(path, work), data_only=True)
    fe1, s1 = full_estimate_sheet(after), summary(after)
    out = []
    for what, a, b in [("the line's resolved hours", resolved, fe1["ws"].cell(r, fe0["cols"]["Resolved Hours"]).value),
                       ("the total hours", ws.cell(fe0["total_row"], fe0["cols"]["Resolved Hours"]).value,
                        fe1["ws"].cell(fe0["total_row"], fe0["cols"]["Resolved Hours"]).value),
                       ("Summary total hours", s0["Total hours"][1], s1["Total hours"][1]),
                       (f"Summary hours of {role}", s0[role][1], s1[role][1]),
                       (f"Summary hours on {platform}", s0[platform][1], s1[platform][1])]:
        if not same(_n(b) - _n(a), add):
            out.append(f"{original.name}: {what} moved by {_n(b) - _n(a)}, expected {add}")
    return out


def no_cost(original: Path) -> list[str]:
    """Check 4: a plain estimator's workbook holds no cost anywhere."""
    wb = openpyxl.load_workbook(original)
    out = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.strip().lower() in ("cost", "cost rate", "margin before contingency"):
                    out.append(f"{original.name}: {ws.title}!{c.coordinate} says {c.value!r}")
    return out


def main(argv: list[str]) -> int:
    work = Path(tempfile.mkdtemp(prefix="recalc-"))
    failures, count = [], 0
    if argv:
        for name in argv:
            path = Path(name)
            fails = compare_formula_cells(path, recalculated(path, work))
            print(("PASS  " if not fails else "FAIL  ") + path.name)
            failures += fails
            count += 1
    else:
        mixed = lines_of(MIXED)
        mixed[1]["adjusted_hours"], mixed[1]["current_hours"], mixed[1]["resolved_hours"] = 120, 120, 120
        cases = [("worked-estimator", lines_of(WORKED), MEDIUM, (), False, False),
                 ("worked-margin-viewer", lines_of(WORKED), MEDIUM, (), True, True),
                 ("mixed-estimator", mixed, MEDIUM, (), False, True),
                 ("mixed-margin-viewer", mixed, {**MEDIUM, "risk": "High"}, (), True, False),
                 ("adjusted-margin-viewer", lines_of(WORKED), MEDIUM, (cell("pm", 3, 30), cell("qa", 2, 0)), True, True)]
        for name, lines, deal, cells, show_cost, ticked in cases:
            content, _fe = workbook(lines, deal, cells=cells, show_cost=show_cost, include_contingency=ticked)
            path = work / f"{name}.xlsx"
            path.write_bytes(content)
            fails = (compare_formula_cells(path, recalculated(path, work)) + type_over_a_week(path, work, show_cost=show_cost)
                     + type_over_a_line(path, work) + ([] if show_cost else no_cost(path)))
            print(("PASS  " if not fails else "FAIL  ") + name)
            failures += fails
            count += 1
    for f in failures:
        print("   ", f)
    print(f"{count - len({f.split(':')[0] for f in failures})} of {count} passed" if not failures else f"{len(failures)} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
