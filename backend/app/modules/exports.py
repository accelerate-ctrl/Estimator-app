"""Excel export (flow F09, TRD-EXP-001).

A revision exports as a workbook with a Full Estimate sheet (lines, tier,
quantity, resolved hours, attribution), a Summary with the full estimate's totals,
the Phases, the Staffing plan by week and the Lines traced into it (version 2,
TRD-V2-EXP-001..003); the file is recorded in estimate.export_job and served
through a signed, expiring link. Cost, cost rates and the margin before
contingency are written only for Administrators and Margin Viewers.

The workbook is a client-facing document, so it is named after the project and
the client, says each thing once, and keeps the system's own bookkeeping — the
run id, the input hash, the rule version — in the database where the export
record already cites it (estimate.export_job.run_id), not on the page
(product owner, 2026-09-30).
"""
import io
import re
from urllib.parse import quote
from datetime import datetime, timezone
from uuid import UUID

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from .. import storage
from ..complexity import TIER_LABELS
from ..db import get_db
from ..events import record_audit
from ..factor import REVIEW_FLAG_LABELS, factor_label, is_fixed_with_quantity
from ..identity import User, current_user
from ..snapshot import adjustment_rows, input_hash, input_snapshot, line_rows
from ..offering_link import resolver
from ..offering_link.labels import resolution_offering_label
from . import full_estimate, gates
from .estimates import _hours_by_offering, withdrawal_of
from .estimates import _revision_for

router = APIRouter(tags=["exports"])


# ---- the workbook -------------------------------------------------------------
# One table a person can read and filter, not a dump: a header row where
# spreadsheet tools expect one, widths that fit what is in the column, long text
# wrapped, numbers as numbers, ONE offering column — the line's productised
# offering on this deal, from the offering mapping of record (PLAN.md §40; the
# frozen attribution's "primary" used to sit beside it and, on lines frozen from
# the catalogue's derivation before v1.29.0, contradicted it) — and the full
# source description, since the short name alone had left the reader opening the
# catalogue beside the workbook (PLAN.md §19.1).
TEAL = "185F60"
LIGHT = "E8F7F6"
LINE = "D6E4E4"

AMBER = "FFF2CC"

# THE HOURS READ LEFT TO RIGHT AS ONE CALCULATION. The factor says what is being
# counted, the quantity how many, then the library figure, any adjustment, and
# the resolved hours the consultant actually signs off — side by side, because
# that last column is the one everyone reads and it used to sit three text
# columns away from the figures it is made of (product owner, 2026-09-30). The
# review flag follows it directly so an exception is seen next to the number it
# qualifies.
COLUMNS = [
    # header, key, width bounds (min, max), number format, wrap
    ("Line", "line_no", (6, 8), "0", False),
    ("SI_ID", "si_id", (10, 14), None, False),
    ("Platform", "snap_platform", (12, 26), None, False),
    ("Group", "snap_group", (14, 34), None, False),
    ("Scope Item", "snap_template_name", (24, 52), None, True),
    ("Description", "snap_description", (40, 70), None, True),
    ("Role", "snap_role", (10, 18), None, False),
    ("Complexity", "complexity", (10, 12), None, False),
    ("Estimating Factor", "estimating_factor", (16, 34), None, True),
    ("Quantity", "quantity", (9, 11), "0.00", False),
    ("Library Hours", "library_hours", (12, 14), "0.00", False),
    ("Adjusted Hours", "adjusted_hours", (13, 15), "0.00", False),
    ("Resolved Hours", "resolved_hours", (13, 15), "0.00", False),
    ("Review Flag", "review_flag", (12, 22), None, True),
    ("Adjustment Reason", "adjustment_reason", (18, 50), None, True),
    ("Deal Assumptions", "deal_assumptions", (18, 50), None, True),
    ("Sub-capabilities", "sub_capabilities", (16, 40), None, True),
    ("Productised Offering", "offering_resolution", (18, 44), None, True),
    # "Offering Capability" (§42) is not printed (product owner, 2026-10-13,
    # PLAN.md §48): the offering column says what the line is sold as, and the
    # capability reads as a second, competing answer to the same question
]


def _num(v):
    return float(v) if v is not None else None


