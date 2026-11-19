"""The exported workbook (PLAN.md §52.9; document 09 §9): one formula workbook for every estimate, in
every state, written with XlsxWriter.

Sheets: Scope, Parameters, Rates, Calc, Phases, Staffing, Summary, Description, Lines traced.

* **Scope** holds the lines. Library hours, resolved hours and the total are formulas.
* **Parameters** and **Rates** hold the run's rule set and rate card; every figure the rules read is
  a named cell there. Nothing in a formula is a rule constant.
* **Calc** is the rule workbook's calculation in formulas, with the shared roles on the weekly build
  load (document 11 §7.2): the derived values, the timeline, one row a build lane, one row a
  staffing row with its two segments.
* **Staffing** is hours per week by role: each week cell a formula on its row's segments in Calc, the
  row totals, revenue and (for a reader who may see it) cost across, the totals down. A cell
  adjusted in the application is the adjusted number, shaded, with the rules' figure in a note.
* **Phases** and **Summary** are formulas on the other sheets.

Every formula is written WITH ITS VALUE, so the file reads correctly in a viewer that does not
calculate. The value is worked here, cell by cell, by the same arithmetic the formula states
(`_Model`); `handoff_v2/qa/export/recalc.py` recalculates an export in LibreOffice and compares
every formula cell with the value written, and the tests compare the written plan with the run.

Cost rates and cost formulas are written only when `show_cost` is true (ADMIN, MARGIN_VIEWER). For
any other reader the margins are values with a note, and no sheet, hidden or not, holds a cost.
"""
import io
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell

from ..complexity import TIER_LABELS
from ..engine.normalise import canon, key
from ..engine.timeline import COMPLEXITIES, PHASE_KEYS, PHASE_LABELS, SIZES
from ..factor import REVIEW_FLAG_LABELS, factor_label, is_fixed_with_quantity
from ..offering_link.labels import resolution_offering_label
from . import full_estimate, not_counted
from ..line_name import name_in_effect
from ..line_role import role_in_effect

SHEETS = ("Scope", "Parameters", "Rates", "Calc", "Phases", "Staffing", "Summary", "Description", "Lines traced")
SPARE_LINES = 10            # blank Scope rows inside the named ranges, for scope added in the workbook
SPARE_LANES = 4             # blank build-lane rows in Calc, for a platform and role the scope did not have
SPARE_WEEKS = 26            # week columns past the current end of the project
SPARE_SPRINTS = 4
TEAL, LIGHT, LINE, AMBER, ADJUSTED = "#185F60", "#E8F7F6", "#D6E4E4", "#FFF2CC", "#FFE9D1"
PHASE_FILL = {"pre": "#D9D9D9", "disc": "#FFF2CC", "s0": "#D9EAD3", "build": "#D9EAD3", "uat": "#FCE5CD",
              "train": "#CFE2F3", "golive": "#F4CCCC", "post": "#D9D9D9"}
YES, NO = "Yes", "No"
ALL = "All"
ASSESSMENT = "Migration Assessment"

# header, key, width, number format, wrap. The hours read left to right as one calculation.
SCOPE_COLUMNS = [
    ("Line", "line_no", 7, "0", False), ("SI_ID", "si_id", 12, None, False), ("Platform", "snap_platform", 22, None, False),
    ("Group", "snap_group", 24, None, False), ("Scope Item", "snap_template_name", 40, None, True),
    ("Description", "snap_description", 56, None, True), ("Role", "snap_role", 18, None, False),
    # the role the line counts as on this estimate: the library's, or the one chosen for it (PLAN.md §53.9 answer 12)
    ("Role used", "role_used", 18, None, False),
    ("Complexity", "complexity", 11, None, False), ("Estimating Factor", "estimating_factor", 24, None, True),
    ("Quantity", "quantity", 10, "0.00", False), ("Library Hours", "library_hours", 13, "0.00", False),
    ("Adjusted Hours", "adjusted_hours", 14, "0.00", False), ("Resolved Hours", "resolved_hours", 14, "0.00", False),
    ("Review Flag", "review_flag", 20, None, True), ("Adjustment Reason", "adjustment_reason", 36, None, True),
    ("Deal Assumptions", "deal_assumptions", 36, None, True), ("Sub-capabilities", "sub_capabilities", 30, None, True),
    ("Productised Offering", "offering_resolution", 34, None, True),
    # what the formulas read: the level as a number and its three library figures, the platform as the
    # rules name it, what the rules count the line's role as, and the group its hours land under on the Summary
    ("Level", "level", 7, "0", False), ("Level 1 Hours", "l1", 11, "0.00", False), ("Level 2 Hours", "l2", 11, "0.00", False),
    ("Level 3 Hours", "l3", 11, "0.00", False), ("Platform (rules)", "normalised_platform", 22, None, False),
    ("Counts as", "counts_as", 22, None, False), ("Summary group", "offering_group", 30, None, False),
    ("In the estimate", "in_estimate", 44, None, True),
    # a library line's own name in the worksheet, where it differs from the library's (PLAN.md §54.10; story_name)
    ("Worksheet label", "worksheet_label", 32, None, True),
]
NOT_COUNTED = "Excluded: the rules do not count this role, so these hours are in no total"
OPTIONAL = ("review_flag", "adjustment_reason", "worksheet_label")     # written only when some line carries one

# name, path in the rule set, label
SCALARS = [
    ("HrsPerFTE", "time.hoursPerFteWeek", "Hours a person works in a week"),
    ("SprintLen", "time.sprintLengthWeeks", "Weeks in a sprint"),
    ("BandStep", "rounding.step", "Weekly hours are rounded to steps of"),
    ("BandMin", "rounding.min", "Least weekly hours of a rounded role"),
    ("BandMax", "rounding.max", "Most weekly hours of one person"),
    ("TailPct", "buildRoles.postBuildPct", "Share of their hours builders keep after the last sprint"),
    ("Size_SmallMax", "size.smallBelowHours", "Small below (build hours)"),
    ("Size_MedMax", "size.mediumUpToHours", "Medium up to (build hours)"),
    ("PreKick_Base", "phases.preKickoffWeeks", "Pre-kickoff weeks"),
    ("PreKick_NewLogoHigh", "phases.preKickoffWeeksNewLogoHigh", "Pre-kickoff weeks, new logo at High complexity"),
    ("Disc_Min", "phases.discoveryMinWeeks", "Discovery weeks, minimum"),
    ("Sprint0_Threshold", "phases.sprint0Threshold", "Sprint 0: sprints up to which it keeps its standard length"),
    ("Sprint0_Base", "phases.sprint0Weeks", "Sprint 0 weeks"),
    ("Sprint0_Large", "phases.sprint0WeeksLarge", "Sprint 0 weeks above that"),
    ("UAT_HighAdd", "phases.uatExtraWeeksHigh", "UAT weeks added at High complexity"),
    ("Train_SmallMax", "phases.trainingSmallMaxSprints", "Training: sprints up to which it is short"),
    ("Train_Small", "phases.trainingSmallWeeks", "Training weeks, short build"),
    ("Train_LargeMin", "phases.trainingLargeMinSprints", "Training: sprints above which it is long"),
    ("Train_Large", "phases.trainingLargeWeeks", "Training weeks, long build"),
    ("Train_Mid", "phases.trainingMidWeeks", "Training weeks, otherwise"),
    ("GoLive_Weeks", "phases.goLiveWeeks", "Go-live weeks"),
    ("PostGoLive_Weeks", "phases.postGoLiveWeeks", "Post go-live weeks"),
    ("BA_Pct", "ratioRoles.businessAnalystPct", "Business Analyst: share of the weekly build load"),
    ("PM_Pct", "ratioRoles.projectManagerPct", "Project Manager: share of the weekly build load"),
    ("SA_Pct", "ratioRoles.solutionArchitectPct", "Solution Architect: share of the platform's weekly build load"),
    ("SA_MinHours", "ratioRoles.solutionArchitectMinPlatformHours", "Solution Architect: least build hours on the platform"),
    ("QA_Pct", "ratioRoles.offshoreQaPct", "Offshore QA: share of the weekly build load"),
    ("DA_Mule_Pct", "ratioRoles.dataArchitectMulesoftPct", "MuleSoft Data Architect: share of the lane's weekly load"),
    ("CM_Pct", "ratioRoles.changeManagementPct", "Change Management: share of its scoped hours"),
    ("ScopeRate", "scopedRoles.dataArchitectAssessmentHrsPerWeek", "Data Architect assessment: hours a week"),
    ("Principal_Low", "fixedRoles.principalLowHrsPerWeek", "Principal: hours a week at the Low role tier"),
    ("TD_Low", "fixedRoles.technicalDirectorLowHrsPerWeek", "Technical Director: hours a week at the Low role tier"),
    ("Fixed_Med", "fixedRoles.mediumHrsPerWeek", "Fixed roles: hours a week at the Medium role tier"),
    ("Fixed_High", "fixedRoles.highHrsPerWeek", "Fixed roles: hours a week at the High role tier"),
    ("Cont_Low", "contingencyPct.Low", "Contingency at Low risk"),
    ("Cont_Med", "contingencyPct.Medium", "Contingency at Medium risk"),
    ("Cont_High", "contingencyPct.High", "Contingency at High risk"),
    ("Lbl_Dev", "scopeRoleLabels.developer", "Scope role that is development"),
    ("Lbl_Cons", "scopeRoleLabels.consultant", "Scope role that is configuration"),
    ("Lbl_CM", "scopeRoleLabels.changeManagement", "Scope role that is Change Management"),
    ("Lbl_DA", "scopeRoleLabels.dataArchitect", "Scope role that is the Data Architect assessment"),
    ("Lbl_Mule", "platformLabels.mulesoft", "The MuleSoft platform"),
    ("Name_PM", "staffing.roleNames.projectManager", "Staffed as: Project Manager"),
    ("Name_BA", "staffing.roleNames.businessAnalyst", "Staffed as: Business Analyst"),
    ("Name_SA", "staffing.roleNames.solutionArchitect", "Staffed as: Solution Architect"),
    ("Name_QA", "staffing.roleNames.offshoreQa", "Staffed as: Offshore QA"),
    ("Name_DA", "staffing.roleNames.dataArchitect", "Staffed as: Data Architect"),
    ("Name_CM", "staffing.roleNames.changeManagement", "Staffed as: Change Management"),
    ("Name_PC", "staffing.roleNames.principal", "Staffed as: Principal"),
    ("Name_TD", "staffing.roleNames.technicalDirector", "Staffed as: Technical Director"),
]


def _f(x) -> float:
    return float(x) if x is not None else 0.0


def _round(x: float, places: int = 0) -> float:
    """ROUND as a spreadsheet does it: a half goes away from zero."""
    q = Decimal(1).scaleb(-places)
    return float(Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP))


def _roundup(x: float) -> float:
    whole = int(x)
    return float(whole if x == whole else whole + 1)


def _param(params: dict, path: str):
    node = params
    for part in path.split("."):
        node = node[part]
    return node


def counts_as(role: str, params: dict) -> str:
    """What the rules count a line's role as (document 11 §4): one of the four scope role labels, or nothing.
    A line that counts as nothing is in no calculation (PLAN.md §53.9 answer 9)."""
    labels = params["scopeRoleLabels"]
    k = key(role or "")
    for name in ("developer", "consultant", "changeManagement", "dataArchitect"):
        if k and k == key(labels[name]):
            return labels[name]
    return ""


