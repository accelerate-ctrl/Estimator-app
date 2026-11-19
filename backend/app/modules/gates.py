"""The five gates before a full estimate exists (PLAN.md §52.4, decision D25; handoff_v2/docs/09 §4.1), as amended
by the owner for release 2.1.1 (PLAN.md §53.9 answer 16): "the changes were to impact the estimate only through the
numbers not the errors i am seeing."

TWO GATES BLOCK, THREE INFORM. If G4 or G5 fails, Calculate, Try changes and validate produce no timeline, no
staffing plan and no price, and say why: these are the owner's decisions about the result itself. G1, G2 and G3 are
evaluated and listed exactly as before, but they no longer withhold the estimate: an estimate that calculated on
release 2.0.0 calculates on 2.1.1. A line G1 names (no role, no hours, no name, a Level or quantity still to confirm)
is calculated as 2.0.0 calculated it, with its resolved hours (0 if it has none, so it adds nothing); a role G2 names
is excluded by the engine with its UNMAPPED_ROLE check, and a platform G3 names is reported by the engine's
UNKNOWN_PLATFORM check, both of which 2.0.0 already did without refusing the calculation. Each result carries
`blocks`, and `all_pass` and `failing` read the blocking gates only. The gates are the application's: they are evaluated here, in
the calculation module, before the engine is called, and the engine's contract is unchanged.
Every other check still reports and never blocks (decision D24 as amended).

    G1  every line has a role (its hours may be 0: zero is a number, PLAN.md §53.9 answer 17); a custom line also has a platform
        and a name that is not a placeholder ("NEW", "Unnamed item")
    G2  no line carries a role that is neither one of the rule set's four scope roles (P36–P39)
        nor a role of the library, matched on the key of document 11 §3. A library role the
        rules do not count (today Solution Architect and Architect) passes: its hours are in no
        calculation and the estimator is told so (modules/not_counted.py; PLAN.md §53.9 answer 9)
    G3  every build line's platform is in platforms.canonical after normalisation; a blank
        platform is unmapped (BLANK_PLATFORM)
    G4  the estimate has build hours (a Developer or Consultant lane)
    G5  complexity, risk, new logo and location were chosen for this estimate

`evaluate` is the one place the rules are stated. It always returns all five, passed or failed,
so a screen can list every gate:

    {"id": "G1", "ok": False, "text": one sentence, "lines": [line numbers to fix],
     "problems": [{"code", "text", "lines"}]}        # what exactly is wrong, by kind
"""
from decimal import Decimal

from ..engine.normalise import canon, key
from ..line_name import NOT_SCOPE_SQL, PLACEHOLDER_NAMES, hours_blank, name_in_effect, not_scope
from ..line_role import role_in_effect
GATE_IDS = ("G1", "G2", "G3", "G4", "G5")
BLOCKING_GATES = ("G4", "G5")           # PLAN.md §53.9 answer 16: G1, G2 and G3 inform and do not block


def missing_fields(line_kind: str, role: str | None, hours, name: str | None, platform: str | None) -> list[str]:
    """What a line still lacks before gate G1 lets its estimate through, by field, in a fixed order:
    `role` (none chosen: the column holds '' for "not chosen", since it is NOT NULL), `hours`
    (only when the line has no hours figure at all: 0 is a number, PLAN.md §53.9 answer 17), and for a custom line `name` (blank or a placeholder) and
    `platform` (blank). The line payload carries this list as `missing` (PLAN.md §52.5)."""
    missing = []
    if not key(role):
        missing.append("role")
    if hours is None:
        missing.append("hours")
    if line_kind == "CUSTOM":
        if not key(name) or key(name) in PLACEHOLDER_NAMES:
            missing.append("name")
        if not key(platform):
            missing.append("platform")
    return missing


TO_CONFIRM = ("level", "quantity")


def to_confirm(db, *, revision_id=None, line_id=None) -> dict:
    """The lines whose Level or quantity nobody has chosen yet, by line id: a worksheet row that named
    a library item and left the Level or the quantity blank (PLAN.md §52.5; the owner: nothing is
    assumed silently). The line's two NOT NULL columns hold the schema's defaults, which are not a
    choice, so the line keeps reading as incomplete until a person sets the field on it.

    It is the line's own column, `estimate_line.to_confirm` (migration 0027; PLAN.md §53.9 answer 5):
    the import writes it, a line update that names the field removes that member, a new revision's
    copy carries it, and nothing else reads or decides it."""
    rows = db.execute(
        """SELECT line_id, to_confirm FROM estimate.estimate_line
            WHERE to_confirm IS NOT NULL AND (%(rev)s::uuid IS NULL OR revision_id = %(rev)s::uuid) AND (%(line)s::uuid IS NULL OR line_id = %(line)s::uuid)""",
        {"rev": revision_id, "line": line_id}).fetchall()
    return {r["line_id"]: [f for f in TO_CONFIRM if f in r["to_confirm"]] for r in rows}


