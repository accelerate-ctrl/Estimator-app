"""Adding Scope Items in bulk: the pipeline behind a spreadsheet upload and the
connector's JSON rows (PLAN.md §19.4).

  read → automap → map → validate → commit as candidates

The same path as the single-item form, applied to many rows at once. Nothing
here writes gsim.scope_item: every valid row becomes a
govern.scope_item_candidate that WAITS FOR A PERSON, and publication stays a
reviewer's act through govern.publish_candidate() — identifiers minted by the
database, the snapshot hash, inheritance, classification and audit all from
the one function. SI_ID columns are recognised and ignored for that reason.

Blanks stay blank. An empty cell in Assumptions, Estimating Factor, Scoping
Guidance or Scoping Questions is stored NULL and reported as blank in the
source, never filled (CLAUDE.md).

The functions take the request's connection and write nothing until
commit_candidates(); read_table and automap touch no database at all, which is
what makes the automapper testable on messy headers without a row of data.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

import openpyxl

# the thirteen fields less SI_ID, in the workbook's order, plus the two
# columns the single-item form asks for and the workbook does not carry
FIELDS = (
    "platform_name", "group_name", "template_name", "description", "assumptions",
    "estimating_factor", "role_name", "level_1_hours", "level_2_hours", "level_3_hours",
    "scoping_guidance", "scoping_questions",
)
EXTRA_FIELDS = ("designation", "sub_capabilities")
REQUIRED = ("platform_name", "group_name", "template_name", "description", "role_name",
            "level_1_hours", "level_2_hours", "level_3_hours")
NULLABLE = ("assumptions", "estimating_factor", "scoping_guidance", "scoping_questions")
HOURS = ("level_1_hours", "level_2_hours", "level_3_hours")

# the workbook's own headers first (they map exactly), then the ways people
# write the same thing; every entry is normalised before comparison
SYNONYMS: dict[str, tuple[str, ...]] = {
    "platform_name": ("platform", "cloud", "product", "platform name"),
    "group_name": ("scope item group name", "scope item group", "group", "group name", "feature area", "module", "area"),
    "template_name": ("scope item template name", "scope item template", "template", "template name",
                      "scope item", "scope item name", "item", "item name", "title", "name"),
    "description": ("description", "detail", "details", "what", "scope"),
    "assumptions": ("assumptions", "assumption"),
    "estimating_factor": ("estimating factor", "factor", "unit", "unit label", "driver", "quantity driver",
                          "estimating basis"),
    "role_name": ("role", "resource", "resource type", "role name"),
    "level_1_hours": ("level 1 hours", "level 1", "l1 hours", "low hours", "low", "tier 1", "tier 1 hours",
                      "minimum hours", "min hours", "hours low", "hours l1"),
    "level_2_hours": ("level 2 hours", "level 2", "l2 hours", "medium hours", "medium", "moderate hours",
                      "moderate", "tier 2", "tier 2 hours", "typical hours", "mid hours", "hours medium", "hours l2"),
    "level_3_hours": ("level 3 hours", "level 3", "l3 hours", "high hours", "high", "tier 3", "tier 3 hours",
                      "maximum hours", "max hours", "hours high", "hours l3"),
    "scoping_guidance": ("scoping guidance", "guidance"),
    "scoping_questions": ("scoping questions", "questions", "scoping question"),
    "designation": ("designation", "type", "item type", "service activity", "build or service"),
    "sub_capabilities": ("sub capabilities", "sub capability", "subcapabilities", "sub caps", "subcaps",
                         "l2", "l2 ids", "capabilities", "capability ids", "sub capability ids"),
}
IGNORED_HEADERS = ("si id", "id", "identifier", "scope item id")

DESIGNATIONS = ("PLATFORM_BUILD", "SERVICE_ACTIVITY")
DESIGNATION_WORDS = {
    "PLATFORM_BUILD": ("platform build", "platform_build", "build", "platform", "pb"),
    "SERVICE_ACTIVITY": ("service activity", "service_activity", "service", "activity", "delivery", "sa"),
}

MAX_ROWS = 2000


def normalise(header) -> str:
    """Lower-case, punctuation to spaces, collapse spaces, drop the filler
    words that vary between people's sheets ("field", "column", "name")."""
    text = str(header or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    words = [w for w in text.split() if w not in ("field", "column", "col")]
    # "template name" keeps its meaning; a trailing "name" elsewhere is noise
    if len(words) > 1 and words[-1] == "name" and " ".join(words) not in ("template name", "group name", "role name",
                                                                             "platform name", "scope item name", "item name"):
        words = words[:-1]
    return " ".join(words)


_NORMALISED_SYNONYMS = {field: tuple(normalise(s) for s in syns) for field, syns in SYNONYMS.items()}


@dataclass
class Table:
    sheet_name: str | None
    header_row: int
    headers: list[str]
    rows: list[dict]          # one dict per data row, keyed by the source header, values as they were
    row_numbers: list[int]    # the source row number of each entry in rows (1-based, as the sheet shows it)


def _is_blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _looks_like_header(cells: list) -> int:
    """How many of the cells are recognisable headers."""
    hits = 0
    for c in cells:
        n = normalise(c)
        if not n:
            continue
        if n in IGNORED_HEADERS or any(n in syns for syns in _NORMALISED_SYNONYMS.values()):
            hits += 1
    return hits


def _pick_sheet(wb) -> str:
    names = wb.sheetnames
    for wanted in ("scope", "master", "items", "import"):
        for n in names:
            if wanted in n.lower():
                return n
    # else the first sheet with a recognisable header row within twenty rows
    for n in names:
        ws = wb[n]
        for row in ws.iter_rows(min_row=1, max_row=20, values_only=True):
            if _looks_like_header(list(row)) >= 4:
                return n
    return names[0]


def read_table(data: bytes, filename: str, sheet_name: str | None = None, header_row: int | None = None) -> Table:
    """Read an .xlsx/.xlsm or .csv into rows keyed by their source headers.
    The sheet is the one named like the master, else the first with a
    recognisable header row; the header row is the first row in the first
    twenty with at least four recognisable headers."""
    name = (filename or "").lower()
    if name.endswith(".csv") or name.endswith(".tsv") or name.endswith(".txt"):
        text = data.decode("utf-8-sig", errors="replace")
        dialect = csv.excel_tab if name.endswith(".tsv") else csv.excel
        grid = [list(r) for r in csv.reader(io.StringIO(text), dialect)]
        chosen = None
    else:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        chosen = sheet_name if sheet_name in wb.sheetnames else _pick_sheet(wb)
        ws = wb[chosen]
        grid = [list(r) for r in ws.iter_rows(values_only=True)]
    if not grid:
        raise ValueError("The file has no rows.")
    if header_row is None:
        header_row = 0
        best = -1
        for i, row in enumerate(grid[:20]):
            hits = _looks_like_header(row)
            if hits > best:
                best, header_row = hits, i
            if hits >= 4:
                break
        if best < 2:
            raise ValueError("No header row found: the first twenty rows carry fewer than two recognisable column names.")
        header_row += 1   # 1-based, as the sheet shows it
    headers_raw = grid[header_row - 1]
    headers: list[str] = []
    for i, h in enumerate(headers_raw):
        label = str(h).strip() if not _is_blank(h) else ""
        headers.append(label or f"column {i + 1}")
    rows, numbers = [], []
    for offset, row in enumerate(grid[header_row:], start=header_row + 1):
        cells = list(row) + [None] * (len(headers) - len(row))
        if all(_is_blank(c) for c in cells[:len(headers)]):
            continue
        rows.append({headers[i]: cells[i] for i in range(len(headers)) if headers[i]})
        numbers.append(offset)
        if len(rows) > MAX_ROWS:
            raise ValueError(f"The file has more than {MAX_ROWS} rows; split it.")
    return Table(sheet_name=chosen, header_row=header_row, headers=[h for h in headers if h], rows=rows, row_numbers=numbers)


@dataclass
class Mapping:
    column_map: dict[str, str]                 # field -> source header
    unmapped: list[str]                        # source headers nothing claimed
    ignored: list[str]                         # SI_ID and the like
    reasons: dict[str, dict] = field(default_factory=dict)   # field -> {column, via}
    ambiguous: dict[str, list[str]] = field(default_factory=dict)  # field -> the headers that competed


def automap(headers: list[str]) -> Mapping:
    """Headers to fields by normalised name and the synonym table. A header
    maps to at most one field; a field with two competing headers is left
    unmapped and both are named — never guessed. Exact matches beat synonyms."""
    claimed: dict[str, str] = {}
    reasons: dict[str, dict] = {}
    ambiguous: dict[str, list[str]] = {}
    ignored: list[str] = []
    taken: set[str] = set()
    norm = {h: normalise(h) for h in headers}
    for h, n in norm.items():
        if n in IGNORED_HEADERS:
            ignored.append(h)
            taken.add(h)
    # pass 1: exact synonym matches, most specific field first (longer synonym lists later)
    for f in FIELDS + EXTRA_FIELDS:
        matches = [h for h, n in norm.items() if h not in taken and n in _NORMALISED_SYNONYMS[f]]
        if len(matches) == 1:
            claimed[f] = matches[0]
            taken.add(matches[0])
            reasons[f] = {"column": matches[0], "via": "exact" if norm[matches[0]] == normalise(SYNONYMS[f][0]) else "synonym"}
        elif len(matches) > 1:
            # prefer the workbook's own header, then the shortest
            exact = [h for h in matches if norm[h] == normalise(SYNONYMS[f][0])]
            if len(exact) == 1:
                claimed[f] = exact[0]
                taken.add(exact[0])
                reasons[f] = {"column": exact[0], "via": "exact"}
            else:
                ambiguous[f] = matches
    # pass 2: a header that CONTAINS a synonym as a whole phrase ("Hours (Low)")
    for f in FIELDS + EXTRA_FIELDS:
        if f in claimed or f in ambiguous:
            continue
        matches = []
        for h, n in norm.items():
            if h in taken:
                continue
            for s in _NORMALISED_SYNONYMS[f]:
                if len(s) >= 4 and re.search(rf"(^|\s){re.escape(s)}(\s|$)", n):
                    matches.append(h)
                    break
        if len(matches) == 1:
            claimed[f] = matches[0]
            taken.add(matches[0])
            reasons[f] = {"column": matches[0], "via": "contains"}
        elif len(matches) > 1:
            ambiguous[f] = matches
    unmapped = [h for h in headers if h not in taken]
    return Mapping(column_map=claimed, unmapped=unmapped, ignored=ignored, reasons=reasons, ambiguous=ambiguous)


def _text(v) -> str | None:
    if _is_blank(v):
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _hours(v):
    """A number of hours from a cell: 8, 8.0, "8", "8 h", "8.5 hrs". None when
    blank; a ValueError when it is not a number."""
    if _is_blank(v):
        return None
    if isinstance(v, (int, float, Decimal)):
        return Decimal(str(v))
    text = str(v).strip().lower()
    text = re.sub(r"\s*(hours|hour|hrs|hr|h)$", "", text).replace(",", "")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"'{v}' is not a number of hours") from exc