# A column that would be blank on every row is not written (product owner,
# 2026-10-07): the review flag and the adjustment reason appear only when some
# line carries one, so the sheet never shows an empty column to be puzzled over.
OPTIONAL_COLUMNS = ("review_flag", "adjustment_reason")


def columns_for(values: list[dict]) -> list:
    present = {key for key in OPTIONAL_COLUMNS if any(v.get(key) for v in values)}
    return [c for c in COLUMNS if c[1] not in OPTIONAL_COLUMNS or c[1] in present]


def working_result(lines) -> dict:
    """The totals a calculation run would record, taken from the saved lines as
    they stand (estimate.line_resolved_hours per line): what the export prints
    when the revision has no run, or its run no longer describes these lines
    (product owner, 2026-10-07: a saved estimate exports; a full calculation is
    not a precondition). Same grouping as calculation.py, by role and Platform."""
    by_role: dict = {}
    by_platform: dict = {}
    total = 0.0
    for line in lines:
        h = float(line.get("current_hours", line["resolved_hours"]) or 0)
        total += h
        by_role[line["snap_role"]] = by_role.get(line["snap_role"], 0.0) + h
        by_platform[line["snap_platform"]] = by_platform.get(line["snap_platform"], 0.0) + h
    return {"run_id": None, "scope_hours": total, "hours_by_role": by_role, "hours_by_platform": by_platform}


def _row_values(line) -> dict:
    tier = line["selected_complexity"]
    library = [None, line["snap_level_1_hours"], line["snap_level_2_hours"], line["snap_level_3_hours"]][tier]
    return {
        "line_no": line["line_no"],
        "si_id": line["si_id"] or "custom",
        "snap_platform": line["snap_platform"],
        "snap_group": line["snap_group"],
        "snap_template_name": line["snap_template_name"],
        "snap_description": line["snap_description"],
        "snap_role": line["snap_role"],
        "complexity": TIER_LABELS[tier],
        "estimating_factor": factor_label(line["snap_estimating_factor"]),
        "quantity": _num(line["quantity"]),
        "library_hours": _num(library),
        "adjusted_hours": _num(line["adjusted_hours"]),
        # the line's figure as it stands — the export only proceeds when the hash proves a run computed exactly
        # these lines, and estimate.line_resolved_hours(l) is that run's figure; l.resolved_hours lags an edit
        "resolved_hours": _num(line.get("current_hours", line["resolved_hours"])),
        "review_flag": (REVIEW_FLAG_LABELS["FIXED_WITH_QUANTITY"]
                        if is_fixed_with_quantity(line["snap_estimating_factor"], line["quantity"]) else None),
        "adjustment_reason": line["adjustment_reason"],
        "deal_assumptions": line["deal_assumptions"],
        # the sub-capabilities by NAME, not by catalogue code (product owner, 2026-10-12; PLAN.md §47):
        # the frozen attribution carries both, and a reader of the workbook knows the names
        "sub_capabilities": ", ".join(dict.fromkeys(
            a.get("sub_cap_name") or a["sub_cap_id"] for a in line["capability_attribution"])) or None,
        # the line's productised offering on this deal — the offering mapping of record, resolved for
        # the deal (PLAN.md §31.2.8 f, §40) — in the words the screens use; the only offering column
        "offering_resolution": resolution_offering_label(line.get("offering_resolution"), line["line_kind"]),
    }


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


def _fit_widths(ws, header_row: int, last_row: int, columns=COLUMNS):
    """Column widths from the content: the longest cell in the column, bounded
    per column so a description does not push everything off screen and an id
    is never squeezed. Wrapped columns are bounded by their maximum and wrap
    inside it; a spreadsheet tool cannot be asked to autofit at write time."""
    for idx, (header, _key, (lo, hi), _fmt, wrap) in enumerate(columns, start=1):
        longest = len(header)
        for r in range(header_row + 1, last_row + 1):
            v = ws.cell(row=r, column=idx).value
            if v is None:
                continue
            text = f"{v:.2f}" if isinstance(v, float) else str(v)
            longest = max(longest, max(len(part) for part in text.splitlines()) if text else 0)
        width = min(max(longest + 2, lo), hi)
        ws.column_dimensions[get_column_letter(idx)].width = width


