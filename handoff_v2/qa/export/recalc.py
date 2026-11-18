"""Recalculate an exported workbook in LibreOffice and compare it with the application's figures
(PLAN.md §52.9, §53.4 P10; document 09 TRD-V2-EXP-001..003).

What it proves, for each workbook:

  1  every formula cell, recalculated by LibreOffice from the workbook's own inputs, equals the value the
     application wrote beside the formula (so the file reads the same before and after recalculation,
     and the formulas state the application's arithmetic);
  2  a staffing week typed over moves its row total, its row revenue, its week total, the total hours,
     the total revenue and, through them, the Summary, by amounts worked here from the change alone;
  3  a scope hour and a parameter typed over give the plan the engine gives on the edited inputs;
  4  changed beyond what its sheets can carry (a project longer than the week columns, scope on a platform and role
     with no lane) the workbook says so on Summary and Staffing, and a platform added through a spare lane is staffed
     as the engine staffs it, its Solution Architect included.

Run with no argument it builds its own workbooks from SYNTHETIC scopes (no database, no client data):
the workbook example, a three-platform scope with MuleSoft, Change Management, an assessment and a
scoped Architect, and an adjusted plan, for an estimator and for a Margin Viewer.

    .venv/bin/python handoff_v2/qa/export/recalc.py            # the synthetic set
    .venv/bin/python handoff_v2/qa/export/recalc.py file.xlsx  # one exported file: checks 1 and 2

LibreOffice (`soffice`) must be installed. It keeps the values stored in a file it did not write
unless told to recalculate on load, so the script runs it on a profile of its own with that set.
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
from app.modules import adjustments, describe, export_workbook, full_estimate  # noqa: E402,F401

SEED = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())
BANDS = json.loads((REPO / "handoff" / "sources" / "estimating" / "shared_role_bands.json").read_text())
TOLERANCE = 1e-6
PROFILE = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="ODFRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""


def seeded_params() -> dict:
    """The seeded rule set, with the shared roles' weekly values from the checksummed source."""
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
    done = subprocess.run([soffice, f"-env:UserInstallation=file://{profile}", "--headless", "--norestore", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                           "--outdir", str(out), str(path)], capture_output=True, text=True, timeout=180)
    result = out / path.name
    if not result.exists():
        raise SystemExit(f"LibreOffice did not write {result}: {done.stdout} {done.stderr}")
    return result


# ---------------- reading a workbook ----------------

def same(a, b) -> bool:
    if a in (None, "") and b in (None, ""):
        return True
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(float(a) - float(b)) <= TOLERANCE * max(1.0, abs(float(a)), abs(float(b)))
    return str(a) == str(b)


def formula_cells(path: Path) -> list[tuple[str, str]]:
    wb = openpyxl.load_workbook(path)
    return [(ws.title, c.coordinate) for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]


def compare_formula_cells(original: Path, recalc: Path) -> list[str]:
    """Check 1: every formula cell's recalculated value against the value the application wrote."""
    wrote = openpyxl.load_workbook(original, data_only=True)
    after = openpyxl.load_workbook(recalc, data_only=True)
    cells = formula_cells(original)
    if not cells:
        return ["the workbook has no formula"]
    out = []
    for sheet, at in cells:
        a, b = wrote[sheet][at].value, after[sheet][at].value
        if not same(a, b):
            out.append(f"{sheet}!{at}: the application wrote {a!r}, recalculated {b!r}")
    return out


def staffing(wb) -> dict:
    """Where things are on the Staffing sheet: the week columns, the total, rate and revenue columns, the rows."""
    ws = wb["Staffing"]
    head = next(r for r in range(1, 12) if ws.cell(r, 1).value == "Role")
    cols = {ws.cell(head, c).value: c for c in range(1, ws.max_column + 1) if ws.cell(head, c).value is not None}
    rows = {}
    r = head + 1
    while ws.cell(r, 1).value != "Total hours":
        if r > ws.max_row:
            raise SystemExit("the Staffing sheet has no Total hours row")
        # two rows can carry one role and platform (the Offshore map sends both lanes to one role): the row number tells them apart
        rows[(ws.cell(r, 1).value, ws.cell(r, 2).value, r)] = r
        r += 1
    return {"ws": ws, "head": head, "cols": cols, "rows": rows, "total_row": r,
            "weeks": {v: c for v, c in cols.items() if isinstance(v, int)}}


