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

What changed in release 2.1.1 (PLAN.md §53.9 answer 15): EVERY LINE IS NAMED BY ITS SCOPE DETAILS. Release 2.0.0
named a row whose Scope Item cell held only the new-scope marker "NEW" "NEW" (the marker was stripped only when a
dash followed it), and 2.1.0 named it nothing; either way gate G1 held the estimate for a name the row had in another
column. The line's name is now the item without the marker, else the row's story, else its description, as the
worksheet gives them. The columns are recognised under the names worksheets use for them ("Item", "Complexity",
"Qty", "Story", "Scope Details", the application's own export's "Resolved Hours"), not only "Scope Item", "Level",
"Quantity" and a header with "hour" in it. A row that is not scope (a total or subtotal, or a row with no item, story
or description) is not imported, and the import's answer lists it (`rows_skipped`).
"""
import difflib
import hashlib
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from .. import storage
from ..complexity import DEFAULT_TIER, tier_from_cell, tier_label
from ..engine.normalise import canon, key as match_key
from ..db import get_db
from ..events import record_audit, record_event
from ..line_name import is_placeholder
from . import sdw_reader
from .gates import TO_CONFIRM, ordered
from ..identity import User, current_user
from ..importing import MAX_ROWS
from .estimates import _freeze_attribution, _next_line_no, _resolve, _revision_for

router = APIRouter(tags=["imports"])

# the same bounds the governed importer keeps (scope_item_import.MAX_BYTES,
# importing.MAX_ROWS): one request must not read an unbounded file into memory
# and then issue three statements per row against a 512 MiB container
MAX_BYTES = 5 * 1024 * 1024

# the worksheet's columns, rows and tables are read by `sdw_reader` (one table of the words headers use, every sheet,
# formulas of the simple forms evaluated, totals and headings recognised); the new-scope marker is the reader's too
item_name = sdw_reader.item_name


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


def _blanks(row: dict, matched: bool, roles: dict, named: str | None = None) -> list[str]:
    """What the worksheet row does not give, in the worksheet's own terms: `role` (blank, or not a
    library role; only an unmatched row needs one, a matched row's role is the library's), `level`,
    `quantity`, `hours` (blank or unreadable; a 0 is a number, PLAN.md §53.9 answer 17) and `name` (an unmatched row with no item name, story or description: an
    earlier release's import only; from 2.1.1 such a row is not imported)."""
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
    # `named`: the name the custom line was given from the row (`_name_of_row`); blank or a placeholder is no name
    if not matched and (not (named or "").strip() or is_placeholder(named)):
        blank.append("name")
    return blank


def _parse_sdw(data: bytes, platforms_known: set[str], library_names: frozenset = frozenset()):
    """The worksheet as the reader finds it (`sdw_reader`, PLAN.md §54): every sheet, the scope tables wherever they sit,
    each column by the field it names, each row classified. A file a person picked is a file a person can get wrong (a
    .csv renamed, a PDF, half a download): that is answered as 422 UNREADABLE_FILE, as the governed importer answers it."""
    try:
        reading = sdw_reader.read(data, platforms_known, max_rows=MAX_ROWS, library_names=library_names)
    except sdw_reader.NoSheets as exc:
        raise HTTPException(status_code=422, detail={
            "code": "UNREADABLE_FILE", "rule": "The workbook has no sheets."}) from exc
    except sdw_reader.TooManyRows as exc:
        raise HTTPException(status_code=422, detail={
            "code": "FILE_TOO_MANY_ROWS", "rule": f"The sheet has more than {MAX_ROWS} rows; split it."}) from exc
    except Exception as exc:  # noqa: BLE001 — openpyxl raises whatever the file made it raise
        raise HTTPException(status_code=422, detail={
            "code": "UNREADABLE_FILE",
            "rule": f"The file could not be read as a spreadsheet ({type(exc).__name__})."}) from exc
    if not reading.sheet_names:
        raise HTTPException(status_code=422, detail={
            "code": "SDW_NO_PLATFORM_HEADER",
            "rule": "No scope table was found: a header row naming a platform and a scope item, label or description."})
    return ", ".join(reading.sheet_names), reading.rows, [s for s in reading.skipped if s["reason"] != "header"], reading.columns


def _rules_params(db) -> dict | None:
    row = db.execute("SELECT params FROM estimate.calculation_rule_version WHERE is_active").fetchone()
    return row["params"] if row else None


def _platform_keys(params: dict | None, library) -> set[str]:
    """Every platform name a worksheet may use: the rule set's canonical names and aliases, and the library's platforms."""
    names = {it["platform_name"] for it in library.items}
    if params:
        names |= set(params["platforms"]["canonical"]) | set(params["platforms"]["aliases"])
    return {match_key(n) for n in names}


def _norm_name(text: str | None) -> str:
    """A library name as it is compared: case, spacing and the en and em dash do not matter."""
    return match_key((text or "").replace("–", "-").replace("—", "-"))


class _Library:
    """The published library, for matching a worksheet's rows: exact on the platform and the name, then near names, offered
    for the estimator to confirm and never decided here (PLAN.md §54.5). Deterministic: sorted, no randomness."""
    NEAR = 0.8                  # a name at least this similar to a library name (difflib ratio) is offered for confirmation

    def __init__(self, db):
        self.items = db.execute(
            """SELECT si_id, platform_name, template_name, level_1_hours, level_2_hours, level_3_hours FROM gsim.scope_item
                WHERE lifecycle_status = 'PUBLISHED' ORDER BY si_id""").fetchall()
        self.by_key: dict[tuple, list] = {}
        self.by_name: dict[str, list] = {}
        for it in self.items:
            self.by_key.setdefault((match_key(it["platform_name"]), _norm_name(it["template_name"])), []).append(it)
            self.by_name.setdefault(_norm_name(it["template_name"]), []).append(it)

    def match(self, platform: str, name: str, platform_known: bool):
        """(item, method, candidates). A name on its platform once is the item; twice, or only nearly, it is offered."""
        n = _norm_name(name)
        hits = self.by_key.get((match_key(platform), n), [])
        if len(hits) == 1:
            return hits[0], "PLATFORM_AND_NAME", []
        if len(hits) > 1:
            return None, "NONE", [h["si_id"] for h in hits]
        if not platform_known:
            named = self.by_name.get(n, [])
            if len(named) == 1:
                return named[0], "NAME_ONLY", []
        near = sorted(((difflib.SequenceMatcher(None, n, _norm_name(it["template_name"])).ratio(), it["si_id"]) for it in self.items
                       if match_key(it["platform_name"]) == match_key(platform)), key=lambda x: (-x[0], x[1]))
        return None, "NONE", [si for ratio, si in near if ratio >= self.NEAR][:3]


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
    params = _rules_params(db)
    library = _Library(db)
    known = _platform_keys(params, library)
    sheet_name, parsed, skipped, columns = _parse_sdw(data, known, frozenset(n for _p, n in library.by_key))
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
        # the platform as the rule set names it: an alias ("FSC", "Mule") is its canonical platform (PLAN.md §54.6)
        r["platform_canonical"] = canon(r["platform"], params) if params else (r["platform"] or "").strip()
        clean = "" if r["new"] else r["match_name"]
        hit, method, r["candidates"] = (None, "NONE", []) if not clean else library.match(
            r["platform_canonical"], clean, match_key(r["platform"] or "") in known)
        override = False
        tier, qty, hours = tier_from_cell(r["level"]), _quantity(r["qty"]), _hours(r["hours"])
        if hit:
            matched += 1
            # the worksheet's hours against the library's, when the row says enough to compare them
            # a blank Level or quantity beside a stated total is read as 2.0.0 read it, Medium and 1, the total kept
            # (PLAN.md §53.9 answer 16)
            if hours is not None:
                master = float(hit[f"level_{tier if tier is not None else DEFAULT_TIER}_hours"]) * (qty if qty is not None else 1)
                # zero is a number (PLAN.md §53.9 answer 17): a stated 0 is the worksheet's figure, as any other
                override = abs(master - hours) > 0.01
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
    # the description is not a column of estimate.import_row (the schema of record); the line made from the row keeps it
    created = _commit_rows(db, user, rev, full, rows, {n: r for n, r in enumerate(parsed, start=1)})
    line_nos = {l["line_id"]: l["line_no"] for l in db.execute(
        "SELECT line_id, line_no FROM estimate.estimate_line WHERE line_id = ANY(%s)", (created,)).fetchall()}
    out = get_import(job["import_id"], db, user)
    for entry, line_id, r in zip(out["rows"], created, parsed):
        entry["line_no"] = line_nos[line_id]
        # where the row sits, and the library items a near or ambiguous name is offered for confirmation (PLAN.md §54.5)
        entry["sheet"], entry["sheet_row"], entry["candidates"] = r["sheet"], r["sheet_row"], r["candidates"]
    out["incomplete_rows"] = [{"row_no": x["row_no"], "line_no": out["rows"][x["row_no"] - 1]["line_no"], "blank": x["blank"], "missing": x["missing"]}
                              for x in out["incomplete_rows"]]
    out["role_differences"] = [{**x, "line_no": out["rows"][x["row_no"] - 1]["line_no"]} for x in out["role_differences"]]
    record_audit(db, user.user_id, "IMPORT_SDW", "estimate.import_job", job["import_id"],
                 {"file": filename, "matched": matched, "unmatched": unmatched,
                  "lines_created": len(created), "incomplete": out["incomplete_count"], "rows_skipped": len(skipped)})
    # the rows that were not scope, by their row on the sheet: nothing is dropped without being said (release 2.1.1)
    # and every header of every scope table, with the field it was read as or none: nothing is read without being said
    return {**out, "lines_created": len(created), "rows_skipped": skipped, "columns": columns}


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
    names = _row_names(db, import_id)
    incomplete, role_differences = [], []
    for row in rows:
        tier = tier_from_cell(row["raw_level"])
        row["complexity"] = tier_label(tier) if tier is not None else None      # None: the worksheet gives no Level, and none is assumed
        row["blank"] = _blanks(row, bool(row["matched_si_id"]), roles, names.get(row["row_no"]))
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


def _row_names(db, import_id) -> dict:
    """The name each custom line made by this import was given from its row, by row number (`_name_of_row`). Read
    through the line's LINE_ADDED event, which names the row."""
    return {int(r["row_no"]): r["snap_template_name"] for r in db.execute(
        """SELECT e.after_value->>'row_no' AS row_no, l.snap_template_name
             FROM insight.estimate_event e JOIN estimate.estimate_line l ON l.line_id = e.line_id
            WHERE e.event_type = 'LINE_ADDED' AND e.after_value->>'import_id' = %s AND l.line_kind = 'CUSTOM'""",
        (str(import_id),)).fetchall()}


def _missing_of_row(blank: list[str], matched: bool, hours: float | None) -> list[str]:
    """What the line made from a row lacks, in the line's terms (gates.missing_fields)."""
    missing = []
    if "role" in blank:
        missing.append("role")
    # a blank hours cell is not zero (PLAN.md §53.9 answer 17): the line lists "hours" as information, holds 0 and never
    # blocks; a 0 is a number and lists nothing. A library row whose Level and quantity are stated takes the library's hours
    if "hours" in blank and not (matched and "level" not in blank and "quantity" not in blank):
        missing.append("hours")
    # the Level and quantity stay to be chosen on the line until a person sets them (gates.to_confirm): a library row's
    # Level or quantity, and a custom row's quantity beside a stated total
    missing += [f for f in TO_CONFIRM if f in blank and (matched or (f == "quantity" and hours is not None))]
    if "name" in blank:
        missing.append("name")
    return ordered(missing)


def _incomplete_reason(job, row, blank: list[str], custom: bool = False) -> str:
    """Why a line arrives with no hours: the worksheet row does not say how many it means. It begins with
    `line_name.BLANK_HOURS_REASON`, which is how the line lists "hours" as information while the cell stays unanswered."""
    lacks = " or ".join({"level": "Level", "quantity": "quantity", "hours": "readable hours"}[b] for b in blank if b in ("level", "quantity", "hours"))
    if custom:
        return (f"Incomplete worksheet row: '{job['file_name']}' row {row['row_no']} gives no readable hours, so the line holds 0 "
                f"until the hours are entered.")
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


def _library(db, si_id) -> dict:
    return db.execute("SELECT template_name, description FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone()


def _worksheet_label(label: str | None, template: str) -> str | None:
    """A library row's label, where it says something the library's name does not: kept in story_name, shown as the
    line's "Scope Item Label", the worksheet's own column name (an import writes no story: the owner, PLAN.md §54)."""
    label = (label or "").strip()
    return label if label and _norm_name(label) != _norm_name(template) else None


def _deal_text(assumptions: str | None, description: str | None, library_description: str | None = None) -> str | None:
    """A library line's deal assumptions from its worksheet row: the row's assumptions, then its description where it
    differs from the library's, said as such. The snapshot keeps the library's description."""
    parts = [(assumptions or "").strip()] if (assumptions or "").strip() else []
    d = (description or "").strip()
    if d and _norm_name(d) != _norm_name(library_description):
        parts.append(f"Scope Item Description: {d}")
    return "\n\n".join(parts) or None


def _name_of_row(r: dict, extra: dict) -> str:
    """A custom line's name from its row (PLAN.md §53.9 answers 15 and 17): the scope item label, else the item without
    the new-scope marker, else the description. Nothing is made up: a row with none of them keeps its
    item cell as written ("NEW"), which is reported as needing a name."""
    # (a story or requirement is never a name: the owner, "The story and requirements are not needed in the estimates")
    # the label, where the worksheet has one, is the name of every line it gives (the owner, for his worksheet's layout)
    candidates = ((extra.get("label") or "").strip(), item_name(r["raw_item"]), (extra.get("description") or "").strip())
    return next((x for x in candidates if x), (r["raw_item"] or "").strip())


def _commit_rows(db, user, rev, job, rows, extras: dict | None = None) -> list:
    """Turn the parsed worksheet into ordinary estimate lines.

    Nothing about these lines is special afterwards: the tier, the quantity, the
    assumptions and the hours are all editable exactly as a line added from the
    catalogue is. Where the worksheet's hours differ from the master's, that is
    recorded as an adjustment with the worksheet as its reason — not refused.
    """
    created = []
    roles = _library_roles(db)
    extras = extras or {}
    for r in rows:
        matched = bool(r["matched_si_id"])
        extra = extras.get(r["row_no"], {})
        description = (extra.get("description") or "").strip() or None
        name = _name_of_row(r, extra)
        blank = _blanks(r, matched, roles, name)
        # what the worksheet says, or None where it does not say it: nothing is assumed in its place
        level, qty, hours = tier_from_cell(r["raw_level"]), _quantity(r["raw_quantity"]), _hours(r["raw_hours"])
        # A BLANK QUANTITY BESIDE A STATED TOTAL (PLAN.md §53.9 answer 16, release 2.1.1). The changes affect the estimate
        # only through the numbers the rules produce, and nothing is assumed silently: the line keeps the worksheet's own
        # total as its hours (quantity 1, the per-unit base equal to the total, exactly as 2.0.0 stored it), and its
        # quantity is marked to confirm, which the checks list. Only a row with neither a quantity nor a total has no hours.
        # The same for a blank Level beside a stated total on a library row: the line holds the schema's Medium, as 2.0.0
        # stored it, the total is kept (an adjustment, the worksheet named as its reason, where it differs from the
        # library's Medium hours) and the Level is marked to confirm. Only a row with no stated total has no hours.
        per = qty if qty is not None else (1 if hours is not None else None)
        no_hours = per is None or hours is None
        # A library row with a blank hours cell but its Level and quantity stated takes the library's hours for them, as
        # 2.0.0 did (PLAN.md §53.9 answer 17): no adjustment. With the Level or the quantity blank as well, nothing says
        # which of the library's figures is meant, and the line carries 0 until they are chosen.
        library_hours = matched and hours is None and level is not None and qty is not None
        # the two columns the schema of record makes NOT NULL hold its own defaults when the worksheet is
        # silent; they decide nothing while the line carries no hours
        tier_column, qty_column = level or DEFAULT_TIER, per if per is not None else 1
        if matched:
            line = db.execute(
                """
                INSERT INTO estimate.estimate_line
                  (revision_id, line_no, line_kind, si_id,
                   snap_platform, snap_group, snap_template_name, snap_description, snap_assumptions,
                   snap_estimating_factor, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
                   snap_scoping_guidance, snap_scoping_questions, snap_source_row_hash,
                   selected_complexity, quantity, deal_assumptions, adjusted_hours, adjustment_reason, story_name, to_confirm)
                SELECT %(rev)s, %(line_no)s, 'GSIM', s.si_id,
                       s.platform_name, s.group_name, s.template_name, s.description, s.assumptions,
                       s.estimating_factor, s.role_name, s.level_1_hours, s.level_2_hours, s.level_3_hours,
                       s.scoping_guidance, s.scoping_questions, s.source_row_hash,
                       %(tier)s, %(qty)s, %(assumptions)s,
                       %(adjusted)s, %(reason)s, %(story)s, %(to_confirm)s
                  FROM gsim.scope_item s WHERE s.si_id = %(si)s AND s.lifecycle_status = 'PUBLISHED'
                RETURNING line_id, si_id
                """,
                {"rev": rev["revision_id"], "line_no": _next_line_no(db, rev["revision_id"]),
                 "si": r["matched_si_id"], "tier": tier_column, "qty": qty_column,
                 # NOTHING IS LOST, THE SNAPSHOT IS THE LIBRARY'S (the owner, PLAN.md §54.10): the row's assumptions and, where
                 # it differs from the library's, its description are the deal's (deal_assumptions)
                 "assumptions": _deal_text(r["raw_assumptions"], description, _library(db, r["matched_si_id"])["description"]),
                 # an incomplete row carries no hours: adjusted to 0, the reason naming what the row lacks
                 "adjusted": None if library_hours else 0 if no_hours else (hours if r["override_detected"] else None),
                 "reason": (None if library_hours else _incomplete_reason(job, r, blank) if no_hours
                            else (_provenance_reason(job, r) if r["override_detected"] else None)),
                 # and the row's label, where it differs from the library's name, is kept and shown as "Scope Item Label"
                 "story": _worksheet_label(extra.get("label"), _library(db, r["matched_si_id"])["template_name"]),
                 # the Level or quantity the worksheet left blank: still to be chosen on the line (migration 0027)
                 "to_confirm": [f for f in TO_CONFIRM if f in blank] or None},
            ).fetchone()
            _freeze_attribution(db, line["line_id"], line["si_id"])
        else:
            # THE LINE'S NAME IS THE ROW'S SCOPE DETAILS (release 2.1.1): the item, without the new-scope marker, else the
            # story, else the description, as the worksheet gives them. Release 2.0.0 named a row whose item cell held
            # only "NEW" "NEW". Nothing is made up: a row marked "NEW" with no story or description keeps the cell as
            # written, which gate G1 reports as needing a name; a row with none of the three is not imported (`_parse_sdw`)
            clean = name                     # 2.1.2: the scope item label before the story and the description
            # PER-UNIT BASE, FOR EVERY POSITIVE QUANTITY. The worksheet gives a
            # TOTAL; the line stores a per-unit tier and resolves to base × qty.
            # Dividing only when qty > 1 was right for whole numbers and silently
            # halved the scope for fractional ones: a row reading Quantity 0.5,
            # Total Hours 10 stored 10 as the per-unit base and resolved to 5
            # (PLAN.md §25). Without a Level, a quantity or readable hours there is
            # no per-unit figure to store, and none is made up: the line carries 0.
            base_hours = 0 if no_hours else hours / per
            line = db.execute(
                """
                INSERT INTO estimate.estimate_line
                  (revision_id, line_no, line_kind, si_id,
                   snap_platform, snap_group, snap_template_name, snap_description, snap_assumptions,
                   snap_estimating_factor, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
                   selected_complexity, quantity, deal_assumptions, story_name, to_confirm, adjusted_hours, adjustment_reason)
                VALUES (%(rev)s, %(line_no)s, 'CUSTOM', NULL,
                        %(platform)s, 'Custom', %(name)s, %(description)s, %(assumptions)s,
                        %(factor)s, %(role)s, %(h)s, %(h)s, %(h)s,
                        %(tier)s, %(qty)s, %(assumptions)s, %(story)s, %(to_confirm)s, %(adjusted)s, %(reason)s)
                RETURNING line_id, si_id
                """,
                {"rev": rev["revision_id"], "line_no": _next_line_no(db, rev["revision_id"]),
                 # the platform as the rule set names it (an alias is its canonical platform), else as written
                 "platform": extra.get("platform_canonical") or r["raw_platform"], "name": clean, "description": description, "assumptions": r["raw_assumptions"],
                 # a blank worksheet factor stays blank — the register never
                 # invents a value for a blank source field (QA 2026-08-28, F6)
                 "factor": r["raw_factor"] or None,
                 # the library's spelling of the worksheet's role, matched on the key; '' when none is chosen
                 "role": roles.get(match_key(r["raw_role"] or ""), ""),
                 "h": base_hours, "tier": tier_column, "qty": qty_column, "story": r["raw_story"],
                 # a blank hours cell: 0, adjusted, its reason naming the row, so the line lists "hours" as information
                 "adjusted": 0 if hours is None else None,
                 "reason": _incomplete_reason(job, r, blank, custom=True) if hours is None else None,
                 # the quantity the worksheet left blank beside a stated total: to confirm, as information
                 "to_confirm": ["quantity"] if "quantity" in blank and hours is not None else None},
            ).fetchone()
        # the line's offering resolution, frozen with it, as add-line does (PLAN.md §43):
        # an imported line used to fall into "Not resolved to an offering"
        _resolve(db, {"line_id": line["line_id"], "si_id": line["si_id"]})
        created.append(line["line_id"])
        record_event(db, user.user_id, "LINE_ADDED", rev["estimate_id"], rev["revision_id"],
                     line["line_id"], line["si_id"],
                     after={"source": "SDW_IMPORT", "import_id": str(job["import_id"]), "row_no": r["row_no"]})

    db.execute("UPDATE estimate.import_job SET status = 'CONFIRMED' WHERE import_id = %s", (job["import_id"],))
    return created