def scope_values(line: dict, params: dict | None, offering_group: str | None) -> dict:
    """One line as the Scope sheet holds it."""
    tier = line["selected_complexity"]
    levels = [line["snap_level_1_hours"], line["snap_level_2_hours"], line["snap_level_3_hours"]]
    return {
        "line_no": line["line_no"], "si_id": line["si_id"] or "custom", "snap_platform": line["snap_platform"],
        # the name the line goes by: its own, else its story, else its description (line_name.py; PLAN.md §53.9 answer 15)
        "snap_group": line["snap_group"], "snap_template_name": name_in_effect(line),
        "snap_description": line["snap_description"], "snap_role": line["snap_role"], "role_used": role_in_effect(line),
        "complexity": TIER_LABELS[tier],
        "estimating_factor": factor_label(line["snap_estimating_factor"]), "quantity": _f(line["quantity"]),
        "library_hours": _f(levels[tier - 1]), "adjusted_hours": None if line["adjusted_hours"] is None else _f(line["adjusted_hours"]),
        "resolved_hours": _f(line.get("current_hours", line["resolved_hours"])),
        "review_flag": (REVIEW_FLAG_LABELS["FIXED_WITH_QUANTITY"]
                        if is_fixed_with_quantity(line["snap_estimating_factor"], line["quantity"]) else None),
        "adjustment_reason": line["adjustment_reason"], "deal_assumptions": line["deal_assumptions"],
        "sub_capabilities": ", ".join(dict.fromkeys(
            a.get("sub_cap_name") or a["sub_cap_id"] for a in line.get("capability_attribution", []))) or None,
        "offering_resolution": resolution_offering_label(line.get("offering_resolution"), line["line_kind"]),
        "level": tier, "l1": None if levels[0] is None else _f(levels[0]), "l2": None if levels[1] is None else _f(levels[1]),
        "l3": None if levels[2] is None else _f(levels[2]),
        "normalised_platform": canon(line["snap_platform"] or "", params) if params else line["snap_platform"],
        "counts_as": counts_as(role_in_effect(line), params) if params else "",
        "offering_group": offering_group or "",
        "worksheet_label": line.get("story_name") if line["line_kind"] == "GSIM" else None,
        "in_estimate": NOT_COUNTED if params and _f(line.get("current_hours", line["resolved_hours"])) > 0 and not counts_as(role_in_effect(line), params) else "",
    }


class _Book:
    """The workbook being written: formats, defined names, and one way to write a formula with its value."""

    def __init__(self):
        self.buffer = io.BytesIO()
        self.wb = xlsxwriter.Workbook(self.buffer, {"in_memory": True})
        self.wb.set_calc_mode("auto")
        f = self.wb.add_format
        self.title = f({"bold": True, "font_size": 14, "font_color": TEAL})
        self.sub = f({"font_color": "#567A7C"})
        self.bold = f({"bold": True})
        self.section = f({"bold": True, "font_color": TEAL})
        self.head = f({"bold": True, "font_color": "#FFFFFF", "bg_color": TEAL, "border": 1, "border_color": LINE, "text_wrap": True, "valign": "vcenter"})
        self.cell = f({"border": 1, "border_color": LINE, "valign": "top"})
        self.wrap = f({"border": 1, "border_color": LINE, "valign": "top", "text_wrap": True})
        self.num = f({"border": 1, "border_color": LINE, "num_format": "0.00", "valign": "top"})
        self.int = f({"border": 1, "border_color": LINE, "num_format": "0", "valign": "top"})
        self.hrs = f({"border": 1, "border_color": LINE, "num_format": "#,##0.##;-#,##0.##;;@", "align": "center"})
        self.adj = f({"border": 2, "border_color": "#FE9732", "bg_color": ADJUSTED, "bold": True, "num_format": "#,##0.##", "align": "center"})
        self.money = f({"border": 1, "border_color": LINE, "num_format": '"$"#,##0.00'})
        self.pct = f({"border": 1, "border_color": LINE, "num_format": "0.00%"})
        self.total = f({"bold": True, "top": 2, "top_color": TEAL, "num_format": "#,##0.##"})
        self.total_money = f({"bold": True, "top": 2, "top_color": TEAL, "num_format": '"$"#,##0.00'})
        self.flag = f({"border": 1, "border_color": LINE, "bg_color": AMBER, "text_wrap": True, "valign": "top"})
        self.note = f({"italic": True, "font_color": "#567A7C", "text_wrap": True})
        self.flag_text = f({"bold": True, "font_color": "#B03A3A"})
        self.input = f({"border": 1, "border_color": TEAL, "bg_color": LIGHT})
        self.phase = {k: f({"bold": True, "bg_color": v, "border": 1, "border_color": LINE, "align": "center", "text_wrap": True}) for k, v in PHASE_FILL.items()}
        self.names: dict[str, object] = {}        # defined name -> the value its cell or range holds
        self.sheets = {name: self.wb.add_worksheet(name) for name in SHEETS}

    def name(self, name: str, sheet: str, ref: str, value=None):
        self.wb.define_name(name, f"='{sheet}'!{ref}")
        self.names[name] = value

    def formula(self, ws, row: int, col: int, formula: str, value, fmt=None):
        """A formula with the value it comes to. A number is stored as a number, text as text."""
        if isinstance(value, bool) or (isinstance(value, float) and value.is_integer()):
            value = int(value)
        ws.write_formula(row, col, formula, fmt, "" if value is None else value)

    def close(self) -> bytes:
        self.wb.close()
        return self.buffer.getvalue()


def abs_ref(row: int, col: int) -> str:
    return xl_rowcol_to_cell(row, col, row_abs=True, col_abs=True)


def col_range(col: int, first: int, last: int) -> str:
    return f"${xl_col_to_name(col)}${first + 1}:${xl_col_to_name(col)}${last + 1}"


# ---------------- Scope ----------------

def _scope_sheet(book: _Book, est, rev, lines_values: list[dict], exported: str, note: str | None, platforms: list[str], labels: list[str]) -> dict:
    ws = book.sheets["Scope"]
    project = (est["estimate_name"] or "").strip() or "Untitled project"
    client = (est["client_name"] or "").strip()
    ws.write(0, 0, project, book.title)
    if client:
        ws.write(1, 0, f"Client: {client}", book.bold)
    ws.write(2, 0, f"Revision {rev['revision_no']} · exported {exported}" + (f" · {note}" if note else ""), book.sub)
    present = {k for k in OPTIONAL if any(v.get(k) for v in lines_values)}
    columns = [c for c in SCOPE_COLUMNS if c[1] not in OPTIONAL or c[1] in present]
    at = {c[1]: i for i, c in enumerate(columns)}
    header = 4
    for i, (label, _k, width, _fmt, _wrap) in enumerate(columns):
        ws.write(header, i, label, book.head)
        ws.set_column(i, i, width)
    ws.set_row(header, 30)
    first = header + 1
    last = first + len(lines_values) + SPARE_LINES - 1
    cell = lambda r, k: xl_rowcol_to_cell(r, at[k])  # noqa: E731
    total = 0.0
    for n in range(len(lines_values) + SPARE_LINES):
        r = first + n
        v = lines_values[n] if n < len(lines_values) else None
        for label, k, _w, fmt, wrap in columns:
            c = at[k]
            style = book.num if fmt == "0.00" else book.int if fmt == "0" else book.wrap if wrap else book.cell
            if v is not None and v["review_flag"] and k in ("quantity", "resolved_hours", "review_flag"):
                style = book.flag
            if k == "complexity":
                book.formula(ws, r, c, f'=IF({cell(r, "level")}="","",CHOOSE({cell(r, "level")},"{TIER_LABELS[1]}","{TIER_LABELS[2]}","{TIER_LABELS[3]}"))',
                             v["complexity"] if v else "", style)
            elif k == "library_hours":
                book.formula(ws, r, c, f'=IF({cell(r, "level")}="",0,CHOOSE({cell(r, "level")},{cell(r, "l1")},{cell(r, "l2")},{cell(r, "l3")}))',
                             v["library_hours"] if v else 0, style)
            elif k == "resolved_hours":
                book.formula(ws, r, c, f'=IF({cell(r, "adjusted_hours")}<>"",{cell(r, "adjusted_hours")},ROUND({cell(r, "library_hours")}*{cell(r, "quantity")},2))',
                             v["resolved_hours"] if v else 0, style)
            elif k == "in_estimate" and labels:
                book.formula(ws, r, c, f'=IF(AND({cell(r, "resolved_hours")}>0,{cell(r, "counts_as")}=""),"{NOT_COUNTED}","")',
                             v["in_estimate"] if v else "", book.flag_text if v and v["in_estimate"] else style)
            elif v is None or v[k] is None or v[k] == "":
                ws.write_blank(r, c, None, style)
            else:
                ws.write(r, c, v[k], style)
        total += v["resolved_hours"] if v else 0
    total_row = last + 1
    ws.write(total_row, 0, "Total hours", book.total)
    for c in range(1, len(columns)):
        ws.write_blank(total_row, c, None, book.total)
    book.formula(ws, total_row, at["resolved_hours"], f"=SUM({xl_rowcol_to_cell(first, at['resolved_hours'])}:{xl_rowcol_to_cell(last, at['resolved_hours'])})",
                 _round(total, 2), book.total)
    # the hours of lines whose role the rules do not count: on the sheet, and in no figure of the estimate
    left_out = _round(sum(v["resolved_hours"] for v in lines_values if v["in_estimate"]), 2)
    if labels:
        hours_cell = xl_rowcol_to_cell(total_row, at["resolved_hours"])
        counted = "+".join(f"SUMIFS(Scope_Hours,Scope_Counts,{name})" for name in ("Lbl_Dev", "Lbl_Cons", "Lbl_CM", "Lbl_DA"))
        ws.write(total_row + 1, 0, "of which not in the estimate (a role the rules do not count)", book.bold)
        book.formula(ws, total_row + 1, at["resolved_hours"], f"=ROUND({hours_cell}-({counted}),2)", left_out, book.num)
        book.name("Scope_NotCounted", "Scope", abs_ref(total_row + 1, at["resolved_hours"]), left_out)
    ws.write(total_row + 3, 0, f"Scope added here: use one of the {SPARE_LINES} blank rows above the total (Level, the three level hours or the adjusted hours, "
                               f"quantity, the platform as the rules name it and what the role counts as). A platform and role the estimate did not have "
                               f"also needs one of the {SPARE_LANES} spare lane rows on Calc.", book.note)
    for name, k in (("Scope_Hours", "resolved_hours"), ("Scope_Platform", "normalised_platform"), ("Scope_Counts", "counts_as"),
                    ("Scope_Role", "role_used"), ("Scope_PlatformAsWritten", "snap_platform"), ("Scope_Offering", "offering_group"), ("Scope_Line", "line_no")):
        book.name(name, "Scope", col_range(at[k], first, last))
    # guards: hours and quantities of zero or more; the level one of three; platforms and roles from lists
    for k in ("adjusted_hours", "l1", "l2", "l3"):
        ws.data_validation(first, at[k], last, at[k], {"validate": "decimal", "criteria": ">=", "value": 0, "ignore_blank": True,
                                                         "error_title": "Hours", "error_message": "Hours are a number of zero or more."})
    ws.data_validation(first, at["quantity"], last, at["quantity"], {"validate": "decimal", "criteria": ">", "value": 0, "ignore_blank": True,
                                                                       "error_title": "Quantity", "error_message": "A quantity is a number above zero."})
    ws.data_validation(first, at["level"], last, at["level"], {"validate": "list", "source": ["1", "2", "3"], "ignore_blank": True})
    if platforms:
        ws.data_validation(first, at["normalised_platform"], last, at["normalised_platform"], {"validate": "list", "source": "=Platform_List", "ignore_blank": True})
    if labels:
        ws.data_validation(first, at["counts_as"], last, at["counts_as"], {"validate": "list", "source": "=CountsAs_List", "ignore_blank": True})
    ws.freeze_panes(first, 2)
    ws.autofilter(header, 0, max(first + len(lines_values) - 1, header), len(columns) - 1)
    ws.set_zoom(90)
    spare = f"Scope!{col_range(at['resolved_hours'], first + len(lines_values), last)}"
    return {"total": _round(total, 2), "first": first, "last": last, "at": at, "spare_hours": spare, "not_counted": left_out, "not_counted_named": bool(labels)}


