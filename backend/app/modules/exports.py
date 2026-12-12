"""Excel export (flow F09; document 09 §9, TRD-V2-EXP-001..003; PLAN.md §53.9 answer 18).

Every export of an estimate is release 2.0.0's workbook, with formulas (the owner, 2026-11-19): Full Estimate,
Summary, Phases, Staffing and Lines traced. This module decides what the workbook may hold: the full estimate only when the revision payload would serve one (the
run matches the lines and adjustments as they stand, no gate fails, the versions are in force);
cost and cost rates only for Administrators and Margin Viewers. The file is recorded in
estimate.export_job and served through a signed, expiring link.

The workbook is a client-facing document, so it is named after the project and the client, and
keeps the system's own bookkeeping (the run id, the input hash) in the database, where the export
record already cites it (estimate.export_job.run_id).
"""
import io
import re
from datetime import datetime, timezone
from urllib.parse import quote
from uuid import UUID

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from .. import storage
from ..db import get_db
from ..events import record_audit
from ..complexity import TIER_LABELS
from ..factor import REVIEW_FLAG_LABELS, factor_label, is_fixed_with_quantity
from ..line_name import NOT_SCOPE_SQL, name_in_effect
from ..line_role import role_in_effect
from ..offering_link.labels import resolution_offering_label
from ..identity import User, current_user
from ..snapshot import adjustment_rows, timeline_rows, input_hash, input_snapshot, line_rows
from ..offering_link import resolver
from . import full_estimate, gates, timeline_adjustments
from .estimates import _hours_by_offering, _revision_for, basis_problem, withdrawal_of

router = APIRouter(tags=["exports"])


def document_title(est) -> str:
    """The project, then the client: what the document is about, not what the
    system calls it. An estimate always has a name; the client is optional."""
    project = (est["estimate_name"] or "").strip() or "Untitled project"
    client = (est["client_name"] or "").strip()
    return f"{project} — {client}" if client else project


def export_file_name(est) -> str:
    """The name the browser saves the workbook as.

    Characters no file system accepts are replaced, and the length is bounded,
    because a client name is typed by a person and ends up in a path. The dash
    is ASCII here, where the title above uses an em dash, so the name survives
    every download manager and zip tool unchanged."""
    project = (est["estimate_name"] or "").strip() or "Untitled project"
    client = (est["client_name"] or "").strip()
    stem = f"{project} - {client}" if client else project
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .") or "Untitled project"
    return f"{stem[:120].rstrip(' .')}.xlsx"


def content_disposition(file_name: str) -> str:
    """An attachment header that names the file correctly in every browser:
    an ASCII fallback in filename=, and the exact name, UTF-8 and percent-
    encoded, in filename*= (RFC 6266 / RFC 5987) for the ones that read it —
    which is all current ones. A client name with an accent or an apostrophe
    is ordinary, and the plain parameter alone cannot carry it."""
    fallback = file_name.encode("ascii", "replace").decode("ascii").replace("?", "_").replace('"', "'")
    return f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(file_name, safe="")}'


# ---- the workbook (release 2.0.0's layout, with formulas; the owner, 2026-11-19) ----------------------------------
# The owner: "the exported excel is not properly formatted and has so many unnecessary worksheets. The previous
# generated worksheet was okay; the only adjustment was to make it have the formulas such that if any adjustment is
# made, for example hours changed, the totals also get adjusted automatically." So: release 2.0.0's five sheets, Full
# Estimate, Summary, Phases, Staffing and Lines traced, in its layout (title block, teal header row, zebra rows, widths,
# number formats, amber flags), without the "Revenue by week" and "Cost by week" rows, and with the totals as formulas.
# No rules engine sits in Excel: a typed line hours moves the Full Estimate total and the Summary's hours; a typed
# staffing week moves its row, its week, the revenue (and, for a reader who may see it, the cost), the Summary and the
# margins. Every formula is written with the value it comes to (XlsxWriter stores both; openpyxl cannot), so the file
# reads correctly before a spreadsheet recalculates it. No cost figure and no cost formula reaches a plain estimator.
TEAL = "#185F60"
LIGHT = "#E8F7F6"
LINE = "#D6E4E4"
AMBER = "#FFF2CC"
ADJUSTED = "#FCE8D2"

COLUMNS = [
    # header, key, width bounds (min, max), number format, wrap
    ("Line", "line_no", (6, 8), "0", False),
    ("SI_ID", "si_id", (10, 14), None, False),
    ("Platform", "snap_platform", (12, 26), None, False),
    ("Group", "snap_group", (14, 34), None, False),
    ("Scope Item", "name", (24, 52), None, True),
    ("Description", "snap_description", (40, 70), None, True),
    ("Role", "snap_role", (10, 18), None, False),
    # the role the line counts as on this estimate: the library's, or the one chosen for it (PLAN.md §53.9 answer 12)
    ("Role used", "role_used", (10, 18), None, False),
    ("Complexity", "complexity", (10, 12), None, False),
    ("Estimating Factor", "estimating_factor", (16, 34), None, True),
    ("Quantity", "quantity", (9, 11), "0.00", False),
    ("Library Hours", "library_hours", (12, 14), "0.00", False),
    ("Adjusted Hours", "adjusted_hours", (13, 15), "0.00", False),
    ("Resolved Hours", "resolved_hours", (13, 15), "0.00", False),
    ("Review Flag", "review_flag", (12, 22), None, True),
    ("Adjustment Reason", "adjustment_reason", (18, 50), None, True),
    ("Deal Assumptions", "deal_assumptions", (18, 50), None, True),
    # a library row's own Scope Item Label, in the worksheet's own words (PLAN.md §54.10)
    ("Scope Item Label", "scope_item_label", (18, 44), None, True),
    ("Sub-capabilities", "sub_capabilities", (16, 40), None, True),
    ("Productised Offering", "offering_resolution", (18, 44), None, True),
]
# A column that would be blank on every row is not written (product owner, 2026-10-07)
OPTIONAL_COLUMNS = ("review_flag", "adjustment_reason", "scope_item_label")
PHASE_FILL = {"pre": "#D9D9D9", "disc": "#FFF2CC", "s0": "#D9EAD3", "build": "#D9EAD3", "uat": "#FCE5CD",
              "train": "#CFE2F3", "golive": "#F4CCCC", "post": "#D9D9D9"}
