"""The `full_estimate` payload (handoff_v2/docs/09 §5.2) and its visibility rule (§7).

Built either from a stored run (what Results, the export, the connector and the console read)
or from an engine result that is not stored (Try changes, the publish impact preview). Both give
the same shape, so a screen cannot tell them apart. Cost, cost rates and margin before
contingency reach only ADMIN and MARGIN_VIEWER: `visible_to` strips them server-side
(TRD-V2-SEC-002, TRD-SEC-006); the gross margin stays for every estimator (BR-V2-07).
"""
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from ..factor import is_fixed_with_quantity
from ..identity import User
from . import describe, not_counted, timeline_adjustments

MARGIN_VIEW = ("ADMIN", "MARGIN_VIEWER")
BASIS_POINT = Decimal("0.0001")
CENT = Decimal("0.01")


def can_view_margin(user: User | None) -> bool:
    return bool(user) and bool(user.roles & set(MARGIN_VIEW))


def q4(x):
    return None if x is None else Decimal(x).quantize(BASIS_POINT, rounding=ROUND_HALF_UP)


def q2(x):
    return None if x is None else Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def route_label(route: str) -> str:
    """The route in words (document 12 §3 row 9): 'Developer lane, MuleSoft', 'Change management pool',
    'Not used by the rules'. Shared by Results, the export and the connector."""
    if route.startswith("lane:"):
        platform, kind = route[len("lane:"):].rsplit("|", 1)
        return f"{kind.capitalize()} lane, {platform}"
    return {"pool:cm": "Change management pool", "pool:da": "Data Architect pool", "excluded": "Not used by the rules",
            "none": "No hours"}.get(route, route)


def _num(x) -> str:
    d = Decimal(str(x))
    return f"{d:,.0f}" if d == d.to_integral_value() else f"{d.normalize():,f}"


def _pct(x) -> str:
    return f"{Decimal(str(x)) * 100:.0f} %" if (Decimal(str(x)) * 100) == (Decimal(str(x)) * 100).to_integral_value() else f"{Decimal(str(x)) * 100:.2f} %"


def explanations(derived: dict, totals: dict, settings: dict, params: dict | None, timeline: dict | None = None) -> dict:
    """Document 12 §1 principle 2: every derived value explained in one line that names its
    parameter, e.g. "Size Medium: 480 build hours, between 400 (P17) and 1,200 (P18)". Empty when
    the run's rule set is a version 1 row without parameters."""
    if not params:
        return {}
    size, tier, builders, sprints = derived["size"], derived["role_tier"], derived["builders"], derived["sprints"]
    if timeline:                # on an adjusted timeline the builders' line states the sprints the rules gave (PLAN.md §72)
        sprints = timeline["base_sprints"]
    build = _num(totals["build_hours"])
    small, medium = params["size"]["smallBelowHours"], params["size"]["mediumUpToHours"]
    if size == "Small":
        size_line = f"Size Small: {build} build hours, below {_num(small)} (P17)"
    elif size == "Medium":
        size_line = f"Size Medium: {build} build hours, between {_num(small)} (P17) and {_num(medium)} (P18)"
    else:
        size_line = f"Size Large: {build} build hours, above {_num(medium)} (P18)"
    levels = ("Low", "Medium", "High")
    tier_line = (f"Role tier {levels[tier - 1]}: the higher of complexity {settings['complexity']} and size {size} (Calc B15)"
                 if 1 <= tier <= 3 else f"Role tier {tier}")
    rung = next((r for r in params["builderLadder"] if r["builders"] == builders), None)
    if builders == 0:
        builders_line = "No builders: no lane carries hours"
    elif rung:
        top = "and up" if rung["maxSprints"] is None else f"to {rung['maxSprints']}"
        builders_line = (f"{builders} builder{'s' if builders != 1 else ''}: {sprints} sprints of {_num(params['time']['sprintLengthWeeks'])} weeks "
                         f"at {_num(params['time']['hoursPerFteWeek'])} h per week (ladder rung {rung['minSprints']} {top} sprints, Parameters A48:C50)")
    else:
        builders_line = f"{builders} builders, {sprints} sprints"
    risk = settings["risk"]
    pid = {"Low": "P19", "Medium": "P20", "High": "P21"}.get(risk, "P19–P21")
    contingency_line = f"Contingency {_pct(params['contingencyPct'][risk])} for {risk} risk ({pid})" if risk in params["contingencyPct"] else ""
    weeks_line = f"{derived['total_weeks']} weeks: the eight phases end to end, Build {derived['build_weeks']} weeks ({sprints} sprints × P2)"
    if timeline:
        weeks_line = (f"{derived['total_weeks']} weeks: the eight phases end to end, adjusted by hand from the {timeline['base_total_weeks']} "
                      f"the rules calculate; Build {derived['build_weeks']} weeks")
    return {"size": size_line, "role_tier": tier_line, "builders": builders_line, "contingency": contingency_line, "total_weeks": weeks_line}


