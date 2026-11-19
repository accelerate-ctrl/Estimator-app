"""P10 (PLAN.md §52.9, §53.4 P10; document 09 TRD-V2-EXP-001..003): every estimate export is one formula
workbook, in every state.

The synthetic estimate is the workbook example of `refined_estimates.py` (Developer 320 h and Consultant
160 h on one platform, Medium, Onshore), whose figures are worked by hand there: 19 weeks, 2,320 staffed
hours, revenue 527,625, cost 199,635, contingency 5 % = 26,381.25.

Proved here: the nine sheets; formulas present, each with its value, in every state (calculated, adjusted,
not yet calculated, failing a gate); no total, revenue, cost or margin cell holding a typed number; the
plan and the totals equal to the screen's; an adjusted cell written as the adjusted number, shaded, with
the rules' figure in a note; the tick a Parameters cell the Summary reads; cost only for a Margin Viewer,
with nothing in an estimator's file from which a cost rate could be read; and, where LibreOffice is
installed, the recalculated file equal to the written one and a typed-over week moving its row, its
column and the Summary (`handoff_v2/qa/export/recalc.py`)."""
import io
import re
import shutil
import sys
import zipfile
from decimal import Decimal as D
from pathlib import Path

import openpyxl
import pytest

from conftest import TESTER, make_estimate
from refined_estimates import PLATFORM, WORKED_ROWS, add_line, calculate, worked_estimate
from test_v2_api import MARGIN_VIEWER, margin_viewer  # noqa: F401 (fixture)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "handoff_v2" / "qa" / "export"))
import recalc  # noqa: E402

SHEETS = ["Scope", "Parameters", "Rates", "Calc", "Phases", "Staffing", "Summary", "Description", "Lines traced"]
needs_libreoffice = pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice is not installed")


def export(client, rev, headers=TESTER) -> bytes:
    job = client.post(f"/api/revisions/{rev}/export", headers=headers)
    assert job.status_code == 201, job.text
    return client.get(job.json()["download_url"], headers=headers).content


def books(content: bytes):
    """The workbook twice: as written (formulas) and as a viewer that does not calculate reads it (values)."""
    return openpyxl.load_workbook(io.BytesIO(content)), openpyxl.load_workbook(io.BytesIO(content), data_only=True)


def saved(tmp_path, content: bytes, name="export.xlsx") -> Path:
    path = tmp_path / name
    path.write_bytes(content)
    return path


def summary(values) -> dict:
    ws = values["Summary"]
    return {ws.cell(r, 1).value: ws.cell(r, 2).value for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value is not None}


def every_formula_has_its_value(formulas, values) -> list[str]:
    """Formula cells with no stored value. A formula that can come to an empty text (it carries `""`, or only points
    at another cell) stores one legitimately; whether each stored value is the right one is what the recalculation
    tests prove."""
    pointer = re.compile(r"^=(?:'?[\w ]+'?!)?\$?[A-Z]+\$?\d+$")
    out = []
    for ws in formulas:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("=") and '""' not in c.value and not pointer.match(c.value) \
                        and values[ws.title][c.coordinate].value is None:
                    out.append(f"{ws.title}!{c.coordinate} {c.value}")
    return out


@pytest.fixture
def calculated(client, writer):
    _est, rev = worked_estimate(client)
    assert calculate(client, rev).status_code == 200
    return rev


