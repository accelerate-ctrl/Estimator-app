"""The description of how an estimate was reached (PLAN.md §52.8; document 09 §4.3).

A pure function of fixed templates. It reads the stored fact record of a run (document 11 §11)
and, from the run itself, the phases, the rows, the settings and the revenue totals. It
calls no model, draws no random number and reads no clock: one run always gives the same entries.

    of(full_estimate) -> [entry, …]

    entry = {"group":   "Scope and size", "Timeline", "Roles" or "Price",
             "key":     the entry's own name,
             "title", "value",
             "text":    one to three plain sentences, written for the branch the engine took,
             "notes":   sentences on what was adjusted by hand, with the hours before and after,
             "working": [[label, text], …] with labels among Inputs, Rule, Arithmetic,
                        What would change it, What it drives, Location,
             "covers":  the derived values and the staffing rows of the fact record it explains, and
                        `absent:<key>` for a role the rules could have staffed and did not,
             "facts":   [{"path": […], "value": …}, …] — every figure, role, platform and phase the
                        entry names, with where it was read}

A fact's path starts at one of `fact_record`, `phases`, `rows`, `settings`, `totals`. A list of
entries is entered by the entry's key or row key, a plain list by position, and
`#` is the number of items of a list. No number, role, platform or phase reaches a text except
through `_Facts.get`, which records it; that is what makes a text checkable against the run.

Cost, cost rates and margins are never read: the description is the same for every reader.
"""
from decimal import ROUND_HALF_UP, Decimal

from ..engine.timeline import COMPLEXITIES, SIZES

GROUP_SCOPE, GROUP_TIMELINE, GROUP_ROLES, GROUP_PRICE = "Scope and size", "Timeline", "Roles", "Price"
INPUTS, RULE, ARITHMETIC, CHANGE, LOCATION = "Inputs", "Rule", "Arithmetic", "What would change it", "Location"
DRIVES = "What it drives"
PHASE_KEYS = ("pre", "disc", "s0", "build", "uat", "train", "golive", "post")
SHARED_BRANCHES = ("share", "share_held_at_the_highest_band")
HELD = "share_held_at_the_highest_band"
ALL_PLATFORMS = "All"


# ---------------- reading facts ----------------