def sprints_of(phases: list[dict], params: dict | None) -> list[dict]:
    """The Build phase cut into its sprints: Sprint 1..N of P2 weeks each (the rule set's
    time.sprintLengthWeeks), contiguous from Build's first week, the last one ending where Build
    ends. The Staffing plan heads its Build weeks with these, on Results and in the workbook, so a
    sprint boundary is the rules' and never the screen's guess."""
    build = next((p for p in phases if p["key"] == "build"), None)
    if not params or build is None or not build["weeks"]:
        return []
    length = max(1, int(params["time"]["sprintLengthWeeks"]))
    out, start = [], build["start_week"]
    while start <= build["end_week"]:
        end = min(start + length - 1, build["end_week"])
        out.append({"sprint": len(out) + 1, "label": f"Sprint {len(out) + 1}", "start_week": start, "end_week": end, "weeks": end - start + 1})
        start = end + 1
    return out


def described(payload: dict) -> dict:
    """The payload with `description`: how the estimate was reached, entry by entry, built from the
    run's fact record by fixed templates (PLAN.md §52.8; `describe.py`). It names no cost and no
    margin, so it is the same for every reader. Empty for a run stored before the fact record."""
    payload["description"] = describe.of(payload)
    # each staffing row names the entry that explains it (PLAN.md §63, D4): a row's key and its entry's key differ
    # (the part-time row of a lane is `lane:X|consultant|pt`, its entry `lane:X|consultant`), and the entry already
    # says which rows it covers, so the link is read from there and never rebuilt from the shape of a key
    topic = {covered: entry["key"] for entry in payload["description"] for covered in entry.get("covers") or []}
    for row in payload.get("rows") or []:
        if row.get("row_key") in topic:
            row["explain_topic"] = topic[row["row_key"]]
    return payload