def _build_workbook(est, rev, lines, result, exported_by: str, hours_by_offering: list | None = None,
                    calculated: bool = True, fe: dict | None = None, show_cost: bool = False, withdrawn: str | None = None) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Full Estimate"
    bold = Font(bold=True)
    title = Font(bold=True, size=14, color=TEAL)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor=TEAL)
    zebra = PatternFill("solid", fgColor=LIGHT)
    flagged = PatternFill("solid", fgColor=AMBER)
    thin = Side(style="thin", color=LINE)
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    exported_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # title block: the project, the client, and one line of provenance
    project = (est["estimate_name"] or "").strip() or "Untitled project"
    client = (est["client_name"] or "").strip()
    ws["A1"] = project
    ws["A1"].font = title
    ws["A2"] = f"Client: {client}" if client else None
    ws["A2"].font = Font(bold=True, color="3F5F60")
    ws["A3"] = (f"Revision {rev['revision_no']} · exported {exported_at} by {exported_by}"
                + ("" if calculated else " · working figures from the saved lines (not yet calculated)"))
    ws["A3"].font = Font(color="567A7C")

    values_by_line = [_row_values(line) for line in lines]
    columns = columns_for(values_by_line)
    header_row = 5
    for idx, (header, *_rest) in enumerate(columns, start=1):
        c = ws.cell(row=header_row, column=idx, value=header)
        c.font = head_font
        c.fill = head_fill
        c.border = border
        c.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[header_row].height = 30

    r = header_row
    for i, values in enumerate(values_by_line):
        r += 1
        for idx, (_header, key, _bounds, fmt, wrap) in enumerate(columns, start=1):
            c = ws.cell(row=r, column=idx, value=values[key])
            c.border = border
            c.alignment = Alignment(vertical="top", wrap_text=wrap,
                                    horizontal="right" if fmt else "left")
            if fmt:
                c.number_format = fmt
            if i % 2 == 1:
                c.fill = zebra
            # the exception is coloured where a reviewer's eye already is: on
            # the quantity that caused it, the hours it produced, and the flag
            if values["review_flag"] and key in ("quantity", "resolved_hours", "review_flag"):
                c.fill = flagged
    last_line_row = r
    first_line_row = header_row + 1

    # ONE TOTAL. It used to be two rows — a SUM formula and, beneath it, the
    # calculation run's own figure — which always agreed (export refuses a
    # stale run) and so said the same number twice (product owner,
    # 2026-09-30). The formula stays because it is the one that remains right
    # if a reader filters or edits the sheet.
    r += 1
    hours_idx = [k for _h, k, *_ in columns].index("resolved_hours") + 1
    hours_col = get_column_letter(hours_idx)
    ws.cell(row=r, column=1, value="Total hours").font = bold
    total = ws.cell(row=r, column=hours_idx)
    if lines:
        total.value = f"=SUM({hours_col}{first_line_row}:{hours_col}{last_line_row})"
    else:
        total.value = 0
    total.number_format = "0.00"
    total.font = bold
    total.alignment = Alignment(horizontal="right")
    top = Border(top=Side(style="medium", color=TEAL))
    for col in range(1, len(columns) + 1):
        ws.cell(row=r, column=col).border = top

    ws.freeze_panes = ws.cell(row=header_row + 1, column=3)     # header and the first two columns stay put
    ws.auto_filter.ref = f"A{header_row}:{get_column_letter(len(columns))}{max(last_line_row, header_row)}"
    _fit_widths(ws, header_row, last_line_row, columns)
    ws.sheet_view.zoomScale = 90

    # ---- Summary ----
    ws2 = wb.create_sheet("Summary")
    ws2["A1"] = document_title(est)
    ws2["A1"].font = title
    flagged_lines = [ln for ln in lines
                     if is_fixed_with_quantity(ln["snap_estimating_factor"], ln["quantity"])]
    rows = [
        ("Total hours", float(result["scope_hours"])),
        ("Lines", len(lines)),
    ]
    if flagged_lines:
        rows.append(("Review flags",
                     f"{len(flagged_lines)} fixed-estimate "
                     f"{'line has' if len(flagged_lines) == 1 else 'lines have'} a quantity above 1 "
                     f"(line {', '.join(str(ln['line_no']) for ln in flagged_lines)})"))
    if withdrawn:
        rows.append(("Figures", "Working figures from the saved lines. No full estimate is exported: " + withdrawn))
    elif not calculated:
        rows.append(("Figures", "Working figures from the saved lines — the estimate has not been calculated since they were saved"))
    rows += [
        ("Revision", rev["revision_no"]),
        ("Exported", f"{exported_at} by {exported_by}"),
        (None, None),
        ("Deal settings", None),
        ("Overall complexity", rev["overall_complexity"]),
        ("Overall size", rev["overall_size"]),            # derived by the calculation (decision B3)
        ("Risk level (sets contingency)", rev["risk_level"]),
        ("New logo client", "Yes" if rev["new_logo"] else "No"),
        ("Delivery location", rev["delivery_location"]),
    ]
    # the full estimate's totals (TRD-V2-EXP-001): staffed hours, revenue, contingency, the price and the
    # gross margin for everyone; cost and the margin before contingency for Administrators and Margin Viewers
    if fe is not None:
        t = fe["totals"]
        rows += [(None, None), ("Full estimate", None),
                 ("Build hours", float(t["build_hours"])), ("Staffed hours", float(t["staffed_hours"])),
                 ("Total weeks", fe["derived"]["total_weeks"]),
                 ("Revenue", float(t["revenue"])),
                 (f"Contingency ({_pct(t['contingency_pct'])} for {fe['settings']['risk']} risk)", float(t["contingency"])),
                 ("Revenue with contingency", float(t["revenue_with_contingency"])),
                 ("Gross margin", _pct(t["margin"]) if t["margin"] is not None else "n/a")]
        if show_cost:
            rows += [("Cost", float(t["cost"])),
                     ("Margin before contingency", _pct(t["margin_before_contingency"]) if t["margin_before_contingency"] is not None else "n/a")]
        rows += [("Rule set", fe["rule_version"]), ("Rate card", fe["rate_card_version"])]
    elif calculated:
        rows += [(None, None), ("Full estimate", "Calculate to include the full estimate")]
    rows += [
        (None, None),
        ("Hours by role", None),
    ]
    for role, hours in sorted((result["hours_by_role"] or {}).items()):
        rows.append((role, float(hours)))
    rows += [(None, None), ("Hours by platform", None)]
    for platform, hours in sorted((result["hours_by_platform"] or {}).items()):
        rows.append((platform, float(hours)))
    # hours by the line's Productised Offering of record (PLAN.md §43): the offerings,
    # then the rows that make the table sum to the total — enabling, delivery
    # services, not productised, not resolved. Hours only; version 1 resolves hours.
    if hours_by_offering:
        rows += [(None, None), ("Hours by productised offering", None)]
        for row in hours_by_offering:
            label = row["label"]
            rows.append((label, float(row["hours"])))
    for i, (k, v) in enumerate(rows, start=3):
        if k is None:
            continue
        kc = ws2.cell(row=i, column=1, value=k)
        vc = ws2.cell(row=i, column=2, value=v)
        if v is None:
            kc.font = Font(bold=True, color=TEAL)
        elif isinstance(v, float):
            vc.number_format = "0.00"
            vc.alignment = Alignment(horizontal="right")
        elif k in ("Review flags", "Figures"):
            vc.fill = PatternFill("solid", fgColor=AMBER)
            vc.alignment = Alignment(wrap_text=True, vertical="top")
    ws2.column_dimensions["A"].width = 30
    ws2.column_dimensions["B"].width = 56

    # The Phases sheet TRD-EXP-001 reserved, filled by version 2 (TRD-V2-EXP-002), then the
    # staffing plan by week and the lines traced into it. Without a full estimate the three
    # sheets say so in one line and nothing else a client should not read.
    ws3 = wb.create_sheet("Phases")
    ws3["A1"] = "Phases"
    ws3["A1"].font = title
    ws3.column_dimensions["A"].width = 30
    ws4 = wb.create_sheet("Staffing")
    ws4["A1"] = "Staffing plan"
    ws4["A1"].font = title
    ws5 = wb.create_sheet("Lines traced")
    ws5["A1"] = "Lines traced into the full estimate"
    ws5["A1"].font = title
    if fe is None:
        for sheet in (ws3, ws4, ws5):
            sheet["A2"] = "Calculate to include the full estimate"
            sheet["A2"].font = Font(color="567A7C")
    else:
        _phases_sheet(ws3, fe, head_font, head_fill, border)
        _staffing_sheet(ws4, fe, show_cost, head_font, head_fill, border, bold)
        _lines_sheet(ws5, fe, lines, show_cost, head_font, head_fill, border, bold)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _pct(x) -> str:
    return f"{float(x) * 100:.2f} %"