def summary(wb) -> dict:
    ws = wb["Summary"]
    return {ws.cell(r, 1).value: ws.cell(r, 2).value for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value is not None}


def no_typed_total(path: Path) -> list[str]:
    """No total, revenue, cost or margin cell holds a typed number where a formula belongs."""
    wb = openpyxl.load_workbook(path)
    out = []
    s = staffing(wb)
    ws = s["ws"]
    money = [c for label, c in s["cols"].items() if label in ("Total", "Bill rate", "Revenue", "Cost rate", "Cost")]
    for r in list(s["rows"].values()) + [s["total_row"]]:
        for c in money:
            v = ws.cell(r, c).value
            if v is not None and not (isinstance(v, str) and v.startswith("=")):
                out.append(f"Staffing!{ws.cell(r, c).coordinate} holds the typed value {v!r}")
    for c in s["weeks"].values():
        v = ws.cell(s["total_row"], c).value
        if not (isinstance(v, str) and v.startswith("=")):
            out.append(f"Staffing!{ws.cell(s['total_row'], c).coordinate} (a week total) holds {v!r}")
    sm = wb["Summary"]
    for r in range(1, sm.max_row + 1):
        if sm.cell(r, 1).value in ("Total hours", "Build hours", "Staffed hours", "Total weeks", "Revenue", "Contingency", "Revenue with contingency", "Cost"):
            v = sm.cell(r, 2).value
            if not (isinstance(v, str) and v.startswith("=")):
                out.append(f"Summary: {sm.cell(r, 1).value} holds the typed value {v!r}")
    return out


# ---------------- check 2: a week typed over ----------------

def type_over_a_week(original: Path, work: Path, add: float = 15.0) -> list[str]:
    """Type a new figure into one staffing week and check what moves, against amounts worked from the change alone."""
    before = openpyxl.load_workbook(original, data_only=True)
    s = staffing(before)
    ws = s["ws"]
    # the first staffed row and a week it works in
    key, r = next((k, r) for k, r in s["rows"].items() if _n(ws.cell(r, s["cols"]["Total"]).value) > 0 and _formula_week(original, r, s))
    week = next(w for w, c in sorted(s["weeks"].items()) if _n(ws.cell(r, c).value) > 0)
    col = s["weeks"][week]
    old = _n(ws.cell(r, col).value)
    rate = _n(ws.cell(r, s["cols"]["Bill rate"]).value)
    sm = summary(before)
    edited = work / f"edited-{original.name}"
    wb = openpyxl.load_workbook(original)
    wb["Staffing"].cell(r, col).value = old + add
    wb.save(edited)
    after = openpyxl.load_workbook(recalculated(edited, work), data_only=True)
    a, asm = staffing(after), summary(after)
    aws = a["ws"]
    tot, rev = s["cols"]["Total"], s["cols"]["Revenue"]
    pct = _n(sm.get("Contingency %"))
    expect = {
        f"the cell {key[0]} week {week}": (aws.cell(r, col).value, old + add),
        "its row total": (aws.cell(r, tot).value, _n(ws.cell(r, tot).value) + add),
        "its row revenue": (aws.cell(r, rev).value, round(_n(ws.cell(r, rev).value) + add * rate, 2)),
        "its week total": (aws.cell(a["total_row"], col).value, _n(ws.cell(s["total_row"], col).value) + add),
        "the total hours": (aws.cell(a["total_row"], tot).value, _n(ws.cell(s["total_row"], tot).value) + add),
        "the total revenue": (aws.cell(a["total_row"], rev).value, round(_n(ws.cell(s["total_row"], rev).value) + add * rate, 2)),
        "Summary staffed hours": (asm["Staffed hours"], _n(sm["Staffed hours"]) + add),
        "Summary revenue": (asm["Revenue"], round(_n(sm["Revenue"]) + add * rate, 2)),
        "Summary contingency": (asm["Contingency"], round((_n(sm["Revenue"]) + add * rate) * pct, 2)),
        "Summary revenue with contingency": (asm["Revenue with contingency"],
                                             round(_n(sm["Revenue"]) + add * rate + round((_n(sm["Revenue"]) + add * rate) * pct, 2), 2)),
    }
    if "Cost" in s["cols"]:
        cost_rate = _n(ws.cell(r, s["cols"]["Cost rate"]).value)
        expect["its row cost"] = (aws.cell(r, s["cols"]["Cost"]).value, round(_n(ws.cell(r, s["cols"]["Cost"]).value) + add * cost_rate, 2))
        expect["Summary cost"] = (asm["Cost"], round(_n(sm["Cost"]) + add * cost_rate, 2))
        revenue, cost = _n(sm["Revenue"]) + add * rate, _n(sm["Cost"]) + add * cost_rate
        expect["Summary margin without contingency"] = (asm["Margin without contingency"], (revenue - cost) / revenue)
    out = [f"{name}: {got!r}, expected {want!r}" for name, (got, want) in expect.items() if not same(got, want)]
    # nothing else on the plan moved: every other row's total is what it was
    for k, rr in s["rows"].items():
        if rr != r and not same(aws.cell(rr, tot).value, ws.cell(rr, tot).value):
            out.append(f"the row {k} moved: {aws.cell(rr, tot).value!r}")
    return out