def check_list(fe: dict, lines: list[dict], *, adjusted_without_reason: int, versions_current: bool) -> list[dict]:
    """The checks of a full estimate (PLAN.md §52.8.2): each always listed, OK or Check, with one sentence.
    Composed here, once, from the run's raised checks, the lines and the versions, and read by Results, the
    connector and the export's Summary alike. A raised check that is not one of the fourteen is added as a Check."""
    raised = {c["code"]: c for c in fe.get("checks") or []}
    t = fe["totals"]
    traced = fe.get("lines") or []
    near = lambda a, b: abs(Decimal(str(a)) - Decimal(str(b))) < Decimal("0.005")  # noqa: E731
    reconciled = (near(sum((Decimal(str(l["staffed_hours"])) for l in traced), Decimal(0)), t["staffed_hours"])
                  and near(sum((Decimal(str(l["revenue"])) for l in traced), Decimal(0)), t["revenue"]))
    fixed = sum(1 for l in lines if is_fixed_with_quantity(l["snap_estimating_factor"], l["quantity"]))
    above = [raised[c]["text"] for c in ("RATIO_CAPPED", "ADJUSTED_ABOVE_WEEKLY_MAXIMUM") if c in raised]
    assessed = any(r["row_key"] == "daa" for r in fe["rows"])
    build_hours = Decimal(str(t["build_hours"]))
    hours = f"{int(build_hours):,}" if build_hours == build_hours.to_integral_value() else f"{build_hours.normalize():,f}"

    def one(code, text_when_ok, text=None):
        return {"code": code, "ok": code not in raised, "text": raised[code]["text"] if code in raised else text or text_when_ok}

    out = [
        one("LANE_SHORTFALL", "Every lane's scoped hours are covered."),
        one("SCOPED_TRUNCATED", "The Data Architect assessment fits inside the project." if assessed else "No Data Architect assessment hours in scope."),
        {"code": "RATIO_CAPPED", "ok": not above, "text": " ".join(above) or "No role exceeds the weekly maximum."},
        {"code": "NO_REASON", "ok": adjusted_without_reason == 0,
         "text": (f"{adjusted_without_reason} adjusted library {'line has' if adjusted_without_reason == 1 else 'lines have'} no reason given."
                  if adjusted_without_reason else "Every adjusted library line has a reason, or none is adjusted.")},
        {"code": "FIXED_WITH_QUANTITY", "ok": fixed == 0,
         "text": f"{fixed} fixed-estimate {'line has' if fixed == 1 else 'lines have'} a quantity above 1." if fixed else "No fixed-estimate line has a quantity above 1."},
        one("MISSING_RATE", "Every staffed role has a bill rate."),
        one("MULESOFT_CONSULTANT", "No MuleSoft Consultant hours left without a Data Architect."),
        {"code": "SIZE", "ok": True, "text": f"Size is {fe['derived']['size']}, derived from {hours} build hours."},
        {"code": "TOTALS", "ok": reconciled, "text": "Line totals equal the estimate totals." if reconciled else "Line totals do not equal the estimate totals."},
        {"code": "VERSIONS", "ok": versions_current,
         "text": "Calculated on the active rule set and rate card." if versions_current else "Calculated on a rule set or rate card that is no longer in force."},
        one("TIMELINE_ADJUSTED", "The timeline is as the rules calculated it."),
        one("STAFFING_ADJUSTED", "The staffing plan is as the rules produced it."),
    ]
    # a role staffed from scoped hours whose weekly figure, rounded to its values, leaves some of them unstaffed
    names = {r["row_key"]: (r["staffing_role"] if r["platform_scope"] == "All" else f"{r['staffing_role']} ({r['platform_scope']})") for r in fe["rows"]}
    short = [(names.get(e["key"], e["key"]), Decimal(str(e["inputs"]["scoped_hours_not_staffed"])), e["inputs"])
             for e in (fe.get("fact_record") or {}).get("rows", []) if Decimal(str(e["inputs"].get("scoped_hours_not_staffed") or 0)) > 0]
    whole = lambda x: f"{int(x):,}" if x == x.to_integral_value() else f"{x.normalize():,f}"  # noqa: E731
    out.insert(2, {"code": "SCOPED_NOT_STAFFED", "ok": not short,
                   "text": " ".join(f"{name}: {whole(n)} scoped hours not staffed ({whole(Decimal(str(i['scoped_hours'])))} scoped, "
                                    f"{whole(Decimal(str(i['hours'])))} staffed at {whole(Decimal(str(i['weekly_hours'])))} a week)." for name, n, i in short)
                           or "Every role staffed from scoped hours is staffed for all of them."})
    out.insert(0, not_counted.check(fe, lines))
    out.insert(1, incomplete_check(lines))
    listed = {c["code"] for c in out} | {"ADJUSTED_ABOVE_WEEKLY_MAXIMUM"}
    out += [{"code": c["code"], "ok": False, "text": c["text"]} for c in fe.get("checks") or [] if c["code"] not in listed]
    return out


NEED_WORDS = {"role": "a role", "hours": "hours", "name": "a name", "platform": "a platform", "level": "a level", "quantity": "a quantity"}