def _header(ws, row: int, headers, head_font, head_fill, border):
    for idx, h in enumerate(headers, start=1):
        c = ws.cell(row=row, column=idx, value=h)
        c.font, c.fill, c.border = head_font, head_fill, border


# THE STAFFING PLAN'S OWN PALETTE (the Estimate Scenario Tester, product owner 2026-10-21): one fill
# per phase over its week columns, the Build weeks headed by sprint, a grey header, a pale green for
# a week a role works, and a sunken footer whose label reads in italics. Results uses the same
# values (styles.css, --ph-*), so the workbook and the screen read as one plan.
PHASE_FILL = {"pre": "D9D9D9", "disc": "FFF2CC", "s0": "D9EAD3", "build": "D9EAD3", "uat": "FCE5CD",
              "train": "CFE2F3", "golive": "F4CCCC", "post": "D9D9D9"}
PLAN_HEADER = "CFCFCF"
PLAN_ON = "EEF5EC"
PLAN_FOOT = "F7F8F6"
PLAN_INK = "1D231F"
PLAN_MUTED = "5B645D"
PLAN_LINE = "D6DAD5"
PLAN_STRONG = "B4BAB3"


def _phases_sheet(ws, fe, head_font, head_fill, border):
    _header(ws, 3, ["Phase", "Weeks", "Start week", "End week"], head_font, head_fill, border)
    for i, p in enumerate(fe["phases"], start=4):
        ws.cell(row=i, column=1, value=p["label"]).fill = PatternFill("solid", fgColor=PHASE_FILL.get(p["key"], PLAN_HEADER))
        ws.cell(row=i, column=2, value=p["weeks"])
        ws.cell(row=i, column=3, value=p["start_week"])
        ws.cell(row=i, column=4, value=p["end_week"])
    last = 3 + len(fe["phases"])
    ws.cell(row=last + 1, column=1, value="Total weeks").font = Font(bold=True)
    ws.cell(row=last + 1, column=2, value=f"=SUM(B4:B{last})").font = Font(bold=True)
    # the Build phase by sprint, as the rule set cuts it (P2 weeks a sprint)
    sprints = fe.get("sprints") or []
    if sprints:
        r = last + 3
        _header(ws, r, ["Build sprint", "Weeks", "Start week", "End week"], head_font, head_fill, border)
        for i, sp in enumerate(sprints, start=r + 1):
            ws.cell(row=i, column=1, value=sp["label"]).fill = PatternFill("solid", fgColor=PHASE_FILL["build"])
            ws.cell(row=i, column=2, value=sp["weeks"])
            ws.cell(row=i, column=3, value=sp["start_week"])
            ws.cell(row=i, column=4, value=sp["end_week"])
    for col, width in (("A", 30), ("B", 10), ("C", 12), ("D", 12)):
        ws.column_dimensions[col].width = width