# ---------------- Parameters and Rates ----------------

def _parameters_sheet(book: _Book, params: dict, settings: dict, include_contingency: bool, rule_version: str, rate_card_version: str | None) -> None:
    ws = book.sheets["Parameters"]
    ws.set_column(0, 0, 58)
    ws.set_column(1, 1, 22)
    ws.set_column(2, 4, 34)
    ws.write(0, 0, "Parameters", book.title)
    ws.write(1, 0, f"Rule set {rule_version}" + (f" · rate card {rate_card_version}" if rate_card_version else "")
             + ". Every figure the calculation reads is a named cell here; change one and the workbook follows.", book.sub)
    r = 3
    ws.write(r, 0, "This estimate", book.section)
    deal = [("In_Complexity", "Overall complexity", settings.get("complexity"), list(COMPLEXITIES)),
            ("In_NewLogo", "New logo client", YES if settings.get("new_logo") else NO, [YES, NO]),
            ("In_Location", "Development team location", settings.get("location"), list(params["locationMap"])),
            ("In_Risk", "Risk level (sets contingency)", settings.get("risk"), list(params["contingencyPct"])),
            ("Include_Contingency", "Include contingency", YES if include_contingency else NO, [YES, NO])]
    for name, label, value, options in deal:
        r += 1
        ws.write(r, 0, label, book.cell)
        ws.write(r, 1, value if value is not None else "", book.input)
        ws.data_validation(r, 1, r, 1, {"validate": "list", "source": options})
        book.name(name, "Parameters", abs_ref(r, 1), value)
    r += 2
    ws.write(r, 0, "The rule set", book.section)
    ws.write(r, 2, "Path in the rule set", book.section)
    for name, path, label in SCALARS:
        r += 1
        value = _param(params, path)
        ws.write(r, 0, label, book.cell)
        ws.write(r, 1, value, book.pct if name.endswith("Pct") or name.startswith("Cont_") else book.cell)
        ws.write(r, 2, path, book.sub)
        book.name(name, "Parameters", abs_ref(r, 1), value)
    # the builder ladder
    r += 2
    ws.write(r, 0, "Builder ladder (builderLadder): the smallest team that finishes the largest lane within its sprints", book.section)
    r += 1
    for i, h in enumerate(("Builders", "Least sprints", "Most sprints (blank: no limit)")):
        ws.write(r, i, h, book.head)
    first = r + 1
    ladder = params["builderLadder"]
    for rung in ladder:
        r += 1
        ws.write(r, 0, rung["builders"], book.cell)
        ws.write(r, 1, rung["minSprints"], book.cell)
        if rung["maxSprints"] is None:
            ws.write_blank(r, 2, None, book.cell)
        else:
            ws.write(r, 2, rung["maxSprints"], book.cell)
    book.name("Ladder_Builders", "Parameters", col_range(0, first, r), [x["builders"] for x in ladder])
    book.name("Ladder_Min", "Parameters", col_range(1, first, r), [x["minSprints"] for x in ladder])
    book.name("Ladder_Max", "Parameters", col_range(2, first, r), [x["maxSprints"] for x in ladder])
    # the weekly values of the shared roles
    r += 2
    ws.write(r, 0, "Weekly hours the shared roles are rounded to (ratioRoles.bands), ascending; a tie goes up", book.section)
    first = r + 1
    bands = list(params["ratioRoles"]["bands"])
    for b in bands:
        r += 1
        ws.write(r, 0, b, book.cell)
    book.name("Bands", "Parameters", col_range(0, first, r), bands)
    # who builds, by location
    r += 2
    ws.write(r, 0, "Who builds, by development team location (locationMap)", book.section)
    r += 1
    for i, h in enumerate(("Location", "Development lane", "Configuration lane")):
        ws.write(r, i, h, book.head)
    first = r + 1
    for location, lanes in params["locationMap"].items():
        r += 1
        ws.write(r, 0, location, book.cell)
        ws.write(r, 1, lanes["developerLane"], book.cell)
        ws.write(r, 2, lanes["consultantLane"], book.cell)
    book.name("LocMap_Loc", "Parameters", col_range(0, first, r))
    book.name("LocMap_Dev", "Parameters", col_range(1, first, r))
    book.name("LocMap_Cfg", "Parameters", col_range(2, first, r))
    # a staffed role priced as another role of the rate card
    r += 2
    ws.write(r, 0, "A staffed role priced as another role of the rate card (staffing.pricedAs)", book.section)
    r += 1
    ws.write(r, 0, "Staffed role", book.head)
    ws.write(r, 1, "Priced as", book.head)
    first = r + 1
    priced = params["staffing"].get("pricedAs") or {}
    for role, as_role in (priced.items() or [("", "")]):
        r += 1
        ws.write(r, 0, role, book.cell)
        ws.write(r, 1, as_role, book.cell)
    book.name("PricedAs_From", "Parameters", col_range(0, first, r))
    book.name("PricedAs_To", "Parameters", col_range(1, first, r))
    # the lists the Scope sheet's guards read
    r += 2
    ws.write(r, 0, "Platforms of the rule set (platforms.canonical)", book.section)
    first = r + 1
    for p in params["platforms"]["canonical"]:
        r += 1
        ws.write(r, 0, p, book.cell)
    book.name("Platform_List", "Parameters", col_range(0, first, r))
    r += 2
    ws.write(r, 0, "What a scope line's role can count as", book.section)
    first = r + 1
    labels = params["scopeRoleLabels"]
    for label in (labels["developer"], labels["consultant"], labels["changeManagement"], labels["dataArchitect"]):
        r += 1
        ws.write(r, 0, label, book.cell)
    book.name("CountsAs_List", "Parameters", col_range(0, first, r))
    r += 2
    ws.write(r, 0, "A scope line whose role is none of these four is in no calculation: " + not_counted.rules(params)["why"], book.sub)
    ws.write(r + 1, 0, "Platform spellings the rules read as a platform above (platforms.aliases): "
             + ", ".join(f"{a} = {p}" for a, p in sorted(params["platforms"].get("aliases", {}).items())), book.note)


def _rates_sheet(book: _Book, rates: dict, rate_card_version: str | None, show_cost: bool) -> None:
    ws = book.sheets["Rates"]
    ws.set_column(0, 0, 44)
    ws.set_column(1, 2, 14)
    ws.write(0, 0, "Rates", book.title)
    ws.write(1, 0, f"Rate card {rate_card_version}. The staffing plan prices each role from this sheet." if rate_card_version else "No rate card.", book.sub)
    for i, h in enumerate(["Role", "Bill rate"] + (["Cost rate"] if show_cost else [])):
        ws.write(3, i, h, book.head)
    r = 3
    first = 4
    for role in sorted(rates):
        r += 1
        ws.write(r, 0, role, book.cell)
        ws.write(r, 1, _f(rates[role].get("bill")), book.money)
        if show_cost:
            ws.write(r, 2, _f(rates[role].get("cost")), book.money)
    last = max(r, first)
    book.name("Rate_Role", "Rates", col_range(0, first, last))
    book.name("Rate_Bill", "Rates", col_range(1, first, last))
    if show_cost:
        book.name("Rate_Cost", "Rates", col_range(2, first, last))
    ws.data_validation(first, 1, last, 2 if show_cost else 1, {"validate": "decimal", "criteria": ">=", "value": 0, "ignore_blank": True})


# ---------------- Calc: the rules in formulas, each with the value it comes to ----------------

BAND = "MIN(BandMax,MAX(BandMin,ROUND(({x})/BandStep,0)*BandStep))"


class _Model:
    """The arithmetic of the Calc sheet, worked beside the formulas that state it."""

    def __init__(self, params: dict, settings: dict, scope: list[dict]):
        self.p = {name: _param(params, path) for name, path, _label in SCALARS}
        self.params = params
        self.settings = settings
        self.scope = scope

    def band(self, x: float) -> float:
        p = self.p
        return min(_f(p["BandMax"]), max(_f(p["BandMin"]), _round(x / _f(p["BandStep"])) * _f(p["BandStep"])))

    def nearest(self, x: float) -> float:
        """The shared roles' weekly value: the band nearest to x, a tie going up (LOOKUP on the midpoints)."""
        bands = [_f(b) for b in self.params["ratioRoles"]["bands"]]
        best = bands[0]
        for i in range(1, len(bands)):
            if x >= (bands[i - 1] + bands[i]) / 2:
                best = bands[i]
        return best

    def hours(self, platform=None, counts=None) -> float:
        return sum(v["resolved_hours"] for v in self.scope
                   if (platform is None or key(v["normalised_platform"]) == key(platform)) and (counts is None or key(v["counts_as"]) == key(counts)))


