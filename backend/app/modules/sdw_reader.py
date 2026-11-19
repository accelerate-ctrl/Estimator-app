"""The Scope Definition Worksheet reader (release 2.1.2 for the owner's layout, family A of QA's corpus; PLAN.md §53.9
answer 17 and §54).

A worksheet is read as a grid, every sheet and every cell, and nothing is read by position:

    read(data, platforms_known) -> Reading(sheet_names, rows, skipped, columns)

1. THE GRID. Values as the file stores them; a formula with no stored value (a file written by a tool that does not
   calculate) is evaluated when it is one of the simple forms a worksheet uses: `=IF(K2="","",K2*12)`, `=K2*12`,
   `=12*K2`, `=SUM(L3:L9)`, a plain reference. Anything else stays blank: nothing is guessed. Merged ranges carry their
   anchor's value. Trailing rows that hold nothing (or only a formula of a blank) are blank rows.
2. THE TABLES. A header row is one whose cells name at least four of the fields below; a header written on two rows
   (a group over its parts, often merged) is read as one, the upper and lower words joined. A table runs from its header
   to the next header or the end of its sheet. A table is scope when it has a platform column and an item, label or
   description column; any other table (a rate card, a summary) is listed as not a scope table.
3. THE COLUMNS. Each header is matched to one field by its words (`FIELDS`, one table, in preference order, a field
   taking the first column that names it). The platform column is confirmed by its content: most of its values must be
   platforms of the rule set or the library, else the column whose values are is taken.
4. THE ROWS. A row is blank, a section or heading (text, but no platform and no item and no hours), a total (a label
   that reads as a total, or hours that are a SUM), or scope: an item, a label or a description beside a platform, a
   role or hours. Every row that is not scope is listed with its reason; nothing is filled.

THE ESTIMATE TAKES THE CORE FIELDS ONLY (the owner, 2026-11-19: "The story and requirements are not needed in the
estimates, the others are"): platform, scope item, scope item label (the name), description (the item's own),
assumptions, role, Level, estimating factor, hours, quantity. A grouping column (Requirement ID and Name, Story ID and
Name, Epic, Feature) and any other column outside the core (Boundary #, a library group, an owner) is recognised, so it
is never taken for a name or a description, and is not written to the line; the readout says so. Same file in, same
result out: no randomness, no clock.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter

from ..engine.normalise import key

# THE FIELDS AND THE WORDS A HEADER USES FOR THEM: one table. Compared on `words()` (lower case, punctuation as spaces,
# spaces collapsed); a field's first name that a header equals wins, then a header that starts with a name. A header
# that names no field is "not used" and listed.
FIELDS: dict[str, tuple[str, ...]] = {
    "platform": ("platform", "product", "cloud", "plat"),
    "item": ("scope item", "scope item template", "template", "scope item name", "template name", "library item", "item",
             "deliverable"),
    "label": ("scope item label", "item label", "label", "scope label"),
    # the library's grouping of a scope item: read, and not a field of the line
    "group": ("group", "scope item group", "scope item group name", "group name", "scope group"),
    "description": ("scope item description", "item description", "description", "scope description", "scope details",
                    "details"),
    "assumptions": ("assumptions", "assumption", "assump", "notes", "deal assumptions", "scope assumptions"),
    "role": ("role", "resource", "resource role", "staffing role"),
    "level": ("level", "complexity", "lvl", "tier"),
    "factor": ("estimating factor", "factor"),
    "qty": ("quantity", "qty", "units", "number of units", "no of units", "unit count"),
    "hours": ("total hours", "hours total", "hours", "est hours", "estimated hours", "effort hrs", "effort hours", "effort",
              "hrs", "build hours", "resolved hours", "total est hours", "total estimated hours", "total effort"),
    "unit_hours": ("hours per unit", "per unit hours", "unit hours", "hours each", "hours unit", "hrs unit", "hours per item"),
    "new_flag": ("new", "is new", "new scope", "new item"),
    "group_id": ("requirement id", "req", "req id", "requirement", "requirement no", "story id", "epic id", "feature id",
                 "user story id"),
    "group_name": ("requirement name", "req title", "requirement title", "story name", "story", "user story", "epic",
                   "epic name", "feature", "feature name", "area", "phase", "workstream", "work stream"),
    "boundary": ("boundary", "boundaries", "boundary no"),
}
NEW_FLAG_YES = ("y", "yes", "true", "x", "1", "new")
# the fields the estimate takes; every other recognised column is read and not used
CORE = ("platform", "item", "label", "description", "assumptions", "role", "level", "factor", "qty", "hours", "unit_hours",
        "new_flag")
# where each core value lands on a line (PLAN.md §54.10), for the readout: custom line, library line
LANDS_IN = {
    "platform": "the line's platform (the rule set's name); a library line's is the library's",
    "item": "matched to the library; a custom line's name when there is no label",
    "label": "a custom line's name; a library line's Scope Item Label (story_name) where it differs from the library's name",
    "description": "a custom line's description; a library line's deal assumptions where it differs from the library's",
    "assumptions": "the line's assumptions (a custom line's own, a library line's deal assumptions)",
    "role": "a custom line's role; a library line keeps the library's",
    "level": "the line's Level", "factor": "a custom line's estimating factor; a library line keeps the library's",
    "qty": "the line's quantity", "hours": "the line's hours (a library line's adjusted hours where they differ)",
    "unit_hours": "the line's hours, times the quantity", "new_flag": "marks a custom item",
}
# the field names the readout uses
PUBLIC = {"item": "scope_item", "factor": "estimating_factor", "qty": "quantity", "unit_hours": "hours_per_unit"}
_OTHER = {"group_id": "grouping", "group_name": "grouping", "boundary": "a sizing note", "group": "the library's group"}


def _reading_of(f: str | None, header: str) -> str:
    """How a column was read, in the readout's words."""
    if f in CORE:
        return f"used: {PUBLIC.get(f, f)}"
    if f in _OTHER:
        return f"recognised, not used in the estimate ({_OTHER[f]}: {header})"
    return "not recognised, not used"