WEEK_WIDTH = 6.5                                    # a week column, in Excel character widths


def group_header_width(label: str) -> float:
    """The width a group header needs so its longest word sits on one line: bold text runs about a
    fifth wider than the character count, plus the cell's padding. A header may still wrap between
    words, and at a hyphen ("Pre-Kick Off")."""
    longest = max((len(w) for w in re.split(r"[\s-]+", label) if w), default=0)
    return longest * 1.2 + 1.5


def week_groups(fe) -> list[tuple[str, str, int, int]]:
    """The staffing plan's header groups, left to right: (phase key, label, first week, last week)
    for every phase with weeks, the Build phase as one group per sprint."""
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


def _staffing_sheet(ws, fe, show_cost, head_font, head_fill, border, bold):
    """Staffing plan, hours per week by role: Role, Platform, HC, one column a week under its phase
    (the Build weeks under Sprint 1..N), Total, then the bill rate and revenue (cost rate and cost
    for Administrators and Margin Viewers); a Total hours footer, the revenue by week, and the
    revenue with contingency (TRD-V2-EXP-002 in the plan's own layout, PLAN.md §50)."""
    weeks = fe["derived"]["total_weeks"]
    rows = fe["rows"]
    ink, muted = Font(color=PLAN_INK, bold=True), Font(color=PLAN_MUTED)
    thin, strong = Side(style="thin", color=PLAN_LINE), Side(style="medium", color=PLAN_STRONG)
    cell_border = Border(right=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor=PLAN_HEADER)
    on_fill, foot_fill = PatternFill("solid", fgColor=PLAN_ON), PatternFill("solid", fgColor=PLAN_FOOT)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws["A2"] = "Hours per week by role"
    ws["A2"].font = muted

    W0 = 4                                           # column of week 1
    tot = W0 + weeks                                 # Total
    money = [("Bill rate", "bill_rate"), ("Revenue", "revenue")] + ([("Cost rate", "cost_rate"), ("Cost", "cost")] if show_cost else [])
    col_of = {key: tot + 1 + i for i, (_, key) in enumerate(money)}
    last_col = tot + len(money)
    h1, h2, first = 3, 4, 5

    # the two header rows: the fixed columns span both, the groups over their weeks, the week numbers below
    for col, label in [(1, "Role"), (2, "Platform"), (3, "HC"), (tot, "Total")] + [(col_of[k], lbl) for lbl, k in money]:
        ws.merge_cells(start_row=h1, start_column=col, end_row=h2, end_column=col)
        c = ws.cell(row=h1, column=col, value=label)
        c.font, c.fill = ink, header_fill
        c.alignment = Alignment(horizontal="left" if col <= 2 else "center", vertical="center")
        for r in (h1, h2):
            ws.cell(row=r, column=col).fill = header_fill
            ws.cell(row=r, column=col).border = cell_border
    starts = set()
    for key, label, a, b in week_groups(fe):
        fill = PatternFill("solid", fgColor=PHASE_FILL.get(key, PLAN_HEADER))
        if b > a:
            ws.merge_cells(start_row=h1, start_column=W0 + a - 1, end_row=h1, end_column=W0 + b - 1)
        c = ws.cell(row=h1, column=W0 + a - 1, value=label)
        c.font, c.alignment = ink, center
        starts.add(a)
        for w in range(a, b + 1):
            ws.cell(row=h1, column=W0 + w - 1).fill = fill
            n = ws.cell(row=h2, column=W0 + w - 1, value=w)
            n.fill, n.font, n.alignment = fill, Font(color=PLAN_INK), Alignment(horizontal="center")

    def edge(c, w=None, left=None):
        """the plan's grid: thin rules, a strong rule where a phase or a sprint begins and before Total"""
        lft = strong if (left or (w is not None and w in starts)) else None
        c.border = Border(left=lft, right=thin, bottom=thin)

    for w in range(1, weeks + 1):
        edge(ws.cell(row=h1, column=W0 + w - 1), w)
        edge(ws.cell(row=h2, column=W0 + w - 1), w)
    for r in (h1, h2):
        edge(ws.cell(row=r, column=tot), left=True)

    r = h2
    for row in rows:
        r += 1
        ws.cell(row=r, column=1, value=row["staffing_role"]).font = Font(bold=True, color=PLAN_INK)
        ws.cell(row=r, column=2, value=row["platform_scope"]).font = muted
        hc = ws.cell(row=r, column=3, value=row["headcount"] or None)
        hc.font, hc.alignment = muted, Alignment(horizontal="center")
        for c in (1, 2, 3):
            ws.cell(row=r, column=c).border = cell_border
        for w, h in enumerate(row["weekly_hours"], start=1):
            v = float(h)
            c = ws.cell(row=r, column=W0 + w - 1, value=v if v else None)
            c.number_format, c.alignment = "General", Alignment(horizontal="center")
            if v:
                c.fill = on_fill
            edge(c, w)
        t = ws.cell(row=r, column=tot, value=float(row["hours"]))
        t.font, t.number_format = bold, "#,##0.00"
        edge(t, left=True)
        for _, key in money:
            c = ws.cell(row=r, column=col_of[key], value=float(row[key]) if row.get(key) is not None else None)
            c.number_format = '"$"#,##0' if key.endswith("rate") else '"$"#,##0.00'
            c.border = cell_border
    last = r

    def foot(r, label, italic=True):
        c = ws.cell(row=r, column=1, value=label)
        c.font, c.alignment = Font(bold=True, italic=italic, color=PLAN_INK), Alignment(horizontal="right")
        for col in range(1, last_col + 1):
            cell = ws.cell(row=r, column=col)
            cell.fill = foot_fill
            if not cell.font.bold:
                cell.font = Font(bold=True, color=PLAN_INK)

    def span(letter):
        return f"{letter}{first}:{letter}{last}"

    # Total hours: the week columns, Total, revenue and cost, each a =SUM() as in version 1
    r = last + 1
    foot(r, "Total hours")
    for w in range(1, weeks + 1):
        c = ws.cell(row=r, column=W0 + w - 1, value=f"=SUM({span(get_column_letter(W0 + w - 1))})" if rows else 0)
        c.number_format, c.alignment = "General", Alignment(horizontal="center")
        c.border = Border(left=strong if w in starts else None, top=strong, right=thin, bottom=thin)
    sums = [tot, col_of["revenue"]] + ([col_of["cost"]] if show_cost else [])
    for col in sums:
        c = ws.cell(row=r, column=col, value=f"=SUM({span(get_column_letter(col))})" if rows else 0)
        c.number_format = "#,##0.00" if col == tot else '"$"#,##0.00'
    for col in (1, 2, 3, tot) + tuple(col_of.values()):
        c = ws.cell(row=r, column=col)
        c.border = Border(left=strong if col == tot else None, top=strong, right=thin, bottom=thin)

    # Revenue (and, for those who may see it, cost) by week: each week's hours times each row's rate
    def by_week(r, label, rate_key):
        foot(r, label)
        rate = get_column_letter(col_of[rate_key])
        for w in range(1, weeks + 1):
            letter = get_column_letter(W0 + w - 1)
            c = ws.cell(row=r, column=W0 + w - 1, value=f"=SUMPRODUCT({span(letter)},{span(rate)})" if rows else 0)
            c.number_format, c.alignment = '"$"#,##0,"k"', Alignment(horizontal="center")
            edge(c, w)
        edge(ws.cell(row=r, column=tot), left=True)

    r += 1
    by_week(r, "Revenue by week", "bill_rate")
    t = fe["totals"]
    r += 1
    foot(r, f"Revenue with {_pct(t['contingency_pct'])} contingency")
    c = ws.cell(row=r, column=col_of["revenue"], value=float(t["revenue_with_contingency"]))
    c.number_format = '"$"#,##0.00'
    if show_cost:
        r += 1
        by_week(r, "Cost by week", "cost_rate")
    ws.cell(row=r + 2, column=1, value=("Revenue and cost by week are in thousands: each week's hours times the row's bill rate and cost rate."
                                        if show_cost else "Revenue by week is in thousands: each week's hours times the row's bill rate.")).font = muted

    ws.freeze_panes = ws.cell(row=first, column=W0)
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 26
    ws.column_dimensions["C"].width = 5
    for w in range(1, weeks + 1):
        ws.column_dimensions[get_column_letter(W0 + w - 1)].width = WEEK_WIDTH
    # a group whose longest word does not fit across its weeks (a one-week "Training & Prep") widens
    # its own columns just enough, so a header wraps between words and never inside one
    for _key, label, a, b in week_groups(fe):
        need, n = group_header_width(label), b - a + 1
        if need > WEEK_WIDTH * n:
            for w in range(a, b + 1):
                ws.column_dimensions[get_column_letter(W0 + w - 1)].width = round(need / n, 1)
    ws.column_dimensions[get_column_letter(tot)].width = 11
    for col in col_of.values():
        ws.column_dimensions[get_column_letter(col)].width = 12
    ws.row_dimensions[h1].height = 46
    ws.sheet_view.zoomScale = 90


