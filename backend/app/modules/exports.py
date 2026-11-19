"""Excel export (flow F09; document 09 §9, TRD-V2-EXP-001..003; PLAN.md §52.9).

Every export of an estimate, in every state, is one formula workbook (`export_workbook.py`): Scope,
Parameters, Rates, Calc, Phases, Staffing, Summary, Description, Lines traced. This module decides
what the workbook may hold: the full estimate only when the revision payload would serve one (the
run matches the lines and adjustments as they stand, no gate fails, the versions are in force);
cost and cost rates only for Administrators and Margin Viewers. The file is recorded in
estimate.export_job and served through a signed, expiring link.

The workbook is a client-facing document, so it is named after the project and the client, and
keeps the system's own bookkeeping (the run id, the input hash) in the database, where the export
record already cites it (estimate.export_job.run_id).
"""
import re
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from .. import storage
from ..db import get_db
from ..events import record_audit
from ..line_name import NOT_SCOPE_SQL
from ..identity import User, current_user
from ..snapshot import adjustment_rows, input_hash, input_snapshot, line_rows
from ..offering_link import resolver
from . import export_workbook, full_estimate, gates
from .calculation import rates_of
from .. import rule_params
from .estimates import OFFERING_BUCKET_LABEL_SQL, _revision_for, basis_problem, withdrawal_of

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


@router.post("/revisions/{revision_id}/export", status_code=201)
def export_revision(revision_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    rev, est = _revision_for(db, user, revision_id)
    # A saved estimate exports (product owner, 2026-10-07): a full calculation is not a precondition.
    # The workbook carries a full estimate only when a run computed exactly the lines and adjustments as
    # they stand now, proven by the input hash; otherwise it holds the saved lines, their totals in
    # formulas, says so on Scope and Summary, and records no run.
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
    for line in lines:
        line["capability_attribution"] = caps.get(line["line_id"], [])
        line["offering_attribution"] = offs.get(line["line_id"], [])
        line["offering_resolution"] = resolver.effective_resolution(db, line, resolutions.get(line["line_id"]), rev["status"])
    # the offering group each line's hours land under on the Summary (the same grouping as the screens)
    offering_groups = {r["line_id"]: r["label"] for r in db.execute(
        f"""SELECT l.line_id, {OFFERING_BUCKET_LABEL_SQL} AS label
              FROM estimate.estimate_line l LEFT JOIN offering.estimate_line_resolution r ON r.line_id = l.line_id
             WHERE l.revision_id = %s""",  # noqa: S608 — a fixed fragment shared with estimates._hours_by_offering
        (revision_id,)).fetchall()}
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
    if fe is not None and fe.get("fact_record"):
        params = db.execute("SELECT params FROM estimate.calculation_rule_version WHERE rule_version = %s", (run["rule_version"],)).fetchone()["params"]
        rates, rule_version, card_version = rates_of(db, run["rate_card_version"]), run["rule_version"], run["rate_card_version"]
    else:
        # no full estimate to export: the versions in force, so the sheet still shows what would apply
        fe = None
        params, rule_version, card_version = active["params"], active["rules"], active["card"]
        # an active rule set that must first be published (an upgraded database, before the publish) is not one whose
        # parameters the workbook can state: the sheet then holds the saved lines only
        if params is not None and rule_params.publishing_problem(params):
            params = None
        rates = rates_of(db, card_version) if card_version else {}
    figures_note = None
    if fe is None:
        figures_note = ("Working figures from the saved lines. No full estimate is exported: " + withdrawn["text"] if withdrawn
                        else "Working figures from the saved lines — the estimate has not been calculated since they were saved")
    checks = None
    if fe is not None:
        versions_current = run["rule_version"] == active["rules"] and run["rate_card_version"] == active["card"]
        checks = full_estimate.check_list(
            fe, lines, versions_current=versions_current,
            adjusted_without_reason=sum(1 for l in lines if l["adjusted_hours"] is not None and not (l["adjustment_reason"] or "").strip()))
    content = export_workbook.build(
        est=est, rev=rev, lines=lines, exported_by=user.user_id, offering_groups=offering_groups, fe=fe, params=params, rates=rates,
        rule_version=rule_version, rate_card_version=card_version, show_cost=show_cost, gate_results=gate_results, figures_note=figures_note,
        include_contingency=bool(rev["include_contingency"]), checks=checks)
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