TOTAL_TEXT = re.compile(r"^\s*(grand\s+)?(sub\s*-?\s*)?totals?\b", re.IGNORECASE)
NEW_MARKER = re.compile(r"^new\s*[–:-]\s*", re.IGNORECASE)
_REF = r"\$?([A-Z]{1,3})\$?(\d+)"


def words(text) -> str:
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text or "").lower()).split())


def norm_name(text: str | None) -> str:
    """A library name as it is compared: case, spacing and the en and em dash do not matter."""
    return key((text or "").replace("–", "-").replace("—", "-"))


def item_name(item: str | None) -> str:
    """The item cell without the new-scope marker; a cell that is only the marker names nothing."""
    text = NEW_MARKER.sub("", (item or "").strip()).strip()
    return "" if text.lower() == "new" else text


class NoSheets(Exception):
    """A workbook with no sheet at all."""


class TooManyRows(Exception):
    """A sheet longer than the import reads (importing.MAX_ROWS)."""


@dataclass
class Reading:
    sheet_names: list[str]
    rows: list[dict] = field(default_factory=list)       # scope rows, in sheet and row order
    skipped: list[dict] = field(default_factory=list)
    columns: list[dict] = field(default_factory=list)    # every header of every scope table, with its field or None


# ---- 1. the grid ---------------------------------------------------------------------------------------------------