def _needs(missing: list[str]) -> str:
    words = [NEED_WORDS.get(m, m) for m in missing]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def incomplete_check(lines: list[dict]) -> dict:
    """INCOMPLETE_LINES (PLAN.md §53.9 answer 16): the lines gate G1 names, as information. They no longer withhold the
    estimate: each is calculated with the hours it has (0 if none, so it adds nothing), as release 2.0.0 calculated it.
    One check, a count by what is missing, and the lines (`lines`) for a "Show the lines" list."""
    from . import gates                                       # gates reads the lines; imported here, where it is used
    lacking = [(l["line_no"], l["missing"] if "missing" in l else gates.missing_of(l, l.get("to_confirm") or [])) for l in lines]
    lacking = [(n, m) for n, m in lacking if m]
    if not lacking:
        return {"code": "INCOMPLETE_LINES", "ok": True, "lines": [],
                "text": "Every line has a role, and every custom line a platform and a name."}
    groups: dict[str, int] = {}
    for _n, m in lacking:
        groups[_needs(m)] = groups.get(_needs(m), 0) + 1
    parts = ", ".join(f"{n} {'needs' if n == 1 else 'need'} {words}" for words, n in sorted(groups.items(), key=lambda g: -g[1]))
    count = len(lacking)
    return {"code": "INCOMPLETE_LINES", "ok": False, "lines": [str(n) for n, _m in lacking],
            "line_needs": [{"line_no": n, "needs": _needs(m)} for n, m in lacking],
            "text": (f"{count} {'line is' if count == 1 else 'lines are'} incomplete and {'is' if count == 1 else 'are'} calculated with "
                     f"the hours {'it has' if count == 1 else 'they have'}, 0 where there are none: {parts}.")}


def plain(node):
    """A structure of the engine as JSON holds it (Decimal → int or float), for jsonb and for a
    payload that must equal what was stored."""
    if isinstance(node, dict):
        return {k: plain(v) for k, v in node.items()}
    if isinstance(node, (list, tuple)):
        return [plain(v) for v in node]
    if isinstance(node, Decimal):
        return int(node) if node == node.to_integral_value() else float(node)
    return str(node) if isinstance(node, UUID) else node


def lanes_of(result) -> list[dict]:
    return plain(result.lanes)


def fact_record_of(result, adjustments: dict | None) -> dict:
    """The run's fact record as stored: the engine's facts, and under `adjustments` the rules' own
    figures for the rows the estimator adjusted (PLAN.md §52.11, §52.16)."""
    record = plain(result.fact_record)
    if adjustments:
        record["adjustments"] = adjustments
    return record


def from_engine(result, *, rule_version, rate_card_version, settings: dict, run_id=None, stale=False, checks=None, params: dict | None = None,
                adjustments: dict | None = None, include_contingency: bool = False) -> dict:
    """The payload of an EngineResult (document 11 §11 → document 09 §5.2). After staffing
    adjustments the rows, lines and totals are the adjusted ones and `adjustments` holds what the
    rules gave."""
    rows = [{
        "row_key": r.row_key, "seq": r.seq, "role_key": r.role_key, "staffing_role": r.staffing_role, "priced_as": r.priced_as,
        "platform_scope": r.platform_scope, "row_type": r.row_type, "headcount": r.headcount, "hours": r.hours,
        "weekly_hours": list(r.weekly), "bill_rate": r.bill_rate, "revenue": q2(r.revenue), "cost_rate": r.cost_rate, "cost": q2(r.cost),
        "driver_line_ids": [str(ln.id) for ln in r.drivers],
    } for r in result.rows]
    t = result.totals
    phases = [{"key": p.key, "label": p.label, "seq": p.seq, "weeks": p.weeks, "start_week": p.start, "end_week": p.end}
              for p in result.phases]
    return described({
        "run_id": run_id, "rule_version": rule_version, "rate_card_version": rate_card_version, "stale": stale,
        "settings": dict(settings),
        "derived": {"size": result.derived["size"], "role_tier": result.derived["role_tier"], "builders": result.derived["builders"],
                    "sprints": result.derived["sprints"], "build_weeks": result.derived["build_weeks"],
                    "total_weeks": result.derived["total_weeks"], "largest_lane_hours": result.derived["largest_lane_hours"]},
        "phases": timeline_adjustments.with_calculated(phases, adjustments),
        "sprints": sprints_of(phases, params),
        "rows": rows,
        "lanes": lanes_of(result),
        "fact_record": fact_record_of(result, adjustments),
        "adjustments": adjustments,
        "include_contingency": bool(include_contingency),
        "lines": [{"line_id": str(l["id"]), "line_no": l["line_no"], "normalized_platform": l["normalized_platform"], "route": l["route"],
                   "route_label": route_label(l["route"]),
                   "scope_hours": l["hours"], "staffed_hours": l["staffed_hours"], "revenue": l["revenue"], "cost": l["cost"]}
                  for l in result.lines],
        "totals": {"scope_hours": t["scope_hours"], "build_hours": t["build_hours"], "staffed_hours": t["staffed_hours"],
                   "revenue": q2(t["revenue"]), "contingency_pct": t["contingency_pct"], "contingency": t["contingency"],
                   "revenue_with_contingency": t["revenue_with_contingency"], "cost": t["cost"],
                   "margin": q4(t["margin"]), "margin_before_contingency": q4(t["margin_before_contingency"])},
        "checks": checks if checks is not None else [{"code": c.code, "text": c.text, "lines": [str(i) for i in c.lines]} for c in result.checks],
        "explanations": explanations(result.derived, t, settings, params, (adjustments or {}).get("timeline")),
    })