def _designation(v) -> str | None:
    text = normalise(v)
    if not text:
        return None
    for code, words in DESIGNATION_WORDS.items():
        if text in (normalise(w) for w in words):
            return code
    return str(v).strip().upper()


def _sub_caps(v) -> list[str]:
    if _is_blank(v):
        return []
    return [s.strip() for s in re.split(r"[,;\n|]+", str(v)) if s.strip()]


def map_row(raw: dict, column_map: dict[str, str]) -> tuple[dict, list[dict]]:
    """The thirteen fields (less SI_ID) plus designation and sub-capabilities
    from one source row, with the issues reading them raised."""
    issues: list[dict] = []
    mapped: dict = {}
    for f in FIELDS + EXTRA_FIELDS:
        col = column_map.get(f)
        v = raw.get(col) if col else None
        if f in HOURS:
            try:
                mapped[f] = _hours(v)
            except ValueError as exc:
                mapped[f] = None
                issues.append({"code": "NOT_A_NUMBER", "field": f, "message": str(exc)})
        elif f == "designation":
            mapped[f] = _designation(v)
        elif f == "sub_capabilities":
            mapped[f] = _sub_caps(v)
        else:
            mapped[f] = _text(v)
    return mapped, issues


class Vocabulary:
    """What the database says exists, read once per validation pass."""

    def __init__(self, db):
        self.platforms = {r["platform_name"].lower(): r["platform_name"]
                          for r in db.execute("SELECT platform_name FROM gsim.platform").fetchall()}
        self.roles = {r["role_name"].lower(): r["role_name"]
                      for r in db.execute("SELECT role_name FROM gsim.role").fetchall()}
        self.factors = {r["factor_text"].lower(): r["factor_text"]
                        for r in db.execute("SELECT factor_text FROM gsim.estimating_factor").fetchall()}
        self.natural_keys = {(r["platform_name"].lower(), r["group_name"].lower(), r["template_name"].lower()): r["si_id"]
                             for r in db.execute("SELECT si_id, platform_name, group_name, template_name FROM gsim.scope_item").fetchall()}
        self.template_names = {}
        for r in db.execute("SELECT si_id, template_name FROM gsim.scope_item ORDER BY si_id").fetchall():
            self.template_names.setdefault(r["template_name"].lower(), r["si_id"])
        self.candidate_keys = {(r["platform_name"].lower(), r["group_name"].lower(), r["template_name"].lower()): str(r["candidate_id"])
                               for r in db.execute("SELECT candidate_id, platform_name, group_name, template_name FROM govern.scope_item_candidate WHERE status IN ('SUBMITTED','IN_REVIEW','APPROVED')").fetchall()}
        self.groups = {(r["platform_name"].lower(), r["group_name"].lower()): r["group_name"]
                       for r in db.execute("SELECT platform_name, group_name FROM gsim.scope_item_group").fetchall()}
        self._legal: dict[tuple[str, str], set[str]] = {}
        self._db = db
        self._rel = db.execute("SELECT release_id FROM capref.capability_release WHERE is_current").fetchone()["release_id"]

    def legal_sub_caps(self, platform: str, group: str) -> set[str]:
        """The sub-capabilities an item under (Platform, Group) may bind to —
        the Group's bridge where it has one, else the Platform's approved L3s;
        the same rule candidates._record_bindings enforces on the form."""
        key = (platform, group)
        if key in self._legal:
            return self._legal[key]
        db, rel = self._db, self._rel
        scoped = db.execute(
            "SELECT count(*) AS n FROM mapping.group_l4_link WHERE platform_name = %s AND group_name = %s AND release_id = %s",
            (platform, group, rel),
        ).fetchone()["n"]
        if scoped:
            rows = db.execute(
                """SELECT DISTINCT l4.sub_cap_id FROM mapping.group_l4_link g
                     JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
                    WHERE g.platform_name = %s AND g.group_name = %s AND g.release_id = %s""",
                (platform, group, rel)).fetchall()
        else:
            rows = db.execute(
                """SELECT DISTINCT x.sub_cap_id FROM capref.l2_l3_link x
                     JOIN mapping.platform_l3_link b ON b.release_id = x.release_id AND b.l3_id = x.l3_id
                      AND b.platform_name = %s AND b.mapping_status = 'APPROVED'
                    WHERE x.release_id = %s""",
                (platform, rel)).fetchall()
        self._legal[key] = {r["sub_cap_id"] for r in rows}
        return self._legal[key]


