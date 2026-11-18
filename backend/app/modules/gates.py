"""The five gates before a full estimate exists (PLAN.md §52.4, decision D25; handoff_v2/docs/09 §4.1).

If a gate fails, Calculate, Try changes and validate produce no timeline, no staffing plan and no
price, and name the lines to fix. The gates are the application's: they are evaluated here, in
the calculation module, before the engine is called, and the engine's contract is unchanged.
Every other check still reports and never blocks (decision D24 as amended).

    G1  every line has a role and resolved hours above zero; a custom line also has a platform
        and a name that is not a placeholder ("NEW", "Unnamed item")
    G2  every line's role is one the rule set recognises: P36–P39 and the Solution Architect
        scope labels, matched on the key of document 11 §3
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

PLACEHOLDER_NAMES = ("new", "unnamed item")       # compared on the key: case and spacing do not matter
GATE_IDS = ("G1", "G2", "G3", "G4", "G5")


def missing_fields(line_kind: str, role: str | None, hours, name: str | None, platform: str | None) -> list[str]:
    """What a line still lacks before gate G1 lets its estimate through, by field, in a fixed order:
    `role` (none chosen: the column holds '' for "not chosen", since it is NOT NULL), `hours`
    (resolved hours not above zero), and for a custom line `name` (blank or a placeholder) and
    `platform` (blank). The line payload carries this list as `missing` (PLAN.md §52.5)."""
    missing = []
    if not key(role):
        missing.append("role")
    if Decimal(str(hours if hours is not None else 0)) <= 0:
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

    No column records "not chosen", so it is read from the estimate's own event log
    (`insight.estimate_event`): the line's LINE_ADDED event says what its worksheet row left blank
    (`to_confirm`), and a LINE_TIER_CHANGED or LINE_QTY_CHANGED event for the line says a person has
    set that field since (the update records one when the field is named for such a line, whether or
    not the value differs from the default)."""
    rows = db.execute(
        """SELECT l.line_id, a.after_value -> 'to_confirm' AS pending,
                  EXISTS (SELECT 1 FROM insight.estimate_event e WHERE e.estimate_id = rv.estimate_id AND e.line_id = l.line_id
                                                                    AND e.event_type = 'LINE_TIER_CHANGED' AND e.event_id > a.event_id) AS level_set,
                  EXISTS (SELECT 1 FROM insight.estimate_event e WHERE e.estimate_id = rv.estimate_id AND e.line_id = l.line_id
                                                                    AND e.event_type = 'LINE_QTY_CHANGED' AND e.event_id > a.event_id) AS quantity_set
             FROM estimate.estimate_line l
             JOIN estimate.estimate_revision rv ON rv.revision_id = l.revision_id
             -- the estimate's own events only: the log is indexed by estimate, so no line makes it scan the whole log
             JOIN LATERAL (SELECT e.event_id, e.after_value FROM insight.estimate_event e
                            WHERE e.estimate_id = rv.estimate_id AND e.line_id = l.line_id AND e.event_type = 'LINE_ADDED' AND e.after_value ? 'to_confirm'
                            ORDER BY e.event_id DESC LIMIT 1) a ON true
            WHERE (%(rev)s::uuid IS NULL OR l.revision_id = %(rev)s::uuid) AND (%(line)s::uuid IS NULL OR l.line_id = %(line)s::uuid)""",
        {"rev": revision_id, "line": line_id}).fetchall()
    out = {}
    for r in rows:
        left = [f for f in TO_CONFIRM if f in (r["pending"] or []) and not r[f"{f}_set"]]
        if left:
            out[r["line_id"]] = left
    return out


def missing_of(line: dict, unconfirmed=()) -> list[str]:
    """`missing_fields` of an estimate_line row (its resolved hours: adjusted, else tier × quantity), and
    the Level or quantity nobody has chosen for it yet (`to_confirm`)."""
    if line.get("current_hours") is not None:
        hours = line["current_hours"]
    elif line.get("adjusted_hours") is not None:
        hours = line["adjusted_hours"]
    else:
        hours = Decimal(str(line[f"snap_level_{line['selected_complexity']}_hours"])) * Decimal(str(line["quantity"]))
    return ordered(missing_fields(line["line_kind"], line["snap_role"], hours, line["snap_template_name"], line["snap_platform"]) + list(unconfirmed))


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
    return {"id": gate_id, "ok": not problems, "text": ok_text if not problems else fail_text, "lines": lines, "problems": problems}