def _calc_sheet(book: _Book, m: _Model, lanes: list[dict], row_keys: list[str], scope_spare: str, not_counted_hours: float = 0.0) -> dict:
    """Writes Calc. `lanes` are the run's build lanes (platform, kind); `row_keys` the staffing rows the run
    produced, in its order. Returns the driver rows (key, row on Calc, the values) and the derived values."""
    ws = book.sheets["Calc"]
    p, params = m.p, m.params
    ws.set_column(0, 0, 34)
    ws.set_column(1, 2, 26)
    ws.set_column(3, 16, 13)
    ws.write(0, 0, "Calculations", book.title)
    ws.write(1, 0, "All formulas, read top to bottom: the derived values, the timeline, the build lanes, the staffing rows. "
                   "They read Scope, Parameters and Rates; Phases, Staffing and Summary read this sheet.", book.sub)

    def named(r, label, name, formula, value, rule, fmt=None):
        ws.write(r, 0, label, book.cell)
        book.formula(ws, r, 1, formula, value, fmt or book.cell)
        ws.write(r, 2, rule, book.sub)
        book.name(name, "Calc", abs_ref(r, 1), value)
        return value

    # the build lanes are written further down; their values are needed first
    hpw, sprint_len = _f(p["HrsPerFTE"]), _f(p["SprintLen"])
    lane_hours = [m.hours(l["platform"], p["Lbl_Dev"] if l["kind"] == "developer" else p["Lbl_Cons"]) for l in lanes]
    total_build = sum(lane_hours)
    h_max = max(lane_hours, default=0.0)

    r = 3
    ws.write(r, 0, "1. Derived values", book.section)
    r += 1
    total_scope = named(r, "Total scope hours", "Total_Scope", "=SUM(Scope_Hours)", _round(m.hours(), 2), "Sum of the resolved hours on Scope")
    r += 1
    named(r, "Total build hours", "Total_Build", "=SUM(Lane_Hours)", total_build, "Sum of the lane hours below")
    r += 1
    named(r, "Largest lane", "H_Max", "=MAX(Lane_Hours)", h_max, "Hours of the largest build lane")
    r += 1
    cm_hours = named(r, "Change Management scope hours", "CM_Hours", "=SUMIFS(Scope_Hours,Scope_Counts,Lbl_CM)", m.hours(counts=p["Lbl_CM"]), "Lines that count as Change Management")
    r += 1
    daa_hours = named(r, "Data Architect assessment hours", "DAA_Hours", "=SUMIFS(Scope_Hours,Scope_Counts,Lbl_DA)", m.hours(counts=p["Lbl_DA"]), "Lines that count as the assessment")
    r += 1
    size = SIZES[0] if total_build < _f(p["Size_SmallMax"]) else SIZES[1] if total_build <= _f(p["Size_MedMax"]) else SIZES[2]
    named(r, "Size (derived)", "Size", f'=IF(Total_Build<Size_SmallMax,"{SIZES[0]}",IF(Total_Build<=Size_MedMax,"{SIZES[1]}","{SIZES[2]}"))', size,
          "Small below, Medium up to, Large above (Parameters)")
    r += 1
    high, medium = COMPLEXITIES[2], COMPLEXITIES[1]
    cx_tier = 3 if m.settings.get("complexity") == high else 2 if m.settings.get("complexity") == medium else 1
    named(r, "Complexity tier", "Cx_Tier", f'=IF(In_Complexity="{high}",3,IF(In_Complexity="{medium}",2,1))', cx_tier, "Low 1, Medium 2, High 3")
    r += 1
    size_tier = SIZES.index(size) + 1
    named(r, "Size tier", "Size_Tier", f'=IF(Size="{SIZES[2]}",3,IF(Size="{SIZES[1]}",2,1))', size_tier, "Small 1, Medium 2, Large 3")
    r += 1
    tier = named(r, "Role tier", "Tier", "=MAX(Cx_Tier,Size_Tier)", max(cx_tier, size_tier), "The higher of the two")
    r += 1
    risk = m.settings.get("risk")
    cont = _f(params["contingencyPct"].get(risk, 0))
    named(r, "Contingency of the risk level", "Cont_Pct", f'=IF(In_Risk="{high}",Cont_High,IF(In_Risk="{medium}",Cont_Med,Cont_Low))', cont, "Set by the risk level", book.pct)

    # the builder ladder: the first rung whose reach covers the largest lane
    r += 2
    ws.write(r, 0, "Builder ladder: what each team finishes within its sprints", book.section)
    r += 1
    for i, h in enumerate(("Rung", "Reach (hours)", "Covers the largest lane")):
        ws.write(r, i, h, book.head)
    ladder = params["builderLadder"]
    first = r + 1
    covers = []
    for i, rung in enumerate(ladder, 1):
        r += 1
        reach = None if rung["maxSprints"] is None else _f(rung["builders"]) * hpw * sprint_len * _f(rung["maxSprints"])
        cover = 1 if reach is None or h_max <= reach else 0
        covers.append(cover)
        ws.write(r, 0, i, book.cell)
        book.formula(ws, r, 1, f'=IF(INDEX(Ladder_Max,{i})="","",INDEX(Ladder_Builders,{i})*HrsPerFTE*SprintLen*INDEX(Ladder_Max,{i}))', "" if reach is None else reach, book.cell)
        book.formula(ws, r, 2, f'=IF(OR({xl_rowcol_to_cell(r, 1)}="",H_Max<={xl_rowcol_to_cell(r, 1)}),1,0)', cover, book.cell)
    book.name("Ladder_Covers", "Calc", col_range(2, first, r), covers)
    r += 1
    rung_no = 0 if h_max == 0 else (covers.index(1) + 1 if 1 in covers else len(ladder))
    named(r, "Ladder rung", "Rung", "=IF(H_Max=0,0,IFERROR(MATCH(1,Ladder_Covers,0),ROWS(Ladder_Covers)))", rung_no, "The first team that covers the largest lane, else the largest team")
    r += 1
    builders = 0 if rung_no == 0 else ladder[rung_no - 1]["builders"]
    named(r, "Builders", "Lead_Builders", "=IF(Rung=0,0,INDEX(Ladder_Builders,Rung))", builders, "The team of that rung")

    # the shared roles' bands: each applies from the midpoint below it
    r += 2
    ws.write(r, 0, "Shared roles: the weekly value nearest to the share, a tie going up", book.section)
    r += 1
    ws.write(r, 0, "Applies from a share of", book.head)
    ws.write(r, 1, "Weekly hours", book.head)
    bands = [_f(b) for b in params["ratioRoles"]["bands"]]
    first = r + 1
    for i, b in enumerate(bands, 1):
        r += 1
        frm = 0.0 if i == 1 else (bands[i - 2] + bands[i - 1]) / 2
        book.formula(ws, r, 0, "=0" if i == 1 else f"=(INDEX(Bands,{i - 1})+INDEX(Bands,{i}))/2", frm, book.cell)
        book.formula(ws, r, 1, f"=INDEX(Bands,{i})", b, book.cell)
    book.name("Band_From", "Calc", col_range(0, first, r))
    book.name("Band_Hours", "Calc", col_range(1, first, r))

    # 2. the timeline
    r += 2
    ws.write(r, 0, "2. Timeline", book.section)
    r += 1
    for i, h in enumerate(("Phase", "Weeks", "Start week", "End week", "Rule")):
        ws.write(r, i, h, book.head)
    new_logo_high = bool(m.settings.get("new_logo")) and m.settings.get("complexity") == high
    by_hours = 0 if not builders else _roundup(h_max / (_f(builders) * hpw * sprint_len))
    build_weeks = 0 if h_max == 0 else sprint_len * max(_f(ladder[rung_no - 1]["minSprints"]), by_hours)
    sprints = 0 if sprint_len == 0 else build_weeks / sprint_len
    disc = max(_f(p["Disc_Min"]), float(int(sprints / 2)))
    weeks = {
        "pre": _f(p["PreKick_NewLogoHigh"] if new_logo_high else p["PreKick_Base"]), "disc": disc,
        "s0": _f(p["Sprint0_Base"] if sprints <= _f(p["Sprint0_Threshold"]) else p["Sprint0_Large"]), "build": build_weeks,
        "uat": disc + (_f(p["UAT_HighAdd"]) if m.settings.get("complexity") == high else 0),
        "train": _f(p["Train_Small"] if sprints <= _f(p["Train_SmallMax"]) else p["Train_Large"] if sprints > _f(p["Train_LargeMin"]) else p["Train_Mid"]),
        "golive": _f(p["GoLive_Weeks"]), "post": _f(p["PostGoLive_Weeks"]),
    }
    phase_rows = {k: r + 1 + i for i, k in enumerate(PHASE_KEYS)}
    weeks_cell = lambda k: xl_rowcol_to_cell(phase_rows[k], 1)  # noqa: E731
    formulas = {
        "pre": (f'=IF(AND(In_NewLogo="{YES}",In_Complexity="{high}"),PreKick_NewLogoHigh,PreKick_Base)', "Longer only for a new logo at High complexity"),
        "disc": ("=MAX(Disc_Min,ROUNDDOWN(Sprints/2,0))", "The larger of its minimum and half the sprints, rounded down"),
        "s0": ("=IF(Sprints<=Sprint0_Threshold,Sprint0_Base,Sprint0_Large)", "Its own length above the threshold"),
        "build": ("=IF(H_Max=0,0,SprintLen*MAX(INDEX(Ladder_Min,Rung),ROUNDUP(H_Max/(Lead_Builders*HrsPerFTE*SprintLen),0)))",
                  "Sprint length × the larger of the team's least sprints and the sprints the largest lane needs"),
        "uat": (f'={weeks_cell("disc")}+IF(In_Complexity="{high}",UAT_HighAdd,0)', "Discovery's weeks, plus the High-complexity weeks"),
        "train": ("=IF(Sprints<=Train_SmallMax,Train_Small,IF(Sprints>Train_LargeMin,Train_Large,Train_Mid))", "By the number of sprints"),
        "golive": ("=GoLive_Weeks", "Fixed"), "post": ("=PostGoLive_Weeks", "Fixed"),
    }
    start, phases = 1.0, {}
    for i, k in enumerate(PHASE_KEYS):
        r += 1
        w = weeks[k]
        end = start + w - 1
        ws.write(r, 0, PHASE_LABELS[k], book.cell)
        book.formula(ws, r, 1, formulas[k][0], w, book.cell)
        book.formula(ws, r, 2, "=1" if i == 0 else f"={xl_rowcol_to_cell(r - 1, 3)}+1", start, book.cell)
        book.formula(ws, r, 3, f"={xl_rowcol_to_cell(r, 2)}+{xl_rowcol_to_cell(r, 1)}-1", end, book.cell)
        ws.write(r, 4, formulas[k][1], book.sub)
        phases[k] = {"weeks": w, "start": start, "end": end, "row": r}
        start = end + 1
    total_weeks = phases["post"]["end"]
    book.name("Build_Weeks", "Calc", abs_ref(phases["build"]["row"], 1), build_weeks)
    book.name("Build_Start", "Calc", abs_ref(phases["build"]["row"], 2), phases["build"]["start"])
    book.name("Build_End", "Calc", abs_ref(phases["build"]["row"], 3), phases["build"]["end"])
    book.name("Disc_Start", "Calc", abs_ref(phases["disc"]["row"], 2), phases["disc"]["start"])
    r += 1
    named(r, "Total weeks", "Total_Weeks", f"={xl_rowcol_to_cell(phases['post']['row'], 3)}", total_weeks, "The end of the last phase")
    r += 1
    named(r, "Sprints", "Sprints", "=IF(SprintLen=0,0,Build_Weeks/SprintLen)", sprints, "Build weeks ÷ sprint length")
    b_start, b_end, d_start = phases["build"]["start"], phases["build"]["end"], phases["disc"]["start"]

    # 3. the build lanes
    r += 2
    ws.write(r, 0, f"3. Build lanes: one row a platform and role. {SPARE_LANES} spare rows: type a platform and what the role counts as "
                   f"({p['Lbl_Dev']} or {p['Lbl_Cons']}).", book.section)
    r += 1
    heads = ("Lane", "Platform", "Role", "Resource", "Lane hours", "Full-time people", "Full-time hrs/wk", "Remainder hrs", "Part-time hrs/wk",
             "Part-time weeks", "After build hrs/wk (each)", "After build hrs/wk (part-time)", "Staffed in Build", "Variance", "Weekly load")
    for i, h in enumerate(heads):
        ws.write(r, i, h, book.head)
    lane_first = r + 1
    lane_rows, loc = [], params["locationMap"].get(m.settings.get("location"), {})
    for n in range(len(lanes) + SPARE_LANES):
        r += 1
        lane = lanes[n] if n < len(lanes) else None
        c = lambda col, rr=r: xl_rowcol_to_cell(rr, col)  # noqa: E731
        hours = lane_hours[n] if lane else 0.0
        ft = float(int(hours / (hpw * build_weeks))) if hours and build_weeks else 0.0
        ft_rate = hpw if ft > 0 else 0.0
        rem = hours - ft * ft_rate * build_weeks
        p_rate = m.band(rem / build_weeks) if rem > 0 and build_weeks else 0.0
        p_weeks = min(build_weeks, max(1.0, _round(rem / p_rate))) if p_rate else 0.0
        tail_pct = _f(p["TailPct"])
        ft_tail = m.band(ft_rate * tail_pct) if ft and tail_pct else 0.0
        p_tail = m.band(p_rate * tail_pct) if p_rate and tail_pct and p_weeks >= build_weeks - sprint_len + 1 else 0.0
        allocated = ft * ft_rate * build_weeks + p_rate * p_weeks
        label = (p["Lbl_Dev"] if lane["kind"] == "developer" else p["Lbl_Cons"]) if lane else ""
        resource = (loc.get("developerLane") if lane["kind"] == "developer" else loc.get("consultantLane")) if lane else ""
        ws.write(r, 0, n + 1, book.cell)
        ws.write(r, 1, lane["platform"] if lane else "", book.input if lane is None else book.cell)
        if lane:
            book.formula(ws, r, 2, "=Lbl_Dev" if lane["kind"] == "developer" else "=Lbl_Cons", label, book.cell)
        else:
            ws.write(r, 2, "", book.input)
        book.formula(ws, r, 3, f'=IF(OR({c(1)}="",{c(2)}=""),"",IF({c(2)}=Lbl_Dev,INDEX(LocMap_Dev,MATCH(In_Location,LocMap_Loc,0)),INDEX(LocMap_Cfg,MATCH(In_Location,LocMap_Loc,0))))',
                     resource or "", book.cell)
        book.formula(ws, r, 4, f'=IF(OR({c(1)}="",{c(2)}=""),0,SUMIFS(Scope_Hours,Scope_Platform,{c(1)},Scope_Counts,{c(2)}))', hours, book.cell)
        book.formula(ws, r, 5, f"=IF(OR({c(4)}=0,Build_Weeks=0),0,INT({c(4)}/(HrsPerFTE*Build_Weeks)))", ft, book.cell)
        book.formula(ws, r, 6, f"=IF({c(5)}>0,HrsPerFTE,0)", ft_rate, book.cell)
        book.formula(ws, r, 7, f"={c(4)}-{c(5)}*{c(6)}*Build_Weeks", rem, book.cell)
        book.formula(ws, r, 8, f"=IF(OR({c(7)}<=0,Build_Weeks=0),0,{BAND.format(x=f'{c(7)}/Build_Weeks')})", p_rate, book.cell)
        book.formula(ws, r, 9, f"=IF({c(8)}=0,0,MIN(Build_Weeks,MAX(1,ROUND({c(7)}/{c(8)},0))))", p_weeks, book.cell)
        book.formula(ws, r, 10, f"=IF(OR({c(5)}=0,TailPct=0),0,{BAND.format(x=f'{c(6)}*TailPct')})", ft_tail, book.cell)
        book.formula(ws, r, 11, f"=IF(OR({c(8)}=0,TailPct=0,{c(9)}<Build_Weeks-SprintLen+1),0,{BAND.format(x=f'{c(8)}*TailPct')})", p_tail, book.cell)
        book.formula(ws, r, 12, f"={c(5)}*{c(6)}*Build_Weeks+{c(8)}*{c(9)}", allocated, book.cell)
        book.formula(ws, r, 13, f"={c(12)}-{c(4)}", allocated - hours, book.cell)
        book.formula(ws, r, 14, f"={c(5)}*{c(6)}+{c(8)}", ft * ft_rate + p_rate, book.cell)
        lane_rows.append({"row": r, "lane": lane, "hours": hours, "ft": ft, "ft_rate": ft_rate, "p_rate": p_rate, "p_weeks": p_weeks, "ft_tail": ft_tail,
                          "p_tail": p_tail, "load": ft * ft_rate + p_rate, "resource": resource or "", "label": label})
    lane_last = r
    if lanes is not None:
        spare_first = lane_first + len(lanes)
        ws.data_validation(spare_first, 1, lane_last, 1, {"validate": "list", "source": "=Platform_List", "ignore_blank": True,
                                                         "error_title": "Platform", "error_message": "Choose a platform of the rule set."})
        ws.data_validation(spare_first, 2, lane_last, 2, {"validate": "list", "source": [str(p["Lbl_Dev"]), str(p["Lbl_Cons"])], "ignore_blank": True,
                                                         "error_title": "Role", "error_message": "A build lane is development or configuration."})
    for name, col in (("Lane_Platforms", 1), ("Lane_Roles", 2), ("Lane_Hours", 4), ("Lane_Load", 14)):
        book.name(name, "Calc", col_range(col, lane_first, lane_last))
    total_load = sum(x["load"] for x in lane_rows)

    def plat(platform, field, counts=None):
        return sum(x[field] for x in lane_rows if x["lane"] and key(x["lane"]["platform"]) == key(platform)
                   and (counts is None or key(x["label"]) == key(counts)))

    # 4. the staffing rows: one row a row of the Staffing sheet, two segments each
    r += 2
    ws.write(r, 0, "4. Staffing rows: hours a week in a first span of weeks and in a second. Staffing reads these.", book.section)
    r += 1
    heads = ("Row", "Role", "Platform", "People", "Base", "Share or rate", "Share of the base", "From week", "To week", "Hours a week",
             "Then from week", "To week", "Hours a week", "Share (weekly)")
    for i, h in enumerate(heads):
        ws.write(r, i, h, book.head)

    # every row the rules could staff on these lanes, in the run's order first
    specs: dict[str, dict] = {}
    for x in lane_rows:
        if x["lane"] is None:
            specs[f"spare:{x['row']}|ft"] = {"kind": "ft", "lane": x}
            specs[f"spare:{x['row']}|pt"] = {"kind": "pt", "lane": x}
        else:
            base = f"lane:{x['lane']['platform']}|{x['lane']['kind']}"
            specs[f"{base}|ft"] = {"kind": "ft", "lane": x}
            specs[f"{base}|pt"] = {"kind": "pt", "lane": x}
    specs["pc"], specs["td"] = {"kind": "pc"}, {"kind": "td"}
    specs["pm"], specs["ba"] = {"kind": "share", "name": "Name_PM", "pct": "PM_Pct"}, {"kind": "share", "name": "Name_BA", "pct": "BA_Pct"}
    architects = list(dict.fromkeys(x["lane"]["platform"] for x in lane_rows if x["lane"]))          # the share only: a scope line staffs no Architect
    for platform in architects:
        specs[f"sa|{platform}"] = {"kind": "sa", "platform": platform}
    specs["qa"] = {"kind": "qa"}
    specs["damule"] = {"kind": "damule"}
    specs["cm"], specs["daa"] = {"kind": "cm"}, {"kind": "daa"}
    # a platform added through a spare lane gets its Solution Architect as any platform does: one spare row a spare
    # lane, last in the table, on the lane's platform when no row above already has it
    for x in lane_rows:
        if x["lane"] is None:
            specs[f"spare:{x['row']}|sa"] = {"kind": "sa_spare", "lane": x}
    order = [k for k in row_keys if k in specs] + [k for k in specs if k not in row_keys]

    drivers = []
    driver_first = r + 1
    for k in order:
        r += 1
        s = specs[k]
        c = lambda col, rr=r: xl_rowcol_to_cell(rr, col)  # noqa: E731
        kind = s["kind"]
        v = {"key": k, "row": r, "role": "", "platform": ALL, "people": 0.0, "a": (1.0, 0.0, 0.0), "b": (0.0, 0.0, 0.0)}
        cells: dict[int, tuple] = {}                     # column -> (formula or None, value)
        if kind in ("ft", "pt"):
            x = s["lane"]
            lr = x["row"]
            L = lambda col: xl_rowcol_to_cell(lr, col, row_abs=True, col_abs=True)  # noqa: E731
            name = x["lane"]["platform"] if x["lane"] else ""
            if kind == "ft":
                v.update(role=x["resource"], platform=name, people=x["ft"], a=(b_start, b_end, x["ft"] * x["ft_rate"]),
                         b=(b_end + 1, total_weeks, x["ft"] * x["ft_tail"]))
                cells = {1: (f"={L(3)}", v["role"]), 2: (f'=IF({L(1)}="","",{L(1)})', name), 3: (f"={L(5)}", x["ft"]),
                         4: (f"={L(5)}*{L(6)}*Build_Weeks", x["ft"] * x["ft_rate"] * build_weeks),
                         7: ("=Build_Start", b_start), 8: ("=Build_End", b_end), 9: (f"={L(5)}*{L(6)}", v["a"][2]),
                         10: ("=Build_End+1", b_end + 1), 11: ("=Total_Weeks", total_weeks), 12: (f"={L(5)}*{L(10)}", v["b"][2])}
            else:
                shown = f"{name} (additional)" if name and x["ft"] > 0 else name
                v.update(role=x["resource"], platform=shown, people=1.0 if x["p_rate"] > 0 else 0.0,
                         a=(b_start, b_start + x["p_weeks"] - 1, x["p_rate"]), b=(b_end + 1, total_weeks, x["p_tail"]))
                cells = {1: (f"={L(3)}", v["role"]), 2: (f'=IF({L(1)}="","",IF({L(5)}>0,{L(1)}&" (additional)",{L(1)}))', shown),
                         3: (f"=IF({L(8)}>0,1,0)", v["people"]), 4: (f"={L(8)}*{L(9)}", x["p_rate"] * x["p_weeks"]),
                         7: ("=Build_Start", b_start), 8: (f"=Build_Start+{L(9)}-1", v["a"][1]), 9: (f"={L(8)}", x["p_rate"]),
                         10: ("=Build_End+1", b_end + 1), 11: ("=Total_Weeks", total_weeks), 12: (f"={L(11)}", x["p_tail"])}
        elif kind in ("share", "qa", "damule"):
            if kind == "share":
                name, pct, base, base_f, frm, frm_f, platform, platform_f = s["name"], s["pct"], total_load, "=SUM(Lane_Load)", 1.0, "=1", ALL, None
            elif kind == "qa":
                name, pct, base, base_f, frm, frm_f, platform, platform_f = ("Name_QA", "QA_Pct", total_load if tier >= 2 else 0.0,
                                                                             "=IF(Tier>=2,SUM(Lane_Load),0)", b_start, "=Build_Start", ALL, None)
            else:
                name, pct, base, base_f, frm, frm_f, platform, platform_f = ("Name_DA", "DA_Mule_Pct", plat(p["Lbl_Mule"], "load", p["Lbl_Dev"]),
                                                                             "=SUMIFS(Lane_Load,Lane_Platforms,Lbl_Mule,Lane_Roles,Lbl_Dev)", b_start, "=Build_Start",
                                                                             p["Lbl_Mule"], "=Lbl_Mule")
            share = base * _f(p[pct])
            weekly = 0.0 if base <= 0 or _f(p[pct]) <= 0 or total_weeks - frm + 1 <= 0 else m.nearest(share)
            v.update(role=p[name], platform=platform, people=1.0 if weekly > 0 else 0.0, a=(frm, total_weeks, weekly))
            cells = {1: (f"={name}", p[name]), 2: (platform_f, platform), 3: (f"=IF({c(9)}>0,1,0)", v["people"]), 4: (base_f, base), 5: (f"={pct}", _f(p[pct])),
                     6: (f"={c(4)}*{c(5)}", share), 7: (frm_f, frm), 8: ("=Total_Weeks", total_weeks),
                     9: (f"=IF(OR({c(4)}<=0,{c(5)}<=0,{c(8)}-{c(7)}+1<=0),0,LOOKUP({c(6)},Band_From,Band_Hours))", weekly),
                     10: (None, 0), 11: (None, 0), 12: (None, 0)}
        elif kind == "sa":
            platform = s["platform"]
            plat_hours = plat(platform, "hours")
            eligible = key(platform) != key(p["Lbl_Mule"]) and plat_hours > 0 and plat_hours >= _f(p["SA_MinHours"])
            base = plat(platform, "load") if eligible else 0.0
            share = base * _f(p["SA_Pct"])
            w_share = 0.0 if base <= 0 or _f(p["SA_Pct"]) <= 0 or total_weeks <= 0 else m.nearest(share)
            weekly = w_share
            v.update(role=p["Name_SA"], platform=platform, people=1.0 if weekly > 0 else 0.0, a=(1.0, total_weeks, weekly))
            cells = {1: ("=Name_SA", p["Name_SA"]), 2: (None, platform), 3: (f"=IF({c(9)}>0,1,0)", v["people"]),
                     4: (f"=IF(OR({c(2)}=Lbl_Mule,SUMIFS(Lane_Hours,Lane_Platforms,{c(2)})<=0,SUMIFS(Lane_Hours,Lane_Platforms,{c(2)})<SA_MinHours),0,"
                         f"SUMIFS(Lane_Load,Lane_Platforms,{c(2)}))", base),
                     5: ("=SA_Pct", _f(p["SA_Pct"])), 6: (f"={c(4)}*{c(5)}", share), 7: ("=1", 1.0), 8: ("=Total_Weeks", total_weeks),
                     9: (f"={c(13)}", weekly), 10: (None, 0), 11: (None, 0), 12: (None, 0),
                     13: (f"=IF(OR({c(4)}<=0,{c(5)}<=0,Total_Weeks<=0),0,LOOKUP({c(6)},Band_From,Band_Hours))", w_share)}
        elif kind == "sa_spare":
            lane_platform = xl_rowcol_to_cell(s["lane"]["row"], 1, row_abs=True, col_abs=True)
            above = lambda col: f"${xl_col_to_name(col)}${driver_first + 1}:${xl_col_to_name(col)}${r}"  # noqa: E731  (the rows above this one)
            hours_on = f"SUMIFS(Lane_Hours,Lane_Platforms,{c(2)})"
            v.update(role="", platform="", people=0.0, a=(1.0, total_weeks, 0.0))
            cells = {1: (f'=IF({c(2)}="","",Name_SA)', ""),
                     2: (f'=IF(OR({lane_platform}="",COUNTIFS({above(1)},Name_SA,{above(2)},{lane_platform})>0),"",{lane_platform})', ""),
                     3: (f"=IF({c(9)}>0,1,0)", 0.0),
                     4: (f'=IF(OR({c(2)}="",{c(2)}=Lbl_Mule,{hours_on}<=0,{hours_on}<SA_MinHours),0,SUMIFS(Lane_Load,Lane_Platforms,{c(2)}))', 0.0),
                     5: ("=SA_Pct", _f(p["SA_Pct"])), 6: (f"={c(4)}*{c(5)}", 0.0), 7: ("=1", 1.0), 8: ("=Total_Weeks", total_weeks),
                     9: (f"={c(13)}", 0.0), 10: (None, 0), 11: (None, 0), 12: (None, 0),
                     13: (f"=IF(OR({c(4)}<=0,{c(5)}<=0,Total_Weeks<=0),0,LOOKUP({c(6)},Band_From,Band_Hours))", 0.0)}
        elif kind == "cm":
            per_week = 0.0 if total_weeks <= 0 else cm_hours * _f(p["CM_Pct"]) / total_weeks
            weekly = 0.0 if cm_hours <= 0 or _f(p["CM_Pct"]) <= 0 or total_weeks <= 0 else m.band(per_week)
            v.update(role=p["Name_CM"], people=1.0 if weekly > 0 else 0.0, a=(1.0, total_weeks, weekly))
            cells = {1: ("=Name_CM", p["Name_CM"]), 2: (None, ALL), 3: (f"=IF({c(9)}>0,1,0)", v["people"]), 4: ("=CM_Hours", cm_hours), 5: ("=CM_Pct", _f(p["CM_Pct"])),
                     6: (f"=IF(Total_Weeks<=0,0,{c(4)}*{c(5)}/Total_Weeks)", per_week), 7: ("=1", 1.0), 8: ("=Total_Weeks", total_weeks),
                     9: (f"=IF(OR({c(4)}<=0,{c(5)}<=0,Total_Weeks<=0),0,{BAND.format(x=c(6))})", weekly), 10: (None, 0), 11: (None, 0), 12: (None, 0)}
        elif kind == "daa":
            rate = _f(p["ScopeRate"])
            needed = 0.0 if daa_hours <= 0 else _roundup(daa_hours / rate)
            end = min(total_weeks, d_start + needed - 1)
            weekly = rate if daa_hours > 0 else 0.0
            v.update(role=p["Name_DA"], platform=ASSESSMENT, people=1.0 if weekly > 0 else 0.0, a=(d_start, end, weekly))
            cells = {1: ("=Name_DA", p["Name_DA"]), 2: (None, ASSESSMENT), 3: (f"=IF({c(9)}>0,1,0)", v["people"]), 4: ("=DAA_Hours", daa_hours), 5: ("=ScopeRate", rate),
                     6: (f"=IF({c(4)}<=0,0,ROUNDUP({c(4)}/{c(5)},0))", needed), 7: ("=Disc_Start", d_start), 8: (f"=MIN(Total_Weeks,{c(7)}+{c(6)}-1)", end),
                     9: (f"=IF({c(4)}<=0,0,{c(5)})", weekly), 10: (None, 0), 11: (None, 0), 12: (None, 0)}
        else:                                           # the fixed roles
            low = "Principal_Low" if kind == "pc" else "TD_Low"
            name = "Name_PC" if kind == "pc" else "Name_TD"
            weekly = _f(p["Fixed_High"] if tier == 3 else p["Fixed_Med"] if tier == 2 else p[low])
            v.update(role=p[name], people=1.0 if weekly > 0 else 0.0, a=(1.0, total_weeks, weekly))
            cells = {1: (f"={name}", p[name]), 2: (None, ALL), 3: (f"=IF({c(9)}>0,1,0)", v["people"]), 5: ("=Tier", tier), 7: ("=1", 1.0), 8: ("=Total_Weeks", total_weeks),
                     9: (f"=IF(Tier=3,Fixed_High,IF(Tier=2,Fixed_Med,{low}))", weekly), 10: (None, 0), 11: (None, 0), 12: (None, 0)}
        ws.write(r, 0, k, book.sub)
        for col in range(1, 16):
            if col not in cells:
                continue
            formula, value = cells[col]
            if formula is None:
                ws.write(r, col, value, book.cell)
            else:
                book.formula(ws, r, col, formula, value, book.cell)
        drivers.append(v)

    # 5. what this workbook can carry: each cell reads OK, or says what has been changed beyond it
    r += 2
    ws.write(r, 0, "5. What this workbook can carry", book.section)
    last_week = int(total_weeks) + SPARE_WEEKS
    listed = int(sprints) + SPARE_SPRINTS
    build_on_scope = "SUMIFS(Scope_Hours,Scope_Counts,Lbl_Dev)+SUMIFS(Scope_Hours,Scope_Counts,Lbl_Cons)"
    # scope hours on lines whose role the rules do not count: the sentence is built from the Parameters cells, so the role names
    # and the percentage follow an edit there; the Solution Architect's own rule is said only when a line left out names that role
    told = not_counted.rules(m.params)
    whole = lambda x: f"{int(x)}" if float(x) == int(x) else f"{x:.15g}"  # noqa: E731  (as a formula joins a number to text)
    architect_hours = sum(v["resolved_hours"] for v in m.scope if v["in_estimate"] and key(v["role_used"]) == key(p["Name_SA"]))
    not_in = "OK"
    if not_counted_hours > 0:
        not_in = (f"Check: {whole(not_counted_hours)} scope hours are on lines whose role the rules do not count, so they are in no figure of this estimate. "
                  + told["why"] + (" " + told["why_architect"] if architect_hours > 0 else "") + " " + told["what_to_do"])
    four = lambda last: f'Lbl_Dev&", "&Lbl_Cons&", "&Lbl_CM&" {last} "&Lbl_DA'  # noqa: E731
    not_in_formula = (
        '=IF(Scope_NotCounted>0,"Check: "&Scope_NotCounted&" scope hours are on lines whose role the rules do not count, so they are in no figure '
        f'of this estimate. "&"The estimating rules count only "&{four("and")}&" scope hours."'
        + """&IF(SUMPRODUCT((Scope_Role=Name_SA)*(Scope_Counts="")*Scope_Hours)>0," A "&Name_SA&" is staffed from the platform's build hours ("&SA_Pct*100&" % of the weekly build load), """
        + """not from scope lines.","")"""
        f'&" If the work should be estimated, change the role on the line to "&{four("or")}&".","OK")')
    capacity = [
        ("Check_Weeks", "Week columns of Staffing",
         f'=IF(Total_Weeks>{last_week},"Check: the project is now "&Total_Weeks&" weeks long and Staffing has week columns to week {last_week}. '
         f'Hours, revenue and the Summary are short. Export again from the application.","OK")'),
        ("Check_Lanes", "Build hours carried by the lanes",
         f'=IF(ABS({build_on_scope}-Total_Build)>0.005,"Check: "&ROUND({build_on_scope}-Total_Build,2)&" build hours on Scope are on a platform and role '
         f'with no lane on Calc, so they are in no total. Add the lane in a spare row of Calc, or export again from the application.","OK")'),
        # not a limit of the workbook: the rule of the files, said where the totals are read (PLAN.md §53.9 answer 9)
        ("Check_NotCounted", "Scope hours not in the estimate",
         not_in_formula, not_in),
        ("Check_ScopeRows", "Spare rows of Scope",
         f'=IF(COUNTIF({scope_spare},">0")>={SPARE_LINES},"Check: every spare row of Scope is used. A row added below them is in no total. '
         f'Export again from the application.","OK")'),
        ("Check_Sprints", "Sprints listed on Phases",
         f'=IF(Sprints>{listed},"Check: the build now has "&Sprints&" sprints and Phases lists {listed}. The weeks are right; the list is short.","OK")'),
    ]
    capacity = [entry if len(entry) == 4 else (*entry, "OK") for entry in capacity]
    for name, label, formula, value in capacity:
        r += 1
        ws.write(r, 0, label, book.cell)
        book.formula(ws, r, 1, formula, value, book.cell)
        book.name(name, "Calc", abs_ref(r, 1), value)
    r += 1
    ws.write(r, 0, "All of the above", book.cell)
    book.formula(ws, r, 1, '=IF(AND(Check_Weeks="OK",Check_Lanes="OK",Check_ScopeRows="OK"),"OK",'
                           '"Check: this workbook has been changed beyond what its sheets can carry, so its totals are not complete. See the top of Summary.")',
                 "OK", book.cell)
    book.name("Check_All", "Calc", abs_ref(r, 1), "OK")
    return {"drivers": drivers, "capacity": capacity, "phases": phases, "total_weeks": total_weeks, "sprints": sprints, "total_scope": total_scope, "total_build": total_build,
            "size": size, "tier": tier, "cont": cont, "builders": builders, "lanes": lane_rows}


