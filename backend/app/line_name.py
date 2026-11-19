"""The name a line goes by, and the line that is not scope (PLAN.md §53.9 answer 15; release 2.1.1).

The owner: "there is no way an estimate will have a line with no name … the user either picks scope items, or imports
them from an SDW or adds a custom scope item, … in each case they must have scope details which constitute the names."

A line's name is the first that is not blank, and not a placeholder ("NEW", "Unnamed item"), of its own name
(`snap_template_name`), the story the worksheet gave (`story_name`) and its description (`snap_description`). Gate G1, the line payload and the Workspace read that name,
so a line whose worksheet row carried its scope details in the story or description column is named by them. Release
2.0.0's import named every row its worksheet marked as new scope ("NEW" in the Scope Item column) "NEW", and kept the
row's story beside it: such a line now reads its story or description as its name, and one with neither keeps "NEW"
and is reported by G1 as needing a name; no name is made up. Nothing is written: a line keeps the cells it was given,
and a frozen revision is never touched.

A custom line with none of the three has no scope details at all. Up to release 2.1.0 a worksheet row with a platform
and a role or hours but no item (a heading, a subtotal, a note, or a row whose item sat in a column the import did
not read) became such a line. From 2.1.1 the import makes no line from such a row; one that an earlier import made is
left in its revision (never deleted), left out of the gates and of the calculation, and counted once in the checks.
This module is the one place that says so, for Python (`name_in_effect`, `not_scope`) and for SQL (`NOT_SCOPE_SQL`).
"""

NAME_FIELDS = ("snap_template_name", "story_name", "snap_description")
PLACEHOLDER_NAMES = ("new", "unnamed item")       # compared on the key: case and spacing do not matter


def _key(value) -> str:
    return " ".join(str(value or "").split()).lower()


def is_placeholder(value) -> bool:
    return _key(value) in PLACEHOLDER_NAMES


# a custom line with no name, no story and no description (alias `l` for estimate.estimate_line)
NOT_SCOPE_SQL = ("(l.line_kind = 'CUSTOM' AND coalesce(btrim(l.snap_template_name), '') = '' "
                 "AND coalesce(btrim(l.story_name), '') = '' AND coalesce(btrim(l.snap_description), '') = '')")


def name_in_effect(line) -> str | None:
    """The first of the line's name, story and description that is not blank and not a placeholder; the line's own name
    otherwise (blank, or the placeholder, which G1 reports)."""
    for field in NAME_FIELDS:
        value = line.get(field)
        if value is not None and str(value).strip() and not is_placeholder(value):
            return str(value).strip()
    return line.get("snap_template_name")


# A BLANK HOURS CELL IS NOT ZERO (the coordinator for the owner, release 2.1.2, PLAN.md §53.9 answer 17). A worksheet row
# whose hours cell is blank or unreadable makes a line that carries no hours: 0, adjusted, with a reason that begins
# with this text (the import's `_incomplete_reason`). Such a line lists "hours" in its `missing`, as information only:
# it never blocks and calculates as 0. A line with an explicit 0 carries no such reason and lacks nothing. No column
# records it (that would be DDL on `to_confirm`): the import's own reason does, and setting the hours clears it.
BLANK_HOURS_REASON = "Incomplete worksheet row:"


def hours_blank(line) -> bool:
    """The line was made from a worksheet row that gave no hours, and nobody has set them since."""
    adjusted, reason = line.get("adjusted_hours"), line.get("adjustment_reason") or ""
    return adjusted is not None and float(adjusted) == 0 and reason.startswith(BLANK_HOURS_REASON) and "readable hours" in reason


def not_scope(line) -> bool:
    """A custom line with no scope details: no name, no story and no description."""
    return line.get("line_kind") == "CUSTOM" and not any(str(line.get(f) or "").strip() for f in NAME_FIELDS)


def not_scope_check(lines) -> dict | None:
    """The one entry the checks carry for the lines that are not scope, or None when there are none."""
    left_out = [l for l in lines if not_scope(l)]
    if not left_out:
        return None
    n = len(left_out)
    numbers = ", ".join(str(l["line_no"]) for l in left_out)
    # one entry, read both as a line warning (`warning`) and as a check of the full estimate (`source`, `code`, `lines`)
    return {"source": "scope", "code": "LINES_WITHOUT_SCOPE_DETAILS", "warning": "LINES_WITHOUT_SCOPE_DETAILS", "count": n,
            "lines": [str(l["line_no"]) for l in left_out],
            "text": (f"{n} {'line has' if n == 1 else 'lines have'} no scope details (no name, story or description) and "
                     f"{'is' if n == 1 else 'are'} left out of the gates and the calculation: an earlier worksheet import made "
                     f"{'it' if n == 1 else 'them'} from a row that was not scope (line{'' if n == 1 else 's'} {numbers}).")}
