"""Scope Definition Worksheet import (flow F08, TRD-IMP-001..004).

Parsing and matching follow the prototype's parseSDW and onSDWFile exactly:
the sheet whose name contains "scope" (else the first), the header row whose
cell equals "Platform" within the first 20 rows, matching by Platform and
template name then by name alone with a leading "new –" marker stripped, an
override flagged when the worksheet hours differ from tier hours × quantity
by more than 0.01, and unmatched rows becoming custom lines with per-unit
base hours. The Level column is read as a complexity tier by number or by
word, because an estimator writes back the Low / Medium / High the
application showed them. Nothing is written to the revision until the user
confirms the preview — and an override needs a reason at confirmation
(UI brief §5.6).
"""
import hashlib
import io
import re
from uuid import UUID

import openpyxl
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel

from .. import storage
from ..complexity import DEFAULT_TIER, tier_from_cell, tier_label
from ..db import get_db
from ..events import record_audit, record_event
from ..identity import User, require_roles
from .estimates import WRITERS, _freeze_attribution, _next_line_no, _revision_for

router = APIRouter(tags=["imports"])

NEW_MARKER = re.compile(r"^new\s*[–-]\s*", re.IGNORECASE)


class ConfirmBody(BaseModel):
    # row_no -> reason for rows flagged as overrides
    override_reasons: dict[int, str] = {}