# ---------------- Phases ----------------

def _phases_sheet(book: _Book, calc: dict, sprint_len: float) -> dict:
    ws = book.sheets["Phases"]
    ws.set_column(0, 0, 30)
    ws.set_column(1, 3, 12)
    ws.write(0, 0, "Phases", book.title)
    for i, h in enumerate(("Phase", "Weeks", "Start week", "End week")):
        ws.write(2, i, h, book.head)
    r = 2
    for i, k in enumerate(PHASE_KEYS):
        r += 1
        ph = calc["phases"][k]
        ws.write(r, 0, PHASE_LABELS[k], book.phase[k])
        book.formula(ws, r, 1, f"=Calc!{abs_ref(ph['row'], 1)}", ph["weeks"], book.int)
        book.formula(ws, r, 2, "=1" if i == 0 else f"={xl_rowcol_to_cell(r - 1, 3)}+1", ph["start"], book.int)
        book.formula(ws, r, 3, f"={xl_rowcol_to_cell(r, 2)}+{xl_rowcol_to_cell(r, 1)}-1", ph["end"], book.int)
    first, last = 3, r
    r += 1
    ws.write(r, 0, "Total weeks", book.total)
    book.formula(ws, r, 1, f"=SUM({xl_rowcol_to_cell(first, 1)}:{xl_rowcol_to_cell(last, 1)})", calc["total_weeks"], book.total)
    ws.write_blank(r, 2, None, book.total)
    book.formula(ws, r, 3, f"={xl_rowcol_to_cell(last, 3)}", calc["total_weeks"], book.total)
    total_cell = abs_ref(r, 3)
    book.name("Phase_Starts", "Phases", col_range(2, first, last))
    book.name("Phase_Names", "Phases", col_range(0, first, last))
    r += 2
    ws.write(r, 0, "Build sprints", book.section)
    r += 1
    for i, h in enumerate(("Sprint", "Weeks", "Start week", "End week")):
        ws.write(r, i, h, book.head)
    b_start = calc["phases"]["build"]["start"]
    for n in range(1, int(calc["sprints"]) + SPARE_SPRINTS + 1):
        r += 1
        on = n <= calc["sprints"]
        ws.write(r, 0, f"Sprint {n}", book.phase["build"])
        book.formula(ws, r, 1, f"=IF({n}<=Sprints,SprintLen,0)", sprint_len if on else 0, book.int)
        book.formula(ws, r, 2, f'=IF({xl_rowcol_to_cell(r, 1)}>0,Build_Start+({n}-1)*SprintLen,"")', b_start + (n - 1) * sprint_len if on else "", book.int)
        book.formula(ws, r, 3, f'=IF({xl_rowcol_to_cell(r, 1)}>0,{xl_rowcol_to_cell(r, 2)}+{xl_rowcol_to_cell(r, 1)}-1,"")',
                     b_start + n * sprint_len - 1 if on else "", book.int)
    ws.write(r + 2, 0, f"{SPARE_SPRINTS} sprints past the current end are listed with no weeks: they fill in if the build grows.", book.note)
    return {"total_cell": total_cell}