PLAN_HEADER = "#CFCFCF"
PLAN_ON = "#EEF5EC"
PLAN_FOOT = "#F7F8F6"
PLAN_INK = "#1D231F"
PLAN_MUTED = "#5B645D"
PLAN_LINE = "#D6DAD5"
PLAN_STRONG = "#B4BAB3"
WEEK_WIDTH = 6.5


def _num(v):
    return float(v) if v is not None else None


def columns_for(values: list[dict]) -> list:
    present = {key for key in OPTIONAL_COLUMNS if any(v.get(key) for v in values)}
    return [c for c in COLUMNS if c[1] not in OPTIONAL_COLUMNS or c[1] in present]


def _row_values(line) -> dict:
    tier = line["selected_complexity"]
    library = [None, line["snap_level_1_hours"], line["snap_level_2_hours"], line["snap_level_3_hours"]][tier]
    return {
        "line_no": line["line_no"], "si_id": line["si_id"] or "custom", "snap_platform": line["snap_platform"],
        "snap_group": line["snap_group"], "name": name_in_effect(line), "snap_description": line["snap_description"],
        "snap_role": line["snap_role"], "role_used": role_in_effect(line), "complexity": TIER_LABELS[tier],
        "estimating_factor": factor_label(line["snap_estimating_factor"]), "quantity": _num(line["quantity"]),
        "library_hours": _num(library), "adjusted_hours": _num(line["adjusted_hours"]),
        "resolved_hours": _num(line.get("current_hours", line["resolved_hours"])),
        "review_flag": (REVIEW_FLAG_LABELS["FIXED_WITH_QUANTITY"]
                        if is_fixed_with_quantity(line["snap_estimating_factor"], line["quantity"]) else None),
        "adjustment_reason": line["adjustment_reason"], "deal_assumptions": line["deal_assumptions"],
        "scope_item_label": line.get("story_name") if line["line_kind"] == "GSIM" else None,
        "sub_capabilities": ", ".join(dict.fromkeys(
            a.get("sub_cap_name") or a["sub_cap_id"] for a in line.get("capability_attribution", []))) or None,
        "offering_resolution": resolution_offering_label(line.get("offering_resolution"), line["line_kind"]),
    }


def _pct(x) -> str:
    return f"{float(x) * 100:.2f} %"


class _Formats:
    def __init__(self, wb):
        f = wb.add_format
        self.title = f({"bold": True, "font_size": 14, "font_color": TEAL})
        self.client = f({"bold": True, "font_color": "#3F5F60"})
        self.sub = f({"font_color": "#567A7C"})
        self.bold = f({"bold": True})
        self.section = f({"bold": True, "font_color": TEAL})
        self.head = f({"bold": True, "font_color": "#FFFFFF", "bg_color": TEAL, "border": 1, "border_color": LINE,
                       "text_wrap": True, "valign": "vcenter"})
        self.amber_text = f({"bg_color": AMBER, "text_wrap": True, "valign": "top"})
        self.money = f({"num_format": '"$"#,##0.00', "align": "right"})
        self.pct = f({"num_format": "0.00%", "align": "right"})
        self.value = f({"num_format": "0.00", "align": "right"})
        self.input = f({"bg_color": LIGHT, "border": 1, "border_color": TEAL})
        self.total = f({"bold": True, "top": 2, "top_color": TEAL})
        self.total_num = f({"bold": True, "top": 2, "top_color": TEAL, "num_format": "0.00", "align": "right"})
        self._cells: dict = {}
        self.wb = wb

    def cell(self, *, fmt=None, wrap=False, zebra=False, flagged=False, right=False):
        """The Full Estimate's cell format: a thin teal-grey border, zebra fill on every other line, amber where flagged."""
        k = (fmt, wrap, zebra, flagged, right)
        if k not in self._cells:
            spec = {"border": 1, "border_color": LINE, "valign": "top", "text_wrap": wrap, "align": "right" if right else "left"}
            if fmt:
                spec["num_format"] = fmt
            if flagged:
                spec["bg_color"] = AMBER
            elif zebra:
                spec["bg_color"] = LIGHT
            self._cells[k] = self.wb.add_format(spec)
        return self._cells[k]


