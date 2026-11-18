"""Scope Definition Worksheet import (flow F08, TRD-IMP-001..004).

Parsing and matching follow the prototype's parseSDW and onSDWFile exactly:
the sheet whose name contains "scope" (else the first), the header row whose
cell equals "Platform" within the first 20 rows, matching by Platform and
template name then by name alone with a leading "new –" marker stripped, an
override flagged when the worksheet hours differ from tier hours × quantity
by more than 0.01, and unmatched rows becoming custom lines with per-unit
base hours. The Level column is read as a complexity tier by number or by
word, because an estimator writes back the Low / Medium / High the
application shows them.

What changed in v1.3.2: a worksheet is the agreed output of requirements and
scoping, so it is the scope rather than a proposal about it. Upload parses and
commits in the same request — there is no preview to confirm and no modal to
scroll — and where the worksheet's hours differ from the library's, the line
arrives adjusted with the worksheet itself, file name and row number, as the
reason. The rule that an adjustment carries a reason is untouched; the
application writes the one the file already gives rather than stopping to ask a
person to retype it row by row.

What changed with the refined estimating model (PLAN.md §52.5, §52.6 row 3): NO BLANK IS FILLED.
A blank role is no longer "Consultant", a blank Level no longer Medium, a blank or unreadable
quantity no longer 1, unreadable hours no longer 0. The row is kept, as a line that says what it
lacks, and gate G1 holds the estimate until the estimator completes it. A worksheet role that
matches a library role on the key (case and spacing) is stored in the library's spelling; one that
matches none is not chosen. The worksheet's cells are kept as written in estimate.import_row.

  An unmatched row becomes a custom line. Without a role its role is not chosen (''). Without a
  Level, a quantity or readable hours the worksheet does not say how many hours a unit takes, so
  the line carries no hours (0) and reports `hours` as missing.
  A matched row is still the library item's line: its snapshot, role and attribution are the
  library's. Without a Level, a quantity or readable hours it carries no hours either: its hours
  are adjusted to 0, with a reason that names the row and what it lacks, until the estimator
  chooses the level and the quantity and clears the adjustment (or enters the hours).
  The columns selected_complexity and quantity are NOT NULL in the schema of record, so such a
  line holds the schema's own defaults there (2 and 1); they decide nothing while the line has no
  hours, and the line is visibly incomplete.
"""
import hashlib
import io
import re
from uuid import UUID

import openpyxl
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from .. import storage
from ..complexity import DEFAULT_TIER, tier_from_cell, tier_label
from ..engine.normalise import key as match_key
from ..db import get_db
from ..events import record_audit, record_event
from .gates import TO_CONFIRM, ordered
from ..identity import User, current_user
from ..importing import MAX_ROWS
from .estimates import _freeze_attribution, _next_line_no, _resolve, _revision_for

router = APIRouter(tags=["imports"])

# the same bounds the governed importer keeps (scope_item_import.MAX_BYTES,
# importing.MAX_ROWS): one request must not read an unbounded file into memory
# and then issue three statements per row against a 512 MiB container
MAX_BYTES = 5 * 1024 * 1024

NEW_MARKER = re.compile(r"^new\s*[–-]\s*", re.IGNORECASE)