def missing_of(line: dict, unconfirmed=()) -> list[str]:
    """`missing_fields` of an estimate_line row (its resolved hours: adjusted, else tier × quantity), and
    the Level or quantity nobody has chosen for it yet (`to_confirm`). The name is the one the line goes by (its own, else
    its story, else its description; line_name.py). A custom line with none of them is not scope: it lacks nothing,
    because the gates and the calculation leave it out (PLAN.md §53.9 answer 15)."""
    if not_scope(line):
        return []
    if line.get("current_hours") is not None:
        hours = line["current_hours"]
    elif line.get("adjusted_hours") is not None:
        hours = line["adjusted_hours"]
    else:
        hours = Decimal(str(line[f"snap_level_{line['selected_complexity']}_hours"])) * Decimal(str(line["quantity"]))
    blank = ["hours"] if hours_blank(line) else []          # a blank hours cell, as information (line_name.hours_blank)
    return ordered(missing_fields(line["line_kind"], role_in_effect(line), hours, name_in_effect(line), line["snap_platform"]) + blank
                   + list(unconfirmed))


ORDER = ("role", "hours", "level", "quantity", "name", "platform")


def ordered(missing: list[str]) -> list[str]:
    return [m for m in ORDER if m in missing]


def _numbers(line_nos) -> str:
    line_nos = list(line_nos)
    return ("Line " if len(line_nos) == 1 else "Lines ") + ", ".join(str(n) for n in line_nos)


def _gate(gate_id: str, ok_text: str, fail_text: str, problems: list[dict]) -> dict:
    problems = [p for p in problems if p["lines"] or p.get("always")]
    for p in problems:
        p.pop("always", None)
    lines = sorted({n for p in problems for n in p["lines"]})
    return {"id": gate_id, "ok": not problems, "text": ok_text if not problems else fail_text, "lines": lines, "problems": problems,
            "blocks": gate_id in BLOCKING_GATES}


def evaluate(lines: list[dict], params: dict, *, settings_chosen: bool, library_roles=()) -> list[dict]:
    """The five gates on these lines. Each line is a mapping with `line_no`, `line_kind`,
    `snap_platform`, `snap_template_name`, `snap_role` and `hours`, the line's resolved hours as
    the line stores them (numeric(10,2); PLAN.md §52.10 row 1). `settings_chosen` is G5's answer,
    which only the caller knows (`settings_were_chosen`). `library_roles` are the roles the library
    carries (`gsim.role`): a line with one of them that the rules do not count is left out of every
    calculation, as the files do, and does not fail G2."""
    labels = params["scopeRoleLabels"]
    build_roles = {key(labels["developer"]), key(labels["consultant"])}
    recognised = build_roles | {key(labels["changeManagement"]), key(labels["dataArchitect"])} | {key(role) for role in library_roles}
    canonical = set(params["platforms"]["canonical"])

    def hours(line) -> Decimal:
        return Decimal(str(line["hours"] if line["hours"] is not None else 0))

    lacks = {l["line_no"]: missing_fields(l["line_kind"], role_in_effect(l), hours(l), name_in_effect(l), l["snap_platform"])
             + (["hours"] if hours_blank(l) else [])
             + list(l.get("to_confirm") or []) for l in lines}
    no_level = [n for n, m in lacks.items() if "level" in m]
    no_quantity = [n for n, m in lacks.items() if "quantity" in m]
    no_role = [n for n, m in lacks.items() if "role" in m]
    no_hours = [n for n, m in lacks.items() if "hours" in m]
    no_platform = [n for n, m in lacks.items() if "platform" in m]
    no_name = [n for n, m in lacks.items() if "name" in m]
    g1 = _gate("G1", "Every line has a role, and every custom line a platform and a name.",
               "Some lines are incomplete: each needs a role, and a custom line also a platform and a name.", [
                   {"code": "NO_ROLE", "text": f"{_numbers(no_role)}: no role chosen.", "lines": no_role},
                   {"code": "NO_HOURS", "text": f"{_numbers(no_hours)}: no hours.", "lines": no_hours},
                   {"code": "NO_LEVEL", "text": f"{_numbers(no_level)}: the worksheet gave no Level and none has been chosen.", "lines": no_level},
                   {"code": "NO_QUANTITY", "text": f"{_numbers(no_quantity)}: the worksheet gave no quantity and none has been chosen.",
                    "lines": no_quantity},
                   {"code": "NO_PLATFORM", "text": f"{_numbers(no_platform)}: a custom line with no platform.", "lines": no_platform},
                   {"code": "PLACEHOLDER_NAME", "text": f"{_numbers(no_name)}: a custom line with no name of its own.", "lines": no_name}])

    # every rule below reads the role in effect: the one chosen on the estimate for a library line, else the snapshot's
    unmapped = [l for l in lines if key(role_in_effect(l)) and key(role_in_effect(l)) not in recognised]
    roles = ", ".join(sorted({role_in_effect(l).strip() for l in unmapped}))
    # a library role the rules do not count does not fail the gate: its hours are left out and the estimator is told (not_counted.py)
    g2 = _gate("G2", "Every role is one the rules recognise.", "Some lines carry a role the rules do not recognise.", [
        {"code": "UNMAPPED_ROLE", "text": f"{_numbers(l['line_no'] for l in unmapped)}: the rules do not recognise the role {roles}.",
         "lines": [l["line_no"] for l in unmapped]}])

    build = [l for l in lines if key(role_in_effect(l)) in build_roles]
    blank = [l["line_no"] for l in build if not key(l["snap_platform"])]
    unknown = [l for l in build if key(l["snap_platform"]) and canon(l["snap_platform"], params) not in canonical]
    platforms = ", ".join(sorted({l["snap_platform"].strip() for l in unknown}))
    g3 = _gate("G3", "Every build line's platform is in the rule set.", "Some build lines are on a platform the rule set does not have.", [
        {"code": "BLANK_PLATFORM", "text": f"{_numbers(blank)}: a build line with no platform.", "lines": blank},
        {"code": "UNKNOWN_PLATFORM", "text": f"{_numbers(l['line_no'] for l in unknown)}: the platform {platforms} is not in the rule set.",
         "lines": [l["line_no"] for l in unknown]}])

    has_build = any(hours(l) > 0 for l in build)
    g4 = _gate("G4", "The scope has build hours (Developer or Consultant).",
               "The scope has no build hours: a full estimate needs at least one Developer or Consultant line with hours.",
               [] if has_build else [{"code": "NO_BUILD_HOURS", "text": "No Developer or Consultant line has hours.", "lines": [], "always": True}])

    g5 = _gate("G5", "Complexity, risk, new logo and location were chosen for this estimate.",
               "Complexity, risk, new logo and location have not been chosen for this estimate.",
               [] if settings_chosen else [{"code": "SETTINGS_NOT_CHOSEN", "always": True, "lines": [],
                                            "text": "Choose the overall complexity, the risk level, whether the client is a new logo and the development team location."}])
    return [g1, g2, g3, g4, g5]


