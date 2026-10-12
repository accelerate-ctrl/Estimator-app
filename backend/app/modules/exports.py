"""Excel export (flow F09, TRD-EXP-001).

A calculated revision exports as a workbook with a Full Estimate sheet (lines,
tier, quantity, resolved hours, attribution) and a reserved Phases sheet; the
file is recorded in estimate.export_job and served through a signed, expiring
link. No rates, revenue or margin appear anywhere in version 1.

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
from ..snapshot import input_hash, input_snapshot, line_rows
from ..offering_link import resolver
from ..offering_link.labels import resolution_capability_label, resolution_offering_label
from .estimates import _hours_by_offering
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
    ("Offering Capability", "offering_capability", (18, 40), None, True),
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
        # ... and the capability of that offering the line delivers (PLAN.md §42), beside it
        "offering_capability": resolution_capability_label(line.get("offering_resolution")),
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
                    calculated: bool = True) -> bytes:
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
    if not calculated:
        rows.append(("Figures", "Working figures from the saved lines — the estimate has not been calculated since they were saved"))
    rows += [
        ("Revision", rev["revision_no"]),
        ("Exported", f"{exported_at} by {exported_by}"),
        (None, None),
        ("Deal settings", None),
        ("Overall complexity", rev["overall_complexity"]),
        ("Overall size", rev["overall_size"]),
        ("Risk level (reference only)", rev["risk_level"]),
        ("New logo client", "Yes" if rev["new_logo"] else "No"),
        ("Delivery location", rev["delivery_location"]),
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

    # TRD-EXP-001 reserves this sheet. It is left as a titled, empty sheet: the
    # sentence explaining what a future version might put here was the kind of
    # internal note a client should not be reading (product owner, 2026-09-30).
    ws3 = wb.create_sheet("Phases")
    ws3["A1"] = "Phases"
    ws3["A1"].font = title
    ws3.column_dimensions["A"].width = 30

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


@router.post("/revisions/{revision_id}/export", status_code=201)
def export_revision(revision_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    rev, est = _revision_for(db, user, revision_id)
    # A saved estimate exports (product owner, 2026-10-07): a full calculation is
    # not a precondition. The workbook cites a calculation run only when one
    # computed exactly the lines as they stand now, proven by the input hash
    # rather than by timestamps; otherwise it prints the saved lines' own figures
    # (estimate.line_resolved_hours per line, the same rule a run applies),
    # says so in the title block and on the Summary, and records no run.
    current_hash = input_hash(input_snapshot(rev, line_rows(db, revision_id)))
    run = db.execute(
        """
        SELECT r.run_id, r.input_hash, c.scope_hours, c.hours_by_role, c.hours_by_platform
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
    calculated = run is not None
    result = run if calculated else working_result(lines)

    content = _build_workbook(est, rev, lines, result, user.user_id, hours_by_offering, calculated=calculated)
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
                 {"revision_id": str(revision_id), "calculated": calculated})
    token = storage.sign_download(str(job["export_id"]))
    return {
        "export_id": job["export_id"], "status": "DONE", "file_name": filename, "calculated": calculated,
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