def test_a_calculated_estimate_exports_the_nine_sheets_in_formulas_with_their_values(client, calculated, tmp_path):
    content = export(client, calculated)
    formulas, values = books(content)
    assert formulas.sheetnames == SHEETS and all(ws.sheet_state == "visible" for ws in formulas)
    # formulas are there, and each carries the value it comes to
    count = sum(1 for ws in formulas for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("="))
    assert count > 300 and every_formula_has_its_value(formulas, values) == []
    assert recalc.no_typed_total(saved(tmp_path, content)) == []
    # the Summary reads as the screen does, before any recalculation
    s = summary(values)
    assert (s["Total hours"], s["Build hours"], s["Staffed hours"], s["Total weeks"]) == (480, 480, 2320, 19)
    assert (s["Revenue"], s["Include contingency"], s["Contingency %"], s["Contingency"], s["Revenue with contingency"]) == (527625, "No", 0, 0, 527625)
    # the checks are the application's one list, as Results shows them
    served = client.get(f"/api/revisions/{calculated}", headers=TESTER).json()["checks"]
    sheet = values["Summary"]
    listed = [(sheet.cell(r, 1).value, sheet.cell(r, 2).value) for r in range(1, sheet.max_row + 1) if sheet.cell(r, 1).value in ("OK", "Check")]
    assert listed == [("OK" if c["ok"] else "Check", c["text"]) for c in served] and len(listed) == 14     # 14 since INCOMPLETE_LINES (PLAN.md §53.9 answer 16)
    # and every one of those is a formula on another sheet
    sf = summary(formulas)
    assert sf["Staffed hours"].startswith("=Staffing!") and sf["Revenue"].startswith("=Staffing!") and sf["Total weeks"].startswith("=Phases!")
    assert sf["Include contingency"] == "=Include_Contingency" and "Include_Contingency" in sf["Contingency %"]
    assert sf["Total hours"] == "=Total_Scope" and sf["Build hours"] == "=Total_Build"


def test_the_staffing_sheet_is_the_screens_plan_in_formulas(client, calculated, tmp_path):
    content = export(client, calculated)
    fe = client.get(f"/api/revisions/{calculated}", headers=TESTER).json()["full_estimate"]
    plan = recalc.staffing(books(content)[1])
    ws = plan["ws"]
    shown = {(role, platform): r for (role, platform, _r), r in plan["rows"].items() if ws.cell(r, plan["cols"]["Total"]).value}
    assert len(shown) == len(fe["rows"]) == len(WORKED_ROWS)
    for row in fe["rows"]:
        r = shown[(row["staffing_role"], row["platform_scope"])]
        assert [ws.cell(r, plan["weeks"][w]).value for w in range(1, 20)] == [float(h) for h in row["weekly_hours"]], row["row_key"]
        assert ws.cell(r, plan["cols"]["Total"]).value == float(row["hours"]) and ws.cell(r, plan["cols"]["Revenue"]).value == float(row["revenue"])
        assert ws.cell(r, plan["cols"]["Bill rate"]).value == float(row["bill_rate"])
    # hand arithmetic: week 1 is 5 + 5 + 20 + 20 + 20 = 70 hours; week 5 is 70 + 40 + 20 + 20 = 150
    assert ws.cell(plan["total_row"], plan["weeks"][1]).value == 70 and ws.cell(plan["total_row"], plan["weeks"][5]).value == 150
    assert ws.cell(plan["total_row"], plan["cols"]["Total"]).value == 2320 and ws.cell(plan["total_row"], plan["cols"]["Revenue"]).value == 527625
    # a week cell is a formula on its row's two segments in Calc; no by-week money rows
    formulas = recalc.staffing(books(content)[0])
    pm = next(r for (role, _p, _r), r in formulas["rows"].items() if role == "=Calc!$B$" + str(0) or True and formulas["ws"].cell(_r, 1).value)
    week = formulas["ws"].cell(pm, formulas["weeks"][1]).value
    assert week.startswith("=IF(AND(") and week.count("Calc!") == 6
    text = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert "Revenue by week" not in text and "Cost by week" not in text
    # the phases by formula, to 19 weeks
    phases = books(content)[1]["Phases"]
    assert [phases.cell(r, 2).value for r in range(4, 12)] == [1, 2, 1, 8, 2, 2, 1, 2] and phases.cell(12, 4).value == 19
    assert books(content)[0]["Phases"].cell(5, 3).value == "=D4+1" and books(content)[0]["Phases"].cell(4, 2).value.startswith("=Calc!")