def _number(value) -> float | None:
    """A worksheet cell as a number, or None when it is blank or is not one. Never 0 for "unreadable"."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and number not in (float("inf"), float("-inf")) else None


def _quantity(value) -> float | None:
    """A quantity the worksheet states: a positive number (a fraction of a unit is allowed), else None."""
    number = _number(value)
    return number if number is not None and number > 0 else None


def _hours(value) -> float | None:
    """Total hours the worksheet states: zero or more, else None."""
    number = _number(value)
    return number if number is not None and number >= 0 else None


def _library_roles(db) -> dict:
    return {match_key(r["role_name"]): r["role_name"] for r in db.execute("SELECT role_name FROM gsim.role").fetchall()}


def _blanks(row: dict, matched: bool, roles: dict) -> list[str]:
    """What the worksheet row does not give, in the worksheet's own terms: `role` (blank, or not a
    library role; only an unmatched row needs one, a matched row's role is the library's), `level`,
    `quantity`, `hours` (blank or unreadable) and `name` (an unmatched row with no item name)."""
    blank = []
    if not matched and match_key(row["raw_role"] or "") not in roles:
        blank.append("role")
    # the Level picks one of a library item's three tiers. A custom line has one figure for all three, so
    # for an unmatched row the Level decides nothing and its blank is not reported
    if matched and tier_from_cell(row["raw_level"]) is None:
        blank.append("level")
    if _quantity(row["raw_quantity"]) is None:
        blank.append("quantity")
    if _hours(row["raw_hours"]) is None:
        blank.append("hours")
    if not matched and not NEW_MARKER.sub("", row["raw_item"] or "").strip():
        blank.append("name")
    return blank


def _parse_sdw(data: bytes):
    # a file a person picked is a file a person can get wrong: a .csv renamed,
    # a PDF, half a download. That is their file, not a fault of ours, so it is
    # answered the way the governed importer answers it (422 UNREADABLE_FILE,
    # scope_item_import.upload_import) rather than as a 500 with a traceback.
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 — openpyxl raises whatever the file made it raise
        raise HTTPException(status_code=422, detail={
            "code": "UNREADABLE_FILE",
            "rule": f"The file could not be read as a spreadsheet ({type(exc).__name__})."}) from exc
    try:
        if not wb.sheetnames:
            raise HTTPException(status_code=422, detail={
                "code": "UNREADABLE_FILE", "rule": "The workbook has no sheets."})
        sheet_name = next((n for n in wb.sheetnames if "scope" in n.lower()), wb.sheetnames[0])
        ws = wb[sheet_name]
        rows = []
        for row in ws.iter_rows(values_only=True):
            if len(rows) > MAX_ROWS:
                raise HTTPException(status_code=422, detail={
                    "code": "FILE_TOO_MANY_ROWS",
                    "rule": f"The sheet has more than {MAX_ROWS} rows; split it."})
            rows.append([("" if c is None else c) for c in row])
    finally:
        # a read-only workbook holds the zip open; abandoning one mid-iteration
        # leaves the handle to the garbage collector, which complains later
        wb.close()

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

    parsed = []
    for row in rows[header_idx + 1:]:
        platform = cell(row, c_platform)
        if not platform:
            continue
        item, role, raw_hours = cell(row, c_item), cell(row, c_role), cell(row, c_hours)
        # a row that carries a platform and neither an item, a role nor hours is a heading or a spacer,
        # not scope. Any other row is kept, complete or not: nothing is dropped and nothing is filled.
        if not item and not role and not _hours(raw_hours):
            continue
        parsed.append({
            "platform": platform, "item": item,
            # the cells as written; what they mean is read where the lines are made (`_commit_rows`)
            "role": role, "level": cell(row, c_level), "factor": cell(row, c_factor),
            "qty": cell(row, c_qty), "hours": raw_hours,
            "assumptions": cell(row, c_assumptions), "story": cell(row, c_story),
        })
    return sheet_name, parsed


@router.post("/revisions/{revision_id}/imports", status_code=201)
async def create_import(revision_id: UUID, file: UploadFile,
                        db=Depends(get_db), user: User = Depends(current_user)):
    """Take an SDW worksheet and turn it into estimate lines.

    THIS IS THE ONLY ASYNC PART, AND IT DOES ONLY THE AWAIT. The route has to be
    `async def` to `await file.read()`, and everything after that read is
    blocking: a revision lookup, an openpyxl parse, a storage write, and one
    database round trip PER WORKSHEET ROW. Run on the event loop — which is
    where an async def body runs — a two-hundred-row import was two hundred
    sequential blocking round trips on the loop, so one person's upload froze
    every other request on the instance for its whole duration, at a request
    concurrency of 80 on one CPU (PLAN.md §25). Every other route in this
    application is a plain def and runs in the threadpool; this one now gets
    there by hand."""
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail={
            "code": "FILE_TOO_LARGE", "rule": "The file is over 5 MB; split it."})
    return await run_in_threadpool(
        _import_worksheet, db, user, revision_id, data, file.filename or "worksheet.xlsx")


def _import_worksheet(db, user: User, revision_id: UUID, data: bytes, filename: str):
    rev, _ = _revision_for(db, user, revision_id, write=True)
    sheet_name, parsed = _parse_sdw(data)
    uri = storage.save(data, "sdw-uploads", filename)

    job = db.execute(
        """
        INSERT INTO estimate.import_job (revision_id, file_name, file_checksum, storage_uri, sheet_name, status, created_by)
        VALUES (%s, %s, %s, %s, %s, 'PARSED', %s) RETURNING import_id
        """,
        (revision_id, filename, hashlib.sha256(data).hexdigest(),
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
        tier, qty, hours = tier_from_cell(r["level"]), _quantity(r["qty"]), _hours(r["hours"])
        if hit:
            matched += 1
            # the worksheet's hours against the library's, when the row says enough to compare them
            if tier is not None and qty is not None and hours is not None:
                master = float(hit[f"level_{tier}_hours"]) * qty
                override = abs(master - hours) > 0.01 and hours > 0
        else:
            unmatched += 1
        db.execute(
            """
            INSERT INTO estimate.import_row
              (import_id, row_no, raw_platform, raw_item, raw_role, raw_level, raw_factor,
               raw_quantity, raw_hours, raw_assumptions, raw_story, match_method, matched_si_id, override_detected)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (job["import_id"], row_no, r["platform"], r["item"], r["role"], r["level"], r["factor"] or None,
             r["qty"], r["hours"], r["assumptions"] or None, r["story"] or None,
             method, hit["si_id"] if hit else None, override),
        )
    db.execute(
        "UPDATE estimate.import_job SET matched_count = %s, unmatched_count = %s WHERE import_id = %s",
        (matched, unmatched, job["import_id"]),
    )
    # A worksheet is not a proposal to be reviewed in a modal: it is the scope,
    # already agreed. It becomes estimate lines here, in the same request, and is
    # edited in the estimate like any other line (BUILD_LOG.md, v1.3.2 - the
    # product owner's decision: "import straight into editable estimate lines").
    full = db.execute("SELECT * FROM estimate.import_job WHERE import_id = %s", (job["import_id"],)).fetchone()
    rows = db.execute(
        "SELECT * FROM estimate.import_row WHERE import_id = %s ORDER BY row_no", (job["import_id"],)
    ).fetchall()
    created = _commit_rows(db, user, rev, full, rows)
    line_nos = {l["line_id"]: l["line_no"] for l in db.execute(
        "SELECT line_id, line_no FROM estimate.estimate_line WHERE line_id = ANY(%s)", (created,)).fetchall()}
    out = get_import(job["import_id"], db, user)
    for entry, line_id in zip(out["rows"], created):
        entry["line_no"] = line_nos[line_id]
    out["incomplete_rows"] = [{"row_no": x["row_no"], "line_no": out["rows"][x["row_no"] - 1]["line_no"], "blank": x["blank"], "missing": x["missing"]}
                              for x in out["incomplete_rows"]]
    out["role_differences"] = [{**x, "line_no": out["rows"][x["row_no"] - 1]["line_no"]} for x in out["role_differences"]]
    record_audit(db, user.user_id, "IMPORT_SDW", "estimate.import_job", job["import_id"],
                 {"file": filename, "matched": matched, "unmatched": unmatched,
                  "lines_created": len(created), "incomplete": out["incomplete_count"]})
    return {**out, "lines_created": len(created)}