def _lines_sheet(ws, fe, lines, show_cost, head_font, head_fill, border, bold):
    headers = ["Line", "SI_ID", "Scope Item", "Platform", "Role", "Scope hours", "Route", "Staffed hours", "Revenue"]
    if show_cost:
        headers.append("Cost")
    _header(ws, 3, headers, head_font, head_fill, border)
    by_no = {l["line_no"]: l for l in lines}
    r = 3
    for tl in fe["lines"]:
        r += 1
        src = by_no.get(tl["line_no"], {})
        values = [tl["line_no"], src.get("si_id") or "custom", src.get("snap_template_name"), src.get("snap_platform"), src.get("snap_role"),
                  float(tl["scope_hours"]), full_estimate.route_label(tl["route"]), float(tl["staffed_hours"]), float(tl["revenue"])]
        if show_cost:
            values.append(float(tl["cost"]))
        for idx, v in enumerate(values, start=1):
            c = ws.cell(row=r, column=idx, value=v)
            c.border = border
            if isinstance(v, float):
                c.number_format = "0.00"
    first, last = 4, r
    r += 1
    ws.cell(row=r, column=1, value="Total").font = bold
    for col in [6, 8, 9] + ([10] if show_cost else []):
        letter = get_column_letter(col)
        c = ws.cell(row=r, column=col, value=f"=SUM({letter}{first}:{letter}{last})" if fe["lines"] else 0)
        c.font = bold
        c.number_format = "0.00"
    for col, width in (("A", 6), ("B", 12), ("C", 40), ("D", 24), ("E", 18), ("G", 34)):
        ws.column_dimensions[col].width = width