def validate_rows(db, mapped_rows: list[tuple[int, dict, list[dict]]], designation_default: str = "PLATFORM_BUILD"):
    """Every row the way the single-item form is checked, plus what only a
    batch can see: duplicates inside the file. Returns
    [(row_no, mapped, issues, status)] with status VALID / INVALID / DUPLICATE."""
    vocab = Vocabulary(db)
    seen_in_file: dict[tuple, int] = {}
    out = []
    for row_no, mapped, read_issues in mapped_rows:
        issues = list(read_issues)
        m = dict(mapped)
        # normalise what the database knows under its own casing
        for f, table in (("platform_name", vocab.platforms), ("role_name", vocab.roles)):
            v = m.get(f)
            if v and v.lower() in table and table[v.lower()] != v:
                issues.append({"code": "NORMALISED", "field": f, "message": f"'{v}' read as '{table[v.lower()]}'"})
                m[f] = table[v.lower()]
        for f in REQUIRED:
            if m.get(f) is None:
                issues.append({"code": "REQUIRED", "field": f, "message": "required and blank"})
        if m.get("platform_name") and m["platform_name"].lower() not in vocab.platforms:
            issues.append({"code": "UNKNOWN_PLATFORM", "field": "platform_name",
                           "message": f"'{m['platform_name']}' is not one of the GSIM Platforms; adding a Platform is a governance decision"})
        if m.get("role_name") and m["role_name"].lower() not in vocab.roles:
            issues.append({"code": "UNKNOWN_ROLE", "field": "role_name",
                           "message": f"'{m['role_name']}' is not one of the GSIM Roles"})
        h = [m.get(x) for x in HOURS]
        if all(v is not None for v in h):
            if any(v < 0 for v in h):
                issues.append({"code": "NEGATIVE_HOURS", "field": "level_1_hours", "message": "hours are never negative"})
            elif not (h[0] <= h[1] <= h[2]):
                issues.append({"code": "HOURS_NOT_MONOTONIC", "field": "level_2_hours",
                               "message": "Level 1 ≤ Level 2 ≤ Level 3 hours is the master's rule"})
        d = m.get("designation") or designation_default
        if d not in DESIGNATIONS:
            issues.append({"code": "UNKNOWN_DESIGNATION", "field": "designation",
                           "message": f"'{m.get('designation')}' is neither platform build nor service activity"})
        m["designation"] = d if d in DESIGNATIONS else designation_default
        subs = m.get("sub_capabilities") or []
        if d == "SERVICE_ACTIVITY" and subs:
            issues.append({"code": "SERVICE_ACTIVITY_BINDS_NOTHING", "field": "sub_capabilities",
                           "message": "a service activity carries no capability binding"})
        elif subs and m.get("platform_name") and m["platform_name"].lower() in vocab.platforms and m.get("group_name"):
            legal = vocab.legal_sub_caps(m["platform_name"], m["group_name"])
            outside = [s for s in subs if s not in legal]
            if outside:
                issues.append({"code": "BINDING_OUTSIDE_LEGAL_SET", "field": "sub_capabilities",
                               "message": f"{', '.join(outside)} is not legal for {m['platform_name']} / {m['group_name']}"})
            if len(subs) > 6:
                issues.append({"code": "TOO_MANY_BINDINGS", "field": "sub_capabilities", "message": "at most six sub-capabilities"})
        if m.get("estimating_factor") and m["estimating_factor"].lower() not in vocab.factors:
            issues.append({"code": "NEW_FACTOR", "field": "estimating_factor",
                           "message": f"'{m['estimating_factor']}' is not in the vocabulary yet; publication adds it"})
        for f in NULLABLE:
            if m.get(f) is None:
                issues.append({"code": "BLANK", "field": f, "message": "blank in the source; stays blank"})
        key = None
        status = "VALID"
        if m.get("platform_name") and m.get("group_name") and m.get("template_name"):
            key = (m["platform_name"].lower(), m["group_name"].lower(), m["template_name"].lower())
            if key in vocab.natural_keys:
                issues.append({"code": "DUPLICATE_OF_MASTER", "field": "template_name",
                               "message": f"already in the master as {vocab.natural_keys[key]}"})
                status = "DUPLICATE"
            elif key in vocab.candidate_keys:
                issues.append({"code": "DUPLICATE_OF_CANDIDATE", "field": "template_name",
                               "message": "already proposed and awaiting review"})
                status = "DUPLICATE"
            elif key in seen_in_file:
                issues.append({"code": "DUPLICATE_IN_FILE", "field": "template_name",
                               "message": f"same Platform, Group and name as row {seen_in_file[key]}"})
                status = "DUPLICATE"
            else:
                seen_in_file[key] = row_no
                similar = vocab.template_names.get(m["template_name"].lower())
                if similar:
                    issues.append({"code": "SIMILAR_NAME", "field": "template_name",
                                   "message": f"{similar} has the same name under another Platform or Group"})
                if (m["platform_name"].lower(), m["group_name"].lower()) not in vocab.groups:
                    issues.append({"code": "NEW_GROUP", "field": "group_name",
                                   "message": "a new Group for this Platform; its bridge is proposed on publication"})
        blocking = {"REQUIRED", "UNKNOWN_PLATFORM", "UNKNOWN_ROLE", "NOT_A_NUMBER", "NEGATIVE_HOURS",
                    "HOURS_NOT_MONOTONIC", "UNKNOWN_DESIGNATION", "SERVICE_ACTIVITY_BINDS_NOTHING",
                    "BINDING_OUTSIDE_LEGAL_SET", "TOO_MANY_BINDINGS"}
        if status == "VALID" and any(i["code"] in blocking for i in issues):
            status = "INVALID"
        out.append((row_no, m, issues, status))
    return out


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def template_workbook() -> bytes:
    """An .xlsx with the workbook's own headers, the two extra columns, and two
    example rows — one platform build with bindings, one service activity."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Scope_Items_Import"
    headers = ["Platform", "Scope Item Group Name", "Scope Item Template Name", "Description", "Assumptions",
               "Estimating Factor", "Role", "Level 1 Hours", "Level 2 Hours", "Level 3 Hours",
               "Scoping Guidance", "Scoping Questions", "Designation", "Sub-capabilities"]
    ws.append(headers)
    ws.append(["Data Cloud", "Identity Resolution", "Identity Resolution Ruleset - Example",
               "Configure an example identity resolution ruleset.", "", "Fixed Estimate", "Consultant",
               8, 16, 40, "", "", "Platform build", "P4C1.4.2"])
    ws.append(["Change Management", "Change Management", "Adoption workshop - Example",
               "Run an adoption workshop for the client's team.", "Client provides the venue", "Per workshop",
               "Consultant", 4, 4, 4, "", "How many sites?", "Service activity", ""])
    for col, width in zip("ABCDEFGHIJKLMN", (16, 24, 36, 48, 28, 18, 14, 14, 14, 14, 28, 28, 16, 24)):
        ws.column_dimensions[col].width = width
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