def from_run(db, run: dict, *, stale: bool, include_contingency: bool = False) -> dict | None:
    """The payload of a stored run; None when the run is a version-1 hours-only run."""
    c = db.execute("SELECT * FROM estimate.calculation_result WHERE run_id = %s", (run["run_id"],)).fetchone()
    if c is None or c["total_weeks"] is None:
        return None
    total_weeks = c["total_weeks"]
    phases = db.execute(
        "SELECT phase_key AS key, phase_name AS label, seq, weeks, start_week, end_week FROM estimate.phase_allocation "
        "WHERE run_id = %s ORDER BY seq", (run["run_id"],)).fetchall()
    rows = db.execute(
        """SELECT row_key, seq, role_key, staffing_role, priced_as, platform_scope, row_type, headcount, hours, bill_rate, revenue,
                  cost_rate, cost, driver_line_ids
             FROM estimate.staffing_row WHERE run_id = %s ORDER BY seq""", (run["run_id"],)).fetchall()
    grid: dict = {}
    for g in db.execute("SELECT row_key, week_no, hours FROM estimate.role_allocation WHERE run_id = %s", (run["run_id"],)).fetchall():
        grid.setdefault(g["row_key"], {})[g["week_no"]] = g["hours"]
    for r in rows:
        weeks = grid.get(r["row_key"], {})
        r["weekly_hours"] = [weeks.get(w, Decimal(0)) for w in range(1, total_weeks + 1)]
        r["driver_line_ids"] = [str(i) for i in (r["driver_line_ids"] or [])]
    lines = db.execute(
        """SELECT line_id, line_no, normalized_platform, route, resolved_hours AS scope_hours, staffed_hours, revenue, cost,
                  category, category_label, snap_role, snap_platform, snap_template_name, si_id
             FROM estimate.line_allocation WHERE run_id = %s ORDER BY line_no""", (run["run_id"],)).fetchall()
    for l in lines:
        l["line_id"] = str(l["line_id"])
        l["route_label"] = route_label(l["route"])
    warnings = run.get("warnings") or []
    checks = [w for w in warnings if isinstance(w, dict) and w.get("source") in ("engine", "adjustment", "scope")]   # "scope": the lines left out (line_name.py)
    fact_record = c.get("fact_record")
    params_row = db.execute("SELECT params FROM estimate.calculation_rule_version WHERE rule_version = %s", (run["rule_version"],)).fetchone()
    settings = {"complexity": c["calc_complexity"], "risk": c["calc_risk_level"], "new_logo": c["calc_new_logo"],
                "location": c["calc_delivery_location"]}
    derived = {"size": c["derived_size"], "role_tier": c["role_tier"], "builders": c["builders"], "sprints": c["sprints"],
               "build_weeks": c["build_weeks"], "total_weeks": total_weeks}
    totals = {"scope_hours": c["scope_hours"], "build_hours": c["build_hours"], "staffed_hours": c["allocated_hours"],
              "revenue": c["revenue"], "contingency_pct": c["contingency_pct"], "contingency": c["contingency"],
              "revenue_with_contingency": c["revenue_with_contingency"], "cost": c["cost"], "margin": c["margin"],
              "margin_before_contingency": c["margin_before_contingency"]}
    return described({
        "run_id": run["run_id"], "rule_version": run["rule_version"], "rate_card_version": run["rate_card_version"], "stale": stale,
        "triggered_by": run.get("triggered_by"), "run_at": run.get("run_at"),
        "settings": settings, "derived": derived,
        "phases": timeline_adjustments.with_calculated(phases, (fact_record or {}).get("adjustments")),
        "sprints": sprints_of(phases, params_row["params"] if params_row else None),
        "rows": rows, "lines": lines, "totals": totals, "checks": checks,
        # migration 0026: NULL on a run stored before it
        "lanes": c.get("lanes") or [], "fact_record": fact_record,
        "adjustments": (fact_record or {}).get("adjustments"),
        "include_contingency": bool(include_contingency),
        "explanations": explanations(derived, totals, settings, params_row["params"] if params_row else None,
                                     ((fact_record or {}).get("adjustments") or {}).get("timeline")),
    })