def test_cells_adjusted_in_the_application_are_the_adjusted_numbers_shaded_with_the_rules_figure(client, calculated, tmp_path):
    """The Project Manager's week 1 from 20 to 30: 390 hours, 10 × 255 = 2,550 more revenue. QA zeroed in every week leaves the plan."""
    put = lambda body: client.put(f"/api/revisions/{calculated}/staffing-adjustments", headers=TESTER, json=body)  # noqa: E731
    assert put({"row_key": "pm", "hours": 30, "scope": "week", "week_no": 1}).status_code == 200
    assert put({"row_key": "qa", "hours": 0, "scope": "row"}).status_code == 200
    assert client.put(f"/api/revisions/{calculated}/settings", headers=TESTER, json={"include_contingency": True}).status_code == 200
    content = export(client, calculated)
    formulas, values = books(content)
    assert every_formula_has_its_value(formulas, values) == [] and recalc.no_typed_total(saved(tmp_path, content)) == []
    plan, raw = recalc.staffing(values), recalc.staffing(formulas)
    row = lambda role: next(r for (name, _p, _r), r in plan["rows"].items() if name == role)  # noqa: E731
    pm, qa = row("Project Manager"), row("Offshore QA Engineer")
    cell = raw["ws"].cell(pm, raw["weeks"][1])
    assert cell.value == 30 and "The rules gave 20" in cell.comment.text and cell.fill.fgColor.rgb.endswith("FFE9D1")
    assert raw["ws"].cell(pm, raw["weeks"][2]).value.startswith("=IF(")                    # the week beside it is still on the rules
    assert plan["ws"].cell(pm, plan["cols"]["Total"]).value == 390 and raw["ws"].cell(pm, raw["cols"]["Total"]).value.startswith("=SUM(")
    assert [raw["ws"].cell(qa, raw["weeks"][w]).value for w in (5, 12, 19)] == [0, 0, 0] and plan["ws"].cell(qa, plan["cols"]["Total"]).value == 0
    # 2,320 + 10 − 300 = 2,030 hours; 527,625 + 2,550 − 300 × 85 = 504,675; ticked, 5 %: 25,233.75 and 529,908.75
    s = summary(values)
    assert (s["Staffed hours"], s["Revenue"], s["Include contingency"], s["Contingency %"]) == (2030, 504675, "Yes", 0.05)
    assert (s["Contingency"], s["Revenue with contingency"]) == (25233.75, 529908.75)
    served = client.get(f"/api/revisions/{calculated}", headers=TESTER).json()["full_estimate"]["totals"]
    assert D(str(s["Revenue with contingency"])) == D(str(served["revenue_with_contingency"])) and D(str(s["Staffed hours"])) == D(str(served["staffed_hours"]))
    # the description names the adjustments on its own sheet
    described = " ".join(str(c.value) for row in values["Description"].iter_rows() for c in row if c.value)
    assert "Project Manager: adjusted by hand in 1 week, 380 → 390 hours." in described