def all_pass(results: list[dict]) -> bool:
    """No blocking gate fails: the full estimate can be produced (G1, G2 and G3 inform only)."""
    return all(g["ok"] for g in results if g["id"] in BLOCKING_GATES)


def failing(results: list[dict]) -> list[str]:
    """The blocking gates that fail: what withholds the full estimate."""
    return [g["id"] for g in results if not g["ok"] and g["id"] in BLOCKING_GATES]


def informing(results: list[dict]) -> list[str]:
    """The gates that fail and only inform (G1, G2, G3)."""
    return [g["id"] for g in results if not g["ok"] and g["id"] not in BLOCKING_GATES]


def settings_were_chosen(db, revision_id) -> bool:
    """G5 for a revision as it stands: it is met once the revision's owner has calculated it (the first
    Calculate carries the four settings, PLAN.md §52.5). A run made by a publish or by the
    recalculation job is not the owner choosing; a revision that was never calculated has not met it."""
    return db.execute("SELECT 1 FROM estimate.calculation_run WHERE revision_id = %s AND triggered_by = 'USER' LIMIT 1",
                      (revision_id,)).fetchone() is not None


def gate_lines(db, revision_id) -> list[dict]:
    """The revision's lines as the gates read them, with the one hours figure every path uses: the
    line's resolved hours rounded as the line stores them, numeric(10,2) (PLAN.md §52.10 row 1), and the
    Level or quantity nobody has chosen for an imported line yet. A line that is not scope (a custom line with no name,
    story or description, made by an earlier import from a row that was not scope; line_name.py) is left out."""
    rows = db.execute(
        f"""SELECT l.line_id, l.line_no, l.line_kind, l.snap_platform, l.snap_template_name, l.story_name, l.snap_description,
                   l.snap_role, l.chosen_role, l.to_confirm, l.adjusted_hours, l.adjustment_reason,
                   coalesce(estimate.line_resolved_hours(l), 0)::numeric(10,2) AS hours
              FROM estimate.estimate_line l WHERE l.revision_id = %s AND NOT {NOT_SCOPE_SQL} ORDER BY l.line_no""",  # noqa: S608 — a fixed fragment
        (revision_id,)).fetchall()
    return rows


def of_revision(db, revision_id, params: dict, *, settings_chosen: bool | None = None) -> list[dict]:
    """The five gates of a revision as it stands."""
    chosen = settings_were_chosen(db, revision_id) if settings_chosen is None else settings_chosen
    library_roles = [r["role_name"] for r in db.execute("SELECT role_name FROM gsim.role").fetchall()]
    return evaluate(gate_lines(db, revision_id), params, settings_chosen=chosen, library_roles=library_roles)