class _Grid:
    def __init__(self, ws_values, ws_formulas):
        self.title = ws_values.title
        self.values, self.formulas = {}, {}
        for row in ws_values.iter_rows():
            for c in row:
                if c.value is not None:
                    self.values[(c.row, c.column)] = c.value
        for row in ws_formulas.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    self.formulas[(c.row, c.column)] = c.value
        for rng in ws_formulas.merged_cells.ranges:
            anchor = self.values.get((rng.min_row, rng.min_col))
            for r in range(rng.min_row, rng.max_row + 1):
                for col in range(rng.min_col, rng.max_col + 1):
                    if (r, col) != (rng.min_row, rng.min_col) and anchor is not None:
                        self.values.setdefault((r, col), anchor)
        cells = set(self.values) | set(self.formulas)
        self.max_row = max((r for r, _ in cells), default=0)
        self.max_col = max((c for _, c in cells), default=0)
        self._busy = set()

    def get(self, r, c):
        """The cell's value: the stored one, else the simple formula evaluated, else None. '' counts as blank."""
        v = self.values.get((r, c))
        if v is None and (r, c) in self.formulas and (r, c) not in self._busy:
            self._busy.add((r, c))
            try:
                v = self._evaluate(self.formulas[(r, c)])
            finally:
                self._busy.discard((r, c))
        if isinstance(v, str) and not v.strip():
            return None
        return v

    def text(self, r, c) -> str:
        v = self.get(r, c)
        if v is None:
            return ""
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return str(v).strip()

    def _ref(self, col, row):
        return self.get(int(row), column_index_from_string(col))

    def _evaluate(self, f: str):
        f = f.replace(" ", "")
        m = re.fullmatch(rf'=IF\({_REF}="","",{_REF}\*([0-9.]+)\)', f, re.IGNORECASE)
        if m:
            ref = self._ref(m.group(1), m.group(2))
            if ref is None or (isinstance(ref, str) and not ref.strip()):
                return ""
            num = _number(self._ref(m.group(3), m.group(4)))
            return None if num is None else num * float(m.group(5))
        m = re.fullmatch(rf"={_REF}\*([0-9.]+)", f, re.IGNORECASE) or re.fullmatch(rf"=([0-9.]+)\*{_REF}", f, re.IGNORECASE)
        if m:
            g = m.groups()
            col, row, n = (g[0], g[1], g[2]) if not g[0][0].isdigit() else (g[1], g[2], g[0])
            num = _number(self._ref(col, row))
            return None if num is None else num * float(n)
        m = re.fullmatch(rf"=SUM\({_REF}:{_REF}\)", f, re.IGNORECASE)
        if m:
            c1, r1, c2, r2 = m.groups()
            total = 0.0
            for r in range(int(r1), int(r2) + 1):
                for c in range(column_index_from_string(c1), column_index_from_string(c2) + 1):
                    total += _number(self.get(r, c)) or 0.0
            return total
        m = re.fullmatch(rf"={_REF}", f, re.IGNORECASE)
        if m:
            return self._ref(m.group(1), m.group(2))
        return None


LEVEL_LETTERS = {"l": "Low", "m": "Medium", "h": "High"}
_HOURS_TEXT = re.compile(r"^\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(h|hr|hrs|hour|hours)?\.?\s*$", re.IGNORECASE)


def _level_text(text: str) -> str:
    """A Level as the worksheet writes it, letters included (L, M, H) and in any case; the tier is read from it later."""
    t = (text or "").strip()
    return LEVEL_LETTERS.get(t.lower(), t)