@pytest.mark.parametrize("state", ["not calculated", "a gate fails"])
def test_an_estimate_with_no_full_estimate_still_exports_the_formula_workbook(client, writer, tmp_path, state):
    _est, rev = worked_estimate(client, name=f"export: {state}")
    if state == "a gate fails":
        assert calculate(client, rev).status_code == 200
        client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={"template_name": "NEW", "platform": PLATFORM})
    job = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    assert job["calculated"] is False
    formulas, values = books(client.get(job["download_url"], headers=TESTER).content)
    assert formulas.sheetnames == SHEETS and every_formula_has_its_value(formulas, values) == []
    scope = formulas["Scope"]
    head = {scope.cell(5, c).value: c for c in range(1, scope.max_column + 1)}
    assert scope.cell(6, head["Library Hours"]).value.startswith("=IF(") and scope.cell(6, head["Resolved Hours"]).value.startswith("=IF(")
    assert values["Scope"].cell(6, head["Resolved Hours"]).value == 320 and values["Scope"].cell(7, head["Resolved Hours"]).value == 160
    s, sf = summary(values), summary(formulas)
    assert s["Total hours"] == 480 and sf["Total hours"] == "=SUM(Scope_Hours)" and "Staffed hours" not in s and "Revenue" not in s
    assert "not been calculated since they were saved" in s["Figures"]         # the added line means no run describes these lines
    # the other sheets say what must be completed, and hold no figure
    for sheet in ("Calc", "Phases", "Staffing", "Description", "Lines traced"):
        cells = [c.value for row in values[sheet].iter_rows() for c in row if c.value is not None]
        assert len(cells) == 2 and not any(isinstance(v, (int, float)) for v in cells), sheet
    gates = {k: v for k, v in s.items() if k[:2] in ("G1", "G5")}
    assert len(gates) == 2, s
    if state == "a gate fails":
        # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): G1 informs, so it is listed as a Check, not a Fix
        assert "G1 · Check" in gates and "Line 3" in gates["G1 · Check"]


def test_cost_is_written_only_for_a_margin_viewer_and_an_estimators_file_holds_none(client, writer, margin_viewer, tmp_path):
    _e, mine = worked_estimate(client)
    _e, theirs = worked_estimate(client, headers=MARGIN_VIEWER)
    assert calculate(client, mine).status_code == 200 and calculate(client, theirs, headers=MARGIN_VIEWER).status_code == 200
    plain, viewer = export(client, mine), export(client, theirs, MARGIN_VIEWER)

    # the Margin Viewer: cost rates, row cost and total cost in formulas; cost 199,635; both margins formulas on it
    vf, vv = books(viewer)
    plan, raw = recalc.staffing(vv), recalc.staffing(vf)
    assert {"Cost rate", "Cost"} <= set(plan["cols"]) and plan["ws"].cell(plan["total_row"], plan["cols"]["Cost"]).value == 199635
    first = min(raw["rows"].values())
    assert raw["ws"].cell(first, raw["cols"]["Cost"]).value.startswith("=ROUND(") and "Rate_Cost" in raw["ws"].cell(first, raw["cols"]["Cost rate"]).value
    s, sf = summary(vv), summary(vf)
    assert s["Cost"] == 199635 and sf["Cost"].startswith("=Staffing!")
    assert sf["Margin without contingency"].startswith("=IF(") and sf["Margin with contingency"].startswith("=IF(")
    assert round(s["Margin without contingency"], 4) == 0.6216 and round(s["Margin with contingency"], 4) == 0.6397       # (527,625 − 199,635) ÷ 527,625
    assert [vv["Rates"].cell(4, c).value for c in (1, 2, 3)] == ["Role", "Bill rate", "Cost rate"]

    # the estimator: the margins as values with a note; nothing anywhere a cost could be read or derived from a rate
    pf, pv = books(plain)
    s, sf = summary(pv), summary(pf)
    assert round(sf["Margin without contingency"], 4) == 0.6216 and round(sf["Margin with contingency"], 4) == 0.6397      # typed values, not formulas
    notes = {pv["Summary"].cell(r, 1).value: pv["Summary"].cell(r, 3).value for r in range(1, pv["Summary"].max_row + 1)}
    assert "does not follow changes made in this workbook" in notes["Margin without contingency"]
    assert "Cost" not in s and [pv["Rates"].cell(4, c).value for c in (1, 2, 3)] == ["Role", "Bill rate", None]
    assert not {"Cost rate", "Cost"} & set(recalc.staffing(pv)["cols"])
    assert all(ws.sheet_state == "visible" for ws in pf) and pf.sheetnames == SHEETS                    # no hidden sheet
    with zipfile.ZipFile(io.BytesIO(plain)) as z:
        everything = " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
    assert "Rate_Cost" not in everything and "Cost rate" not in everything and ">Cost<" not in everything
    # and no sheet of the estimator's file has a column beyond those of the bill rate
    assert all(pv["Rates"].cell(r, 3).value is None for r in range(1, pv["Rates"].max_row + 1))
    with zipfile.ZipFile(io.BytesIO(viewer)) as z:
        assert "Rate_Cost" in " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))


