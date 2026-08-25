"""Excel export (flow F09, TRD-EXP-001).

A calculated revision exports as a workbook with a Full Estimate sheet (lines,
tier, quantity, resolved hours, attribution) and a reserved Phases sheet; the
file is recorded in estimate.export_job and served through a signed, expiring
link. No rates, revenue or margin appear anywhere in version 1.
"""
import io
from uuid import UUID

import openpyxl
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from .. import storage
from ..db import get_db
from ..events import record_audit
from ..identity import User, current_user, require_roles
from .calculation import _input_hash, _input_snapshot, _lines
from .estimates import WRITERS, _revision_for

router = APIRouter(tags=["exports"])

TIER_LABELS = {1: "Low", 2: "Moderate", 3: "High"}


def _build_workbook(est, rev, lines, result) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Full Estimate"
    ws.append([f"{est['client_name'] or 'Zennify'}: {est['estimate_name']}"])
    ws.append([f"Revision {rev['revision_no']} · rule {rev['rule_version']} · release {rev['capability_release_id']} · hours only (version 1)"])
    ws.append([])
    ws.append(["Line", "Kind", "SI_ID", "Platform", "Group", "Scope Item", "Role",
               "Complexity", "Quantity", "Estimating Factor", "Resolved Hours",
               "Override", "Override Reason", "Deal Assumptions", "Story",
               "Sub-capabilities", "Offerings"])
    for line in lines:
        ws.append([
            line["line_no"], line["line_kind"], line["si_id"], line["snap_platform"], line["snap_group"],
            line["snap_template_name"], line["snap_role"], TIER_LABELS[line["selected_complexity"]],
            float(line["quantity"]), line["snap_estimating_factor"],
            float(line["resolved_hours"]) if line["resolved_hours"] is not None else None,
            float(line["adjusted_hours"]) if line["adjusted_hours"] is not None else None,
            line["adjustment_reason"], line["deal_assumptions"], line["story_name"],
            ", ".join(a["sub_cap_id"] for a in line["capability_attribution"]),
            ", ".join(a["offering_id"] for a in line["offering_attribution"]),
        ])
    ws.append([])
    ws.append(["Scope hours", float(result["scope_hours"])])
    for role, hours in sorted((result["hours_by_role"] or {}).items()):
        ws.append([f"Hours — {role}", hours])
    for platform, hours in sorted((result["hours_by_platform"] or {}).items()):
        ws.append([f"Hours — {platform}", hours])

    ws2 = wb.create_sheet("Phases")
    ws2.append(["Reserved for version 2: timeline, staffing and financials are not part of version 1."])

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


@router.post("/revisions/{revision_id}/export", status_code=201)
def export_revision(revision_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*WRITERS))):
    rev, est = _revision_for(db, user, revision_id)
    # the exported workbook must be internally consistent: the run it cites
    # must have calculated exactly the lines as they stand now, proven by the
    # input hash rather than by timestamps
    current_hash = _input_hash(_input_snapshot(rev, _lines(db, revision_id)))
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
    if run is None:
        any_run = db.execute(
            "SELECT 1 FROM estimate.calculation_run WHERE revision_id = %s AND status = 'SUCCEEDED' LIMIT 1",
            (revision_id,),
        ).fetchone()
        if any_run:
            raise HTTPException(status_code=409, detail={
                "code": "CALCULATION_STALE",
                "rule": "The lines changed since the last calculation; recalculate before exporting."})
        raise HTTPException(status_code=409, detail={
            "code": "NO_CALCULATION_RUN", "rule": "Export requires a completed calculation run."})
    lines = db.execute(
        "SELECT * FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no", (revision_id,)
    ).fetchall()
    for line in lines:
        line["capability_attribution"] = db.execute(
            "SELECT sub_cap_id FROM estimate.estimate_line_capability_attribution WHERE line_id = %s ORDER BY sub_cap_id",
            (line["line_id"],),
        ).fetchall()
        line["offering_attribution"] = db.execute(
            "SELECT offering_id FROM estimate.estimate_line_offering_attribution WHERE line_id = %s ORDER BY is_primary DESC, offering_id",
            (line["line_id"],),
        ).fetchall()

    content = _build_workbook(est, rev, lines, run)
    filename = f"{est['client_name'] or 'Zennify'}_{est['estimate_name']}_FullEstimate.xlsx"
    uri = storage.save(content, "exports", filename)
    job = db.execute(
        """
        INSERT INTO estimate.export_job (revision_id, run_id, format, storage_uri, status, created_by)
        VALUES (%s, %s, 'XLSX', %s, 'DONE', %s) RETURNING export_id
        """,
        (revision_id, run["run_id"], uri, user.user_id),
    ).fetchone()
    record_audit(db, user.user_id, "EXPORT_REVISION", "estimate.export_job", job["export_id"],
                 {"revision_id": str(revision_id)})
    token = storage.sign_download(str(job["export_id"]))
    return {
        "export_id": job["export_id"], "status": "DONE", "file_name": filename,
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
    content = storage.load(job["storage_uri"])
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="estimate.xlsx"'},
    )
