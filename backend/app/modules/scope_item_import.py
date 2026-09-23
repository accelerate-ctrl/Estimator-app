"""Adding Scope Items from a spreadsheet, or from the connector's rows
(PLAN.md §19.4). The endpoints around app/importing.py:

  POST /admin/scope-items/imports            upload a file      -> staged, automapped, validated
  POST /admin/scope-items/imports/rows       JSON rows          -> the same, source CONNECTOR
  GET  /admin/scope-items/imports            past imports, paged
  GET  /admin/scope-items/imports/template   an .xlsx with the headers and two examples
  GET  /admin/scope-items/imports/{id}       the record and its rows, paged
  PUT  /admin/scope-items/imports/{id}/mapping   correct the column map; re-validate
  POST /admin/scope-items/imports/{id}/commit    every VALID row -> a candidate awaiting review
  POST /admin/scope-items/imports/{id}/discard

Committed rows are govern.scope_item_candidate rows exactly as the single-item
form writes them (candidates.create_candidate), with the import and row number
as their provenance. They wait for a person; publication is a reviewer's act.
The application never writes gsim.scope_item here and never fills a blank.

Registered in main.py BEFORE scope_item_admin, whose /admin/scope-items/{si_id}
would otherwise read "imports" as an identifier.
"""
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import Response
from psycopg.types.json import Jsonb
from pydantic import AfterValidator, BaseModel, Field

from .. import channel, importing, storage
from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles
from ..jobs import _register as register
from .candidates import CandidateBody, _record_bindings

router = APIRouter(tags=["scope-item-imports"])

ADMINS = GOVERNED
MAX_BYTES = 5 * 1024 * 1024


def _stated(v: str) -> str:
    if not v or not v.strip():
        raise ValueError("must say something")
    return v.strip()


class MappingBody(BaseModel):
    column_map: dict[str, str] = Field(default_factory=dict)   # field -> source column
    designation_default: str = Field("PLATFORM_BUILD", pattern="^(PLATFORM_BUILD|SERVICE_ACTIVITY)$")


class CommitBody(BaseModel):
    only_rows: list[int] | None = None
    designation_default: str = Field("PLATFORM_BUILD", pattern="^(PLATFORM_BUILD|SERVICE_ACTIVITY)$")


class RowsBody(BaseModel):
    """The connector's twin of the upload: rows as objects whose keys are read
    exactly as a spreadsheet's headers would be, so an AI-supplied row gets the
    same automapping and the same validation as a person's file."""
    rows: list[dict] = Field(min_length=1, max_length=importing.MAX_ROWS)
    file_name: str = "connector-rows.json"
    commit: bool = False
    designation_default: str = Field("PLATFORM_BUILD", pattern="^(PLATFORM_BUILD|SERVICE_ACTIVITY)$")


class DiscardBody(BaseModel):
    reason: Annotated[str, AfterValidator(_stated)]