def evaluate(lines: list[dict], params: dict, *, settings_chosen: bool) -> list[dict]:
    """The five gates on these lines. Each line is a mapping with `line_no`, `line_kind`,
    `snap_platform`, `snap_template_name`, `snap_role` and `hours`, the line's resolved hours as
    the line stores them (numeric(10,2); PLAN.md §52.10 row 1). `settings_chosen` is G5's answer,
    which only the caller knows (`settings_were_chosen`)."""
    labels = params["scopeRoleLabels"]
    build_roles = {key(labels["developer"]), key(labels["consultant"])}
    recognised = build_roles | {key(labels["changeManagement"]), key(labels["dataArchitect"])} \
        | {key(label) for label in params["staffing"]["solutionArchitectScopeLabels"]}
    canonical = set(params["platforms"]["canonical"])

    def hours(line) -> Decimal:
        return Decimal(str(line["hours"] if line["hours"] is not None else 0))

    lacks = {l["line_no"]: missing_fields(l["line_kind"], l["snap_role"], hours(l), l["snap_template_name"], l["snap_platform"])
             + list(l.get("to_confirm") or []) for l in lines}
    no_level = [n for n, m in lacks.items() if "level" in m]
    no_quantity = [n for n, m in lacks.items() if "quantity" in m]
    no_role = [n for n, m in lacks.items() if "role" in m]
    no_hours = [n for n, m in lacks.items() if "hours" in m]
    no_platform = [n for n, m in lacks.items() if "platform" in m]
    no_name = [n for n, m in lacks.items() if "name" in m]
    g1 = _gate("G1", "Every line has a role and hours above zero, and every custom line a platform and a name.",
               "Some lines are incomplete: each needs a role and hours above zero, and a custom line also a platform and a name.", [
                   {"code": "NO_ROLE", "text": f"{_numbers(no_role)}: no role chosen.", "lines": no_role},
                   {"code": "NO_HOURS", "text": f"{_numbers(no_hours)}: no hours.", "lines": no_hours},
                   {"code": "NO_LEVEL", "text": f"{_numbers(no_level)}: the worksheet gave no Level and none has been chosen.", "lines": no_level},
                   {"code": "NO_QUANTITY", "text": f"{_numbers(no_quantity)}: the worksheet gave no quantity and none has been chosen.",
                    "lines": no_quantity},
                   {"code": "NO_PLATFORM", "text": f"{_numbers(no_platform)}: a custom line with no platform.", "lines": no_platform},
                   {"code": "PLACEHOLDER_NAME", "text": f"{_numbers(no_name)}: a custom line with no name of its own.", "lines": no_name}])

    unmapped = [l for l in lines if key(l["snap_role"]) and key(l["snap_role"]) not in recognised]
    roles = ", ".join(sorted({l["snap_role"].strip() for l in unmapped}))
    g2 = _gate("G2", "Every role is one the rules recognise.", "Some lines carry a role the rules do not recognise.", [
        {"code": "UNMAPPED_ROLE", "text": f"{_numbers(l['line_no'] for l in unmapped)}: the rules do not recognise the role {roles}.",
         "lines": [l["line_no"] for l in unmapped]}])

    build = [l for l in lines if key(l["snap_role"]) in build_roles]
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
    return all(g["ok"] for g in results)


def failing(results: list[dict]) -> list[str]:
    return [g["id"] for g in results if not g["ok"]]


def settings_were_chosen(db, revision_id) -> bool:
    """G5 for a revision as it stands: it is met once the revision's owner has calculated it (the first
    Calculate carries the four settings, PLAN.md §52.5). A run made by a publish or by the
    recalculation job is not the owner choosing; a revision that was never calculated has not met it."""
    return db.execute("SELECT 1 FROM estimate.calculation_run WHERE revision_id = %s AND triggered_by = 'USER' LIMIT 1",
                      (revision_id,)).fetchone() is not None


def gate_lines(db, revision_id) -> list[dict]:
    """The revision's lines as the gates read them, with the one hours figure every path uses: the
    line's resolved hours rounded as the line stores them, numeric(10,2) (PLAN.md §52.10 row 1), and the
    Level or quantity nobody has chosen for an imported line yet."""
    rows = db.execute(
        """SELECT l.line_id, l.line_no, l.line_kind, l.snap_platform, l.snap_template_name, l.snap_role,
                  coalesce(estimate.line_resolved_hours(l), 0)::numeric(10,2) AS hours
             FROM estimate.estimate_line l WHERE l.revision_id = %s ORDER BY l.line_no""", (revision_id,)).fetchall()
    unconfirmed = to_confirm(db, revision_id=revision_id)
    return [{**l, "to_confirm": unconfirmed.get(l["line_id"], [])} for l in rows]


def of_revision(db, revision_id, params: dict, *, settings_chosen: bool | None = None) -> list[dict]:
    """The five gates of a revision as it stands."""
    chosen = settings_were_chosen(db, revision_id) if settings_chosen is None else settings_chosen
    return evaluate(gate_lines(db, revision_id), params, settings_chosen=chosen)