def _formula_week(path: Path, r: int, s: dict) -> bool:
    """Whether the row has a week still on its formula (a cell adjusted in the application is already a typed number)."""
    ws = openpyxl.load_workbook(path)["Staffing"]
    return any(isinstance(ws.cell(r, c).value, str) for c in s["weeks"].values())


def _n(v) -> float:
    return float(v) if isinstance(v, (int, float)) else 0.0


# ---------------- synthetic workbooks ----------------

def line(n: int, platform: str, role: str, hours: float, *, adjusted: float | None = None, quantity: float = 1, kind: str = "CUSTOM") -> dict:
    """A scope line as the estimate stores it: one figure for every level unless `adjusted` sets the hours."""
    resolved = adjusted if adjusted is not None else hours * quantity
    return {"line_id": str(uuid.uuid5(uuid.NAMESPACE_OID, f"synthetic-{n}")), "line_no": n, "line_kind": kind, "si_id": None if kind == "CUSTOM" else f"SI-SYN-{n:03d}",
            "snap_platform": platform, "snap_group": "Synthetic", "snap_template_name": f"Synthetic scope {n}", "snap_description": "Synthetic line for the export check",
            "snap_assumptions": None, "snap_estimating_factor": "Fixed Estimate", "snap_role": role, "snap_level_1_hours": hours, "snap_level_2_hours": hours,
            "snap_level_3_hours": hours, "selected_complexity": 2, "quantity": quantity, "adjusted_hours": adjusted,
            "adjustment_reason": "synthetic reason" if adjusted is not None else None, "resolved_hours": resolved, "current_hours": resolved,
            "deal_assumptions": None, "capability_attribution": [], "offering_resolution": None}


def engine_result(lines: list[dict], deal: dict, params: dict, rates: dict, cells=()):
    result = run_engine([{"id": l["line_id"], "line_no": l["line_no"], "platform": l["snap_platform"], "role": l["snap_role"], "hours": l["current_hours"]}
                         for l in lines], deal, params, rates)
    summary_, _dropped, _checks = adjustments.apply(result, [dict(c) for c in cells], params)
    return result, summary_


def workbook(lines: list[dict], deal: dict, *, cells=(), show_cost: bool = False, include_contingency: bool = False,
             params: dict | None = None, rates: dict | None = None) -> tuple[bytes, dict]:
    """A workbook of a synthetic estimate, built as the application builds it, and the full estimate it holds."""
    params = params or seeded_params()
    rates = rates or SEED["rates"]
    result, adjusted = engine_result(lines, deal, params, rates, cells)
    settings = {"complexity": deal["complexity"], "risk": deal["risk"], "new_logo": deal["newLogo"], "location": deal["location"]}
    fe = full_estimate.plain(full_estimate.from_engine(result, rule_version="synthetic-rules", rate_card_version="synthetic-card", settings=settings,
                                                       params=params, adjustments=adjusted, include_contingency=include_contingency))
    by_id = {l["line_id"]: l for l in lines}
    for traced in fe["lines"]:
        traced["line_no"] = by_id[traced["line_id"]]["line_no"]
    content = export_workbook.build(
        est={"estimate_name": "Synthetic estimate", "client_name": "Synthetic client"}, rev={"revision_no": 1, "overall_complexity": deal["complexity"],
                                                                                           "risk_level": deal["risk"], "new_logo": deal["newLogo"],
                                                                                           "delivery_location": deal["location"]},
        lines=lines, exported_by="synthetic@example.com", offering_groups={l["line_id"]: "Not resolved to an offering" for l in lines}, fe=fe,
        params=params, rates=rates, rule_version="synthetic-rules", rate_card_version="synthetic-card", show_cost=show_cost, gate_results=None,
        figures_note=None, include_contingency=include_contingency)
    return content, fe