@router.post("/revisions/{revision_id}/export", status_code=201)
def export_revision(revision_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    rev, est = _revision_for(db, user, revision_id)
    # A saved estimate exports (product owner, 2026-10-07): a full calculation is
    # not a precondition. The workbook cites a calculation run only when one
    # computed exactly the lines as they stand now, proven by the input hash
    # rather than by timestamps; otherwise it prints the saved lines' own figures
    # (estimate.line_resolved_hours per line, the same rule a run applies),
    # says so in the title block and on the Summary, and records no run.
    current_hash = input_hash(input_snapshot(rev, line_rows(db, revision_id), adjustment_rows(db, revision_id)))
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
    lines = db.execute(
        "SELECT l.*, estimate.line_resolved_hours(l) AS current_hours FROM estimate.estimate_line l WHERE revision_id = %s ORDER BY line_no", (revision_id,)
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
    hours_by_offering = resolver.hours_by_offering_from_lines(lines) if from_record else _hours_by_offering(db, revision_id)
    if not lines:
        raise HTTPException(status_code=409, detail={"code": "NO_LINES", "rule": "There is nothing saved on this revision to export yet."})
    # AN EXPORT CARRIES A FULL ESTIMATE ONLY WHEN THE REVISION PAYLOAD WOULD SERVE ONE (QA review of P5, B2):
    # the same rule, `estimates.withdrawal_of`. A run that matches the lines by hash is still not exported
    # when the scope fails a gate as it stands, or when the run is on a rule set or rate card that is no
    # longer the active one; the workbook then holds the saved lines only and says why.
    withdrawn = None
    if run is not None:
        active = db.execute(
            "SELECT (SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active) AS rules, "
            "(SELECT params FROM estimate.calculation_rule_version WHERE is_active) AS params, "
            "(SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active) AS card").fetchone()
        gate_results = gates.of_revision(db, revision_id, active["params"]) if active["params"] else None
        withdrawn = withdrawal_of(rev, run, gate_results, active["rules"], active["card"])
        if withdrawn:
            run = None
            rev = {**rev, "overall_size": None}          # the size the withdrawn estimate derived is not printed either
    calculated = run is not None
    result = run if calculated else working_result(lines)
    # the full estimate of the run that describes these lines (TRD-V2-EXP-003); None without one or for a
    # version 1 run. Cost columns follow the viewer's roles, server-side (TRD-V2-SEC-002)
    fe = full_estimate.from_run(db, run, stale=False) if calculated and run["total_weeks"] is not None else None
    show_cost = full_estimate.can_view_margin(user)

    content = _build_workbook(est, rev, lines, result, user.user_id, hours_by_offering, calculated=calculated, fe=fe, show_cost=show_cost,
                              withdrawn=withdrawn["text"] if withdrawn else None)
    filename = export_file_name(est)
    uri = storage.save(content, "exports", filename)
    job = db.execute(
        """
        INSERT INTO estimate.export_job (revision_id, run_id, format, storage_uri, status, created_by)
        VALUES (%s, %s, 'XLSX', %s, 'DONE', %s) RETURNING export_id
        """,
        (revision_id, result["run_id"], uri, user.user_id),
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