def _parse_sdw(data: bytes):
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheet_name = next((n for n in wb.sheetnames if "scope" in n.lower()), wb.sheetnames[0])
    ws = wb[sheet_name]
    rows = [[("" if c is None else c) for c in row] for row in ws.iter_rows(values_only=True)]

    header_idx = next(
        (i for i, row in enumerate(rows[:20]) if any(str(c).strip().lower() == "platform" for c in row)),
        None,
    )
    if header_idx is None:
        raise HTTPException(status_code=422, detail={
            "code": "SDW_NO_PLATFORM_HEADER", "rule": "No 'Platform' header found in the first 20 rows."})
    hdr = [str(c).strip().lower() for c in rows[header_idx]]

    def col(pred):
        return next((i for i, h in enumerate(hdr) if pred(h)), -1)

    c_platform = col(lambda h: h == "platform")
    c_item = col(lambda h: h == "scope item")
    c_role = col(lambda h: h == "role")
    c_level = col(lambda h: h == "level")
    c_factor = col(lambda h: "estimating factor" in h)
    c_qty = col(lambda h: h == "quantity")
    c_hours = col(lambda h: h in ("total hours", "build hours"))
    if c_hours < 0:
        c_hours = col(lambda h: "hour" in h)
    c_assumptions = col(lambda h: h == "assumptions")
    c_story = col(lambda h: "story" in h and "name" in h)

    def cell(row, idx):
        return str(row[idx]).strip() if 0 <= idx < len(row) else ""

    def number(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    parsed = []
    for row in rows[header_idx + 1:]:
        platform = cell(row, c_platform)
        if not platform:
            continue
        hours = number(row[c_hours] if 0 <= c_hours < len(row) else 0)
        role = cell(row, c_role)
        if not role and not hours:
            continue
        level = tier_from_cell(row[c_level] if 0 <= c_level < len(row) else None)
        parsed.append({
            "platform": platform,
            "item": cell(row, c_item),
            "role": role or "Consultant",
            "level": level,
            "factor": cell(row, c_factor),
            "qty": max(1.0, number(row[c_qty] if 0 <= c_qty < len(row) else 0)),
            "hours": hours,
            "assumptions": cell(row, c_assumptions),
            "story": cell(row, c_story),
        })
    return sheet_name, parsed


@router.post("/revisions/{revision_id}/imports", status_code=201)
async def create_import(revision_id: UUID, file: UploadFile,
                        db=Depends(get_db), user: User = Depends(require_roles(*WRITERS))):
    rev, _ = _revision_for(db, user, revision_id, write=True)
    data = await file.read()
    sheet_name, parsed = _parse_sdw(data)
    uri = storage.save(data, "sdw-uploads", file.filename or "worksheet.xlsx")

    job = db.execute(
        """
        INSERT INTO estimate.import_job (revision_id, file_name, file_checksum, storage_uri, sheet_name, status, created_by)
        VALUES (%s, %s, %s, %s, %s, 'PARSED', %s) RETURNING import_id
        """,
        (revision_id, file.filename or "worksheet.xlsx", hashlib.sha256(data).hexdigest(),
         uri, sheet_name, user.user_id),
    ).fetchone()

    matched = unmatched = 0
    for row_no, r in enumerate(parsed, start=1):
        clean = NEW_MARKER.sub("", r["item"])
        hit = db.execute(
            """
            SELECT si_id, platform_name, template_name, level_1_hours, level_2_hours, level_3_hours
              FROM gsim.scope_item
             WHERE lifecycle_status = 'PUBLISHED'
               AND lower(platform_name) = lower(%(platform)s) AND lower(template_name) = lower(%(name)s)
            """,
            {"platform": r["platform"], "name": clean},
        ).fetchone()
        method = "PLATFORM_AND_NAME" if hit else None
        if hit is None:
            hit = db.execute(
                """
                SELECT si_id, platform_name, template_name, level_1_hours, level_2_hours, level_3_hours
                  FROM gsim.scope_item
                 WHERE lifecycle_status = 'PUBLISHED' AND lower(template_name) = lower(%(name)s)
                 ORDER BY si_id LIMIT 1
                """,
                {"name": clean},
            ).fetchone()
            method = "NAME_ONLY" if hit else "NONE"
        override = False
        if hit:
            matched += 1
            master = float(hit[f"level_{r['level']}_hours"]) * r["qty"]
            override = abs(master - r["hours"]) > 0.01 and r["hours"] > 0
        else:
            unmatched += 1
        db.execute(
            """
            INSERT INTO estimate.import_row
              (import_id, row_no, raw_platform, raw_item, raw_role, raw_level, raw_factor,
               raw_quantity, raw_hours, raw_assumptions, raw_story, match_method, matched_si_id, override_detected)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (job["import_id"], row_no, r["platform"], r["item"], r["role"], str(r["level"]), r["factor"] or None,
             str(r["qty"]), str(r["hours"]), r["assumptions"] or None, r["story"] or None,
             method, hit["si_id"] if hit else None, override),
        )
    db.execute(
        "UPDATE estimate.import_job SET matched_count = %s, unmatched_count = %s WHERE import_id = %s",
        (matched, unmatched, job["import_id"]),
    )
    record_audit(db, user.user_id, "CREATE_IMPORT", "estimate.import_job", job["import_id"],
                 {"file": file.filename, "matched": matched, "unmatched": unmatched})
    return get_import(job["import_id"], db, user)


@router.get("/imports/{import_id}")
def get_import(import_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*WRITERS))):
    job = db.execute("SELECT * FROM estimate.import_job WHERE import_id = %s", (import_id,)).fetchone()
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "IMPORT_NOT_FOUND", "rule": "No such import."})
    _revision_for(db, user, job["revision_id"])
    rows = db.execute(
        """
        SELECT r.*, s.template_name AS matched_template_name,
               s.level_1_hours, s.level_2_hours, s.level_3_hours
          FROM estimate.import_row r
          LEFT JOIN gsim.scope_item s ON s.si_id = r.matched_si_id
         WHERE r.import_id = %s ORDER BY r.row_no
        """,
        (import_id,),
    ).fetchall()
    # the preview says which tier each row was understood as: the Level column
    # is the one field a worksheet can express several ways, so what was read
    # from it is shown rather than assumed
    for row in rows:
        row["complexity"] = tier_label(tier_from_cell(row["raw_level"]))
    return {**job, "rows": rows}


@router.post("/imports/{import_id}/confirm")
def confirm_import(import_id: UUID, body: ConfirmBody,
                   db=Depends(get_db), user: User = Depends(require_roles(*WRITERS))):
    job = db.execute(
        "SELECT * FROM estimate.import_job WHERE import_id = %s FOR UPDATE", (import_id,)
    ).fetchone()
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "IMPORT_NOT_FOUND", "rule": "No such import."})
    if job["status"] != "PARSED":
        raise HTTPException(status_code=409, detail={
            "code": "IMPORT_NOT_PENDING", "rule": f"This import is already {job['status']}."})
    rev, _ = _revision_for(db, user, job["revision_id"], write=True)
    rows = db.execute(
        "SELECT * FROM estimate.import_row WHERE import_id = %s ORDER BY row_no", (import_id,)
    ).fetchall()

    missing = [r["row_no"] for r in rows
               if r["override_detected"] and not (body.override_reasons.get(r["row_no"], "").strip())]
    if missing:
        raise HTTPException(status_code=422, detail={
            "code": "OVERRIDE_NEEDS_REASON",
            "rule": "An hours override requires a reason.",
            "rows": missing})

    # the confirmed lines must be what the preview showed: if a matched item
    # was retired or its tier hours changed since parse, the preview is stale
    stale = []
    for r in rows:
        if not r["matched_si_id"]:
            continue
        master = db.execute(
            "SELECT level_1_hours, level_2_hours, level_3_hours FROM gsim.scope_item WHERE si_id = %s AND lifecycle_status = 'PUBLISHED'",
            (r["matched_si_id"],),
        ).fetchone()
        if master is None:
            stale.append(r["row_no"])
            continue
        level = tier_from_cell(r["raw_level"] or DEFAULT_TIER)
        qty = max(1.0, float(r["raw_quantity"] or 1))
        hours = float(r["raw_hours"] or 0)
        override_now = abs(float(master[f"level_{level}_hours"]) * qty - hours) > 0.01 and hours > 0
        if override_now != r["override_detected"]:
            stale.append(r["row_no"])
    if stale:
        raise HTTPException(status_code=409, detail={
            "code": "IMPORT_PREVIEW_STALE",
            "rule": "The master changed since this preview was produced; upload the worksheet again.",
            "rows": stale})

    created = []
    for r in rows:
        level = tier_from_cell(r["raw_level"] or DEFAULT_TIER)
        qty = max(1.0, float(r["raw_quantity"] or 1))
        hours = float(r["raw_hours"] or 0)
        if r["matched_si_id"]:
            line = db.execute(
                """
                INSERT INTO estimate.estimate_line
                  (revision_id, line_no, line_kind, si_id,
                   snap_platform, snap_group, snap_template_name, snap_description, snap_assumptions,
                   snap_estimating_factor, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
                   snap_scoping_guidance, snap_scoping_questions, snap_source_row_hash,
                   selected_complexity, quantity, deal_assumptions, adjusted_hours, adjustment_reason, story_name)
                SELECT %(rev)s, %(line_no)s, 'GSIM', s.si_id,
                       s.platform_name, s.group_name, s.template_name, s.description, s.assumptions,
                       s.estimating_factor, s.role_name, s.level_1_hours, s.level_2_hours, s.level_3_hours,
                       s.scoping_guidance, s.scoping_questions, s.source_row_hash,
                       %(tier)s, %(qty)s, coalesce(%(assumptions)s, s.assumptions),
                       %(adjusted)s, %(reason)s, %(story)s
                  FROM gsim.scope_item s WHERE s.si_id = %(si)s AND s.lifecycle_status = 'PUBLISHED'
                RETURNING line_id, si_id
                """,
                {"rev": rev["revision_id"], "line_no": _next_line_no(db, rev["revision_id"]),
                 "si": r["matched_si_id"], "tier": level, "qty": qty,
                 "assumptions": r["raw_assumptions"],
                 "adjusted": hours if r["override_detected"] else None,
                 "reason": body.override_reasons.get(r["row_no"], "").strip() or None if r["override_detected"] else None,
                 "story": r["raw_story"]},
            ).fetchone()
            _freeze_attribution(db, line["line_id"], line["si_id"])
        else:
            clean = NEW_MARKER.sub("", r["raw_item"] or "") or "Unnamed item"
            base_hours = hours / qty if qty > 1 else hours  # prototype: per-unit base
            line = db.execute(
                """
                INSERT INTO estimate.estimate_line
                  (revision_id, line_no, line_kind, si_id,
                   snap_platform, snap_group, snap_template_name, snap_assumptions,
                   snap_estimating_factor, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
                   selected_complexity, quantity, deal_assumptions, story_name)
                VALUES (%(rev)s, %(line_no)s, 'CUSTOM', NULL,
                        %(platform)s, 'Custom', %(name)s, %(assumptions)s,
                        %(factor)s, %(role)s, %(h)s, %(h)s, %(h)s,
                        %(tier)s, %(qty)s, %(assumptions)s, %(story)s)
                RETURNING line_id, si_id
                """,
                {"rev": rev["revision_id"], "line_no": _next_line_no(db, rev["revision_id"]),
                 "platform": r["raw_platform"], "name": clean, "assumptions": r["raw_assumptions"],
                 "factor": r["raw_factor"] or "Fixed Estimate", "role": r["raw_role"] or "Consultant",
                 "h": base_hours, "tier": level, "qty": qty, "story": r["raw_story"]},
            ).fetchone()
        created.append(line["line_id"])
        record_event(db, user.user_id, "LINE_ADDED", rev["estimate_id"], rev["revision_id"],
                     line["line_id"], line["si_id"],
                     after={"source": "SDW_IMPORT", "import_id": str(import_id), "row_no": r["row_no"]})

    db.execute("UPDATE estimate.import_job SET status = 'CONFIRMED' WHERE import_id = %s", (import_id,))
    record_audit(db, user.user_id, "CONFIRM_IMPORT", "estimate.import_job", import_id,
                 {"lines_created": len(created)})
    return {"import_id": import_id, "status": "CONFIRMED", "lines_created": len(created)}


@router.post("/imports/{import_id}/reject")
def reject_import(import_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*WRITERS))):
    job = db.execute(
        "SELECT * FROM estimate.import_job WHERE import_id = %s FOR UPDATE", (import_id,)
    ).fetchone()
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "IMPORT_NOT_FOUND", "rule": "No such import."})
    if job["status"] != "PARSED":
        raise HTTPException(status_code=409, detail={
            "code": "IMPORT_NOT_PENDING", "rule": f"This import is already {job['status']}."})
    _revision_for(db, user, job["revision_id"], write=True)
    db.execute("UPDATE estimate.import_job SET status = 'REJECTED' WHERE import_id = %s", (import_id,))
    record_audit(db, user.user_id, "REJECT_IMPORT", "estimate.import_job", import_id)
    return {"import_id": import_id, "status": "REJECTED"}