MEDIUM = {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"}
WORKED = [("Financial Services Cloud", "Developer", 320), ("Financial Services Cloud", "Consultant", 160)]
MIXED = [("Financial Services Cloud", "Developer", 410), ("Financial Services Cloud", "Consultant", 95), ("MuleSoft", "Developer", 130),
         ("Experience Cloud", "Consultant", 60), ("Change Management", "Change Management Consultant", 28), ("Data Migration", "Data Architect", 50),
         ("Marketing Cloud", "Solution Architect", 100), ("Financial Services Cloud", "Architect", 40)]


def lines_of(rows) -> list[dict]:
    return [line(i, *row) for i, row in enumerate(rows, 1)]


def cell(row_key: str, week: int, hours: float) -> dict:
    return {"row_key": row_key, "week_no": week, "hours": Decimal(str(hours)), "adjusted_by": "synthetic@example.com", "adjusted_at": None}


def plan_of(path: Path) -> list:
    """The staffed rows of a (recalculated) workbook, sorted: (role, platform, [hours of week 1, 2, …])."""
    s = staffing(openpyxl.load_workbook(path, data_only=True))
    ws = s["ws"]
    out = []
    for (role, platform, _r), r in s["rows"].items():
        weekly = [round(_n(ws.cell(r, c).value), 6) for _w, c in sorted(s["weeks"].items())]
        if any(weekly):
            out.append((role, platform, weekly))
    return sorted(out)


def plan_of_engine(fe: dict, weeks: int) -> list:
    """The run's rows in the same shape, over the workbook's week columns."""
    return sorted((r["staffing_role"], r["platform_scope"], ([round(float(h), 6) for h in r["weekly_hours"]] + [0.0] * weeks)[:weeks]) for r in fe["rows"])


def plan_differences(got: list, want: list, what: str) -> list[str]:
    if got == want:
        return []
    return [f"{what}: the workbook gives {g}, the engine {w}" for g, w in zip(got + [None] * len(want), want + [None] * len(got)) if g != w][:6]


def edited_inputs_match_the_engine(work: Path) -> list[str]:
    """Check 3: type over a scope hour and a parameter in the workbook; the recalculated plan is the engine's on those inputs."""
    out = []
    lines = lines_of(MIXED)
    content, _fe = workbook(lines, MEDIUM, show_cost=True)
    original = work / "inputs.xlsx"
    original.write_bytes(content)
    wb = openpyxl.load_workbook(original)
    scope = wb["Scope"]
    head = next(r for r in range(1, 12) if scope.cell(r, 1).value == "Line")
    cols = {scope.cell(head, c).value: c for c in range(1, scope.max_column + 1)}
    # line 1's hours from 410 to 600: a fourth sprint, a longer build
    for name in ("Level 1 Hours", "Level 2 Hours", "Level 3 Hours"):
        scope.cell(head + 1, cols[name]).value = 600
    # and the Project Manager's share from 25 % to 40 %, High complexity
    par = wb["Parameters"]
    for r in range(1, par.max_row + 1):
        if par.cell(r, 3).value == "ratioRoles.projectManagerPct":
            par.cell(r, 2).value = 0.4
        if par.cell(r, 1).value == "Overall complexity":
            par.cell(r, 2).value = "High"
    edited = work / "inputs-edited.xlsx"
    wb.save(edited)
    params = seeded_params()
    params["ratioRoles"]["projectManagerPct"] = 0.4
    changed = lines_of([("Financial Services Cloud", "Developer", 600)] + MIXED[1:])
    result, _ = engine_result(changed, {**MEDIUM, "complexity": "High"}, params, SEED["rates"])
    fe = full_estimate.plain(full_estimate.from_engine(result, rule_version="x", rate_card_version="x", params=params,
                                                       settings={"complexity": "High", "risk": "Medium", "new_logo": False, "location": "Onshore"}))
    got = plan_of(recalculated(edited, work))
    weeks = len(got[0][2])
    if fe["derived"]["total_weeks"] > weeks:
        return [f"the edited project is {fe['derived']['total_weeks']} weeks long and the sheet has {weeks} week columns: choose a smaller edit"]
    return out + plan_differences(got, plan_of_engine(fe, weeks), "after the edits")


def _scope_columns(wb):
    scope = wb["Scope"]
    head = next(r for r in range(1, 12) if scope.cell(r, 1).value == "Line")
    return scope, head, {scope.cell(head, c).value: c for c in range(1, scope.max_column + 1)}


def _add_scope_row(wb, n_lines: int, platform: str, counts_as: str, hours: float) -> None:
    """A line typed into the first spare row of Scope, as the note under its total asks."""
    scope, head, cols = _scope_columns(wb)
    r = head + 1 + n_lines
    values = {"Line": n_lines + 1, "Platform": platform, "Role": counts_as, "Role used": counts_as, "Quantity": 1, "Level": 2, "Level 1 Hours": hours, "Level 2 Hours": hours,
              "Level 3 Hours": hours, "Platform (rules)": platform, "Counts as": counts_as}
    for name, value in values.items():
        scope.cell(r, cols[name]).value = value


def _add_spare_lane(wb, n_lanes: int, platform: str, role: str) -> None:
    """The platform and role typed into the first spare lane row of Calc."""
    calc = wb["Calc"]
    head = next(r for r in range(1, calc.max_row + 1) if calc.cell(r, 1).value == "Lane" and calc.cell(r, 2).value == "Platform")
    calc.cell(head + 1 + n_lanes, 2).value = platform
    calc.cell(head + 1 + n_lanes, 3).value = role


def capacity_and_spare_rows(work: Path) -> list[str]:
    """Beyond what its sheets can carry the workbook says so, and inside it an added platform is staffed as the engine staffs it
    (QA review of P10, D1 to D3). Scope hours on a role the rules do not count are named, and enter the plan once the role is one
    the rules count (PLAN 53.9 answer 9)."""
    out = []
    lines = lines_of(MIXED)
    content, fe = workbook(lines, MEDIUM, show_cost=True)
    original = work / "capacity.xlsx"
    original.write_bytes(content)
    labels = ("Week columns of Staffing", "Build hours carried by the lanes", "Spare rows of Scope")
    untouched = summary(openpyxl.load_workbook(recalculated(original, work), data_only=True))
    out += [f"untouched, {label} reads {untouched.get(label)!r}" for label in labels if untouched.get(label) != "OK"]

    # scope lines whose role the rules do not count (PLAN 53.9 answer 9): the two Architect lines, 100 + 40 hours, are named as left out;
    # with the second counted as a Developer its 40 hours are build hours and the plan is the engine's on that scope
    left_out = "Scope hours not in the estimate"
    if not str(untouched.get(left_out)).startswith("Check: 140 scope hours"):
        out.append(f"with 140 hours on Architect lines, Summary says {untouched.get(left_out)!r}")
    # the Summary's total says the part that is not in the estimate, beside the figure (QA review of P10b, F2)
    sm = openpyxl.load_workbook(recalculated(original, work), data_only=True)["Summary"]
    beside_total = next((sm.cell(r, 3).value for r in range(1, sm.max_row + 1) if sm.cell(r, 1).value == "Total hours"), None)
    if beside_total != "140 of them not in the estimate":
        out.append(f"beside Total hours the Summary says {beside_total!r}")
    # the Solution Architect's own rule is explained because a line left out names that role (F3), in the rule set's words
    if "A Solution Architect is staffed from the platform's build hours (25 % of the weekly build load)" not in str(untouched.get(left_out)):
        out.append(f"the Solution Architect's rule is missing from {untouched.get(left_out)!r}")
    wb = openpyxl.load_workbook(original)
    scope, head, cols = _scope_columns(wb)
    scope.cell(head + 8, cols["Counts as"]).value = "Developer"
    counted = work / "capacity-role-changed.xlsx"
    wb.save(counted)
    counted_path = recalculated(counted, work)
    said = summary(openpyxl.load_workbook(counted_path, data_only=True))
    if not str(said.get(left_out)).startswith("Check: 100 scope hours"):
        out.append(f"with one Architect line counted as a Developer, Summary says {said.get(left_out)!r}")
    # the sentence is built from the Parameters cells: with the Solution Architect line counted too, only "Architect" lines could
    # remain, and with none left the cell reads OK
    wb = openpyxl.load_workbook(original)
    scope, head, cols = _scope_columns(wb)
    scope.cell(head + 7, cols["Counts as"]).value = "Consultant"
    only_architect = work / "capacity-architect-only.xlsx"
    wb.save(only_architect)
    said_one = summary(openpyxl.load_workbook(recalculated(only_architect, work), data_only=True))
    if not str(said_one.get(left_out)).startswith("Check: 40 scope hours") or "is staffed from the platform's build hours" in str(said_one.get(left_out)):
        out.append(f"with only the Architect line left out, Summary says {said_one.get(left_out)!r}")
    as_developer = lines[:7] + [line(8, "Financial Services Cloud", "Developer", 40)]
    result, _ = engine_result(as_developer, MEDIUM, seeded_params(), SEED["rates"])
    want = full_estimate.plain(full_estimate.from_engine(result, rule_version="x", rate_card_version="x", params=seeded_params(),
                                                         settings={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}))
    got = plan_of(counted_path)
    out += plan_differences(got, plan_of_engine(want, len(got[0][2])), "with an Architect line counted as a Developer")

    # D1: line 1 from 410 to 9,000 hours: a build far longer than the week columns
    wb = openpyxl.load_workbook(original)
    scope, head, cols = _scope_columns(wb)
    for name in ("Level 1 Hours", "Level 2 Hours", "Level 3 Hours"):
        scope.cell(head + 1, cols[name]).value = 9000
    longer = work / "capacity-longer.xlsx"
    wb.save(longer)
    after = openpyxl.load_workbook(recalculated(longer, work), data_only=True)
    said = summary(after)
    weeks = len(staffing(after)["weeks"])
    if not (isinstance(said["Total weeks"], (int, float)) and said["Total weeks"] > weeks):
        out.append(f"the edit was meant to pass the week columns: {said['Total weeks']} weeks, {weeks} columns")
    if not str(said["Week columns of Staffing"]).startswith("Check: the project is now"):
        out.append(f"past the last week column, Summary says {said['Week columns of Staffing']!r}")
    if not str(after["Staffing"].cell(3, 1).value or "").startswith("Check:"):
        out.append(f"past the last week column, Staffing says {after['Staffing'].cell(3, 1).value!r} above its plan")
    sm = after["Summary"]
    beside = {sm.cell(r, 1).value: sm.cell(r, 3).value for r in range(1, sm.max_row + 1)}
    for label in ("Staffed hours", "Revenue"):
        if not str(beside.get(label) or "").startswith("Check:"):
            out.append(f"past the last week column, nothing beside {label} says its figure is short")

    # D3: 200 Developer hours on a platform the estimate did not have, with no lane: named as left out
    wb = openpyxl.load_workbook(original)
    _add_scope_row(wb, len(lines), "Data Cloud", "Developer", 200)
    no_lane = work / "capacity-no-lane.xlsx"
    wb.save(no_lane)
    said = summary(openpyxl.load_workbook(recalculated(no_lane, work), data_only=True))
    if not str(said["Build hours carried by the lanes"]).startswith("Check: 200 build hours"):
        out.append(f"with scope on a platform and role that has no lane, Summary says {said['Build hours carried by the lanes']!r}")

    # D2: the same line WITH its spare lane: every check OK, and the plan is the engine's, its Solution Architect included
    wb = openpyxl.load_workbook(original)
    _add_scope_row(wb, len(lines), "Data Cloud", "Developer", 200)
    _add_spare_lane(wb, len(fe["lanes"]), "Data Cloud", "Developer")
    with_lane = work / "capacity-with-lane.xlsx"
    wb.save(with_lane)
    recalc_path = recalculated(with_lane, work)
    said = summary(openpyxl.load_workbook(recalc_path, data_only=True))
    out += [f"with the lane added, {label} reads {said.get(label)!r}" for label in labels if said.get(label) != "OK"]
    added = lines + [line(len(lines) + 1, "Data Cloud", "Developer", 200)]
    result, _ = engine_result(added, MEDIUM, seeded_params(), SEED["rates"])
    want = full_estimate.plain(full_estimate.from_engine(result, rule_version="x", rate_card_version="x", params=seeded_params(),
                                                         settings={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}))
    if ("Solution Architect", "Data Cloud") not in [(r["staffing_role"], r["platform_scope"]) for r in want["rows"]]:
        out.append("the engine was expected to staff a Solution Architect for the added platform")
    got = plan_of(recalc_path)
    out += plan_differences(got, plan_of_engine(want, len(got[0][2])), "with a platform added through a spare lane")
    if not same(said["Staffed hours"], float(want["totals"]["staffed_hours"])) or not same(said["Revenue"], float(want["totals"]["revenue"])):
        out.append(f"with a platform added: Summary {said['Staffed hours']} h and {said['Revenue']}, the engine {want['totals']['staffed_hours']} h and {want['totals']['revenue']}")
    return out


def check(path: Path, work: Path, *, edit: bool = True) -> list[str]:
    found = no_typed_total(path)
    found += compare_formula_cells(path, recalculated(path, work))
    if edit:
        found += type_over_a_week(path, work)
    return found


def synthetic_set(work: Path) -> dict[str, list[str]]:
    cases = {
        "worked-example": dict(lines=lines_of(WORKED), deal=MEDIUM),
        "worked-example-margin-viewer": dict(lines=lines_of(WORKED), deal=MEDIUM, show_cost=True, include_contingency=True),
        "three-platforms": dict(lines=lines_of(MIXED), deal={**MEDIUM, "location": "Nearshore"}, show_cost=True),
        "high-new-logo-offshore": dict(lines=lines_of([("Financial Services Cloud", "Developer", 2000), ("Financial Services Cloud", "Consultant", 700)]),
                                       deal={"complexity": "High", "risk": "High", "newLogo": True, "location": "Offshore"}, include_contingency=True),
        "low-small": dict(lines=lines_of([("Data Cloud", "Consultant", 140)]), deal={"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"}),
        "adjusted": dict(lines=lines_of(WORKED), deal=MEDIUM, show_cost=True,
                         cells=[cell("pm", 1, 30), cell("pm", 2, 30)] + [cell("qa", w, 0) for w in range(5, 20)]),
        "library-hours-set-by-hand": dict(lines=[line(1, "Financial Services Cloud", "Developer", 240, adjusted=320, kind="GSIM"),
                                                 line(2, "Financial Services Cloud", "Consultant", 80, quantity=2, kind="GSIM")], deal=MEDIUM),
    }
    results = {}
    for name, case in cases.items():
        content, fe = workbook(**case)
        path = work / f"{name}.xlsx"
        path.write_bytes(content)
        found = check(path, work)
        # the plan the workbook holds, recalculated, is the run's (adjusted cells included)
        got = plan_of(recalculated(path, work))
        found += plan_differences(got, plan_of_engine(fe, len(got[0][2]) if got else 0), "the plan")
        results[name] = found
    results["edited scope hour and parameter"] = edited_inputs_match_the_engine(work)
    results["beyond capacity, and a platform added through a spare lane"] = capacity_and_spare_rows(work)
    return results


def main(argv: list[str]) -> int:
    with tempfile.TemporaryDirectory(prefix="export-recalc-") as tmp:
        work = Path(tmp)
        if len(argv) > 1:
            source = Path(argv[1]).resolve()
            copy_ = work / source.name
            shutil.copyfile(source, copy_)
            results = {source.name: check(copy_, work)}
        else:
            results = synthetic_set(work)
    failed = 0
    for name, found in results.items():
        print(f"{'PASS' if not found else 'FAIL'}  {name}")
        for f in found[:25]:
            print(f"        {f}")
        failed += bool(found)
    print(f"{len(results) - failed} of {len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