def _plain(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _step(node, seg):
    if isinstance(node, list):
        if seg == "#":
            return len(node)
        if isinstance(seg, int):
            return node[seg]
        for item in node:
            if isinstance(item, dict) and seg in (item.get("key"), item.get("row_key")):
                return item
        raise KeyError(seg)
    return node[seg]


class _Facts:
    """The run, read one fact at a time. Every fact read is kept with its path."""

    def __init__(self, run: dict):
        self._run = run
        self.used: list[dict] = []

    def has(self, *path) -> bool:
        try:
            node = self._run
            for seg in path:
                node = _step(node, seg)
        except (KeyError, IndexError, TypeError):
            return False
        return node is not None

    def get(self, *path):
        node = self._run
        for seg in path:
            node = _step(node, seg)
        fact = {"path": list(path), "value": _plain(node)}
        if fact not in self.used:
            self.used.append(fact)
        return node

    def each(self, *path) -> list:
        return [self.get(*path, i) for i in range(self.get(*path, "#"))]

    # the fact record
    def branch(self, kind, key):
        return self.get("fact_record", kind, key, "branch")

    def inp(self, kind, key, name):
        return self.get("fact_record", kind, key, "inputs", name)

    def par(self, kind, key, path):
        return self.get("fact_record", kind, key, "params", path)

    def param_like(self, kind, key, prefix):
        """The one parameter of an entry whose path starts with `prefix`, or None."""
        params = _step(_step(_step(self._run["fact_record"], kind), key), "params")
        found = [p for p in params if p.startswith(prefix)]
        return self.par(kind, key, found[0]) if found else None

    # the run
    def phase(self, key, field):
        return self.get("phases", key, field)

    def role(self, row_key):
        if self.has("rows", row_key):
            return self.get("rows", row_key, "staffing_role")
        return self.get("fact_record", "adjustments", "rows", row_key, "staffing_role")

    def platform(self, row_key):
        if self.has("rows", row_key):
            return self.get("rows", row_key, "platform_scope")
        return self.get("fact_record", "adjustments", "rows", row_key, "platform_scope")


# ---------------- words ----------------

def _dec(x) -> Decimal:
    return Decimal(str(x))


def _exact(x) -> bool:
    """Whether a figure can be written in full: at most two decimal places."""
    return x is not None and _dec(x) == _dec(x).quantize(Decimal("0.01"))


def _n(x) -> str:
    d = _dec(x)
    return f"{int(d):,}" if d == d.to_integral_value() else f"{d.normalize():,f}"


def _money(x) -> str:
    d = _dec(x)
    if d == d.to_integral_value():
        return f"${int(d):,}"
    return f"${d:,.2f}" if _exact(d) else f"${d.normalize():,f}"


def _pct(x) -> str:
    return f"{_n(_dec(x) * 100)} %"


def _count(x, one: str, many: str | None = None) -> str:
    return f"{_n(x)} {one if _dec(x) == 1 else (many or one + 's')}"


def _weeks(x) -> str:
    return _count(x, "week")


def _hours(x) -> str:
    return _count(x, "hour")


def _tier(x) -> str:
    """A role tier or a complexity tier by its name (Low, Medium, High): a reader is never shown the number."""
    return COMPLEXITIES[int(_dec(x)) - 1]


def _listed(items, last="and") -> str:
    items = [str(i) for i in items]
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {last} {items[-1]}"


def _unique(items) -> list:
    return list(dict.fromkeys(items))


def _name(f: _Facts, row_key) -> str:
    """A row as a person would call it: the role, with its platform when it has one."""
    role, platform = f.role(row_key), f.platform(row_key)
    return role if platform == ALL_PLATFORMS else f"{role} ({platform})"


def _spans(run, *keys) -> bool:
    """Every named phase is in the run and has weeks, so its first and last week exist."""
    by = {p["key"]: p for p in run.get("phases") or []}
    return all(k in by and by[k].get("weeks") and by[k].get("start_week") is not None for k in keys)


def _lane_keys(run) -> list[str]:
    """The first staffing row of each build lane, in the run's order (the full-time row when there is one)."""
    out, seen = [], set()
    for e in run["fact_record"]["rows"]:
        k = e["key"]
        if k.startswith("lane:") and k.rsplit("|", 1)[0] not in seen:
            seen.add(k.rsplit("|", 1)[0])
            out.append(k)
    return out


def _scope_role(f: _Facts, key) -> str:
    """The scope role of a build lane (Developer or Consultant, as the rule set names them), never the resource that
    staffs it: an Offshore Consultant lane is staffed by an Offshore Developer and is still Consultant scope."""
    kind = key.rsplit("|", 2)[1]
    return f.par("derived", "build_hours", f"scopeRoleLabels.{kind}")


def _lane_name(f: _Facts, key) -> str:
    """A lane as a person would call it: its scope role and its platform, without the part-time row's marker."""
    return f"{_scope_role(f, key)} ({str(f.platform(key)).replace(' (additional)', '')})"


def _entry(f: _Facts, group, key, title, value, sentences, working, covers=(), notes=()) -> dict:
    return {"group": group, "key": key, "title": title, "value": value, "text": " ".join(s for s in sentences if s),
            "notes": list(notes), "working": [[label, text] for label, text in working if text],
            "covers": list(covers), "facts": f.used}


def _adjusted_notes(f: _Facts, row_keys) -> list[str]:
    """What was adjusted by hand on these rows: the weeks, and the hours the rules gave and the hours now."""
    out = []
    for key in row_keys:
        if not f.has("fact_record", "adjustments", "rows", key):
            continue
        base = ("fact_record", "adjustments", "rows", key)
        role, platform = f.get(*base, "staffing_role"), f.get(*base, "platform_scope")
        name = role if platform == ALL_PLATFORMS else f"{role} ({platform})"
        out.append(f"{name}: adjusted by hand in {_weeks(f.get(*base, 'adjusted_weeks', '#'))}, "
                   f"{_n(f.get(*base, 'rule', 'hours'))} → {_hours(f.get(*base, 'adjusted', 'hours'))}.")
    return out


# ---------------- scope and size ----------------

def _chosen_sentence(f: _Facts) -> str | None:
    """The library lines that count as another role on this estimate (migration 0028), from the run's fact record."""
    if not f.has("fact_record", "chosen_roles"):
        return None
    said = []
    for i in range(f.get("fact_record", "chosen_roles", "#")):
        c = ("fact_record", "chosen_roles", i)
        said.append(f"line {_n(f.get(*c, 'line_no'))} counts as {f.get(*c, 'role_used')}, not as its library role "
                    f"{f.get(*c, 'library_role')}")
    return "On this estimate " + _listed(said) + "."


def _build_hours(run) -> dict:
    f = _Facts(run)
    d = ("derived", "build_hours")
    hours = f.inp(*d, "build_hours")
    developer, consultant = f.par(*d, "scopeRoleLabels.developer"), f.par(*d, "scopeRoleLabels.consultant")
    if f.branch(*d) == "lanes":
        lanes = _lane_keys(run)
        sentences = [f"The estimate is sized on the build work only: the {developer} and {consultant} lines.",
                     f"Each is summed into the lane of its platform and role: "
                     + "; ".join(f"{_lane_name(f, k)} {_hours(f.inp('rows', k, 'scoped_hours'))}" for k in lanes) + "." if lanes else None,
                     f"They come to {_hours(hours)} in {_count(f.inp(*d, 'lanes'), 'build lane')}, "
                     f"and the largest lane has {_hours(f.inp(*d, 'largest_lane_hours'))}.",
                     _chosen_sentence(f),
                     "That figure decides the size, and the largest lane decides how many builders the build needs and how long it runs; "
                     + ("the other counted scope lines are staffed by their own rules, and the lines whose role the rules do not count by none."
                        if f.has("fact_record", "derived", "scope_not_counted") else "the other scope lines are staffed by their own rules.")]
    else:
        sentences = [f"No line is for a {developer} or a {consultant}, so there are no build hours and nothing sets a build timeline.",
                     _chosen_sentence(f),
                     "Without them there is no size to derive and no build team for the shared roles to follow."]
    return _entry(f, GROUP_SCOPE, "build_hours", "Build hours", _hours(hours), sentences, [
        (RULE, f"Build hours are the hours of the lines whose role is {developer} or {consultant}, summed by platform and role into build lanes."),
        (CHANGE, "Adding or removing development or configuration scope."),
    ], covers=["build_hours"])


def _not_counted(run) -> dict | None:
    """The scope hours the rules leave out, why, and what to do (PLAN.md §53.9 answer 9)."""
    f = _Facts(run)
    d = ("derived", "scope_not_counted")
    if not f.has("fact_record", *d):
        return None
    hours, lines = f.inp(*d, "hours"), f.inp(*d, "lines")
    roles = [f.par(*d, f"scopeRoleLabels.{name}") for name in ("developer", "consultant", "changeManagement", "dataArchitect")]
    architect, pct = f.par(*d, "staffing.roleNames.solutionArchitect"), f.par(*d, "ratioRoles.solutionArchitectPct")
    return _entry(f, GROUP_SCOPE, "scope_not_counted", "Scope hours not in the estimate", _hours(hours), [
        f"{_count(lines, 'scope line carries', 'scope lines carry')} a role the estimating rules do not count, so "
        f"{'its' if _dec(lines) == 1 else 'their'} {_hours(hours)} are in no part of this estimate: not the build hours, the timeline, the staffing or the price.",
        f"The rules count only {_listed(roles)} scope hours.",
        (f"A {architect} is staffed from the platform's build hours, at {_pct(pct)} of the weekly build load, not from scope lines."
         if _dec(f.inp(*d, "architect_lines")) > 0 else ""),
    ], [
        (RULE, f"A scope line whose role is none of {_listed(roles, 'or')} is left out of every calculation. It never stops the estimate."),
        (CHANGE, f"The role on the line changed to {_listed(roles, 'or')}: its hours then enter the estimate under that role's rule."),
    ], covers=["scope_not_counted"])


def _size(run) -> dict:
    f = _Facts(run)
    s, t = ("derived", "size"), ("derived", "role_tier")
    hours = f.inp(*s, "build_hours")
    size = f.branch(*s)
    below, up_to = f.par(*s, "size.smallBelowHours"), f.par(*s, "size.mediumUpToHours")
    tier = _tier(f.inp(*t, "role_tier"))
    if size == "small":
        first = f"With {_count(hours, 'build hour')} the project is Small: below {_hours(below)}."
        change = f"{_count(below, 'build hour')} or more would make the project Medium."
    elif size == "medium":
        first = f"With {_count(hours, 'build hour')} the project is Medium: from {_n(below)} up to {_hours(up_to)}."
        change = f"Fewer than {_n(below)} build hours would make the project Small; more than {_n(up_to)} would make it Large."
    else:
        first = f"With {_count(hours, 'build hour')} the project is Large: above {_hours(up_to)}."
        change = f"{_count(up_to, 'build hour')} or fewer would make the project Medium."
    decided = f.branch(*t)
    if decided == "complexity":
        second = f"The chosen complexity is the higher of the two, so the role tier is {tier}."
    elif decided == "size":
        second = f"The size is the higher of the two, so the role tier is {tier}."
    else:
        second = f"The chosen complexity and the size are at the same tier, so the role tier is {tier}."
    staffed = [f.role(k) for k in ("pc", "td") if f.has("rows", k)]
    meaning = None
    if staffed:
        meaning = f"For this estimate that tier sets the weekly level of the {_listed(staffed)}"
        if f.has("rows", "qa"):
            meaning += f", and brings in the {f.role('qa')}."
        elif f.has("fact_record", "absent", "qa"):
            meaning += f", and leaves out the {f.par('absent', 'qa', 'staffing.roleNames.offshoreQa')}."
        else:
            meaning += "."
    return _entry(f, GROUP_SCOPE, "size", "Size and role tier", f"{size.capitalize()} · {tier}",
                  ["The size starts from the build hours alone: the other scope lines do not change it.", first, second, meaning], [
        (INPUTS, f"Build hours {_n(hours)}; complexity {_tier(f.inp(*t, 'complexity_tier'))}; size {SIZES[int(_dec(f.inp(*t, 'size_tier'))) - 1]}."),
        (RULE, "The size comes from the build hours alone. The role tier is the higher of the chosen complexity and the size, "
               "Small counting as Low and Large as High."),
        (DRIVES, "The weekly hours of the fixed roles, and whether QA is staffed."),
        (CHANGE, change + " A different complexity can change the role tier."),
    ], covers=["size", "role_tier"])


def _adjusted_lines(run) -> dict | None:
    """The library lines whose hours were set by hand: the hours before and after, the direction, the
    reason as entered, and what the changes did to the estimate as a whole."""
    f = _Facts(run)
    base = ("fact_record", "line_adjustments")
    if not f.has(*base, "lines"):
        return None
    changed = []
    for i in range(f.get(*base, "lines", "#")):
        line = (*base, "lines", i)
        name = f.get(*line, "name") if f.has(*line, "name") else f"Line {_n(f.get(*line, 'line_no'))}"
        hours = f.get(*line, "hours")
        if f.has(*line, "library_hours"):
            library = f.get(*line, "library_hours")
            direction = "up" if _dec(hours) > _dec(library) else "down" if _dec(hours) < _dec(library) else "unchanged"
            text = f"{name}: {_n(library)} → {_hours(hours)}, {direction}."
        else:
            text = f"{name}: {_hours(hours)} set by hand; the library gives no hours for it."
        if f.has(*line, "reason"):
            text += f" Reason as entered: \"{f.get(*line, 'reason')}\"."
        changed.append(text)
    sentences = [("The hours of one library line were" if len(changed) == 1 else "The hours of the library lines listed were")
                 + " set by hand, and the estimate uses those hours."]
    if f.has(*base, "without"):
        at_library = lambda k: f.get(*base, "without", k)  # noqa: E731
        as_it_is = lambda k: f.get(*base, "with", k)  # noqa: E731
        sentences.append(f"At the library's hours the rules would staff {_hours(at_library('staffed_hours'))} over {_weeks(at_library('total_weeks'))}, "
                         f"for {_money(at_library('revenue'))}; with the changes they staff {_hours(as_it_is('staffed_hours'))} over "
                         f"{_weeks(as_it_is('total_weeks'))}, for {_money(as_it_is('revenue'))}.")
    return _entry(f, GROUP_SCOPE, "adjusted_lines", "Adjusted lines", "Hours set by hand", sentences, [
        (INPUTS, " ".join(changed)),
        (RULE, "Hours set by hand on a line replace the library's hours for that line. A reason is optional."),
    ])


# ---------------- timeline ----------------

def _builders(run) -> dict:
    f = _Facts(run)
    b, s = ("derived", "builders"), ("derived", "sprints")
    builders, sprints = f.inp(*b, "builders"), f.inp(*s, "sprints")
    largest = f.inp(*b, "largest_lane_hours")
    per_week, sprint_weeks = f.par(*s, "time.hoursPerFteWeek"), f.par(*s, "time.sprintLengthWeeks")
    rung, how = f.branch(*b), f.branch(*s)
    arithmetic, change = None, "Hours in a build lane."
    if rung == "none":
        sentences = ["There is no build lane, so there is no builder and no sprint.",
                     "The timeline then has no build weeks, and nothing in the scope sets its length but the fixed phases."]
        value = "No build"
        inputs = "No build hours in scope."
    else:
        at = int(rung.split(":")[1]) - 1                                   # the step of the builder ladder that applied
        step = ("fact_record", "derived", "builders", "params", "builderLadder", at)
        per_sprint = f.inp(*b, "hours_per_builder_sprint")
        sentences = [f"The largest build lane, {_hours(largest)}, sets the build."]
        if f.has("fact_record", *b, "inputs", "team_reach_hours"):
            reach = f.inp(*b, "team_reach_hours")
            sentences.append(f"{_count(builders, 'builder')} can finish up to {_hours(reach)} within {_count(f.get(*step, 'maxSprints'), 'sprint')}, "
                             f"so no {'second' if _dec(builders) == 1 else 'further'} builder is added.")
            larger = ("fact_record", "derived", "builders", "params", "builderLadder", at + 1)
            change = (f"More than {_hours(reach)} in the largest lane brings in {_count(f.get(*larger, 'builders'), 'builder')}."
                      if f.has(*larger, "builders") else f"More than {_hours(reach)} in the largest lane lengthens the build.")
        else:
            sentences.append(f"That is more than a smaller team finishes within its sprints, so the largest team of the rule set, "
                             f"{_count(builders, 'builder')}, is used.")
            change = "More or fewer hours in the largest lane change the number of sprints."
        if f.has("fact_record", *b, "inputs", "smaller_team_reach_hours"):
            sentences.append(f"{_hours(largest)} is above the {_n(f.inp(*b, 'smaller_team_reach_hours'))} that "
                             f"{_count(f.inp(*b, 'smaller_team_builders'), 'builder')} "
                             f"{'finishes' if _dec(f.inp(*b, 'smaller_team_builders')) == 1 else 'finish'} within "
                             f"{_count(f.inp(*b, 'smaller_team_max_sprints'), 'sprint')}, so a smaller team is not enough.")
        by_hours = f.inp(*s, "sprints_by_hours")
        if how == "rung_minimum":
            sentences.append(f"The hours alone would need {_count(by_hours, 'sprint')}, but a team of {_n(builders)} is planned for at least "
                             f"{_n(f.get(*step, 'minSprints'))}, so {_count(sprints, 'sprint')} apply.")
        else:
            sentences.append(f"The hours decide the sprints: {_n(sprints)}, each of {_weeks(sprint_weeks)}.")
        inputs = (f"Largest lane {_hours(largest)}. One builder works {_hours(per_week)} a week in sprints of {_weeks(sprint_weeks)}: "
                  f"{_hours(per_sprint)} a sprint.")
        arithmetic = f"{_n(largest)} ÷ ({_n(builders)} × {_n(per_sprint)}), rounded up, is {_count(by_hours, 'sprint')}."
        value = f"{_count(builders, 'builder')}, {_count(sprints, 'sprint')}"
    if rung != "none" and f.has("phases", "build"):
        build = ("derived", "phase:build")
        if f.has("fact_record", *build, "inputs", "adjusted_weeks"):
            sentences.append(f"So the rules give {f.phase('build', 'label')} {_weeks(f.inp(*build, 'weeks'))}; it was adjusted by hand to "
                             f"{_weeks(f.inp(*build, 'adjusted_weeks'))}, the time in which the lanes are staffed for their scoped hours.")
        else:
            sentences.append(f"So {f.phase('build', 'label')} runs for {_weeks(f.phase('build', 'weeks'))}: the time in which the lanes "
                             f"are staffed for their scoped hours.")
    return _entry(f, GROUP_TIMELINE, "builders", "Builders and sprints", value, sentences, [
        (INPUTS, inputs),
        (RULE, "The smallest team that finishes the largest lane within the sprints the rule set allows it is used, and each team has a "
               "least number of sprints. The builders set the length of the build; each lane is then staffed for its own hours."),
        (ARITHMETIC, arithmetic),
        (CHANGE, change),
    ], covers=["builders", "sprints"])


def _phase_facts(f: _Facts, key):
    d = ("derived", f"phase:{key}")
    return d, f.phase(key, "label"), f.inp(*d, "weeks"), f.branch(*d)


def _adjusted_to(f: _Facts, d):
    """The weeks a phase was adjusted to by hand (PLAN.md §72), or None when it has the weeks the rules gave it."""
    return f.inp(*d, "adjusted_weeks") if f.has("fact_record", *d, "inputs", "adjusted_weeks") else None


def _in_effect(f: _Facts, d, weeks):
    adjusted = _adjusted_to(f, d)
    return weeks if adjusted is None else adjusted


def _by_hand(f: _Facts, d, label) -> str | None:
    adjusted = _adjusted_to(f, d)
    return None if adjusted is None else f"{label} was then adjusted by hand to {_weeks(adjusted)}."


def _early_phases(run) -> dict:
    f = _Facts(run)
    pre, pre_label, pre_weeks, pre_branch = _phase_facts(f, "pre")
    disc, disc_label, disc_weeks, disc_branch = _phase_facts(f, "disc")
    s0, s0_label, s0_weeks, s0_branch = _phase_facts(f, "s0")
    minimum = f.par(*disc, "phases.discoveryMinWeeks")
    threshold = f.par(*s0, "phases.sprint0Threshold")
    sentences = [
        f"{pre_label} is {_weeks(pre_weeks)} because this is a new logo at High complexity." if pre_branch == "new_logo_high"
        else f"{pre_label} is at its standard {_weeks(pre_weeks)}.",
        f"{disc_label} is {_weeks(disc_weeks)}, half the {_n(f.inp(*disc, 'sprints'))} sprints, rounded down." if disc_branch == "half_the_sprints"
        else f"{disc_label} is at its minimum of {_weeks(disc_weeks)}.",
        f"{s0_label} is {_weeks(s0_weeks)} because there are more than {_count(threshold, 'sprint')}." if s0_branch == "large"
        else f"{s0_label} is at its standard {_weeks(s0_weeks)}.",
        _by_hand(f, pre, pre_label), _by_hand(f, disc, disc_label), _by_hand(f, s0, s0_label),
    ]
    if _spans(run, "pre", "s0", "build"):
        sentences.append(f"Together they take weeks {_n(f.phase('pre', 'start_week'))} to {_n(f.phase('s0', 'end_week'))}, "
                         f"before {f.phase('build', 'label')} starts in week {_n(f.phase('build', 'start_week'))}.")
    return _entry(f, GROUP_TIMELINE, "phases_early", ", ".join([pre_label, disc_label, s0_label]),
                  f"{_n(_in_effect(f, pre, pre_weeks))}, {_n(_in_effect(f, disc, disc_weeks))} and {_n(_in_effect(f, s0, s0_weeks))} weeks", sentences, [
        (INPUTS, f"{_count(f.inp(*disc, 'sprints'), 'sprint')}."),
        (RULE, f"{pre_label} has its own length for a new logo at High complexity. {disc_label} is the larger of {_weeks(minimum)} and "
               f"half the sprint count, rounded down. {s0_label} has its own length above {_count(threshold, 'sprint')}."),
        (CHANGE, "A longer or shorter build, or a new logo at High complexity."),
    ], covers=["phase:pre", "phase:disc", "phase:s0"])


def _build_phase(run) -> dict:
    f = _Facts(run)
    d, label, weeks, branch = _phase_facts(f, "build")
    sprint_weeks = f.par(*d, "time.sprintLengthWeeks")
    arithmetic = None
    if branch == "none":
        sentences = [f"There is nothing to build, so {label} takes no weeks.",
                     "No lane is staffed in it, and the shared roles have no build load to follow."]
    else:
        adjusted = _adjusted_to(f, d)
        sentences = [f"It starts from the {_count(f.inp(*d, 'sprints'), 'sprint')} the builders need for the largest lane.",
                     f"{label} runs for {_weeks(weeks)} in sprints of {_weeks(sprint_weeks)}, "
                     f"from week {_n(f.inp(*d, 'start_week'))} to week {_n(f.inp(*d, 'end_week'))}." if adjusted is None else
                     f"By the rules {label} runs for {_weeks(weeks)} in sprints of {_weeks(sprint_weeks)}. It was then adjusted by hand to "
                     f"{_weeks(adjusted)}, from week {_n(f.inp(*d, 'start_week'))} to week {_n(f.inp(*d, 'end_week'))}.",
                     "The build lanes are staffed for their scoped hours in these weeks, and the shared roles are sized on what the build team works in one of them."]
        arithmetic = f"{_n(f.inp(*d, 'sprints'))} × {_n(sprint_weeks)} = {_weeks(weeks)}."
    return _entry(f, GROUP_TIMELINE, "phase:build", label, _weeks(_in_effect(f, d, weeks)), sentences, [
        (RULE, f"{label} lasts the number of sprints times the length of a sprint."),
        (ARITHMETIC, arithmetic),
        (CHANGE, "More or fewer sprints."),
    ], covers=["phase:build"])


def _late_phases(run) -> dict:
    f = _Facts(run)
    uat, uat_label, uat_weeks, uat_branch = _phase_facts(f, "uat")
    train, train_label, train_weeks, train_branch = _phase_facts(f, "train")
    disc_label = f.phase("disc", "label")
    discovery = f.inp(*uat, "discovery_weeks")                        # the length Discovery actually has in this run
    small_max = f.par(*train, "phases.trainingSmallMaxSprints")
    if uat_branch == "discovery_plus_high":
        first = (f"{uat_label} is {_weeks(uat_weeks)}: the {_n(discovery)} of {disc_label} plus "
                 f"{_n(f.par(*uat, 'phases.uatExtraWeeksHigh'))} for High complexity.")
    else:
        first = f"{uat_label} matches {disc_label}: {_weeks(uat_weeks)}."
    if train_branch == "small":
        second = f"{train_label} is {_weeks(train_weeks)} because the build has {_n(small_max)} or fewer sprints."
    elif train_branch == "large":
        second = (f"{train_label} is {_weeks(train_weeks)} because the build has more than "
                  f"{_count(f.par(*train, 'phases.trainingLargeMinSprints'), 'sprint')}.")
    else:
        second = (f"{train_label} is {_weeks(train_weeks)} because the build is between the short and the long: over {_n(small_max)} "
                  f"sprints and up to {_n(f.par(*train, 'phases.trainingLargeMinSprints'))}.")
    third = None
    second = " ".join(x for x in (second, _by_hand(f, uat, uat_label), _by_hand(f, train, train_label)) if x)
    if _spans(run, "uat", "train"):
        third = f"They follow the build, from week {_n(f.phase('uat', 'start_week'))} to week {_n(f.phase('train', 'end_week'))}."
    return _entry(f, GROUP_TIMELINE, "phases_late", f"{uat_label} and {train_label}",
                  f"{_n(_in_effect(f, uat, uat_weeks))} and {_n(_in_effect(f, train, train_weeks))} weeks",
                  [first, second, third], [
        (INPUTS, f"{disc_label} {_weeks(discovery)}; {_count(f.inp(*train, 'sprints'), 'sprint')}."),
        (RULE, f"{uat_label} matches {disc_label}, with extra time at High complexity. {train_label} is set by the number of sprints."),
        (CHANGE, "High complexity, or a longer or shorter build."),
    ], covers=["phase:uat", "phase:train"])


def _closing_phases(run) -> dict:
    f = _Facts(run)
    g, go_label, go_weeks, _gb = _phase_facts(f, "golive")
    p, post_label, post_weeks, _pb = _phase_facts(f, "post")
    return _entry(f, GROUP_TIMELINE, "phases_close", f"{go_label} and {post_label}",
                  f"{_n(_in_effect(f, g, go_weeks))} and {_n(_in_effect(f, p, post_weeks))} weeks",
                  [f"Both are fixed lengths in the rule set: {go_label} is {_weeks(go_weeks)} and {post_label} is {_weeks(post_weeks)}.",
                   _by_hand(f, g, go_label), _by_hand(f, p, post_label),
                   f"They close the project, from week {_n(f.phase('golive', 'start_week'))} to week {_n(f.phase('post', 'end_week'))}, "
                   f"whatever the scope." if _spans(run, "golive", "post") else None], [
        (RULE, "Fixed lengths, whatever the scope."),
        (CHANGE, "Only a new rule set."),
    ], covers=["phase:golive", "phase:post"])


def _total_weeks(run) -> dict:
    f = _Facts(run)
    d = ("derived", "total_weeks")
    total = f.inp(*d, "total_weeks")
    parts = [f.inp(*d, f"{k}_weeks") for k in PHASE_KEYS]
    return _entry(f, GROUP_TIMELINE, "total_weeks", "Total length", _weeks(total),
                  ["The phases run one after another with no overlap, so the project length is their sum.",
                   f"The rules calculate {_weeks(f.inp(*d, 'calculated_total_weeks'))}; the timeline was then adjusted by hand."
                   if f.has("fact_record", *d, "inputs", "calculated_total_weeks") else None,
                   f"The project runs from week {_n(f.phase('pre', 'start_week'))} to week {_n(total)}, and every role that spans the "
                   f"project is staffed across all of those weeks." if _dec(total) > 0 and _spans(run, "pre") else None], [
        (RULE, "The length of the project is the sum of its phases."),
        (ARITHMETIC, f"{' + '.join(_n(p) for p in parts)} = {_weeks(total)}."),
    ], covers=["total_weeks"])


def _timeline_adjusted(run) -> dict | None:
    """The timeline adjusted by hand (PLAN.md §72): each adjusted phase with the weeks the rules gave it and the weeks
    it has now, the reason as entered, the project's length before and after, and the estimate on the calculated
    timeline. None when the timeline is the calculated one."""
    f = _Facts(run)
    base = ("fact_record", "adjustments", "timeline")
    if not f.has(*base, "phases"):
        return None
    sentences, reasons = [], []
    for i in range(f.get(*base, "phases", "#")):
        at = (*base, "phases", i)
        label, was, to = f.get(*at, "label"), f.get(*at, "calculated_weeks"), f.get(*at, "weeks")
        moved = _dec(to) - _dec(was)
        if moved == 0:
            continue
        text = f"{label} was {'lengthened' if moved > 0 else 'shortened'} by {_weeks(abs(moved))}, from {_n(was)} to {_n(to)}"
        if f.has(*at, "delta_sprints") and _dec(f.get(*at, "delta_sprints")) != 0:
            by = _dec(f.get(*at, "delta_sprints"))
            text += f" ({_count(abs(by), 'sprint')} {'more' if by > 0 else 'fewer'})"
        sentences.append(text + ".")
        if f.has(*at, "reason"):
            reasons.append(f"{label}: {f.get(*at, 'reason')}")
    total_was, total_to = f.get(*base, "base_total_weeks"), f.get(*base, "total_weeks")
    sentences.append(f"The project runs for {_weeks(total_to)} in place of the {_n(total_was)} the rules calculate.")
    sentences.append("The staffing plan is built on the adjusted phases by the same rules, so every role's weeks and hours, and the price, follow.")
    if f.has(*base, "rule_totals", "revenue") and f.has("totals", "revenue"):
        sentences.append(f"On the calculated timeline the rules staff {_hours(f.get(*base, 'rule_totals', 'staffed_hours'))} for "
                         f"{_money(f.get(*base, 'rule_totals', 'revenue'))}; on this one, {_hours(f.get('totals', 'staffed_hours'))} for "
                         f"{_money(f.get('totals', 'revenue'))}.")
    return _entry(f, GROUP_TIMELINE, "timeline_adjusted", "Timeline adjusted by hand", f"{_weeks(total_to)} in place of {_n(total_was)}",
                  sentences, [
        (RULE, "The estimator may lengthen or shorten any phase. The rules are not changed: they are applied to the adjusted phases."),
        ("Reason", " ".join(f"{r}." if not r.endswith(".") else r for r in reasons) or None),
        (CHANGE, "Returning the timeline to the calculated one."),
    ], covers=["timeline_adjusted"])


# ---------------- roles ----------------

def _step_cause(raw, step, lowest, highest) -> str:
    """Why a weekly figure is what it is, in the workbook's steps: capped, raised, rounded, or exact."""
    raw, step, lowest, highest = _dec(raw), _dec(step), _dec(lowest), _dec(highest)
    if raw > highest:
        return f"capped at the maximum of {_hours(highest)} a week"
    nearest = (raw / step).quantize(Decimal(1), rounding=ROUND_HALF_UP) * step
    if nearest < lowest:
        return f"raised to the minimum of {_hours(lowest)} a week"
    return f"rounded to the nearest {_hours(step)}" if nearest != raw else "with no rounding needed"


def _steps(f: _Facts, key):
    r = ("rows", key)
    return f.par(*r, "rounding.step"), f.par(*r, "rounding.min"), f.par(*r, "rounding.max")


def _lane(run, lane_key, row_keys) -> dict:
    f = _Facts(run)
    first = row_keys[0]
    r = ("rows", first)
    build_label = f.phase("build", "label")
    role, resource = _scope_role(f, first), f.role(first)
    platform = str(f.platform(first)).replace(" (additional)", "")
    title = f"{role} ({platform})"
    scoped, build_weeks = f.inp(*r, "scoped_hours"), f.inp(*r, "build_weeks")
    people, full_rate = f.inp(*r, "full_time"), f.inp(*r, "full_time_rate")
    part_rate, part_weeks = f.inp(*r, "part_time_rate"), f.inp(*r, "part_time_weeks")
    full_week = f.par(*r, "time.hoursPerFteWeek")
    staffed_by = "" if " ".join(str(resource).split()).lower() == " ".join(str(role).split()).lower() else f", staffed by an {resource}" if str(resource)[:1] in "AEIOU" else f", staffed by a {resource}"
    sentences, tails = [f"It starts from the {_hours(scoped)} of {role} scope on {platform}{staffed_by}, "
                        f"to be worked within the {_count(build_weeks, 'build week')}."], {}
    gap = ""
    for key in row_keys:
        if f.has("fact_record", "rows", key, "inputs", "part_time_gap_from_week"):
            a, b = f.inp("rows", key, "part_time_gap_from_week"), f.inp("rows", key, "part_time_gap_to_week")
            span = f"in week {_n(a)}" if _dec(a) == _dec(b) else f"from week {_n(a)} to week {_n(b)}"
            gap = f", with no hours {span}, the rest of {build_label}"
    for key in row_keys:
        branch = f.branch("rows", key)
        kind = branch.replace("+post_build", "")
        if branch.endswith("+post_build"):
            tails[kind] = f.inp("rows", key, "post_build_hours")
        # T2, T3 (QA review of P13): a full week is full time, and one person is one
        if kind == "full_time":
            sentences.append(f"{_count(people, 'person works', 'people work')} full time through {build_label}, at {_hours(full_rate)} a week"
                             f"{' each' if _dec(people) > 1 else ''}.")
        elif kind == "part_time_additional":
            how = "full time" if _dec(part_rate) >= _dec(full_week) else "part time"
            sentences.append(f"One additional person works {how}, {_hours(part_rate)} a week for {_weeks(part_weeks)}{gap}.")
        elif _dec(part_rate) >= _dec(full_week):
            sentences.append(f"The scope fills one person, who works full time, {_hours(part_rate)} a week for {_weeks(part_weeks)}{gap}.")
        else:
            sentences.append(f"The scope fills less than one person, so one person works part time, {_hours(part_rate)} a week for "
                             f"{_weeks(part_weeks)}{gap}.")
    if tails:
        span = f"from week {_n(f.inp(*r, 'post_build_from_week'))} to week {_n(f.inp(*r, 'post_build_to_week'))}"
        part = tails.get("part_time_additional", tails.get("part_time_only"))
        if "full_time" in tails and part is not None:
            who = "the full-time people stay on" if _dec(people) > 1 else "the full-time person stays on"
            together = " together" if _dec(people) > 1 else ""
            sentences.append(f"After the last sprint {who} at {_hours(tails['full_time'])} a week{together} and the "
                             f"additional person at {_n(part)}, {span}.")
        elif "full_time" in tails:
            sentences.append(f"After the last sprint {'that person stays' if _dec(people) == 1 else 'they stay'} on at "
                             f"{_hours(tails['full_time'])} a week{'' if _dec(people) == 1 else ' together'}, {span}.")
        else:
            sentences.append(f"After the last sprint that person stays on at {_hours(part)} a week, {span}.")
    allocated, short, over = f.inp(*r, "allocated"), f.inp(*r, "unstaffed_hours"), f.inp(*r, "overstaffed_hours")
    if _dec(short) > 0:
        sentences.append(f"In {build_label} the lane is staffed for {_hours(allocated)}, {_hours(short)} short of its scope.")
    elif _dec(over) > 0:
        sentences.append(f"In {build_label} the lane is staffed for {_hours(allocated)}, {_hours(over)} more than its scope.")
    else:
        sentences.append(f"In {build_label} the lane is staffed for {_hours(allocated)}, all of its scope.")
    step, lowest, highest = _steps(f, first)
    worked = []
    if _dec(people) > 0:
        worked.append(f"{_n(people)} × {_n(full_rate)} hours × {_count(build_weeks, 'build week')} = {_hours(f.inp(*r, 'full_time_hours'))}.")
    if _dec(part_rate) > 0:
        worked.append(f"{'The remaining ' if _dec(people) > 0 else 'The '}{_hours(f.inp(*r, 'remainder'))}: {_n(part_rate)} hours a week for "
                      f"{_weeks(part_weeks)} = {_hours(f.inp(*r, 'part_time_hours'))}.")
    if _dec(over) > 0:
        worked.append(f"Staffed in {build_label}: {_hours(allocated)} against {_n(scoped)} scoped. The part-time figure moves in steps of "
                      f"{_n(step)} hours a week and in whole weeks, which staffs {_hours(over)} more than scoped.")
    elif _dec(short) > 0:
        worked.append(f"Staffed in {build_label}: {_hours(allocated)} against {_n(scoped)} scoped. The part-time figure moves in steps of "
                      f"{_n(step)} hours a week and in whole weeks, which leaves {_hours(short)} unstaffed.")
    else:
        worked.append(f"Staffed in {build_label}: {_hours(allocated)}, all that is scoped.")
    resource = f.param_like("rows", first, "locationMap.")
    location = f"This lane is staffed by {resource}." if resource else None
    if resource and f.has("settings", "location"):
        location = f"Development team location is {f.get('settings', 'location')}, so this lane is staffed by {resource}."
    return _entry(f, GROUP_ROLES, lane_key, title, "Build lane", sentences, [
        (INPUTS, f"{_count(scoped, 'scoped hour')} over {_count(build_weeks, 'build week')}. The timeline's {_count(f.inp(*r, 'builders'), 'builder')} "
                 f"set how long {build_label} is; the people on this lane are what its own hours need in that time."),
        (RULE, f"Full-time people first, {_hours(f.par(*r, 'time.hoursPerFteWeek'))} a week each; any remainder goes to one more person, "
               f"in steps of {_n(step)} hours a week (at least {_n(lowest)}, at most {_n(highest)}), for only the weeks needed. After the last "
               f"sprint, the people staffed in it stay at {_pct(f.par(*r, 'buildRoles.postBuildPct'))} of their hours, in the same steps."),
        (ARITHMETIC, " ".join(worked)),
        (CHANGE, "More or fewer hours on this platform and role, or a longer or shorter build."),
        (LOCATION, location),
    ], covers=row_keys, notes=_adjusted_notes(f, row_keys))


def _share_arithmetic(f: _Facts, key, weekly_name="weekly_hours") -> str:
    r = ("rows", key)
    pct, load, share = f.inp(*r, "pct"), f.inp(*r, "weekly_build_load"), f.inp(*r, "share")
    weekly = f.inp(*r, weekly_name)
    worked = f"{_pct(pct)} of {_n(load)} = {_n(share)}" if _exact(share) and _exact(load) else f"{_pct(pct)} of the weekly build load"
    return f"{_name(f, key)}: {worked}, so {_hours(weekly)} a week."


def _in_all(f: _Facts, key) -> str:
    """A row's hours as the rules gave them, over its span."""
    r = ("rows", key)
    return f"{_name(f, key)}: {_hours(f.inp(*r, 'hours'))} from week {_n(f.inp(*r, 'from_week'))} to week {_n(f.inp(*r, 'to_week'))}."


def _bands(f: _Facts, key) -> list:
    return f.each("fact_record", "rows", key, "params", "ratioRoles.bands")


def _held_sentence(f: _Facts, keys, bands) -> str | None:
    held = [k for k in keys if f.branch("rows", k) == HELD]
    if not held:
        return None
    names = _unique(_name(f, k) for k in held)
    return (f"The share of {_listed(names)} is above what one person gives, so {'it is' if len(names) == 1 else 'they are'} "
            f"held at the highest value, {_hours(bands[-1])} a week.")


def _shared(run, keys) -> dict:
    f = _Facts(run)
    bands = _bands(f, keys[0])
    sentences = [f"Each is set at a share of what the build team works in a week, rounded to the nearest of {_listed([_n(b) for b in bands], 'or')} "
                 f"hours, and holds that level from the first week to the last.", _held_sentence(f, keys, bands)]
    rule = f"A percentage of the weekly build load, rounded to the nearest of {_listed([_n(b) for b in bands], 'or')} hours a week; a tie goes up."
    architects = [k for k in keys if k.startswith("sa|")]
    if architects:
        a = ("rows", architects[0])
        rule += (f" One {f.par(*a, 'staffing.roleNames.solutionArchitect')} for each platform with at least "
                 f"{_count(f.par(*a, 'ratioRoles.solutionArchitectMinPlatformHours'), 'build hour')}; "
                 f"none for {f.par(*a, 'platformLabels.mulesoft')}.")
    whole = [k for k in keys if not k.startswith("sa|")]
    inputs = f"The build team works {_hours(f.inp('rows', whole[0], 'weekly_build_load'))} in a build week." if whole else None
    lanes = _lane_keys(run)
    if lanes:
        total = f" {_hours(f.inp('rows', whole[0], 'weekly_build_load'))} in all," if whole else ""
        sentences.insert(0, f"They start from what the build team works in one build week,{total} lane by lane: "
                         + "; ".join(f"{_lane_name(f, k)} {_hours(f.inp('rows', k, 'weekly_load'))}" for k in lanes) + ".")
    if architects:
        sentences.append(f"A {f.role(architects[0])} takes its share of its own platform's lanes only.")
    sentences.append("Here that gives " + _listed([f"the {_name(f, k)} {_hours(f.inp('rows', k, 'weekly_hours'))} "
                                                   f"({_pct(f.inp('rows', k, 'pct'))} of {_n(f.inp('rows', k, 'weekly_build_load'))})" for k in keys])
                     + f" a week, from week {_n(f.inp('rows', keys[0], 'from_week'))} to week {_n(f.inp('rows', keys[0], 'to_week'))}.")
    return _entry(f, GROUP_ROLES, "shared", ", ".join(_unique(f.role(k) for k in keys)), "Shared roles", sentences, [
        (INPUTS, inputs),
        (RULE, rule),
        (ARITHMETIC, " ".join(_share_arithmetic(f, k) for k in keys) + " " + " ".join(_in_all(f, k) for k in keys)),
        (CHANGE, "More or fewer people in the build lanes."),
    ], covers=keys, notes=_adjusted_notes(f, keys))


def _not_staffed(f: _Facts, key) -> str:
    """The scoped hours a rounded weekly figure leaves unstaffed, when there are any."""
    if not f.has("fact_record", "rows", key, "inputs", "scoped_hours_not_staffed"):
        return ""
    left = f.inp("rows", key, "scoped_hours_not_staffed")
    return f" {_count(left, 'scoped hour is', 'scoped hours are')} not staffed." if _dec(left) > 0 else ""


def _span_share(run, key, opening) -> dict:
    """Offshore QA and the MuleSoft Data Architect: a share that starts with Build."""
    f = _Facts(run)
    r = ("rows", key)
    bands = _bands(f, key)
    start, end = f.inp(*r, "from_week"), f.inp(*r, "to_week")
    build_label = f.phase("build", "label")
    sentences = [opening(f), f"It starts with {build_label} in week {_n(start)} and runs to week {_n(end)}, at the nearest of "
                             f"{_listed([_n(b) for b in bands], 'or')} hours to its share of the weekly build load.",
                 _held_sentence(f, [key], bands),
                 f"That load is {_hours(f.inp(*r, 'weekly_build_load'))} a week, and its share of it gives {_hours(f.inp(*r, 'weekly_hours'))} "
                 f"a week: {_hours(f.inp(*r, 'hours'))} in all."]
    return _entry(f, GROUP_ROLES, key, _name(f, key), f"From week {_n(start)}", sentences, [
        (RULE, f"A percentage of the weekly build load, rounded to the nearest of {_listed([_n(b) for b in bands], 'or')} hours a week, "
               f"from the first week of {build_label} to the last week of the project."),
        (ARITHMETIC, _share_arithmetic(f, key) + " " + _in_all(f, key)),
        (CHANGE, "More or fewer people in the build lanes, or a different role tier."),
    ], covers=[key], notes=_adjusted_notes(f, [key]))


def _qa_opening(f: _Facts) -> str:
    return f"{f.role('qa')} is staffed because the role tier is {_tier(f.inp('rows', 'qa', 'role_tier'))}, above the lowest."


def _mule_opening(f: _Facts) -> str:
    return f"{f.platform('damule')} development carries a {f.role('damule')}, sized on that lane alone."


def _change_management(run) -> dict:
    f = _Facts(run)
    r = ("rows", "cm")
    role = f.role("cm")
    scoped, weeks, weekly, staffed = f.inp(*r, "scoped_hours"), f.inp(*r, "total_weeks"), f.inp(*r, "weekly_hours"), f.inp(*r, "hours")
    step, lowest, highest = _steps(f, "cm")
    cause = _step_cause(f.inp(*r, "per_week"), step, lowest, highest)
    sentences = [f"It starts from the scope's own {role} lines, not from the build.",
                 f"The {_hours(scoped)} of {role} in scope are spread over the {_weeks(weeks)} of the project."]
    against = f"{_hours(staffed)} are staffed against the {_n(scoped)} scoped"
    if f.branch("rows", "cm") == "capped":
        sentences.append(f"That would be more than one person works, so the role is capped at {_hours(weekly)} a week: {against}.")
    elif cause.startswith("raised"):
        sentences.append(f"That is less than the least a person is staffed for, so the role is raised to {_hours(weekly)} a week: {against}.")
    elif cause.startswith("rounded"):
        sentences.append(f"Rounded to the nearest {_hours(step)} that is {_hours(weekly)} a week: {against}.")
    else:
        sentences.append(f"That is {_hours(weekly)} a week: {against}.")
    sentences.append("So the role is on the project from its first week to its last, at the same weekly figure throughout.")
    return _entry(f, GROUP_ROLES, "cm", role, "Scoped hours", sentences, [
        (RULE, f"{_pct(f.inp(*r, 'pct'))} of the scoped hours, spread over the whole project and rounded to {_hours(step)}, "
               f"between {_n(lowest)} and {_n(highest)} a week."),
        (ARITHMETIC, f"{_pct(f.inp(*r, 'pct'))} of {_n(scoped)} hours ÷ {_weeks(weeks)}, {cause}, is {_hours(weekly)} a week. "
                     f"{_n(weekly)} × {_n(weeks)} = {_hours(staffed)}." + _not_staffed(f, "cm")),
        (CHANGE, "More or fewer scoped hours, or a longer or shorter project."),
    ], covers=["cm"], notes=_adjusted_notes(f, ["cm"]))


def _assessment(run) -> dict:
    f = _Facts(run)
    r = ("rows", "daa")
    scoped, rate = f.inp(*r, "scoped_hours"), f.par(*r, "scopedRoles.dataArchitectAssessmentHrsPerWeek")
    start, end, staffed, needed = f.inp(*r, "from_week"), f.inp(*r, "to_week"), f.inp(*r, "hours"), f.inp(*r, "weeks_needed")
    disc_label = f.phase("disc", "label")
    if f.branch("rows", "daa") == "truncated":
        sentences = [f"The {_hours(scoped)} of assessment are worked at {_hours(rate)} a week from the first week of {disc_label}.",
                     f"They need {_weeks(needed)} from week {_n(start)}, but the project ends before that, at week "
                     f"{_n(f.inp(*r, 'total_weeks'))}, so {_n(staffed)} of the {_hours(scoped)} are staffed."]
        worked = f"{_n(scoped)} hours ÷ {_n(rate)} a week, rounded up, is {_weeks(needed)}; the project has room for {_hours(staffed)}."
    else:
        sentences = [f"The {_hours(scoped)} of assessment are worked at {_hours(rate)} a week in whole weeks from the first week of {disc_label}, "
                     f"week {_n(start)} to week {_n(end)}, which fits inside the project.",
                     f"{_hours(staffed)} are staffed against the {_n(scoped)} scoped."]
        worked = f"{_n(scoped)} hours ÷ {_n(rate)} a week, rounded up, is {_weeks(needed)}; {_n(needed)} × {_n(rate)} = {_hours(staffed)}."
    sentences.append("It is staffed for the assessment's own hours: the size of the build does not change it.")
    return _entry(f, GROUP_ROLES, "daa", _name(f, "daa"), "Scoped hours", sentences, [
        (RULE, f"Assessment hours in scope are worked at a set number of hours a week, in whole weeks, starting with {disc_label}, until they "
               f"are done or the project ends."),
        (ARITHMETIC, worked),
        (CHANGE, "More or fewer assessment hours in scope."),
    ], covers=["daa"], notes=_adjusted_notes(f, ["daa"]))


def _fixed(run, keys) -> dict:
    f = _Facts(run)
    level = f.branch("rows", keys[0]).capitalize()
    tier = _tier(f.inp("derived", "role_tier", "role_tier")) if f.has("fact_record", "derived", "role_tier") else level
    sentences = [f"{'They start' if len(keys) > 1 else 'It starts'} from the role tier, {tier}, which the complexity and the size set together.",
                 f"{'Both are' if len(keys) > 1 else 'It is'} at the {level} weekly level for the whole project.",
                 "The hours do not scale with the scope, so a longer project carries more of them."]
    worked = [f"{f.role(k)}: {_hours(f.inp('rows', k, 'weekly_hours'))} a week from week {_n(f.inp('rows', k, 'from_week'))} to week "
              f"{_n(f.inp('rows', k, 'to_week'))}." for k in keys]
    return _entry(f, GROUP_ROLES, "fixed", ", ".join(f.role(k) for k in keys), "Fixed weekly roles", sentences, [
        (RULE, "A fixed number of hours a week for each of these roles, set by the role tier."),
        (ARITHMETIC, " ".join(worked)),
        (CHANGE, "A different complexity, or build hours that cross a size boundary."),
    ], covers=keys, notes=_adjusted_notes(f, keys))


def _absent(run) -> list[dict]:
    """The roles the rules could have staffed on this scope and did not, each with why."""
    absent = {e["key"]: e["branch"] for e in run["fact_record"].get("absent") or []}
    lane_rows = [e["key"] for e in run["fact_record"]["rows"] if e["key"].startswith("lane:")]
    out = []
    architects = [k for k in absent if k.startswith("sa|")]
    if architects:
        f = _Facts(run)
        a = ("absent", architects[0])
        role, minimum = f.par(*a, "staffing.roleNames.solutionArchitect"), f.par(*a, "ratioRoles.solutionArchitectMinPlatformHours")

        def platform(key):
            rows = [k for k in lane_rows if k.startswith(f"lane:{key.split('|', 1)[1]}|")]
            rows.sort(key=lambda k: k.endswith("|pt"))
            return f.platform(rows[0]).replace(" (additional)", "") if rows else None

        small = [k for k in architects if absent[k] == "below_minimum"]
        names = [n for n in (platform(k) for k in small) if n]
        sentences, listed = [], []
        if small:
            who = _listed(names) if len(names) == len(small) else "Some platforms"
            sentences.append(f"{who} {'has' if len(small) == 1 else 'have'} fewer than {_count(minimum, 'build hour')}, so no {role} is "
                             f"staffed for {'it' if len(small) == 1 else 'them'}.")
            listed = [f"{platform(k) or 'A platform'}: {_count(f.inp('absent', k, 'platform_build_hours'), 'build hour')}." for k in small]
        if any(absent[k] == "mulesoft" for k in architects):
            sentences.append(f"{f.par(*a, 'platformLabels.mulesoft')} has no {role} by rule.")
        if any(e["key"].startswith("sa|") for e in run["fact_record"]["rows"]):
            sentences.append(f"Each platform's build is checked on its own, so the {role} staffed elsewhere is unchanged, and no hours of the "
                             f"role are priced for these platforms.")
        else:
            sentences.append(f"Each platform's build is checked on its own, and no platform of this estimate has one, so no hours of the "
                             f"role are priced.")
        out.append(_entry(f, GROUP_ROLES, "absent:sa", role, "Not staffed on every platform", sentences, [
            (INPUTS, " ".join(listed)),
            (RULE, f"One {role} for each platform with at least {_count(minimum, 'build hour')}; none for {f.par(*a, 'platformLabels.mulesoft')}."),
            (CHANGE, f"{_count(minimum, 'build hour')} or more on the platform."),
        ], covers=[f"absent:{k}" for k in architects]))
    if "qa" in absent:
        f = _Facts(run)
        role = f.par("absent", "qa", "staffing.roleNames.offshoreQa")
        out.append(_entry(f, GROUP_ROLES, "absent:qa", role, "Not staffed",
                          [f"There is no {role} because the role tier is {_tier(f.inp('absent', 'qa', 'role_tier'))}, the lowest.",
                           "Here the chosen complexity and the size both give that tier, so the role has no hours and no price in this estimate."], [
            (RULE, f"QA is staffed when the role tier is {COMPLEXITIES[1]} or higher."),
            (CHANGE, "A higher complexity, or enough build hours for a larger size."),
        ], covers=["absent:qa"]))
    if "damule" in absent:
        f = _Facts(run)
        a = ("absent", "damule")
        mule, role = f.par(*a, "platformLabels.mulesoft"), f.par(*a, "staffing.roleNames.dataArchitect")
        developer, consultant = f.par(*a, "scopeRoleLabels.developer"), f.par(*a, "scopeRoleLabels.consultant")
        out.append(_entry(f, GROUP_ROLES, "absent:damule", f"{role} ({mule})", "Not staffed",
                          [f"{mule} has {consultant} hours only, {_n(f.inp(*a, 'consultant_hours'))}, and its {role} follows {developer} hours, "
                           f"so none is staffed.", f"The {consultant} hours on {mule} are still built and priced in their own lane."], [
            (RULE, f"A {role} is staffed for {mule} on the weekly load of its {developer} lane."),
            (CHANGE, f"{developer} hours on {mule}."),
        ], covers=["absent:damule"]))
    for key, name in (("pc", "staffing.roleNames.principal"), ("td", "staffing.roleNames.technicalDirector")):
        if key in absent:
            f = _Facts(run)
            role = f.par("absent", key, name)
            out.append(_entry(f, GROUP_ROLES, f"absent:{key}", role, "Not staffed",
                              [f"There is no {role} at the {_tier(f.inp('absent', key, 'role_tier'))} role tier: the rule set gives the role no hours there.",
                               "So the role is left out of the staffing plan and the price of this estimate."], [
                (RULE, "A fixed number of hours a week, set by the role tier; a tier with none leaves the role out."),
                (CHANGE, "A higher complexity, or enough build hours for a larger size."),
            ], covers=[f"absent:{key}"]))
    return out


def _roles(run) -> list[dict]:
    keys = [e["key"] for e in run["fact_record"]["rows"]]
    branch = {e["key"]: e["branch"] for e in run["fact_record"]["rows"]}
    out = []
    lanes: dict[str, list] = {}
    for key in keys:
        if key.startswith("lane:"):
            lanes.setdefault(key.rsplit("|", 1)[0], []).append(key)
    out += [_lane(run, lane_key, row_keys) for lane_key, row_keys in lanes.items()]
    shared = [k for k in keys if k in ("pm", "ba") or (k.startswith("sa|") and branch[k] in SHARED_BRANCHES)]
    if shared:
        out.append(_shared(run, shared))
    if "qa" in keys:
        out.append(_span_share(run, "qa", _qa_opening))
    if "damule" in keys:
        out.append(_span_share(run, "damule", _mule_opening))
    if "cm" in keys:
        out.append(_change_management(run))
    if "daa" in keys:
        out.append(_assessment(run))
    fixed = [k for k in keys if k in ("pc", "td")]
    if fixed:
        out.append(_fixed(run, fixed))
    return out + _absent(run)


# ---------------- price ----------------

def _revenue(run) -> dict | None:
    f = _Facts(run)
    if not f.has("totals", "revenue"):
        return None
    revenue = f.get("totals", "revenue")
    notes = []
    if f.has("fact_record", "adjustments", "rule_totals", "revenue"):
        by_rules = f.get("fact_record", "adjustments", "rule_totals", "revenue")
        if _dec(by_rules) != _dec(revenue):
            notes.append(f"Hand adjustments moved it from {_money(by_rules)}.")
    location = None
    if f.has("settings", "location"):
        builders = _unique(f.role(e["key"]) for e in run["fact_record"]["rows"] if e["key"].startswith("lane:"))
        location = f"Development team location is {f.get('settings', 'location')}."
        if builders:
            location += f" The build lanes are staffed and priced as {_listed(builders)}."
    return _entry(f, GROUP_PRICE, "revenue", "Revenue", _money(revenue),
                  [f"It starts from the staffing plan: {_count(f.get('rows', '#'), 'row')}, {_hours(f.get('totals', 'staffed_hours'))} in all.",
                   "Each role's hours are priced at its bill rate on the rate card, and the full estimate is their sum.",
                   f"That gives {_money(revenue)} before any contingency."], [
        (RULE, "Hours × bill rate for every row; the estimate is the sum of the rows."),
        (ARITHMETIC, " ".join(f"{_name(f, r['row_key'])}: {_n(f.get('rows', r['row_key'], 'hours'))} × {_money(f.get('rows', r['row_key'], 'bill_rate'))} = "
                              f"{_money(f.get('rows', r['row_key'], 'revenue'))}." for r in run["rows"])),
        (LOCATION, location),
    ], notes=notes)


def _contingency(run, ticked: bool) -> dict:
    f = _Facts(run)
    d = ("derived", "contingency")
    risk = f.branch(*d).split(":", 1)[1]
    pct = f.inp(*d, "contingency_pct")
    sentences = ["It starts from the revenue and the risk level chosen for this estimate.",
                 "Contingency is set by the risk level and is added only when the box is ticked."]
    value = "Not included"
    if f.has("totals", "contingency"):
        amount = f.get("totals", "contingency")
        sentences.append(f"At {risk} risk it {'adds' if ticked else 'would add'} {_money(amount)}.")
        if ticked:
            value = f"{_pct(pct)} · {_money(amount)}"
    else:
        sentences.append(f"At {risk} risk it is {_pct(pct)} of revenue.")
    return _entry(f, GROUP_PRICE, "contingency", "Contingency", value, sentences, [
        (RULE, f"At {risk} risk the rule set gives {_pct(pct)} of revenue."),
        (CHANGE, "The risk level, and whether the box is ticked."),
    ], covers=["contingency"])


# ---------------- the description ----------------

def entries(fact_record, phases, rows, *, settings=None, totals=None, include_contingency=False) -> list[dict]:
    """The entries of the description, in the order they are shown. Empty for a run that has no
    fact record (a run made before the fact record was stored)."""
    if not fact_record or not fact_record.get("derived"):
        return []
    run = {"fact_record": fact_record, "phases": phases or [], "rows": rows or [], "settings": settings or {},
           "totals": totals or {}}
    out = [_build_hours(run), _not_counted(run), _size(run), _adjusted_lines(run),
           _builders(run), _early_phases(run), _build_phase(run), _late_phases(run), _closing_phases(run), _total_weeks(run), _timeline_adjusted(run),
           *_roles(run),
           _revenue(run), _contingency(run, bool(include_contingency))]
    return [e for e in out if e is not None]


def of(full_estimate: dict | None) -> list[dict]:
    """The description of a full estimate as the application serves it."""
    if not full_estimate:
        return []
    return entries(full_estimate.get("fact_record"), full_estimate.get("phases"), full_estimate.get("rows"),
                   settings=full_estimate.get("settings"), totals=full_estimate.get("totals"),
                   include_contingency=full_estimate.get("include_contingency", False))