def test_scope_hours_set_by_hand_and_the_library_tiers_are_in_formulas(client, conn, writer, tmp_path):
    """SI-DC-037: 16 library hours at Medium. Quantity 3 gives 48; hours set by hand to 99 give 99."""
    _est, rev = make_estimate(client, name="export: library lines")
    a = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3}).json()
    b = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-038"}).json()
    assert client.patch(f"/api/lines/{b['line_id']}", headers=TESTER, json={"adjusted_hours": 99}).status_code == 200
    formulas, values = books(export(client, rev))
    scope, shown = formulas["Scope"], values["Scope"]
    head = {scope.cell(5, c).value: c for c in range(1, scope.max_column + 1)}
    assert shown.cell(6, head["Level"]).value == 2 and shown.cell(6, head["Level 2 Hours"]).value == 16 and shown.cell(6, head["Complexity"]).value == "Medium"
    assert "CHOOSE(" in scope.cell(6, head["Library Hours"]).value and shown.cell(6, head["Library Hours"]).value == 16
    assert shown.cell(6, head["Resolved Hours"]).value == 48 and shown.cell(7, head["Resolved Hours"]).value == 99 and shown.cell(7, head["Adjusted Hours"]).value == 99
    assert shown.cell(6, head["Platform (rules)"]).value == "Data Cloud" and shown.cell(6, head["Counts as"]).value == a["snap_role"]
    assert summary(values)["Total hours"] == 147 and "Adjustment Reason" not in head           # no line carries a reason


@needs_libreoffice
def test_an_export_recalculated_in_libreoffice_equals_what_the_application_wrote_and_a_typed_week_moves_the_totals(client, calculated, tmp_path):
    put = client.put(f"/api/revisions/{calculated}/staffing-adjustments", headers=TESTER, json={"row_key": "pm", "hours": 30, "scope": "week", "week_no": 1})
    assert put.status_code == 200
    path = saved(tmp_path, export(client, calculated), "api-export.xlsx")
    assert recalc.check(path, tmp_path) == []


@needs_libreoffice
def test_the_synthetic_set_of_the_recalculation_script_passes(tmp_path):
    """Seven synthetic scopes (estimator and Margin Viewer, three platforms, Offshore, adjusted, hours set by hand), an
    edited scope hour and parameter checked against the engine on the edited inputs, and (added 2026-11-18, review of P10
    D1 to D3) the capacity warnings and a platform added through a spare lane."""
    results = recalc.synthetic_set(tmp_path)
    assert len(results) == 9 and {name: found for name, found in results.items() if found} == {}


@needs_libreoffice
@pytest.mark.parametrize("case_id", ["G-T02", "G-LT01", "G-LT01-OFF", "G-MS02", "G-D12a", "G-7P"])
def test_golden_cases_recalculate_to_the_engines_plan(case_id, tmp_path):
    from engine_cases import GOLDEN_CASES
    case = GOLDEN_CASES[case_id]
    lines = recalc.lines_of([(l["platform"], l["role"], l["hours"]) for l in case["lines"]])
    content, fe = recalc.workbook(lines, case["deal"], show_cost=True)
    path = saved(tmp_path, content, f"{case_id}.xlsx")
    assert recalc.compare_formula_cells(path, recalc.recalculated(path, tmp_path)) == []
    got = recalc.plan_of(recalc.recalculated(path, tmp_path))
    assert recalc.plan_differences(got, recalc.plan_of_engine(fe, len(got[0][2])), case_id) == []