COST_ROW_FIELDS = ("cost_rate", "cost", "margin")
COST_LINE_FIELDS = ("cost",)
COST_TOTAL_FIELDS = ("cost",)


def _without_cost(node):
    if isinstance(node, dict):
        return {k: _without_cost(v) for k, v in node.items() if k not in ("cost", "cost_rate")}
    if isinstance(node, list):
        return [_without_cost(v) for v in node]
    return node


def visible_to(payload: dict | None, user: User | None) -> dict | None:
    """The payload as `user` may see it: cost, cost rates and any per-row margin are omitted (not
    blanked) for a viewer who is neither ADMIN nor MARGIN_VIEWER, in the rules' own figures of an
    adjusted plan too. Both margins, without contingency and with it, are served to every
    estimator (PLAN.md §52.7; the screen shows the one that follows the saved tick)."""
    if payload is None or can_view_margin(user):
        return payload
    out = dict(payload)
    out["rows"] = [{k: v for k, v in r.items() if k not in COST_ROW_FIELDS} for r in payload.get("rows", [])]
    out["lines"] = [{k: v for k, v in l.items() if k not in COST_LINE_FIELDS} for l in payload.get("lines", [])]
    out["totals"] = {k: v for k, v in payload.get("totals", {}).items() if k not in COST_TOTAL_FIELDS}
    out["lanes"] = [dict(l) for l in payload.get("lanes") or []]
    for key in ("adjustments", "fact_record"):
        if payload.get(key) is not None:
            out[key] = _without_cost(payload[key])
    return out


def delta(current: dict | None, tried: dict) -> dict:
    """Try changes: tried minus current, per row_key (hours and revenue) and on the totals and the
    derived values. A row present on one side only shows the other side as 0."""
    def num(x):
        return Decimal(str(x)) if x is not None else None
    cur_rows = {r["row_key"]: r for r in (current or {}).get("rows", [])}
    new_rows = {r["row_key"]: r for r in tried.get("rows", [])}
    rows = {}
    for key in sorted(cur_rows.keys() | new_rows.keys()):
        a, b = cur_rows.get(key), new_rows.get(key)
        rows[key] = {"staffing_role": (b or a)["staffing_role"], "platform_scope": (b or a)["platform_scope"],
                     "hours": (num(b["hours"]) if b else Decimal(0)) - (num(a["hours"]) if a else Decimal(0)),
                     "revenue": (num(b["revenue"]) if b else Decimal(0)) - (num(a["revenue"]) if a else Decimal(0)),
                     "in_current": a is not None, "in_tried": b is not None}
    totals = {}
    for key, value in tried.get("totals", {}).items():
        before = (current or {}).get("totals", {}).get(key)
        totals[key] = (num(value) - num(before)) if (value is not None and before is not None) else None
    derived = {}
    for key, value in tried.get("derived", {}).items():
        before = (current or {}).get("derived", {}).get(key)
        if isinstance(value, str):
            derived[key] = {"before": before, "after": value, "changed": before != value}
        else:
            derived[key] = (num(value) - num(before)) if (value is not None and before is not None) else None
    return {"has_current": current is not None, "rows": rows, "totals": totals, "derived": derived}