# ---------------- Staffing ----------------

def _staffing_sheet(book: _Book, calc: dict, rates: dict, priced_as: dict, cells: dict, staffed: set, show_cost: bool) -> dict:
    """`cells` are the cells adjusted in the application: {(row_key, week): (hours, the rules' figure)}."""
    ws = book.sheets["Staffing"]
    weeks = int(calc["total_weeks"]) + SPARE_WEEKS
    ws.write(0, 0, "Staffing plan", book.title)
    ws.write(1, 0, f"Hours per week by role. Type over a week and its row, its week and the Summary follow. A shaded cell was adjusted in the application; "
                   f"its note holds what the rules gave. {SPARE_WEEKS} weeks past the current end are kept for a longer project; the line below turns to a check if it is passed.", book.sub)
    # totals are never shown as if complete once the workbook has been changed beyond its sheets
    book.formula(ws, 2, 0, '=IF(Check_All="OK","",Check_All)', "", book.flag_text)
    head_phase, head_week = 3, 4
    first_week = 3
    total_col = first_week + weeks
    ws.set_column(0, 0, 32)
    ws.set_column(1, 1, 30)
    ws.set_column(2, 2, 5)
    ws.set_column(first_week, total_col - 1, 6)
    ws.set_column(total_col, total_col + 4, 14)
    for i, h in enumerate(("Role", "Platform", "HC")):
        ws.write(head_phase, i, "", book.head)
        ws.write(head_week, i, h, book.head)
    phase_of = {}
    for k in PHASE_KEYS:
        ph = calc["phases"][k]
        for w in range(int(ph["start"]), int(ph["end"]) + 1):
            phase_of[w] = k
    for n in range(weeks):
        w = n + 1
        col = first_week + n
        ws.write(head_week, col, w, book.phase[phase_of[w]] if w in phase_of else book.head)
        # the phase a week falls in, read from Phases (the later phase where one has no weeks)
        book.formula(ws, head_phase, col, f'=IF({xl_rowcol_to_cell(head_week, col)}<=Total_Weeks,LOOKUP({xl_rowcol_to_cell(head_week, col)},Phase_Starts,Phase_Names),"")',
                     PHASE_LABELS[phase_of[w]] if w in phase_of else "", book.phase[phase_of[w]] if w in phase_of else book.head)
    tail = ["Total", "Bill rate", "Revenue"] + (["Cost rate", "Cost"] if show_cost else [])
    for i, h in enumerate(tail):
        ws.write(head_phase, total_col + i, "", book.head)
        ws.write(head_week, total_col + i, h, book.head)
    ws.set_row(head_phase, 30)

    def rate_of(role: str, field: str) -> float:
        return _f((rates.get(priced_as.get(role, role)) or {}).get(field))

    def lookup(role_cell: str, rng: str) -> str:
        return (f"=IFERROR(INDEX({rng},MATCH(IFERROR(INDEX(PricedAs_To,MATCH({role_cell},PricedAs_From,0)),{role_cell}),Rate_Role,0)),0)")

    r = head_week
    first_row = r + 1
    week_totals = [0.0] * weeks
    total_hours = total_revenue = total_cost = 0.0
    rows = []
    for d in calc["drivers"]:
        r += 1
        cr = d["row"]
        role_cell = xl_rowcol_to_cell(r, 0)
        book.formula(ws, r, 0, f"=Calc!{abs_ref(cr, 1)}", d["role"], book.bold if d["key"] in staffed else book.sub)
        book.formula(ws, r, 1, f"=Calc!{abs_ref(cr, 2)}", d["platform"], book.cell if d["key"] in staffed else book.sub)
        book.formula(ws, r, 2, f"=Calc!{abs_ref(cr, 3)}", d["people"], book.hrs)
        hours = 0.0
        weekly = []
        for n in range(weeks):
            w = n + 1
            col = first_week + n
            (a0, a1, ah), (b0, b1, bh) = d["a"], d["b"]
            rule = (ah if a0 <= w <= a1 else 0.0) + (bh if b0 <= w <= b1 else 0.0)
            if (d["key"], w) in cells:
                value, was = cells[(d["key"], w)]
                ws.write_number(r, col, value, book.adj)
                ws.write_comment(r, col, f"Adjusted in the application. The rules gave {was:g}.")
            else:
                value = rule
                wk = xl_rowcol_to_cell(head_week, col, row_abs=True)
                book.formula(ws, r, col,
                             f"=IF(AND({wk}>=Calc!$H${cr + 1},{wk}<=Calc!$I${cr + 1}),Calc!$J${cr + 1},0)+IF(AND({wk}>=Calc!$K${cr + 1},{wk}<=Calc!$L${cr + 1}),Calc!$M${cr + 1},0)",
                             value, book.hrs)
            hours += value
            week_totals[n] += value
            weekly.append(value)
        bill = rate_of(d["role"], "bill")
        revenue = _round(hours * bill, 2)
        book.formula(ws, r, total_col, f"=SUM({xl_rowcol_to_cell(r, first_week)}:{xl_rowcol_to_cell(r, total_col - 1)})", hours, book.total)
        book.formula(ws, r, total_col + 1, lookup(role_cell, "Rate_Bill"), bill, book.money)
        book.formula(ws, r, total_col + 2, f"=ROUND({xl_rowcol_to_cell(r, total_col)}*{xl_rowcol_to_cell(r, total_col + 1)},2)", revenue, book.money)
        total_hours += hours
        total_revenue += revenue
        if show_cost:
            cost_rate = rate_of(d["role"], "cost")
            cost = _round(hours * cost_rate, 2)
            book.formula(ws, r, total_col + 3, lookup(role_cell, "Rate_Cost"), cost_rate, book.money)
            book.formula(ws, r, total_col + 4, f"=ROUND({xl_rowcol_to_cell(r, total_col)}*{xl_rowcol_to_cell(r, total_col + 3)},2)", cost, book.money)
            total_cost += cost
        rows.append({"key": d["key"], "row": r, "hours": hours, "revenue": revenue, "weekly": weekly})
    last_row = r
    r += 1
    ws.write(r, 0, "Total hours", book.total)
    ws.write_blank(r, 1, None, book.total)
    ws.write_blank(r, 2, None, book.total)
    for n in range(weeks):
        col = first_week + n
        book.formula(ws, r, col, f"=SUM({xl_rowcol_to_cell(first_row, col)}:{xl_rowcol_to_cell(last_row, col)})", week_totals[n], book.total)
    book.formula(ws, r, total_col, f"=SUM({xl_rowcol_to_cell(first_row, total_col)}:{xl_rowcol_to_cell(last_row, total_col)})", total_hours, book.total)
    ws.write_blank(r, total_col + 1, None, book.total)
    book.formula(ws, r, total_col + 2, f"=SUM({xl_rowcol_to_cell(first_row, total_col + 2)}:{xl_rowcol_to_cell(last_row, total_col + 2)})",
                 _round(total_revenue, 2), book.total_money)
    out = {"hours_cell": abs_ref(r, total_col), "revenue_cell": abs_ref(r, total_col + 2), "hours": total_hours, "revenue": _round(total_revenue, 2),
           "rows": rows, "first_week_col": first_week, "weeks": weeks, "total_col": total_col, "total_row": r}
    if show_cost:
        ws.write_blank(r, total_col + 3, None, book.total)
        book.formula(ws, r, total_col + 4, f"=SUM({xl_rowcol_to_cell(first_row, total_col + 4)}:{xl_rowcol_to_cell(last_row, total_col + 4)})",
                     _round(total_cost, 2), book.total_money)
        out.update(cost_cell=abs_ref(r, total_col + 4), cost=_round(total_cost, 2))
    ws.data_validation(first_row, first_week, last_row, total_col - 1, {"validate": "decimal", "criteria": ">=", "value": 0, "ignore_blank": True,
                                                                         "error_title": "Hours", "error_message": "Hours are a number of zero or more."})
    ws.write(r + 2, 0, "Rows in grey are roles the rules did not staff on this scope. They are part of the formulas and fill in if the inputs change. "
                       "A role the rules do not have cannot be added.", book.note)
    ws.freeze_panes(head_week + 1, first_week)
    return out