def _formula(ws, row, col, formula, value, fmt=None):
    """A formula with the value it comes to, so the file reads the same before it recalculates."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    ws.write_formula(row, col, formula, fmt, "" if value is None else value)


def _set_width(ws, first, last, width):
    """A column width as Excel reads it back: XlsxWriter adds the cell padding (5 px, 5/7 of a character) to the width
    given, so it is taken off here and the stored width is the width meant, as openpyxl wrote it in release 2.0.0."""
    ws.set_column(first, last, max(width - 5 / 7, 0))


def _ref(row, col, absolute=True):
    return xl_rowcol_to_cell(row, col, row_abs=absolute, col_abs=absolute)


def _build_workbook(est, rev, lines, result, exported_by: str, hours_by_offering: list | None = None, calculated: bool = True,
                    fe: dict | None = None, show_cost: bool = False, figures_note: str | None = None,
                    include_contingency: bool = False) -> bytes:
    buffer = io.BytesIO()
    wb = xlsxwriter.Workbook(buffer, {"in_memory": True})
    wb.set_calc_mode("auto")
    F = _Formats(wb)
    exported_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ws = wb.add_worksheet("Full Estimate")
    ws2 = wb.add_worksheet("Summary")
    ws3 = wb.add_worksheet("Phases")
    ws4 = wb.add_worksheet("Staffing")
    ws5 = wb.add_worksheet("Lines traced")

    # ---- Full Estimate: the title block, the lines, one total ----
    project = (est["estimate_name"] or "").strip() or "Untitled project"
    client = (est["client_name"] or "").strip()
    ws.write(0, 0, project, F.title)
    if client:
        ws.write(1, 0, f"Client: {client}", F.client)
    ws.write(2, 0, f"Revision {rev['revision_no']} · exported {exported_at} by {exported_by}"
             + ("" if calculated else " · working figures from the saved lines (not yet calculated)"), F.sub)
    values_by_line = [_row_values(line) for line in lines]
    columns = columns_for(values_by_line)
    keys = [c[1] for c in columns]
    header_row = 4
    for idx, (header, *_rest) in enumerate(columns):
        ws.write(header_row, idx, header, F.head)
    ws.set_row(header_row, 30)
    q, lib, adj, res = (keys.index(k) for k in ("quantity", "library_hours", "adjusted_hours", "resolved_hours"))
    r = header_row
    for i, values in enumerate(values_by_line):
        r += 1
        for idx, (_header, key, _bounds, fmt, wrap) in enumerate(columns):
            flagged = bool(values["review_flag"]) and key in ("quantity", "resolved_hours", "review_flag")
            fm = F.cell(fmt=fmt, wrap=wrap, zebra=i % 2 == 1, flagged=flagged, right=bool(fmt))
            if key == "resolved_hours":
                # the line's hours: the adjusted hours where some are typed, else its Level hours times its quantity
                _formula(ws, r, idx, f"=IF(ISNUMBER({_ref(r, adj, False)}),{_ref(r, adj, False)},"
                                     f"{_ref(r, lib, False)}*{_ref(r, q, False)})", values[key], fm)
            elif values[key] is None:
                ws.write_blank(r, idx, None, fm)
            else:
                ws.write(r, idx, values[key], fm)
    first_line_row, last_line_row = header_row + 1, r
    r += 1
    ws.write(r, 0, "Total hours", F.total)
    for col in range(1, len(columns)):
        ws.write_blank(r, col, None, F.total)
    total_value = sum(v["resolved_hours"] or 0 for v in values_by_line)
    hours_total_ref = f"'Full Estimate'!{_ref(r, res)}"
    _formula(ws, r, res, f"=SUM({_ref(first_line_row, res, False)}:{_ref(max(last_line_row, first_line_row), res, False)})" if lines else "=0",
             total_value, F.total_num)
    ws.freeze_panes(header_row + 1, 2)
    ws.autofilter(header_row, 0, max(last_line_row, header_row), len(columns) - 1)
    for idx, (header, key, (lo, hi), _fmt, _wrap) in enumerate(columns):
        longest = len(header)
        for v in values_by_line:
            x = v[key]
            if x is not None:
                text = f"{x:.2f}" if isinstance(x, float) else str(x)
                longest = max(longest, max((len(p) for p in text.splitlines()), default=0))
        _set_width(ws, idx, idx, min(max(longest + 2, lo), hi))
    ws.set_zoom(90)
    role_col, platform_col = keys.index("role_used"), keys.index("snap_platform")
    rng = lambda col: f"'Full Estimate'!{_ref(first_line_row, col)}:{_ref(max(last_line_row, first_line_row), col)}"  # noqa: E731

    # ---- Phases ----
    ws3.write(0, 0, "Phases", F.title)
    _set_width(ws3, 0, 0, 30)
    total_weeks_ref = None
    build_start_ref = None
    if fe is not None:
        for idx, h in enumerate(["Phase", "Weeks", "Start week", "End week"]):
            ws3.write(2, idx, h, F.head)
        first = 3
        for i, p in enumerate(fe["phases"], start=first):
            ws3.write(i, 0, p["label"], wb.add_format({"bg_color": PHASE_FILL.get(p["key"], PLAN_HEADER)}))
            ws3.write(i, 1, p["weeks"], F.input)
            weeks_ref, so_far = _ref(i, 1, False), f"SUM({_ref(first, 1)}:{_ref(i, 1, False)})"
            # the start and the end follow the weeks above: a phase of no weeks has neither
            _formula(ws3, i, 2, f'=IF({weeks_ref}=0,"",{so_far}-{weeks_ref}+1)', p["start_week"] if p["weeks"] else None)
            _formula(ws3, i, 3, f'=IF({weeks_ref}=0,"",{so_far})', p["end_week"] if p["weeks"] else None)
            if p["key"] == "build":
                build_start_ref = _ref(i, 2)
        last = first + len(fe["phases"]) - 1
        ws3.write(last + 1, 0, "Total weeks", F.bold)
        _formula(ws3, last + 1, 1, f"=SUM({_ref(first, 1, False)}:{_ref(last, 1, False)})", fe["derived"]["total_weeks"], F.bold)
        total_weeks_ref = f"Phases!{_ref(last + 1, 1)}"
        sprints = fe.get("sprints") or []
        if sprints:
            r3 = last + 3
            for idx, h in enumerate(["Build sprint", "Weeks", "Start week", "End week"]):
                ws3.write(r3, idx, h, F.head)
            for j, sp in enumerate(sprints, start=r3 + 1):
                ws3.write(j, 0, sp["label"], wb.add_format({"bg_color": PHASE_FILL["build"]}))
                ws3.write(j, 1, sp["weeks"], F.input)
                start = build_start_ref if j == r3 + 1 else f"{_ref(j - 1, 3, False)}+1"
                _formula(ws3, j, 2, f"={start}", sp["start_week"])
                _formula(ws3, j, 3, f"={_ref(j, 2, False)}+{_ref(j, 1, False)}-1", sp["end_week"])
        for col, width in ((1, 10), (2, 12), (3, 12)):
            _set_width(ws3, col, col, width)
    else:
        ws3.write(1, 0, "Calculate to include the full estimate", F.sub)

    # ---- Staffing: hours per week by role, totals across and down ----
    ws4.write(0, 0, "Staffing plan", F.title)
    staffing = _staffing_sheet(wb, ws4, fe, show_cost, F) if fe is not None else None
    if fe is None:
        ws4.write(1, 0, "Calculate to include the full estimate", F.sub)

    # ---- Lines traced ----
    ws5.write(0, 0, "Lines traced into the full estimate", F.title)
    if fe is not None:
        _lines_sheet(wb, ws5, fe, lines, show_cost, F)
    else:
        ws5.write(1, 0, "Calculate to include the full estimate", F.sub)

    # ---- Summary: the figures, each a formula on the sheet it comes from ----
    ws2.write(0, 0, document_title(est), F.title)
    _set_width(ws2, 0, 0, 34)
    _set_width(ws2, 1, 1, 56)
    flagged_lines = [ln for ln in lines if is_fixed_with_quantity(ln["snap_estimating_factor"], ln["quantity"])]
    row = 2

    def put(label, value=None, fmt=None, formula=None, section=False):
        nonlocal row
        if label is None:
            row += 1
            return None
        if section:
            ws2.write(row, 0, label, F.section)
        else:
            ws2.write(row, 0, label)
            if formula is not None:
                _formula(ws2, row, 1, formula, value, fmt)
            elif value is not None:
                ws2.write(row, 1, value, fmt)
        cell = f"Summary!{_ref(row, 1)}"
        row += 1
        return cell

    put("Total hours", total_value, F.value, formula=f"={hours_total_ref}")
    put("Lines", len(lines))
    if flagged_lines:
        put("Review flags", f"{len(flagged_lines)} fixed-estimate {'line has' if len(flagged_lines) == 1 else 'lines have'} a quantity "
                            f"above 1 (line {', '.join(str(ln['line_no']) for ln in flagged_lines)})", F.amber_text)
    if not calculated or figures_note:
        put("Figures", figures_note or "Working figures from the saved lines — the estimate has not been calculated since they were saved",
            F.amber_text)
    put("Revision", rev["revision_no"])
    put("Exported", f"{exported_at} by {exported_by}")
    put(None)
    put("Deal settings", section=True)
    put("Overall complexity", rev["overall_complexity"])
    put("Overall size", rev["overall_size"] if fe is not None else None)          # derived by the calculation
    put("Risk level (sets contingency)", rev["risk_level"])
    put("New logo client", "Yes" if rev["new_logo"] else "No")
    put("Delivery location", rev["delivery_location"])
    if fe is not None:
        t = fe["totals"]
        put(None)
        put("Full estimate", section=True)
        put("Build hours", float(t["build_hours"]), F.value)
        put("Staffed hours", float(t["staffed_hours"]), F.value, formula=f"={staffing['hours']}")
        put("Total weeks", fe["derived"]["total_weeks"], formula=f"={total_weeks_ref}")
        revenue = put("Revenue", float(t["revenue"]), F.money, formula=f"={staffing['revenue']}")
        pct = put(f"Contingency % ({fe['settings']['risk']} risk)", float(t["contingency_pct"]), wb.add_format({"num_format": "0.00%", "bg_color": LIGHT}))
        include = put("Include contingency", "Yes" if include_contingency else "No", F.input)
        contingency = put("Contingency", float(t["contingency"]), F.money, formula=f"={revenue}*{pct}")
        with_cont = put("Revenue with contingency", float(t["revenue_with_contingency"]), F.money, formula=f"={revenue}+{contingency}")
        price_value = float(t["revenue_with_contingency"] if include_contingency else t["revenue"])
        put("Price", price_value, F.money, formula=f'=IF({include}="Yes",{with_cont},{revenue})')
        mbc, mwc = t["margin_before_contingency"], t["margin"]
        if show_cost:
            cost = put("Cost", float(t["cost"]), F.money, formula=f"={staffing['cost']}")
            put("Margin without contingency", None if mbc is None else float(mbc), F.pct, formula=f'=IF({revenue}=0,"",({revenue}-{cost})/{revenue})')
            put("Margin with contingency", (None if mwc is None else float(mwc)) if include_contingency else None, F.pct,
                formula=f'=IF(OR({include}<>"Yes",{with_cont}=0),"",({with_cont}-{cost})/{with_cont})')
        else:
            # the margins as the application calculated them; no cost reaches this reader, so they are values
            put("Margin without contingency", None if mbc is None else float(mbc), F.pct)
            if include_contingency:
                put("Margin with contingency", None if mwc is None else float(mwc), F.pct)
        adjusted = (fe.get("adjustments") or {}).get("rows") or {}
        if adjusted:
            names = "; ".join(f"{a['staffing_role']} ({a['platform_scope']}): week {', '.join(str(w) for w in sorted(a['adjusted_weeks']))}"
                              for a in adjusted.values())
            put("Staffing adjusted by hand", names, F.amber_text)
        # the timeline adjusted by hand (PLAN.md §72): what was changed, and the reasons as entered
        timeline = (fe.get("adjustments") or {}).get("timeline")
        if timeline:
            reasons = "; ".join(f"{p['label']}: {p['reason']}" for p in timeline["phases"] if p.get("reason"))
            put("Timeline adjusted by hand", timeline_adjustments.sentence(timeline) + (f". Reason: {reasons}" if reasons else ""), F.amber_text)
        put("Rule set", fe["rule_version"])
        put("Rate card", fe["rate_card_version"])
    elif calculated:
        put(None)
        put("Full estimate", "Calculate to include the full estimate")
    put(None)
    put("Hours by role", section=True)
    for role in sorted({v["role_used"] for v in values_by_line if v["role_used"]}):
        hours = sum(v["resolved_hours"] or 0 for v in values_by_line if v["role_used"] == role)
        put(role, hours, F.value, formula=f'=SUMIF({rng(role_col)},"{role}",{rng(res)})')
    put(None)
    put("Hours by platform", section=True)
    for platform in sorted({v["snap_platform"] for v in values_by_line if v["snap_platform"]}):
        hours = sum(v["resolved_hours"] or 0 for v in values_by_line if v["snap_platform"] == platform)
        put(platform, hours, F.value, formula=f'=SUMIF({rng(platform_col)},"{platform}",{rng(res)})')
    if hours_by_offering:
        put(None)
        put("Hours by productised offering", section=True)
        for o in hours_by_offering:
            put(o["label"], float(o["hours"]), F.value)
    wb.close()
    return buffer.getvalue()


def week_groups(fe) -> list[tuple[str, str, int, int]]:
    """The staffing plan's header groups, left to right: (phase key, label, first week, last week) for every phase with
    weeks, the Build phase as one group per sprint."""
    sprints = fe.get("sprints") or []
    groups = []
    for p in fe["phases"]:
        if not p["weeks"]:
            continue
        if p["key"] == "build" and sprints:
            groups += [("build", sp["label"], sp["start_week"], sp["end_week"]) for sp in sprints]
        else:
            groups.append((p["key"], p["label"], p["start_week"], p["end_week"]))
    return groups


def group_header_width(label: str) -> float:
    longest = max((len(w) for w in re.split(r"[\s-]+", label) if w), default=0)
    return longest * 1.2 + 1.5


def _staffing_sheet(wb, ws, fe, show_cost, F) -> dict:
    """Release 2.0.0's staffing plan (PLAN.md §50): Role, Platform, HC, a column a week under its phase (the Build weeks
    under Sprint 1..N), Total, then the bill rate and revenue (and, for those who may see them, the cost rate and cost).
    Each row's total is a SUM of its weeks and its revenue its total times its rate; each week's total is a SUM down,
    and so are the grand totals. A week adjusted by hand in the application is the adjusted figure, shaded."""
    weeks = fe["derived"]["total_weeks"]
    rows = fe["rows"]
    f = wb.add_format
    ink = f({"bold": True, "font_color": PLAN_INK, "bg_color": PLAN_HEADER, "border": 1, "border_color": PLAN_LINE, "valign": "vcenter"})
    muted = f({"font_color": PLAN_MUTED, "border": 1, "border_color": PLAN_LINE})
    role_f = f({"bold": True, "font_color": PLAN_INK, "border": 1, "border_color": PLAN_LINE})
    hc_f = f({"font_color": PLAN_MUTED, "align": "center", "border": 1, "border_color": PLAN_LINE})
    week_f = f({"align": "center", "border": 1, "border_color": PLAN_LINE})
    week_on = f({"align": "center", "border": 1, "border_color": PLAN_LINE, "bg_color": PLAN_ON})
    week_adj = f({"align": "center", "border": 2, "border_color": "#FE9732", "bg_color": ADJUSTED, "bold": True})
    total_f = f({"bold": True, "num_format": "#,##0.00", "border": 1, "border_color": PLAN_LINE, "left": 2, "left_color": PLAN_STRONG})
    rate_f = f({"num_format": '"$"#,##0', "border": 1, "border_color": PLAN_LINE})
    money_f = f({"num_format": '"$"#,##0.00', "border": 1, "border_color": PLAN_LINE})
    foot_label = f({"bold": True, "italic": True, "font_color": PLAN_INK, "bg_color": PLAN_FOOT, "align": "right", "top": 2, "top_color": PLAN_STRONG})
    foot_num = f({"bold": True, "font_color": PLAN_INK, "bg_color": PLAN_FOOT, "align": "center", "top": 2, "top_color": PLAN_STRONG})
    foot_total = f({"bold": True, "font_color": PLAN_INK, "bg_color": PLAN_FOOT, "num_format": "#,##0.00", "top": 2, "top_color": PLAN_STRONG})
    foot_money = f({"bold": True, "font_color": PLAN_INK, "bg_color": PLAN_FOOT, "num_format": '"$"#,##0.00', "top": 2, "top_color": PLAN_STRONG})
    foot_blank = f({"bg_color": PLAN_FOOT, "top": 2, "top_color": PLAN_STRONG})
    ws.write(1, 0, "Hours per week by role", f({"font_color": PLAN_MUTED}))

    W0 = 3                                            # column of week 1 (0-based: D)
    tot = W0 + weeks
    money = [("Bill rate", "bill_rate"), ("Revenue", "revenue")] + ([("Cost rate", "cost_rate"), ("Cost", "cost")] if show_cost else [])
    col_of = {k: tot + 1 + i for i, (_, k) in enumerate(money)}
    h1, h2, first = 2, 3, 4
    for col, label in [(0, "Role"), (1, "Platform"), (2, "HC"), (tot, "Total")] + [(col_of[k], lbl) for lbl, k in money]:
        ws.merge_range(h1, col, h2, col, label, ink)
    for key, label, a, b in week_groups(fe):
        fill = f({"bold": True, "font_color": PLAN_INK, "bg_color": PHASE_FILL.get(key, PLAN_HEADER), "align": "center",
                  "valign": "vcenter", "text_wrap": True, "border": 1, "border_color": PLAN_LINE})
        if b > a:
            ws.merge_range(h1, W0 + a - 1, h1, W0 + b - 1, label, fill)
        else:
            ws.write(h1, W0 + a - 1, label, fill)
        num = f({"font_color": PLAN_INK, "bg_color": PHASE_FILL.get(key, PLAN_HEADER), "align": "center", "border": 1, "border_color": PLAN_LINE})
        for w in range(a, b + 1):
            ws.write(h2, W0 + w - 1, w, num)
    adjusted = {(c["row_key"], int(c["week_no"])) for c in ((fe.get("adjustments") or {}).get("applied") or [])}
    r = h2
    for row in rows:
        r += 1
        ws.write(r, 0, row["staffing_role"], role_f)
        ws.write(r, 1, row["platform_scope"], muted)
        if row["headcount"]:
            ws.write(r, 2, row["headcount"], hc_f)
        else:
            ws.write_blank(r, 2, None, hc_f)
        for w, h in enumerate(row["weekly_hours"], start=1):
            v = float(h)
            fm = week_adj if (row["row_key"], w) in adjusted else (week_on if v else week_f)
            if v:
                ws.write_number(r, W0 + w - 1, v, fm)
            else:
                ws.write_blank(r, W0 + w - 1, None, fm)
        _formula(ws, r, tot, f"=SUM({_ref(r, W0, False)}:{_ref(r, tot - 1, False)})", float(row["hours"]), total_f)
        ws.write_number(r, col_of["bill_rate"], float(row["bill_rate"] or 0), rate_f)
        _formula(ws, r, col_of["revenue"], f"={_ref(r, tot, False)}*{_ref(r, col_of['bill_rate'], False)}", float(row["revenue"]), money_f)
        if show_cost:
            ws.write_number(r, col_of["cost_rate"], float(row.get("cost_rate") or 0), rate_f)
            _formula(ws, r, col_of["cost"], f"={_ref(r, tot, False)}*{_ref(r, col_of['cost_rate'], False)}", float(row.get("cost") or 0), money_f)
    last = r
    r = last + 1
    ws.write(r, 0, "Total hours", foot_label)
    ws.write_blank(r, 1, None, foot_blank)
    ws.write_blank(r, 2, None, foot_blank)
    for w in range(1, weeks + 1):
        c = W0 + w - 1
        week_total = sum(float(row["weekly_hours"][w - 1]) for row in rows)
        _formula(ws, r, c, f"=SUM({_ref(first, c, False)}:{_ref(last, c, False)})" if rows else "=0", week_total, foot_num)
    t = fe["totals"]
    span = lambda c: f"{_ref(first, c, False)}:{_ref(max(last, first), c, False)}"  # noqa: E731
    _formula(ws, r, tot, f"=SUM({span(tot)})" if rows else "=0", float(t["staffed_hours"]), foot_total)
    ws.write_blank(r, col_of["bill_rate"], None, foot_blank)
    _formula(ws, r, col_of["revenue"], f"=SUM({span(col_of['revenue'])})" if rows else "=0", float(t["revenue"]), foot_money)
    refs = {"hours": f"Staffing!{_ref(r, tot)}", "revenue": f"Staffing!{_ref(r, col_of['revenue'])}"}
    if show_cost:
        ws.write_blank(r, col_of["cost_rate"], None, foot_blank)
        _formula(ws, r, col_of["cost"], f"=SUM({span(col_of['cost'])})" if rows else "=0", float(t["cost"]), foot_money)
        refs["cost"] = f"Staffing!{_ref(r, col_of['cost'])}"
    r += 1
    ws.write(r, 0, f"Revenue with {_pct(t['contingency_pct'])} contingency", foot_label)
    _formula(ws, r, col_of["revenue"], f"={_ref(r - 1, col_of['revenue'], False)}*(1+{float(t['contingency_pct'])})",
             float(t["revenue_with_contingency"]), foot_money)
    if adjusted:
        ws.write(r + 2, 0, "Shaded weeks were adjusted by hand in the application; the totals include them.",
                 f({"font_color": PLAN_MUTED}))
    ws.freeze_panes(first, W0)
    _set_width(ws, 0, 0, 30)
    _set_width(ws, 1, 1, 26)
    _set_width(ws, 2, 2, 5)
    widths = {w: WEEK_WIDTH for w in range(1, weeks + 1)}
    for _key, label, a, b in week_groups(fe):
        need, n = group_header_width(label), b - a + 1
        if need > WEEK_WIDTH * n:
            for w in range(a, b + 1):
                widths[w] = round(need / n, 1)
    for w, width in widths.items():
        _set_width(ws, W0 + w - 1, W0 + w - 1, width)
    _set_width(ws, tot, tot, 11)
    for c in col_of.values():
        _set_width(ws, c, c, 12)
    ws.set_row(h1, 46)
    ws.set_zoom(90)
    return refs


def _lines_sheet(wb, ws, fe, lines, show_cost, F):
    headers = ["Line", "SI_ID", "Scope Item", "Platform", "Role", "Scope hours", "Route", "Staffed hours", "Revenue"] + (["Cost"] if show_cost else [])
    for idx, h in enumerate(headers):
        ws.write(2, idx, h, F.head)
    border = wb.add_format({"border": 1, "border_color": LINE})
    num = wb.add_format({"border": 1, "border_color": LINE, "num_format": "0.00"})
    by_no = {l["line_no"]: l for l in lines}
    r = 2
    for tl in fe["lines"]:
        r += 1
        src = by_no.get(tl["line_no"], {})
        values = [tl["line_no"], src.get("si_id") or "custom", name_in_effect(src) if src else None, src.get("snap_platform"),
                  role_in_effect(src) if src else None, float(tl["scope_hours"]), full_estimate.route_label(tl["route"]),
                  float(tl["staffed_hours"]), float(tl["revenue"])] + ([float(tl["cost"])] if show_cost else [])
        for idx, v in enumerate(values):
            if v is None:
                ws.write_blank(r, idx, None, border)
            elif isinstance(v, float):
                ws.write_number(r, idx, v, num)
            else:
                ws.write(r, idx, v, border)
    first, last = 3, r
    r += 1
    ws.write(r, 0, "Total", F.bold)
    total_fmt = wb.add_format({"bold": True, "num_format": "0.00"})
    for col, key in [(5, "scope_hours"), (7, "staffed_hours"), (8, "revenue")] + ([(9, "cost")] if show_cost else []):
        value = sum(float(tl[key]) for tl in fe["lines"])
        _formula(ws, r, col, f"=SUM({_ref(first, col, False)}:{_ref(last, col, False)})" if fe["lines"] else "=0", value, total_fmt)
    for col, width in ((0, 6), (1, 12), (2, 40), (3, 24), (4, 18), (6, 34)):
        _set_width(ws, col, col, width)


@router.post("/revisions/{revision_id}/export", status_code=201)
def export_revision(revision_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    rev, est = _revision_for(db, user, revision_id)
    # A saved estimate exports (product owner, 2026-10-07): a full calculation is not a precondition.
    # The workbook carries a full estimate only when a run computed exactly the lines and adjustments as
    # they stand now, proven by the input hash; otherwise it holds the saved lines, their totals in
    # formulas, says so on Scope and Summary, and records no run.
    current_hash = input_hash(input_snapshot(rev, line_rows(db, revision_id), adjustment_rows(db, revision_id), timeline_rows(db, revision_id)))
    run = db.execute(
        """
        SELECT r.run_id, r.input_hash, r.rule_version, r.rate_card_version, r.triggered_by, r.run_at, r.warnings,
               c.scope_hours, c.hours_by_role, c.hours_by_platform, c.total_weeks
          FROM estimate.calculation_run r
          JOIN estimate.calculation_result c ON c.run_id = r.run_id
         WHERE r.revision_id = %s AND r.status = 'SUCCEEDED' AND r.input_hash = %s
         ORDER BY r.run_at DESC LIMIT 1
        """,
        (revision_id, current_hash),
    ).fetchone()
    # a line that is not scope (a custom line with no name, story or description; line_name.py) is in no figure, so it is
    # not in the workbook either: its formulas would otherwise count hours the estimate leaves out
    lines = db.execute(
        f"SELECT l.*, estimate.line_resolved_hours(l) AS current_hours FROM estimate.estimate_line l WHERE revision_id = %s AND NOT {NOT_SCOPE_SQL} "  # noqa: S608
        "ORDER BY line_no", (revision_id,)
    ).fetchall()
    ids = [line["line_id"] for line in lines]
    caps: dict = {}
    for a in db.execute(
        "SELECT line_id, sub_cap_id, sub_cap_name FROM estimate.estimate_line_capability_attribution WHERE line_id = ANY(%s) ORDER BY sub_cap_id",
        (ids,),
    ).fetchall():
        caps.setdefault(a["line_id"], []).append(a)
    offs: dict = {}
    for a in db.execute(
        """SELECT line_id, offering_id, offering_name, is_primary
             FROM estimate.estimate_line_offering_attribution
            WHERE line_id = ANY(%s) ORDER BY is_primary DESC, offering_id""",
        (ids,),
    ).fetchall():
        offs.setdefault(a["line_id"], []).append(a)
    resolutions: dict = {}
    for a in db.execute(
        f"""SELECT {resolver.RESOLUTION_COLUMNS} {resolver.RESOLUTION_FROM} WHERE r.line_id = ANY(%s)""",  # noqa: S608
        (ids,),
    ).fetchall():
        resolutions[a.pop("line_id")] = a
    # a SUPERSEDED revision prints the mapping of record's answer where it stores none, marked (PLAN.md §42)
    from_record = False
    for line in lines:
        line["capability_attribution"] = caps.get(line["line_id"], [])
        line["offering_attribution"] = offs.get(line["line_id"], [])
        res = resolver.effective_resolution(db, line, resolutions.get(line["line_id"]), rev["status"])
        from_record = from_record or bool(res and res.get("from_current_record"))
        line["offering_resolution"] = res
    # the hours by the line's productised offering, as the screens group them (PLAN.md §43)
    hours_by_offering = resolver.hours_by_offering_from_lines(lines) if from_record else _hours_by_offering(db, revision_id)
    if not lines:
        raise HTTPException(status_code=409, detail={"code": "NO_LINES", "rule": "There is nothing saved on this revision to export yet."})
    # AN EXPORT CARRIES A FULL ESTIMATE ONLY WHEN THE REVISION PAYLOAD WOULD SERVE ONE (QA review of P5, B2):
    # the same rule, `estimates.withdrawal_of`. A run that matches the lines by hash is still not exported
    # when the scope fails a gate as it stands, or when the run is on a rule set or rate card that is no
    # longer the active one; the workbook then holds the saved lines only and says why.
    active = db.execute(
        "SELECT (SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active) AS rules, "
        "(SELECT params FROM estimate.calculation_rule_version WHERE is_active) AS params, "
        "(SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active) AS card").fetchone()
    editable = rev["status"] in ("DRAFT", "CALCULATED")
    gate_results = gates.of_revision(db, revision_id, active["params"]) if (active["params"] and editable) else None
    withdrawn = None
    if run is not None:
        withdrawn = withdrawal_of(rev, run, gate_results, active["rules"], active["card"], basis_problem(db, run))
        if withdrawn:
            run = None
    calculated = run is not None
    # the full estimate of the run that describes these lines; None without one or for a version 1 run
    fe = (full_estimate.from_run(db, run, stale=False, include_contingency=rev["include_contingency"])
          if calculated and run["total_weeks"] is not None else None)
    # cost and cost rates follow the reader's roles, on the server (TRD-V2-SEC-002)
    show_cost = full_estimate.can_view_margin(user)
    if fe is not None and not fe.get("fact_record"):
        fe = None                                   # a run from before the fact record (2.0.0) is not exported as one
    figures_note = None
    if fe is None:
        figures_note = ("Working figures from the saved lines. No full estimate is exported: " + withdrawn["text"] if withdrawn
                        else "Working figures from the saved lines — the estimate has not been calculated since they were saved")
    content = _build_workbook(est, rev, lines, run, user.user_id, hours_by_offering, calculated=fe is not None, fe=fe,
                              show_cost=show_cost, figures_note=figures_note, include_contingency=bool(rev["include_contingency"]))
    filename = export_file_name(est)
    uri = storage.save(content, "exports", filename)
    job = db.execute(
        """
        INSERT INTO estimate.export_job (revision_id, run_id, format, storage_uri, status, created_by)
        VALUES (%s, %s, 'XLSX', %s, 'DONE', %s) RETURNING export_id
        """,
        (revision_id, run["run_id"] if calculated else None, uri, user.user_id),
    ).fetchone()
    record_audit(db, user.user_id, "EXPORT_REVISION", "estimate.export_job", job["export_id"],
                 {"revision_id": str(revision_id), "calculated": calculated, "withdrawn": withdrawn["code"] if withdrawn else None})
    token = storage.sign_download(str(job["export_id"]))
    return {
        "export_id": job["export_id"], "status": "DONE", "file_name": filename, "calculated": calculated,
        "full_estimate_withdrawn": {"code": withdrawn["code"], "text": withdrawn["text"]} if withdrawn else None,
        "download_url": f"/api/exports/{job['export_id']}/file?token={token}",
        "expires_in_seconds": 600,
    }


@router.get("/exports/{export_id}/file")
def download_export(export_id: UUID, token: str, db=Depends(get_db), user: User = Depends(current_user)):
    if not storage.verify_download(str(export_id), token):
        raise HTTPException(status_code=403, detail={
            "code": "DOWNLOAD_LINK_EXPIRED", "rule": "This download link has expired; export again."})
    job = db.execute("SELECT * FROM estimate.export_job WHERE export_id = %s", (export_id,)).fetchone()
    if job is None or job["status"] != "DONE":
        raise HTTPException(status_code=404, detail={"code": "EXPORT_NOT_FOUND", "rule": "No such export."})
    # THE TOKEN IS NOT THE AUTHORISATION. It proves the link was minted here and
    # has not expired; it says nothing about who is holding it. Without this the
    # link was a bare capability: any signed-in @zennify.com account that came
    # across one — pasted into a chat, left in browser history on a shared
    # machine, in a proxy log — could download another person's whole workbook,
    # client name and every line, while /api/estimates/{id} correctly refused
    # them 403 (PLAN.md §25). _revision_for applies the same ownership rule as
    # every other estimate route, so the answer is the same answer.
    #
    # One reader besides the builder: the workspace owner, who reads everyone's
    # estimates in the Admin Console and re-mints export links there (Files →
    # Exports, PLAN.md §28). An Administrator who is not the owner is refused
    # like anyone else.
    if user.is_owner:
        est = db.execute(
            """SELECT e.* FROM estimate.estimate e
                 JOIN estimate.estimate_revision r ON r.estimate_id = e.estimate_id
                WHERE r.revision_id = %s""", (job["revision_id"],)).fetchone()
    else:
        _, est = _revision_for(db, user, job["revision_id"])
    # The record of an export outlives its file: the exports bucket expires its
    # objects (Terraform, bucket_retention.transient_days) because a workbook is
    # rebuilt from the revision's own frozen snapshot whenever anyone asks. Say
    # that, rather than failing on the missing file.
    try:
        content = storage.load(job["storage_uri"])
    except (FileNotFoundError, NotADirectoryError):
        raise HTTPException(status_code=410, detail={
            "code": "EXPORT_FILE_EXPIRED",
            "rule": "This export's file is no longer stored; export the revision again to rebuild it."})
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        # the project and the client, not "estimate.xlsx" — which is what every
        # workbook was saved as, whatever the stored file was called
        headers={"Content-Disposition": content_disposition(export_file_name(est))},
    )