@router.get("/imports/{import_id}")
def get_import(import_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    job = db.execute("SELECT * FROM estimate.import_job WHERE import_id = %s", (import_id,)).fetchone()
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "IMPORT_NOT_FOUND", "rule": "No such import."})
    _revision_for(db, user, job["revision_id"])
    rows = db.execute(
        """
        SELECT r.*, s.template_name AS matched_template_name, s.role_name AS matched_role_name,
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
    roles = _library_roles(db)
    incomplete, role_differences = [], []
    for row in rows:
        tier = tier_from_cell(row["raw_level"])
        row["complexity"] = tier_label(tier) if tier is not None else None      # None: the worksheet gives no Level, and none is assumed
        row["blank"] = _blanks(row, bool(row["matched_si_id"]), roles)
        row["missing"] = _missing_of_row(row["blank"], bool(row["matched_si_id"]), _hours(row["raw_hours"]))
        if row["blank"] or row["missing"]:
            incomplete.append({"row_no": row["row_no"], "blank": row["blank"], "missing": row["missing"]})
        # a matched row takes the library's role (library roles are never relabelled); a worksheet cell that says otherwise is reported
        library_role = row.pop("matched_role_name")
        if row["matched_si_id"] and (row["raw_role"] or "").strip() and match_key(row["raw_role"]) != match_key(library_role or ""):
            row["role_used"] = {"worksheet": row["raw_role"].strip(), "library": library_role}
            role_differences.append({"row_no": row["row_no"], "worksheet": row["raw_role"].strip(), "library": library_role})
    # the import summary: the rows kept incomplete, each with what the worksheet does not give (`blank`)
    # and what its line therefore lacks (`missing`, the line payload's own list)
    return {**job, "rows": rows, "incomplete_count": len(incomplete), "incomplete_rows": incomplete,
            "role_differences": role_differences}


def _missing_of_row(blank: list[str], matched: bool, hours: float | None) -> list[str]:
    """What the line made from a row lacks, in the line's terms (gates.missing_fields)."""
    missing = []
    if "role" in blank:
        missing.append("role")
    if {"level", "quantity", "hours"} & set(blank) or (not matched and not hours):
        missing.append("hours")
    # a matched row's Level and quantity stay to be chosen on the line until a person sets them (gates.to_confirm)
    missing += [f for f in TO_CONFIRM if matched and f in blank]
    if "name" in blank:
        missing.append("name")
    return ordered(missing)


def _incomplete_reason(job, row, blank: list[str]) -> str:
    """Why a matched library line arrives with no hours: the worksheet row does not say how many it means."""
    lacks = " or ".join({"level": "Level", "quantity": "quantity", "hours": "readable hours"}[b] for b in blank if b in ("level", "quantity", "hours"))
    return (f"Incomplete worksheet row: '{job['file_name']}' row {row['row_no']} gives no {lacks}, so no hours are taken from it. "
            f"Choose the level and the quantity and clear this adjustment to use the library hours, or enter the hours.")


def _provenance_reason(job, row) -> str:
    """A Scope Definition Worksheet is the agreed output of requirements and
    scoping, so its hours are a decision that has already been taken. The rule
    that an override carries a reason still holds — the reason is simply the
    worksheet itself, and the application writes it rather than stopping to ask
    a person to retype what the file already says."""
    return (f"Hours as scoped: taken from the Scope Definition Worksheet "
            f"'{job['file_name']}' row {row['row_no']}, the agreed output of requirements and scoping. "
            f"Edit the hours here to change them for this estimate.")


def _commit_rows(db, user, rev, job, rows) -> list:
    """Turn the parsed worksheet into ordinary estimate lines.

    Nothing about these lines is special afterwards: the tier, the quantity, the
    assumptions and the hours are all editable exactly as a line added from the
    catalogue is. Where the worksheet's hours differ from the master's, that is
    recorded as an adjustment with the worksheet as its reason — not refused.
    """
    created = []
    roles = _library_roles(db)
    for r in rows:
        matched = bool(r["matched_si_id"])
        blank = _blanks(r, matched, roles)
        # what the worksheet says, or None where it does not say it: nothing is assumed in its place
        level, qty, hours = tier_from_cell(r["raw_level"]), _quantity(r["raw_quantity"]), _hours(r["raw_hours"])
        no_hours = qty is None or hours is None or (matched and level is None)
        # the two columns the schema of record makes NOT NULL hold its own defaults when the worksheet is
        # silent; they decide nothing while the line carries no hours
        tier_column, qty_column = level or DEFAULT_TIER, qty if qty is not None else 1
        if matched:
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
                       %(tier)s, %(qty)s, %(assumptions)s,
                       %(adjusted)s, %(reason)s, %(story)s
                  FROM gsim.scope_item s WHERE s.si_id = %(si)s AND s.lifecycle_status = 'PUBLISHED'
                RETURNING line_id, si_id
                """,
                {"rev": rev["revision_id"], "line_no": _next_line_no(db, rev["revision_id"]),
                 "si": r["matched_si_id"], "tier": tier_column, "qty": qty_column,
                 "assumptions": r["raw_assumptions"],
                 # an incomplete row carries no hours: adjusted to 0, the reason naming what the row lacks
                 "adjusted": 0 if no_hours else (hours if r["override_detected"] else None),
                 "reason": _incomplete_reason(job, r, blank) if no_hours else (_provenance_reason(job, r) if r["override_detected"] else None),
                 "story": r["raw_story"]},
            ).fetchone()
            _freeze_attribution(db, line["line_id"], line["si_id"])
        else:
            # the item's own name, or none: a row with no name is not called "Unnamed item" for the estimator
            clean = NEW_MARKER.sub("", r["raw_item"] or "").strip()
            # PER-UNIT BASE, FOR EVERY POSITIVE QUANTITY. The worksheet gives a
            # TOTAL; the line stores a per-unit tier and resolves to base × qty.
            # Dividing only when qty > 1 was right for whole numbers and silently
            # halved the scope for fractional ones: a row reading Quantity 0.5,
            # Total Hours 10 stored 10 as the per-unit base and resolved to 5
            # (PLAN.md §25). Without a Level, a quantity or readable hours there is
            # no per-unit figure to store, and none is made up: the line carries 0.
            base_hours = 0 if no_hours else hours / qty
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
                 # a blank worksheet factor stays blank — the register never
                 # invents a value for a blank source field (QA 2026-08-28, F6)
                 "factor": r["raw_factor"] or None,
                 # the library's spelling of the worksheet's role, matched on the key; '' when none is chosen
                 "role": roles.get(match_key(r["raw_role"] or ""), ""),
                 "h": base_hours, "tier": tier_column, "qty": qty_column, "story": r["raw_story"]},
            ).fetchone()
        # the line's offering resolution, frozen with it, as add-line does (PLAN.md §43):
        # an imported line used to fall into "Not resolved to an offering"
        _resolve(db, {"line_id": line["line_id"], "si_id": line["si_id"]})
        created.append(line["line_id"])
        record_event(db, user.user_id, "LINE_ADDED", rev["estimate_id"], rev["revision_id"],
                     line["line_id"], line["si_id"],
                     after={"source": "SDW_IMPORT", "import_id": str(job["import_id"]), "row_no": r["row_no"],
                            # what the worksheet left blank and a person has still to choose on the line (gates.to_confirm)
                            **({"to_confirm": [f for f in TO_CONFIRM if f in blank]} if matched and set(blank) & set(TO_CONFIRM) else {})})

    db.execute("UPDATE estimate.import_job SET status = 'CONFIRMED' WHERE import_id = %s", (job["import_id"],))
    return created