# ---------------- Summary ----------------

def _summary_sheet(book: _Book, est, rev, exported: str, lines_values: list[dict], scope: dict, figures_note: str | None, gate_results: list | None,
                   settings: dict, plan: dict | None, calc: dict | None, phases: dict | None, totals: dict | None, show_cost: bool,
                   rule_version: str | None, rate_card_version: str | None, has_model: bool, checks: list | None = None) -> None:
    ws = book.sheets["Summary"]
    ws.set_column(0, 0, 38)
    ws.set_column(1, 1, 56)
    ws.set_column(2, 2, 60)
    project = (est["estimate_name"] or "").strip() or "Untitled project"
    client = (est["client_name"] or "").strip()
    ws.write(0, 0, f"{project} — {client}" if client else project, book.title)
    r = 2

    def row(label, formula=None, value=None, fmt=None, note=None):
        nonlocal r
        ws.write(r, 0, label, book.cell)
        if formula is not None:
            book.formula(ws, r, 1, formula, value, fmt or book.cell)
        elif value is not None:
            ws.write(r, 1, value, fmt or book.cell)
        if note:
            ws.write(r, 2, note, book.note)
        r += 1
        return xl_rowcol_to_cell(r - 1, 1)

    def heading(label):
        nonlocal r
        r += 1
        ws.write(r, 0, label, book.section)
        r += 1

    if plan is not None:
        # what this workbook can carry: OK, or what has been changed beyond its sheets (formulas, they follow every edit)
        ws.write(r, 0, "This workbook", book.section)
        r += 1
        for name, label, _formula, value in calc["capacity"]:
            row(label, f"={name}", value, book.wrap)
        r += 1
    total_formula = "=Total_Scope" if has_model else "=SUM(Scope_Hours)"
    row("Total hours", total_formula, scope["total"], book.num)
    if scope.get("not_counted_named"):
        # the total is every line's hours: the part on lines the rules do not count is said beside the figure
        x = scope["not_counted"]
        book.formula(ws, r - 1, 2, '=IF(Scope_NotCounted>0,Scope_NotCounted&" of them not in the estimate","")',
                     (f"{int(x) if float(x) == int(x) else format(x, '.15g')} of them not in the estimate" if x > 0 else ""), book.flag_text)
    row("Lines", "=COUNT(Scope_Line)", len(lines_values), book.int)
    flagged = [v for v in lines_values if v["review_flag"]]
    if flagged:
        row("Review flags", value=f"{len(flagged)} fixed-estimate {'line has' if len(flagged) == 1 else 'lines have'} a quantity above 1 "
                                  f"(line {', '.join(str(v['line_no']) for v in flagged)})", fmt=book.flag)
    if figures_note:
        row("Figures", value=figures_note, fmt=book.flag)
    row("Revision", value=rev["revision_no"])
    row("Exported", value=exported)

    heading("Deal settings")
    if has_model:
        row("Overall complexity", "=In_Complexity", settings.get("complexity") or "")
        row("Overall size", "=Size", calc["size"] if calc else "", note="Derived from the build hours; never chosen.")
        row("Risk level (sets contingency)", "=In_Risk", settings.get("risk") or "")
        row("New logo client", "=In_NewLogo", YES if settings.get("new_logo") else NO)
        row("Development team location", "=In_Location", settings.get("location") or "")
    else:
        row("Overall complexity", value=rev["overall_complexity"])
        row("Risk level (sets contingency)", value=rev["risk_level"])
        row("New logo client", value=YES if rev["new_logo"] else NO)
        row("Development team location", value=rev["delivery_location"])

    if plan is not None:
        heading("Full estimate")
        row("Build hours", "=Total_Build", calc["total_build"], book.num)
        row("Staffed hours", f"=Staffing!{plan['hours_cell']}", plan["hours"], book.num)
        book.formula(ws, r - 1, 2, '=IF(Check_All="OK","",Check_All)', "", book.flag_text)
        row("Total weeks", f"=Phases!{phases['total_cell']}", calc["total_weeks"], book.int)
        revenue = row("Revenue", f"=Staffing!{plan['revenue_cell']}", plan["revenue"], book.money)
        book.formula(ws, r - 1, 2, '=IF(Check_All="OK","",Check_All)', "", book.flag_text)
        ticked = book.names["Include_Contingency"] == YES
        row("Include contingency", "=Include_Contingency", YES if ticked else NO, note="Change it on Parameters: the three figures below follow.")
        pct = calc["cont"] if ticked else 0.0
        pct_cell = row("Contingency %", f'=IF(Include_Contingency="{YES}",Cont_Pct,0)', pct, book.pct)
        contingency = _round(plan["revenue"] * pct, 2)
        cont_cell = row("Contingency", f"=ROUND({revenue}*{pct_cell},2)", contingency, book.money)
        price = _round(plan["revenue"] + contingency, 2)
        price_cell = row("Revenue with contingency", f"={revenue}+{cont_cell}", price, book.money)
        with_all = _round(plan["revenue"] * (1 + calc["cont"]), 2)
        if show_cost:
            cost = row("Cost", f"=Staffing!{plan['cost_cell']}", plan["cost"], book.money)
            row("Margin without contingency", f'=IF({revenue}=0,"n/a",({revenue}-{cost})/{revenue})',
                "n/a" if plan["revenue"] == 0 else (plan["revenue"] - plan["cost"]) / plan["revenue"], book.pct)
            row("Margin with contingency", f'=IF({revenue}=0,"n/a",(ROUND({revenue}*(1+Cont_Pct),2)-{cost})/ROUND({revenue}*(1+Cont_Pct),2))',
                "n/a" if with_all == 0 else (with_all - plan["cost"]) / with_all, book.pct)
        else:
            said = "As the application calculated it. It does not follow changes made in this workbook."
            for label, k in (("Margin without contingency", "margin_before_contingency"), ("Margin with contingency", "margin")):
                value = totals.get(k)
                row(label, value="n/a" if value is None else float(value), fmt=book.pct, note=said)
        row("Rule set", value=rule_version)
        row("Rate card", value=rate_card_version)
    else:
        heading("Full estimate")
        row("Not produced", value=figures_note or "Calculate to include the full estimate", fmt=book.flag)

    if checks:
        # the application's checks of the estimate as it was calculated (the same list as Results shows)
        heading("Checks of the estimate, by the application when it was exported (they do not follow changes made in this workbook)")
        for c in checks:
            row("OK" if c["ok"] else "Check", value=c["text"], fmt=book.wrap if c["ok"] else book.flag)
    # only G4 and G5 withhold the full estimate (PLAN.md §53.9 answer 16); G1 to G3 are listed as a Check, not a Fix
    if gate_results and (plan is None or not all(g["ok"] for g in gate_results if g.get("blocks", True))):
        heading("What the estimate needs before it can be priced")
        for g in gate_results:
            badge = "OK" if g["ok"] else ("Fix" if g.get("blocks", True) else "Check")
            row(f"{g['id']} · {badge}", value=g["text"] + ("" if g["ok"] else " " + " ".join(p["text"] for p in g["problems"])),
                fmt=book.wrap if g["ok"] else book.flag)

    def breakdown(title, k, rng):
        heading(title)
        for label in sorted({v[k] for v in lines_values}, key=lambda s: (s is None, str(s))):
            hours = _round(sum(v["resolved_hours"] for v in lines_values if v[k] == label), 2)
            ws.write(r, 0, label if label not in (None, "") else "(none)", book.cell)
            book.formula(ws, r, 1, f"=SUMIFS(Scope_Hours,{rng},{xl_rowcol_to_cell(r, 0)})" if label not in (None, "") else f'=SUMIFS(Scope_Hours,{rng},"")', hours, book.num)
            nonlocal_r()

    def nonlocal_r():
        nonlocal r
        r += 1

    breakdown("Hours by role", "role_used", "Scope_Role")
    breakdown("Hours by platform", "snap_platform", "Scope_PlatformAsWritten")
    breakdown("Hours by productised offering", "offering_group", "Scope_Offering")