def _hours_value(v):
    """Hours as a number: a number, or text a person types for one ("16 h", "12 hrs", "1,200"); else None."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = _HOURS_TEXT.match(str(v))
    return float(m.group(1).replace(",", "") + (m.group(2) or "")) if m else None


def _number(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except ValueError:
        return None


# ---- 2 and 3. the tables and their columns --------------------------------------------------------------------------

def _field_of(header: str) -> str | None:
    w = words(header)
    if not w:
        return None
    for f, names in FIELDS.items():
        if w in names:
            return f
    for f, names in FIELDS.items():
        if any(w.startswith(n + " ") for n in names):
            return f
    return None


def _header_fields(grid: _Grid, r: int) -> dict[int, str]:
    return {c: f for c in range(1, grid.max_col + 1) if (f := _field_of(grid.text(r, c)))}


def _is_platform(text: str, platforms_known: set[str]) -> bool:
    return bool(text) and key(text) in platforms_known


def _find_header(grid: _Grid, start: int, platforms_known: set[str]):
    """The next header at or after `start`: (first row, last row, {column: header text})."""
    for r in range(start, grid.max_row + 1):
        hits = _header_fields(grid, r)
        if len(set(hits.values())) < 4 or any(_is_platform(grid.text(r, c), platforms_known) for c in range(1, grid.max_col + 1)):
            continue
        headers = {c: grid.text(r, c) for c in range(1, grid.max_col + 1) if grid.text(r, c)}
        last = r
        # a second header row: text only, no platform, no number, and its words add to the row above
        nxt = r + 1
        below = {c: grid.text(nxt, c) for c in range(1, grid.max_col + 1) if grid.text(nxt, c)}
        if below and not any(_is_platform(t, platforms_known) for t in below.values()) \
                and not any(_number(grid.get(nxt, c)) is not None for c in below):
            joined = {}
            for c in sorted(set(headers) | set(below)):
                top, bottom = headers.get(c, ""), below.get(c, "")
                joined[c] = top if top == bottom or not bottom else (f"{top} {bottom}".strip())
            if len(set(f for c, h in joined.items() if (f := _field_of(h)))) >= len(set(hits.values())):
                headers, last = joined, nxt
        return r, last, headers
    return None


def _assign(headers: dict[int, str]) -> dict[str, int]:
    """Each field to the first column (left to right) whose header names it best: an exact name before a prefix."""
    taken: dict[str, int] = {}
    for c in sorted(headers):
        f = _field_of(headers[c])
        if f and f not in taken:
            taken[f] = c
    return taken


# ---- 4. the rows ----------------------------------------------------------------------------------------------------

def read(data: bytes, platforms_known: set[str], max_rows: int | None = None, library_names: frozenset = frozenset()) -> Reading:
    """`platforms_known`: the keys of every platform name the rule set and the library know (canonical and aliases).
    `library_names`: the library's template names as `norm_name` gives them, the evidence for an item column whose
    header names none of the fields ("Integration", "Workstream item")."""
    wv = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    wf = openpyxl.load_workbook(io.BytesIO(data), data_only=False)
    try:
        if not list(getattr(wv, "sheetnames", [])):
            raise NoSheets()
        if max_rows is not None and any(ws.max_row > max_rows + 1 for ws in wf.worksheets):
            raise TooManyRows()
        grids = [_Grid(wv[name], wf[name]) for name in wv.sheetnames]
    finally:
        wv.close()
        wf.close()
    reading = Reading(sheet_names=[])
    for g in grids:
        start = 1
        while (found := _find_header(g, start, platforms_known)) is not None:
            first, last, headers = found
            cols = _assign(headers)
            nxt = _find_header(g, last + 1, platforms_known)
            end = (nxt[0] - 1) if nxt else g.max_row
            # the platform column, confirmed by its content
            plat = cols.get("platform")
            body = range(last + 1, end + 1)

            def share(c):
                vals = [g.text(r, c) for r in body if g.text(r, c)]
                return sum(_is_platform(v, platforms_known) for v in vals) / len(vals) if vals else 0.0
            if plat is None or share(plat) < 0.5:
                best = max(range(1, g.max_col + 1), key=lambda c: (share(c), -c), default=None)
                plat = best if best is not None and share(best) >= 0.5 else plat
                if plat is not None:
                    cols["platform"] = plat
            # an item column known by its content when its header names no field: most of its values are library names or
            # carry the new-scope marker
            if not any(f in cols for f in ("item", "label", "description")):
                def item_share(c):
                    vals = [g.text(r, c) for r in body if g.text(r, c)]
                    hits = sum(norm_name(v) in library_names or (bool(v) and not item_name(v)) or bool(NEW_MARKER.match(v)) for v in vals)
                    return hits / len(vals) if vals else 0.0
                free = [c for c in sorted(headers) if c not in cols.values()]
                best = max(free, key=lambda c: (item_share(c), -c), default=None)
                if best is not None and item_share(best) >= 0.5:
                    cols["item"] = best
            scope = "platform" in cols and any(f in cols for f in ("item", "label", "description"))
            for r in range(first, last + 1):
                reading.skipped.append({"sheet": g.title, "sheet_row": r, "reason": "header"})
            if scope:
                if g.title not in reading.sheet_names:
                    reading.sheet_names.append(g.title)
                for c in sorted(headers):
                    # the field the column was assigned, else the one its header names (a second grouping column, say)
                    f = next((f for f, i in cols.items() if i == c), None) or (None if _field_of(headers[c]) in CORE else _field_of(headers[c]))
                    reading.columns.append({"sheet": g.title, "table_header_row": first, "column": get_column_letter(c), "header": headers[c],
                                            "field": PUBLIC.get(f, f) if f in CORE else "not used",
                                            **({} if f in CORE else {"kind": "grouping" if f in ("group_id", "group_name") else "other"}),
                                            "reading": _reading_of(f, headers[c]), "lands_in": LANDS_IN.get(f) if f in CORE else None})
                _rows(g, cols, body, reading)
            else:
                for r in body:
                    if any(g.text(r, c) for c in range(1, g.max_col + 1)):
                        reading.skipped.append({"sheet": g.title, "sheet_row": r, "reason": "not a scope table"})
            start = end + 1
    return reading


def _rows(g: _Grid, cols: dict[str, int], body, reading: Reading):
    def t(r, f):
        return g.text(r, cols[f]) if f in cols else ""

    for r in body:
        cells = [g.text(r, c) for c in range(1, g.max_col + 1)]
        filled = [x for x in cells if x]
        platform, item, label, description = t(r, "platform"), t(r, "item"), t(r, "label"), t(r, "description")
        hours_formula = g.formulas.get((r, cols["hours"])) if "hours" in cols else None
        if not filled:
            continue                                         # a blank row (trailing rows included) is not listed
        # a total: a row labelled as one (in its item, label or first text cell) that names no role, or hours that are a SUM
        first_text = next((x for x in filled if _number(x) is None), "")
        labelled = any(TOTAL_TEXT.match(x) for x in (item, label, first_text) if x) and not t(r, "role")
        if labelled or (hours_formula and hours_formula.upper().startswith("=SUM")):
            reading.skipped.append({"sheet": g.title, "sheet_row": r, "platform": platform or None, "item": item or None,
                                    "reason": "a total or subtotal row"})
            continue
        if not (item or label or description):
            # a row with only its platform is a spacer: not listed; one that carries anything else is listed
            if any(x for c, x in enumerate(cells, start=1) if c != cols.get("platform")):
                reading.skipped.append({"sheet": g.title, "sheet_row": r, "platform": platform or None, "item": None,
                                        "reason": "no scope item, label, story or description"})
            continue
        if not (platform or t(r, "role") or t(r, "hours")):
            reading.skipped.append({"sheet": g.title, "sheet_row": r, "platform": None, "item": item or label or None,
                                    "reason": "a section or heading row"})
            continue
        hours = _hours_value(g.get(r, cols["hours"])) if "hours" in cols else None
        if hours is None and "unit_hours" in cols and "qty" in cols:
            unit, qty = _hours_value(g.get(r, cols["unit_hours"])), _number(g.get(r, cols["qty"]))
            hours = unit * qty if unit is not None and qty is not None else None
        reading.rows.append({
            "sheet": g.title, "sheet_row": r, "platform": platform, "item": item, "label": label, "description": description,
            "role": t(r, "role"), "level": _level_text(t(r, "level")), "factor": t(r, "factor"), "qty": t(r, "qty"),
            # the hours as a number where they read as one; an unreadable cell is kept as written ("TBC") and reads as blank
            "hours": t(r, "hours") if hours is None else (str(int(hours)) if isinstance(hours, float) and hours.is_integer() else str(hours)),
            "assumptions": t(r, "assumptions"), "story": "",      # a grouping is not written to the line (the owner)
            # new scope: the flag says so, or the item cell holds only the marker; a flagged row is not looked up in the library
            "new": t(r, "new_flag").lower() in NEW_FLAG_YES or (bool(item) and not item_name(item)),
            # the name the library is searched for: the item, else (a worksheet with no item column) the label
            "match_name": item_name(item) if "item" in cols else label,
        })