def _json_safe(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


def _record(db, import_id: UUID):
    row = db.execute("SELECT * FROM govern.scope_item_import WHERE import_id = %s", (import_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "IMPORT_NOT_FOUND", "rule": "No such import."})
    return row


def _stage(db, user: User, *, source: str, file_name: str, data: bytes | None, table: importing.Table,
           designation_default: str) -> dict:
    mapping = importing.automap(table.headers)
    validated = _validate(db, table, mapping.column_map, designation_default)
    valid = sum(1 for _r, _m, _i, s in validated if s == "VALID")
    summary = {
        "reasons": mapping.reasons, "ambiguous": mapping.ambiguous, "ignored": mapping.ignored,
        "designation_default": designation_default,
        "storage_uri": storage.save(data, "scope-item-imports", file_name) if data is not None else None,
        "issue_counts": _issue_counts(validated),
    }
    rec = db.execute(
        """
        INSERT INTO govern.scope_item_import
          (source, file_name, file_sha256, sheet_name, header_row, column_map, unmapped_columns,
           row_count, valid_count, status, summary, created_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'STAGED', %s, %s)
        RETURNING *
        """,
        (source, file_name, importing.sha256(data) if data is not None else None, table.sheet_name, table.header_row,
         Jsonb(mapping.column_map), Jsonb(mapping.unmapped), len(table.rows), valid, Jsonb(summary), user.user_id),
    ).fetchone()
    for (row_no, mapped, issues, status), raw in zip(validated, table.rows):
        db.execute(
            "INSERT INTO govern.scope_item_import_row (import_id, row_no, raw, mapped, issues, status) VALUES (%s, %s, %s, %s, %s, %s)",
            (rec["import_id"], row_no, Jsonb(_json_safe(raw)), Jsonb(_json_safe(mapped)), Jsonb(issues), status),
        )
    record_audit(db, user.user_id, "STAGE_SCOPE_ITEM_IMPORT", "govern.scope_item_import", rec["import_id"],
                 {"source": source, "file_name": file_name, "rows": len(table.rows), "valid": valid,
                  "unmapped": mapping.unmapped, "ambiguous": mapping.ambiguous})
    return _payload(db, rec)


def _validate(db, table: importing.Table, column_map: dict, designation_default: str):
    mapped_rows = []
    for row_no, raw in zip(table.row_numbers, table.rows):
        mapped, issues = importing.map_row(raw, column_map)
        mapped_rows.append((row_no, mapped, issues))
    return importing.validate_rows(db, mapped_rows, designation_default)


def _issue_counts(validated) -> dict:
    counts: dict = {"VALID": 0, "INVALID": 0, "DUPLICATE": 0, "by_code": {}}
    for _r, _m, issues, status in validated:
        counts[status] = counts.get(status, 0) + 1
        for i in issues:
            counts["by_code"][i["code"]] = counts["by_code"].get(i["code"], 0) + 1
    return counts


def _payload(db, rec, *, status: str | None = None, limit: int = 50, offset: int = 0) -> dict:
    total = db.execute(
        "SELECT count(*) AS n FROM govern.scope_item_import_row WHERE import_id = %(id)s AND (%(s)s::text IS NULL OR status = %(s)s)",
        {"id": rec["import_id"], "s": status}).fetchone()["n"]
    rows = db.execute(
        """SELECT row_no, raw, mapped, issues, status, candidate_id
             FROM govern.scope_item_import_row
            WHERE import_id = %(id)s AND (%(s)s::text IS NULL OR status = %(s)s)
            ORDER BY row_no LIMIT %(limit)s OFFSET %(offset)s""",
        {"id": rec["import_id"], "s": status, "limit": limit, "offset": offset}).fetchall()
    return {**rec, "fields": list(importing.FIELDS + importing.EXTRA_FIELDS), "required": list(importing.REQUIRED),
            "rows": {"total": total, "limit": limit, "offset": offset, "items": rows}}


# ---------------- the endpoints ----------------

@router.get("/admin/scope-items/imports")
def list_imports(status: str | None = None, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                 db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    params = {"s": status, "limit": limit, "offset": offset}
    where = "WHERE (%(s)s::text IS NULL OR status = %(s)s)"
    total = db.execute(f"SELECT count(*) AS n FROM govern.scope_item_import {where}", params).fetchone()["n"]  # noqa: S608
    rows = db.execute(
        f"""SELECT import_id, source, file_name, sheet_name, row_count, valid_count, status, created_by, created_at, committed_at,
                   (SELECT count(*) FROM govern.scope_item_import_row r WHERE r.import_id = i.import_id AND r.status = 'CANDIDATE') AS candidates
              FROM govern.scope_item_import i {where} ORDER BY created_at DESC LIMIT %(limit)s OFFSET %(offset)s""",  # noqa: S608
        params).fetchall()
    return {"total": total, "limit": limit, "offset": offset, "imports": rows}


@router.get("/admin/scope-items/imports/template")
def import_template(user: User = Depends(require_roles(*ADMINS))):
    return Response(
        content=importing.template_workbook(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="scope-items-import-template.xlsx"'},
    )


@router.post("/admin/scope-items/imports", status_code=201)
async def upload_import(file: UploadFile, designation_default: str = Query("PLATFORM_BUILD", pattern="^(PLATFORM_BUILD|SERVICE_ACTIVITY)$"),
                        db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Stage a spreadsheet of Scope Items for review.

    Async only for the `await file.read()`; everything after it — the openpyxl
    parse and the whole of _stage's database work — is blocking and belongs in
    the threadpool, not on the event loop. See create_import in modules/imports
    for the measurement and PLAN.md §25."""
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail={"code": "FILE_TOO_LARGE", "rule": "The file is over 5 MB; split it."})
    return await run_in_threadpool(
        _stage_spreadsheet, db, user, data, file.filename or "scope-items.xlsx", designation_default)


def _stage_spreadsheet(db, user: User, data: bytes, name: str, designation_default: str):
    try:
        table = importing.read_table(data, name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "UNREADABLE_FILE", "rule": str(exc)}) from exc
    except Exception as exc:  # noqa: BLE001 — a corrupt workbook is the person's file, not a fault
        raise HTTPException(status_code=422, detail={
            "code": "UNREADABLE_FILE", "rule": f"The file could not be read as a spreadsheet ({type(exc).__name__})."}) from exc
    return _stage(db, user, source="SPREADSHEET", file_name=name, data=data, table=table,
                  designation_default=designation_default)


@router.post("/admin/scope-items/imports/rows", status_code=201)
def import_rows(body: RowsBody, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    headers: list[str] = []
    for row in body.rows:
        for k in row:
            if k not in headers:
                headers.append(str(k))
    table = importing.Table(sheet_name=None, header_row=1, headers=headers,
                            rows=[{str(k): v for k, v in r.items()} for r in body.rows],
                            row_numbers=list(range(2, len(body.rows) + 2)))
    # rows arrive as JSON on this route however they were dispatched, so the
    # provenance is CONNECTOR either way; govern.scope_item_import.source
    # permits only SPREADSHEET and CONNECTOR, and no file was uploaded here
    staged = _stage(db, user, source="CONNECTOR", file_name=body.file_name, data=None, table=table,
                    designation_default=body.designation_default)
    if body.commit:
        return commit_import(staged["import_id"], CommitBody(designation_default=body.designation_default), db, user)
    return staged


@router.get("/admin/scope-items/imports/{import_id}")
def get_import(import_id: UUID, status: str | None = None,
               limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
               db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    return _payload(db, _record(db, import_id), status=status, limit=limit, offset=offset)


@router.put("/admin/scope-items/imports/{import_id}/mapping")
def remap_import(import_id: UUID, body: MappingBody, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    rec = _record(db, import_id)
    if rec["status"] in ("COMMITTED", "DISCARDED"):
        raise HTTPException(status_code=409, detail={
            "code": "IMPORT_CLOSED", "rule": f"This import is {rec['status'].lower()}; upload the file again to start over."})
    unknown = [f for f in body.column_map if f not in importing.FIELDS + importing.EXTRA_FIELDS]
    if unknown:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_FIELD", "rule": f"{', '.join(unknown)} is not a Scope Item field.", "fields": list(importing.FIELDS + importing.EXTRA_FIELDS)})
    raw_rows = db.execute(
        "SELECT row_no, raw FROM govern.scope_item_import_row WHERE import_id = %s ORDER BY row_no", (import_id,)).fetchall()
    headers = list(rec["column_map"].values()) + list(rec["unmapped_columns"]) + list((rec["summary"] or {}).get("ignored", []))
    known = set()
    for r in raw_rows:
        known.update(r["raw"].keys())
    bad = [c for c in body.column_map.values() if c not in known]
    if bad:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_COLUMN", "rule": f"{', '.join(bad)} is not a column of the file.", "columns": sorted(known)})
    table = importing.Table(sheet_name=rec["sheet_name"], header_row=rec["header_row"] or 1,
                            headers=[h for h in headers if h in known] or sorted(known),
                            rows=[r["raw"] for r in raw_rows], row_numbers=[r["row_no"] for r in raw_rows])
    column_map = {f: c for f, c in body.column_map.items() if c}
    validated = _validate(db, table, column_map, body.designation_default)
    valid = sum(1 for _r, _m, _i, s in validated if s == "VALID")
    unmapped = [h for h in known if h not in column_map.values() and h not in (rec["summary"] or {}).get("ignored", [])]
    summary = {**(rec["summary"] or {}), "designation_default": body.designation_default,
               "issue_counts": _issue_counts(validated), "ambiguous": {}}
    db.execute(
        """UPDATE govern.scope_item_import
              SET column_map = %s, unmapped_columns = %s, valid_count = %s, status = 'MAPPED', summary = %s
            WHERE import_id = %s""",
        (Jsonb(column_map), Jsonb(sorted(unmapped)), valid, Jsonb(summary), import_id))
    for row_no, mapped, issues, status in validated:
        db.execute(
            "UPDATE govern.scope_item_import_row SET mapped = %s, issues = %s, status = %s WHERE import_id = %s AND row_no = %s",
            (Jsonb(_json_safe(mapped)), Jsonb(issues), status, import_id, row_no))
    record_audit(db, user.user_id, "REMAP_SCOPE_ITEM_IMPORT", "govern.scope_item_import", import_id,
                 {"column_map": column_map, "valid": valid})
    return _payload(db, _record(db, import_id))


@router.post("/admin/scope-items/imports/{import_id}/commit")
def commit_import(import_id: UUID, body: CommitBody, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Every VALID row becomes a candidate that waits for review — one
    transaction, the request's. A row the database refuses (a natural key
    raced in since validation) fails the whole commit; nothing is half done."""
    # THE LOCK IS THE POINT. Reading the status with a plain SELECT and acting
    # on it is a check-then-act: two commits of the same import — a double
    # click, a retried request — both read STAGED and both ran the whole loop,
    # so a five-row import produced TEN candidates in the steward's queue.
    # Nothing caught it afterwards either: import_row.candidate_id points only
    # at the second set, so the first five were orphaned but live, and
    # validate_rows' DUPLICATE_OF_CANDIDATE check is snapshot-based and cannot
    # see the other transaction (PLAN.md §25). FOR UPDATE makes the second
    # commit wait, and it then reads COMMITTED and refuses as it should.
    rec = db.execute(
        "SELECT * FROM govern.scope_item_import WHERE import_id = %s FOR UPDATE", (import_id,)).fetchone()
    if rec is None:
        raise HTTPException(status_code=404, detail={"code": "IMPORT_NOT_FOUND", "rule": "No such import."})
    if rec["status"] == "COMMITTED":
        raise HTTPException(status_code=409, detail={
            "code": "IMPORT_ALREADY_COMMITTED", "rule": "This import was already committed; its candidates are in the queue."})
    if rec["status"] == "DISCARDED":
        raise HTTPException(status_code=409, detail={"code": "IMPORT_DISCARDED", "rule": "This import was discarded."})
    rows = db.execute(
        "SELECT row_no, mapped, issues, status FROM govern.scope_item_import_row WHERE import_id = %s ORDER BY row_no",
        (import_id,)).fetchall()
    # validate again against the database as it is now: the master or the queue
    # may have moved since the file was staged
    mapped_rows = [(r["row_no"], _decimals(r["mapped"]), [i for i in r["issues"] if i["code"] == "NOT_A_NUMBER"]) for r in rows]
    validated = importing.validate_rows(db, mapped_rows, body.designation_default)
    # `is not None`, not truthiness: an explicit [] is "commit none of them",
    # which is what a person who deselected every row asked for. Falsiness read
    # it as "no filter" and committed the lot.
    chosen = set(body.only_rows) if body.only_rows is not None else None
    # The register row lives on a connection of its own, so a commit that fails
    # still leaves a FAILED row behind. Opened on the request's connection it
    # was rolled back by the very failure it was there to record, and this job
    # could only ever look healthy (PLAN.md §25).
    with register.recorded_alongside("scope-item-import", user.user_id, channel.current()) as run:
        return _commit_rows_as_candidates(db, user, import_id, body, rec, validated, chosen, run)


def _commit_rows_as_candidates(db, user, import_id, body, rec, validated, chosen, run):
    created, skipped = [], []
    for row_no, m, issues, status in validated:
        if chosen is not None and row_no not in chosen:
            db.execute("UPDATE govern.scope_item_import_row SET mapped = %s, issues = %s, status = 'SKIPPED' WHERE import_id = %s AND row_no = %s",
                       (Jsonb(_json_safe(m)), Jsonb(issues), import_id, row_no))
            skipped.append({"row_no": row_no, "reason": "not chosen"})
            continue
        if status != "VALID":
            db.execute("UPDATE govern.scope_item_import_row SET mapped = %s, issues = %s, status = %s WHERE import_id = %s AND row_no = %s",
                       (Jsonb(_json_safe(m)), Jsonb(issues), status, import_id, row_no))
            skipped.append({"row_no": row_no, "reason": status.lower(),
                            "issues": [i for i in issues if i["code"] not in ("BLANK", "NORMALISED", "SIMILAR_NAME", "NEW_GROUP", "NEW_FACTOR")]})
            continue
        candidate_body = CandidateBody(
            platform_name=m["platform_name"], group_name=m["group_name"], template_name=m["template_name"],
            description=m["description"], role_name=m["role_name"],
            level_1_hours=m["level_1_hours"], level_2_hours=m["level_2_hours"], level_3_hours=m["level_3_hours"],
            assumptions=m.get("assumptions"), estimating_factor=m.get("estimating_factor"),
            scoping_guidance=m.get("scoping_guidance"), scoping_questions=m.get("scoping_questions"),
            designation=m["designation"], sub_cap_ids=m.get("sub_capabilities") or [],
        )
        is_new_group = db.execute(
            "SELECT 1 FROM gsim.scope_item_group WHERE platform_name = %s AND group_name = %s",
            (m["platform_name"], m["group_name"])).fetchone() is None
        similar = db.execute(
            "SELECT si_id FROM gsim.scope_item WHERE lower(template_name) = lower(%s) ORDER BY si_id LIMIT 1",
            (m["template_name"],)).fetchone()
        candidate = db.execute(
            """
            INSERT INTO govern.scope_item_candidate
              (origin_line_id, status, platform_name, group_name, template_name, description, assumptions,
               estimating_factor, role_name, level_1_hours, level_2_hours, level_3_hours,
               scoping_guidance, scoping_questions, is_new_group, duplicate_natural_key,
               possible_existing_si_id, created_by, designation, import_id, import_row_no)
            VALUES (NULL, 'SUBMITTED', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, false, %s, %s, %s, %s, %s)
            RETURNING candidate_id
            """,
            (m["platform_name"], m["group_name"], m["template_name"], m["description"],
             m.get("assumptions"), m.get("estimating_factor"), m["role_name"],
             m["level_1_hours"], m["level_2_hours"], m["level_3_hours"],
             m.get("scoping_guidance"), m.get("scoping_questions"), is_new_group,
             similar["si_id"] if similar else None, user.user_id, m["designation"], import_id, row_no),
        ).fetchone()
        bound = _record_bindings(db, candidate["candidate_id"], candidate_body)
        db.execute(
            "UPDATE govern.scope_item_import_row SET mapped = %s, issues = %s, status = 'CANDIDATE', candidate_id = %s WHERE import_id = %s AND row_no = %s",
            (Jsonb(_json_safe(m)), Jsonb(issues), candidate["candidate_id"], import_id, row_no))
        record_audit(db, user.user_id, "PROPOSE_CANDIDATE", "govern.scope_item_candidate", candidate["candidate_id"],
                     {"template": m["template_name"], "platform": m["platform_name"], "designation": m["designation"],
                      "bound_features": bound, "import_id": str(import_id), "row_no": row_no})
        created.append({"row_no": row_no, "candidate_id": candidate["candidate_id"], "template_name": m["template_name"]})
    summary = {**(rec["summary"] or {}), "committed": {"candidates": len(created), "skipped": len(skipped)},
               "issue_counts": _issue_counts(validated)}
    db.execute(
        "UPDATE govern.scope_item_import SET status = 'COMMITTED', committed_at = now(), valid_count = %s, summary = %s WHERE import_id = %s",
        (len(created), Jsonb(summary), import_id))
    run["summary"] = {"import_id": str(import_id), "candidates": len(created), "skipped": len(skipped)}
    record_audit(db, user.user_id, "COMMIT_SCOPE_ITEM_IMPORT", "govern.scope_item_import", import_id,
                 {"candidates": len(created), "skipped": len(skipped)})
    return {"import_id": import_id, "status": "COMMITTED", "candidates_created": len(created),
            "created": created, "skipped": skipped,
            "next": "The candidates wait for review under Scope library → Candidates; nothing is in the master until a person publishes it."}


@router.post("/admin/scope-items/imports/{import_id}/discard")
def discard_import(import_id: UUID, body: DiscardBody, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    rec = _record(db, import_id)
    if rec["status"] == "COMMITTED":
        raise HTTPException(status_code=409, detail={
            "code": "IMPORT_ALREADY_COMMITTED", "rule": "A committed import is a record; its candidates are reviewed in the queue."})
    if rec["status"] == "DISCARDED":
        raise HTTPException(status_code=409, detail={
            "code": "IMPORT_ALREADY_DISCARDED",
            "rule": "This import was already discarded; the reason it was discarded for stands."})
    db.execute("UPDATE govern.scope_item_import SET status = 'DISCARDED', summary = %s WHERE import_id = %s",
               (Jsonb({**(rec["summary"] or {}), "discard_reason": body.reason}), import_id))
    record_audit(db, user.user_id, "DISCARD_SCOPE_ITEM_IMPORT", "govern.scope_item_import", import_id, {"reason": body.reason})
    return {"import_id": import_id, "status": "DISCARDED"}


def _decimals(mapped: dict) -> dict:
    out = dict(mapped)
    for f in importing.HOURS:
        v = out.get(f)
        out[f] = Decimal(str(v)) if v is not None else None
    return out