# ---------------- Description and Lines traced ----------------

def _description_sheet(book: _Book, entries: list[dict]) -> None:
    ws = book.sheets["Description"]
    ws.write(0, 0, "How this estimate was produced", book.title)
    labels = ["Inputs", "Rule", "Arithmetic", "What would change it", "What it drives", "Location"]
    for i, h in enumerate(["Group", "Entry", "Value", "What was produced and why", "Adjusted by hand"] + labels):
        ws.write(2, i, h, book.head)
    for i, width in enumerate((16, 34, 24, 70, 44, 50, 60, 60, 44, 36, 44)):
        ws.set_column(i, i, width)
    r = 2
    for e in entries:
        r += 1
        working = dict(e["working"])
        values = [e["group"], e["title"], e["value"], e["text"], " ".join(e.get("notes") or [])] + [working.get(label, "") for label in labels]
        for i, v in enumerate(values):
            ws.write(r, i, v, book.wrap)
    ws.freeze_panes(3, 2)


def _lines_sheet(book: _Book, fe: dict, lines: list[dict], show_cost: bool) -> None:
    ws = book.sheets["Lines traced"]
    ws.write(0, 0, "Lines traced into the full estimate", book.title)
    ws.write(1, 0, "How each line's hours were carried into the staffing plan the application calculated. These are the application's figures: "
                   "they do not follow changes made in this workbook.", book.sub)
    headers = ["Line", "SI_ID", "Scope Item", "Platform", "Role", "Scope hours", "Route", "Staffed hours", "Revenue"] + (["Cost"] if show_cost else []) + ["In the estimate"]
    for i, h in enumerate(headers):
        ws.write(3, i, h, book.head)
    for i, width in enumerate((6, 12, 40, 24, 18, 12, 34, 14, 16, 16)):
        ws.set_column(i, i, width)
    ws.set_column(len(headers) - 1, len(headers) - 1, 70)
    by_no = {l["line_no"]: l for l in lines}
    r = 3
    sums = {5: 0.0, 7: 0.0, 8: 0.0, 9: 0.0}
    for tl in fe["lines"]:
        r += 1
        src = by_no.get(tl["line_no"], {})
        values = [tl["line_no"], src.get("si_id") or "custom", name_in_effect(src) if src else None, src.get("snap_platform"), role_in_effect(src) if src else None,
                  _f(tl["scope_hours"]), full_estimate.route_label(tl["route"]), _f(tl["staffed_hours"]), _f(tl["revenue"])] + ([_f(tl["cost"])] if show_cost else []) \
            + [NOT_COUNTED if tl["route"] == "excluded" else ""]
        for i, v in enumerate(values):
            ws.write(r, i, v, book.num if isinstance(v, float) else book.cell)
            if i in sums and isinstance(v, float):
                sums[i] += v
    first, last = 4, r
    r += 1
    ws.write(r, 0, "Total", book.total)
    for col in [5, 7, 8] + ([9] if show_cost else []):
        if fe["lines"]:
            book.formula(ws, r, col, f"=SUM({xl_rowcol_to_cell(first, col)}:{xl_rowcol_to_cell(last, col)})", _round(sums[col], 2), book.total)
        else:
            book.formula(ws, r, col, "=0", 0, book.total)


def _placeholder(book: _Book, sheet: str, title: str, text: str) -> None:
    ws = book.sheets[sheet]
    ws.set_column(0, 0, 100)
    ws.write(0, 0, title, book.title)
    ws.write(1, 0, text, book.sub)


# ---------------- the workbook ----------------

def build(*, est, rev, lines: list[dict], exported_by: str, offering_groups: dict, fe: dict | None, params: dict | None, rates: dict | None,
          rule_version: str | None, rate_card_version: str | None, show_cost: bool, gate_results: list | None, figures_note: str | None,
          include_contingency: bool = False, checks: list | None = None, now: datetime | None = None) -> bytes:
    """The workbook of an estimate. With a full estimate (`fe`, and the `params` and `rates` it was
    calculated on) every sheet is live. Without one, Scope and its totals are in formulas, Parameters and
    Rates hold the versions in force when there are any, and the other sheets say what must be completed."""
    book = _Book()
    exported = f"{(now or datetime.now(timezone.utc)).strftime('%Y-%m-%d %H:%M UTC')} by {exported_by}"
    values = [scope_values(line, params, offering_groups.get(line["line_id"])) for line in lines]
    platforms = list(params["platforms"]["canonical"]) if params else []
    labels = list(params["scopeRoleLabels"].values()) if params else []
    note = None if fe is not None else "working figures from the saved lines (not yet calculated)"
    scope = _scope_sheet(book, est, rev, values, exported, note, platforms, labels)
    settings = (fe or {}).get("settings") or {"complexity": rev["overall_complexity"], "risk": rev["risk_level"], "new_logo": rev["new_logo"],
                                             "location": rev["delivery_location"]}
    shown_rates = {role: ({"bill": r.get("bill"), "cost": r.get("cost")} if show_cost else {"bill": r.get("bill")}) for role, r in (rates or {}).items()}
    if params:
        _parameters_sheet(book, params, settings, include_contingency, rule_version, rate_card_version)
        _rates_sheet(book, shown_rates, rate_card_version, show_cost)
    else:
        _placeholder(book, "Parameters", "Parameters", "No rule set is published yet.")
        _placeholder(book, "Rates", "Rates", "No rate card is published yet.")
    waiting = figures_note or "Calculate to include the full estimate"
    if fe is None or not params:
        for sheet, title in (("Calc", "Calculations"), ("Phases", "Phases"), ("Staffing", "Staffing plan"), ("Description", "How this estimate was produced"),
                             ("Lines traced", "Lines traced into the full estimate")):
            _placeholder(book, sheet, title, waiting)
        _summary_sheet(book, est, rev, exported, values, scope, waiting, gate_results, settings, None, None, None, None, show_cost,
                       rule_version, rate_card_version, has_model=False)
        return book.close()
    model = _Model(params, settings, values)
    adjusted = (fe.get("adjustments") or {})
    cells = {(a["row_key"], int(a["week_no"])): (_f(a["hours"]), _f(a["rule_hours"])) for a in adjusted.get("applied", [])}
    row_keys = [r["row_key"] for r in fe["rows"]]
    calc = _calc_sheet(book, model, [{"platform": l["platform"], "kind": l["kind"]} for l in fe.get("lanes") or []], row_keys, scope["spare_hours"], scope["not_counted"])
    phases = _phases_sheet(book, calc, _f(model.p["SprintLen"]))
    plan = _staffing_sheet(book, calc, shown_rates, params["staffing"].get("pricedAs") or {}, cells, set(row_keys), show_cost)
    _summary_sheet(book, est, rev, exported, values, scope, None, gate_results, settings, plan, calc, phases, fe["totals"], show_cost,
                   rule_version, rate_card_version, has_model=True, checks=checks)
    _description_sheet(book, fe.get("description") or [])
    _lines_sheet(book, fe, lines, show_cost)
    return book.close()
