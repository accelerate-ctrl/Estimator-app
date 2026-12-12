"""The calculation: version 2, the full estimate (handoff_v2/docs/10 §5, docs/09 §4; PLAN.md §49).

Version 1 resolved each line's hours (estimate.line_resolved_hours: adjusted hours if present,
else tier hours × quantity) and aggregated them by role and by platform. Version 2 keeps that,
verbatim, and runs the engine (app.engine, document 11) on the resolved hours with the revision's
four deal settings, the active rule set and the active rate card, then stores the full estimate:
the run, the result, the eight phases, the staffing rows, the weekly grid and one allocation row
per line (decision D15). The write order below is the one document 10 §5 requires: the versions
and the derived size are stamped on the revision BEFORE the input hash is taken, so the stored
hash describes what was calculated and a fresh run is never stale on arrival.

Checks never block (D24), except the five gates (decision D25, PLAN.md §52.4): they are evaluated
here, before the engine is called, and a scope that fails one gets no timeline, staffing plan or
price (409 ESTIMATE_GATES_FAILED with every gate listed). The other refusals are structural: no
lines, no active rule set, a rule set that predates the shared-role rounding, no active rate
card, a frozen revision. After the engine the revision's staffing adjustments are applied
(PLAN.md §52.16; `adjustments.apply`): the stored rows, grid, totals and line trace are the
adjusted ones, and the rules' own figures are kept in the stored fact record. Before commit the stored sums are re-read from the database
and must reconcile exactly (Σ line staffed hours = staffed hours, Σ line revenue = revenue,
Σ line cost = cost, Σ line resolved hours = scope hours); if they do not, nothing is committed.
"""
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .. import line_name, line_role, rule_params
from ..db import get_db
from ..engine import run as run_engine
from ..events import record_audit, record_event
from ..factor import is_fixed_with_quantity
from ..identity import User, current_user
from ..snapshot import adjustment_rows, timeline_rows, input_hash, input_snapshot, line_rows
from . import adjustments, full_estimate, gates, timeline_adjustments
from .estimates import OFFERING_BUCKET_LABEL_SQL, OFFERING_BUCKET_SQL, _revision_for, _revision_payload

router = APIRouter(tags=["calculation"])

TRIGGERS = ("USER", "RULE_PUBLISH", "RATE_CARD_PUBLISH")


def adjusted_without_reason(lines) -> int:
    """How many lines carry adjusted hours and no reason: a count for the checks (PLAN.md §52.8), not an error."""
    return sum(1 for line in lines if line["adjusted_hours"] is not None and not (line["adjustment_reason"] or "").strip())


def _warnings_for(lines) -> list[dict]:
    """The version 1 line warnings, unchanged in shape (TRD-V2-CAL-005). A line that is not scope (line_name.py) has
    none of its own: the lines that are not scope are one entry, a count, at the end (PLAN.md §53.9 answer 15)."""
    warnings = []
    for line in lines:
        if line_name.not_scope(line):
            continue
        ref = {"line_no": line["line_no"], "si_id": line["si_id"], "template_name": line["snap_template_name"]}
        if line["snap_estimating_factor"] is None:
            warnings.append({**ref, "warning": "BLANK_ESTIMATING_FACTOR"})
        if line["line_kind"] == "CUSTOM":
            warnings.append({**ref, "warning": "CUSTOM_LINE"})
        if line["adjusted_hours"] is not None:
            # a reason is optional (decision D30, PLAN.md §52.5): a line without one is reported, never refused
            warnings.append({**ref, "warning": "OVERRIDE_PRESENT",
                             "has_reason": bool((line["adjustment_reason"] or "").strip())})
        # A FIXED ROW COUNTED MORE THAN ONCE. It resolves as quantity × hours
        # like every other row — the rule is not bent for it — but a fixed item
        # is the whole piece of work, so a quantity above one is a decision a
        # reviewer should see rather than infer from the arithmetic (product
        # owner, 2026-09-30). Flagged whether or not an override is present:
        # the quantity on a fixed row is itself the thing being questioned.
        if is_fixed_with_quantity(line["snap_estimating_factor"], line["quantity"]):
            warnings.append({**ref, "warning": "FIXED_WITH_QUANTITY",
                             "quantity": str(line["quantity"])})
    left_out = line_name.not_scope_check(lines)
    if left_out:
        warnings.append(left_out)
    return warnings


# ---------------- the active versions ----------------

def active_rules(db) -> dict | None:
    return db.execute("SELECT rule_version, params FROM estimate.calculation_rule_version WHERE is_active").fetchone()


def active_rate_card(db) -> dict | None:
    return db.execute("SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active").fetchone()


def rates_of(db, rate_card_version: str) -> dict:
    return {r["staffing_role"]: {"bill": r["bill_rate"], "cost": r["cost_rate"]}
            for r in db.execute("SELECT staffing_role, bill_rate, cost_rate FROM estimate.rate_card_rate WHERE rate_card_version = %s",
                                (rate_card_version,)).fetchall()}


RULES_NEED_PUBLISHING = "RULES_NEED_PUBLISHING"


def rules_need_publishing(rules: dict) -> str | None:
    """Why this rule set cannot be calculated on, or None when it can (`rule_params.publishing_problem`). A rule set
    published by an earlier release may lack a setting the rules now need (`ratioRoles.bands`, PLAN.md §52.3) or carry one
    they no longer have (`staffing.solutionArchitectScopeLabels`, §53.9 answer 9): a published version is never edited, so
    it stays that way until an Administrator publishes a new one, and the engine does not run on it. Every path to the
    engine passes through `require_active_versions`, so this is the one place the refusal is made, in the calculation
    module, never in the engine."""
    problem = rule_params.publishing_problem(rules.get("params"))
    if problem is None:
        return None
    return (f"The active rule set {rules['rule_version']} was published before the rules now in force ({problem}), so no "
            "estimate can be calculated on it. An Administrator must publish a new rule-set version, "
            "in the Admin Console under Estimating, Rules.")


def require_active_versions(db, rules: dict | None = None, card: dict | None = None) -> tuple[dict, dict]:
    """The rule set and the rate card a calculation runs on: the active ones, unless a publishing
    transaction passes the draft it is about to publish (document 10 §6)."""
    rules = rules or active_rules(db)
    if rules is None:
        raise HTTPException(status_code=409, detail={"code": "NO_ACTIVE_RULES", "rule": "No rule set is active; publish one in the Admin Console."})
    problem = rules_need_publishing(rules)
    if problem:
        raise HTTPException(status_code=409, detail={"code": RULES_NEED_PUBLISHING, "rule": problem})
    if card is None:
        active = active_rate_card(db)
        if active is None:
            raise HTTPException(status_code=409, detail={"code": "NO_ACTIVE_RATE_CARD", "rule": "No rate card is active; publish one in the Admin Console."})
        card = {"rate_card_version": active["rate_card_version"], "rates": rates_of(db, active["rate_card_version"])}
    return rules, card


# ---------------- the engine's inputs ----------------

def deal_of(rev: dict) -> dict:
    return {"complexity": rev["overall_complexity"], "risk": rev["risk_level"], "newLogo": bool(rev["new_logo"]),
            "location": rev["delivery_location"]}


def settings_of(rev: dict) -> dict:
    return {"complexity": rev["overall_complexity"], "risk": rev["risk_level"], "new_logo": bool(rev["new_logo"]),
            "location": rev["delivery_location"]}


def engine_lines(db, revision_id, column: str = "resolved_hours") -> list[dict]:
    """The engine's lines: id, line_no, platform, role and hours — the stored resolved hours after
    calculate's step 2, or the line's current hours for a dry run (`column='current'`). A line that is not scope is left
    out (line_name.py)."""
    # ONE HOURS FIGURE (PLAN.md §52.10 row 1). A dry run used the unrounded tier hours × quantity while
    # Calculate used the stored numeric(10,2): 97.56 h × 4.10 previewed Small and calculated Medium.
    # Every path now uses the figure the line stores.
    hours = "(estimate.line_resolved_hours(l))::numeric(10,2)" if column == "current" else "l.resolved_hours"
    # the role in effect: the one chosen on the estimate for a library line, else the snapshot's (line_role, migration 0028)
    return [{"id": r["line_id"], "line_no": r["line_no"], "platform": r["snap_platform"], "role": r["role"], "hours": r["hours"]}
            for r in db.execute(
                f"SELECT l.line_id, l.line_no, l.snap_platform, {line_role.SQL} AS role, coalesce({hours}, 0) AS hours "  # noqa: S608 — fixed fragments
                f"FROM estimate.estimate_line l WHERE l.revision_id = %s AND NOT {line_name.NOT_SCOPE_SQL} ORDER BY l.line_no",  # noqa: S608
                (revision_id,)).fetchall()]


def engine_on_timeline(lines, deal: dict, rules: dict, card: dict, timeline_rows):
    """The engine with the revision's timeline adjustments (PLAN.md §72). Returns (result, summary, dropped).
    With no adjustment this is the engine alone, called exactly as before: `summary` is None. With some, the
    calculated timeline is produced first (the engine without them); the adjustments it can take are given to
    the engine, and `summary` states the calculated figures beside the adjusted ones; those it cannot take
    (the scope or the rules shortened the timeline under them) are returned in `dropped` and not applied."""
    if not timeline_rows:
        return run_engine(lines, deal, rules["params"], card["rates"]), None, []
    calculated = run_engine(lines, deal, rules["params"], card["rates"])
    kept, dropped = timeline_adjustments.usable(calculated.phases, timeline_rows, rules["params"])
    if not kept:
        return calculated, None, dropped
    result = run_engine(lines, deal, rules["params"], card["rates"], timeline=timeline_adjustments.engine_input(kept))
    return result, timeline_adjustments.summary(calculated, result, kept), dropped


def dry_run(db, rev: dict, lines=None, deal: dict | None = None, rules=None, card=None, adjustment_rows=None, timeline_rows=None):
    """The engine on the revision's current lines, then the revision's staffing adjustments (nothing
    written): Try changes, the publish impact preview and `validate`'s engine checks. The caller
    evaluates the gates first. The result carries `adjustments`, `dropped_adjustments` and
    `adjustment_checks` as Calculate would store them."""
    rules, card = require_active_versions(db, rules, card)
    lines = engine_lines(db, rev["revision_id"], column="current") if lines is None else lines
    on_timeline = timeline_adjustments.rows_of(db, rev["revision_id"]) if timeline_rows is None else timeline_rows
    result, timeline, result.dropped_timeline_adjustments = engine_on_timeline(lines, deal or deal_of(rev), rules, card, on_timeline)
    rows = adjustments.rows_of(db, rev["revision_id"]) if adjustment_rows is None else adjustment_rows
    by_hand, result.dropped_adjustments, result.adjustment_checks = adjustments.apply(result, rows, rules["params"])
    result.adjustments = timeline_adjustments.combined(by_hand, timeline)
    if timeline:
        result.adjustment_checks = [timeline_adjustments.check(timeline), *result.adjustment_checks]
    return result, rules, card


def _whole(result) -> dict:
    """The figures of a run that the description compares: no cost among them."""
    return {"scope_hours": result.totals["scope_hours"], "staffed_hours": result.totals["staffed_hours"],
            "revenue": full_estimate.q2(result.totals["revenue"]), "total_weeks": result.derived["total_weeks"]}


def line_adjustments(db, revision_id, lines, deal, rules, card, result, timeline: dict | None = None) -> dict | None:
    """What hours set by hand on library lines did to the estimate (PLAN.md §52.8): each such line with
    the library's hours, its hours now and the reason as entered, and the estimate by the rules on
    the same lines at the library's hours (`without`) beside the estimate as it is (`with`, before
    any staffing adjustment). None when no library line has hours set by hand. A line whose library
    hours are blank is listed without them and no comparison is made: a blank is never filled."""
    changed = db.execute(
        """SELECT l.line_id, l.line_no, l.snap_template_name AS name, l.resolved_hours AS hours, nullif(btrim(l.adjustment_reason), '') AS reason,
                  ((CASE l.selected_complexity WHEN 1 THEN l.snap_level_1_hours WHEN 2 THEN l.snap_level_2_hours ELSE l.snap_level_3_hours END)
                   * l.quantity)::numeric(10,2) AS library_hours
             FROM estimate.estimate_line l
            WHERE l.revision_id = %s AND l.line_kind = 'GSIM' AND l.adjusted_hours IS NOT NULL ORDER BY l.line_no""", (revision_id,)).fetchall()
    if not changed:
        return None
    out = {"lines": [{**c, "line_id": str(c["line_id"])} for c in changed]}
    if all(c["library_hours"] is not None for c in changed):
        library = {c["line_id"]: c["library_hours"] for c in changed}
        at_library = [{**ln, "hours": library.get(ln["id"], ln["hours"])} for ln in lines]
        without = run_engine(at_library, deal, rules["params"], card["rates"])
        if timeline:        # the comparison is of the hours alone: on the same adjusted timeline where it can be taken
            try:
                without = run_engine(at_library, deal, rules["params"], card["rates"], timeline=timeline)
            except ValueError:
                pass
        out["without"], out["with"] = _whole(without), _whole(result)
    return full_estimate.plain(out)


GATES_FAILED = "ESTIMATE_GATES_FAILED"


def gates_failed(results: list[dict], settings_received: dict | None = None) -> HTTPException:
    """The refusal of Calculate and Try changes when a gate fails: every gate, passed or failed. Nothing
    is written on a refusal, the settings a Calculate carried included, so they are echoed back
    (`settings_received`) for the screen to send again once the scope is complete."""
    detail = {"code": GATES_FAILED,
              "rule": "This estimate has no timeline, staffing plan or price until the points listed are completed: "
                      + ", ".join(gates.failing(results)) + ".",
              "gates": results}
    if settings_received is not None:
        detail["settings_received"] = settings_received
    return HTTPException(status_code=409, detail=detail)


# ---------------- the calculation ----------------

def perform_calculation(db, rev: dict, actor: str, *, triggered_by: str = "USER", rules: dict | None = None,
                        card: dict | None = None, lines=None, settings_chosen: bool | None = None,
                        settings_received: dict | None = None) -> dict:
    """The write sequence of document 10 §5, inside the caller's transaction. `rev` is the locked
    revision row (`_revision_for(write=True)` or the publishing lock). Returns the calculate
    response of TRD-V2-CAL-001: the v1 fields plus `rate_card_version`, `full_estimate`, the gate
    results and the adjustments dropped. `settings_chosen` is gate G5's answer when the caller
    knows it (the Calculate that carries the four settings); otherwise it is read from the
    revision's runs."""
    assert triggered_by in TRIGGERS
    revision_id = rev["revision_id"]
    if lines is None:
        lines = line_rows(db, revision_id)
    if not lines:
        raise HTTPException(status_code=409, detail={"code": "NO_LINES", "rule": "This revision has no lines; add scope before calculating."})
    warnings = _warnings_for(lines)
    # the active versions, then the gates: before anything is written and before the engine (PLAN.md §52.4)
    rules, card = require_active_versions(db, rules, card)
    gate_results = gates.of_revision(db, revision_id, rules["params"], settings_chosen=settings_chosen)
    if not gates.all_pass(gate_results):
        raise gates_failed(gate_results, settings_received)

    # 2. resolved hours (the version 1 statement, unchanged)
    db.execute("UPDATE estimate.estimate_line l SET resolved_hours = estimate.line_resolved_hours(l) WHERE l.revision_id = %s", (revision_id,))
    # 3. the engine, then the revision's staffing adjustments, applied after it (PLAN.md §52.16)
    lines_run = engine_lines(db, revision_id)
    # the revision's timeline adjustments are the engine's optional input (PLAN.md §72): none, and this is the engine alone
    timeline_saved = timeline_adjustments.rows_of(db, revision_id)
    result, timeline, dropped_timeline = engine_on_timeline(lines_run, deal_of(rev), rules, card, timeline_saved)
    for gone in dropped_timeline:       # one the calculated timeline can no longer take is dropped and listed
        db.execute("DELETE FROM estimate.timeline_adjustment WHERE revision_id = %s AND phase_key = %s", (revision_id, gone["phase"]))
    gone_phases = {g["phase"] for g in dropped_timeline}
    timeline_input = timeline_adjustments.engine_input([t for t in timeline_saved if t["phase"] not in gone_phases]) if timeline else None
    by_hand = line_adjustments(db, revision_id, lines_run, deal_of(rev), rules, card, result, timeline_input)
    if by_hand:                         # what hours set by hand on library lines did to the estimate, for the description
        result.fact_record = {**result.fact_record, "line_adjustments": by_hand}
    # the library lines that count as another role on this estimate (migration 0028), for the description (PLAN.md §53.9 answer 13)
    chosen = db.execute("""SELECT line_no, chosen_role AS role_used, snap_role AS library_role FROM estimate.estimate_line
                            WHERE revision_id = %s AND chosen_role IS NOT NULL ORDER BY line_no""", (revision_id,)).fetchall()
    if chosen:
        result.fact_record = {**result.fact_record, "chosen_roles": [dict(c) for c in chosen]}
    staffing_adjusted, dropped, adjustment_checks = adjustments.apply(result, adjustments.rows_of(db, revision_id), rules["params"])
    adjusted = timeline_adjustments.combined(staffing_adjusted, timeline)
    if timeline:
        adjustment_checks = [timeline_adjustments.check(timeline), *adjustment_checks]
    for gone in dropped:                # an adjustment whose row or week the plan no longer has is dropped and listed
        db.execute("DELETE FROM estimate.staffing_adjustment WHERE revision_id = %s AND row_key = %s AND week_no = %s",
                   (revision_id, gone["row_key"], gone["week_no"]))
    # 4. stamp the versions and the derived size on the revision
    size = result.derived["size"]
    db.execute("UPDATE estimate.estimate_revision SET rule_version = %s, rate_card_version = %s, overall_size = %s WHERE revision_id = %s",
               (rules["rule_version"], card["rate_card_version"], size, revision_id))
    stamped = {**rev, "rule_version": rules["rule_version"], "rate_card_version": card["rate_card_version"], "overall_size": size}
    # 5. the input hash on the revision as stamped and the lines as resolved
    snapshot_hash = input_hash(input_snapshot(stamped, line_rows(db, revision_id), adjustment_rows(db, revision_id), timeline_rows(db, revision_id)))
    # 6. the run: the v1 line warnings followed by the engine checks and the two reports of an adjusted plan
    engine_checks = [{"source": "engine", "code": c.code, "text": c.text, "lines": [str(i) for i in c.lines]} for c in result.checks]
    engine_checks += adjustment_checks
    run = db.execute(
        """
        INSERT INTO estimate.calculation_run (revision_id, rule_version, rate_card_version, input_hash, status, warnings, run_by, triggered_by)
        VALUES (%s, %s, %s, %s, 'SUCCEEDED', %s, %s, %s) RETURNING run_id, run_at
        """,
        (revision_id, rules["rule_version"], card["rate_card_version"], snapshot_hash, Jsonb(warnings + engine_checks), actor, triggered_by),
    ).fetchone()
    run_id = run["run_id"]
    # 7. the result: the v1 aggregates exactly as v1 computed them, plus every v2 column
    t = result.totals
    phases_json = [{"key": p.key, "label": p.label, "seq": p.seq, "weeks": p.weeks, "start_week": p.start, "end_week": p.end}
                   for p in result.phases]
    totals = db.execute(
        """
        INSERT INTO estimate.calculation_result
          (run_id, scope_hours, hours_by_role, hours_by_platform,
           total_weeks, sprints, phases, allocated_hours, revenue, cost, margin,
           build_hours, derived_size, role_tier, builders, build_weeks, contingency_pct, contingency, revenue_with_contingency,
           margin_before_contingency, calc_complexity, calc_risk_level, calc_new_logo, calc_delivery_location, lanes, fact_record)
        SELECT %(run)s,
               coalesce(sum(resolved_hours), 0),
               coalesce((SELECT jsonb_object_agg(r.role, r.hours)
                           FROM (SELECT coalesce(chosen_role, snap_role) AS role, sum(resolved_hours) AS hours
                                   FROM estimate.estimate_line l WHERE revision_id = %(rev)s AND NOT {NOT_SCOPE}
                                  GROUP BY coalesce(chosen_role, snap_role)) r), '{{}}'::jsonb),
               coalesce((SELECT jsonb_object_agg(p.platform, p.hours)
                           FROM (SELECT snap_platform AS platform, sum(resolved_hours) AS hours
                                   FROM estimate.estimate_line l WHERE revision_id = %(rev)s AND NOT {NOT_SCOPE}
                                  GROUP BY snap_platform) p), '{{}}'::jsonb),
               %(total_weeks)s, %(sprints)s, %(phases)s, %(staffed)s, %(revenue)s, %(cost)s, %(margin)s,
               %(build_hours)s, %(size)s, %(tier)s, %(builders)s, %(build_weeks)s, %(cont_pct)s, %(contingency)s, %(price)s,
               %(margin_bc)s, %(complexity)s, %(risk)s, %(new_logo)s, %(location)s, %(lanes)s, %(fact_record)s
          FROM estimate.estimate_line l WHERE revision_id = %(rev)s AND NOT {NOT_SCOPE}
        RETURNING scope_hours, hours_by_role, hours_by_platform
        """.format(NOT_SCOPE=line_name.NOT_SCOPE_SQL),  # a fixed fragment: a line that is not scope is in no figure (line_name.py)
        {"run": run_id, "rev": revision_id, "total_weeks": result.derived["total_weeks"], "sprints": result.derived["sprints"],
         "phases": Jsonb(phases_json), "staffed": t["staffed_hours"], "revenue": full_estimate.q2(t["revenue"]), "cost": t["cost"],
         "margin": full_estimate.q4(t["margin"]), "build_hours": t["build_hours"], "size": size, "tier": result.derived["role_tier"],
         "builders": result.derived["builders"], "build_weeks": result.derived["build_weeks"], "cont_pct": t["contingency_pct"],
         "contingency": t["contingency"], "price": t["revenue_with_contingency"], "margin_bc": full_estimate.q4(t["margin_before_contingency"]),
         "complexity": rev["overall_complexity"], "risk": rev["risk_level"], "new_logo": bool(rev["new_logo"]),
         "location": rev["delivery_location"],
         # migration 0026: the build lanes and the fact record, with the rules' own figures of the adjusted rows
         "lanes": Jsonb(full_estimate.lanes_of(result)), "fact_record": Jsonb(full_estimate.fact_record_of(result, adjusted))},
    ).fetchone()
    # 8. the phases, the staffing rows, the weekly grid, the line allocations
    cur = db.cursor()
    cur.executemany(
        "INSERT INTO estimate.phase_allocation (run_id, phase_name, seq, weeks, phase_key, start_week, end_week) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        [(run_id, p.label, p.seq, p.weeks, p.key, p.start, p.end) for p in result.phases])
    cur.executemany(
        """INSERT INTO estimate.staffing_row (run_id, row_key, seq, role_key, staffing_role, priced_as, platform_scope, row_type, headcount,
                                             hours, bill_rate, revenue, cost_rate, cost, driver_line_ids)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        [(run_id, r.row_key, r.seq, r.role_key, r.staffing_role, r.priced_as, r.platform_scope, r.row_type, r.headcount, r.hours,
          r.bill_rate, full_estimate.q2(r.revenue), r.cost_rate, full_estimate.q2(r.cost), [ln.id for ln in r.drivers]) for r in result.rows])
    cur.executemany(
        "INSERT INTO estimate.role_allocation (run_id, row_key, staffing_role, platform_scope, week_no, hours) VALUES (%s, %s, %s, %s, %s, %s)",
        [(run_id, r.row_key, r.staffing_role, r.platform_scope, w, h) for r in result.rows for w, h in enumerate(r.weekly, 1) if h > 0])
    traced = {l["id"]: l for l in result.lines}
    line_facts = db.execute(
        f"""
        SELECT l.line_id, l.line_no, l.line_kind, l.si_id, l.snap_platform, l.snap_group, l.snap_template_name, l.snap_role,
               l.selected_complexity, l.quantity,
               (CASE l.selected_complexity WHEN 1 THEN l.snap_level_1_hours WHEN 2 THEN l.snap_level_2_hours ELSE l.snap_level_3_hours END) * l.quantity AS library_hours,
               (l.adjusted_hours IS NOT NULL) AS is_adjusted, coalesce(l.resolved_hours, 0) AS resolved_hours,
               r.method, r.offering_id, {OFFERING_BUCKET_SQL} AS category, {OFFERING_BUCKET_LABEL_SQL} AS category_label,
               r.capability_id, r.gap_cluster_id, r.service_type
          FROM estimate.estimate_line l
          LEFT JOIN offering.estimate_line_resolution r ON r.line_id = l.line_id
         WHERE l.revision_id = %s AND NOT {line_name.NOT_SCOPE_SQL} ORDER BY l.line_no
        """,  # noqa: S608 — fixed fragments shared with estimates._hours_by_offering
        (revision_id,),
    ).fetchall()
    cur.executemany(
        """INSERT INTO estimate.line_allocation
             (run_id, line_id, line_no, line_kind, si_id, snap_platform, normalized_platform, snap_group, snap_template_name, snap_role,
              selected_complexity, quantity, library_hours, is_adjusted, resolved_hours, resolution_method, offering_id, category,
              category_label, capability_id, gap_cluster_id, service_type, route, staffed_hours, revenue, cost)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        [(run_id, f["line_id"], f["line_no"], f["line_kind"], f["si_id"], f["snap_platform"], traced[f["line_id"]]["normalized_platform"],
          f["snap_group"], f["snap_template_name"], f["snap_role"], f["selected_complexity"], f["quantity"], f["library_hours"],
          f["is_adjusted"], f["resolved_hours"], f["method"], f["offering_id"], f["category"], f["category_label"], f["capability_id"],
          f["gap_cluster_id"], f["service_type"], traced[f["line_id"]]["route"], traced[f["line_id"]]["staffed_hours"],
          traced[f["line_id"]]["revenue"], traced[f["line_id"]]["cost"]) for f in line_facts])
    # 9. the status, the event, the audit
    if rev["status"] == "DRAFT":
        db.execute("UPDATE estimate.estimate_revision SET status = 'CALCULATED' WHERE revision_id = %s", (revision_id,))
    record_event(db, actor, "CALCULATED", rev["estimate_id"], revision_id,
                 after={"run_id": str(run_id), "input_hash": snapshot_hash, "scope_hours": str(totals["scope_hours"]),
                        "staffed_hours": str(t["staffed_hours"]), "revenue_with_contingency": str(t["revenue_with_contingency"]),
                        "total_weeks": result.derived["total_weeks"], "rule_version": rules["rule_version"],
                        "rate_card_version": card["rate_card_version"], "trigger": triggered_by})
    record_audit(db, actor, "CALCULATE", "estimate.calculation_run", run_id,
                 {"revision_id": str(revision_id), "input_hash": snapshot_hash, "triggered_by": triggered_by})
    # 10. the reconciliation, read back from what was stored (document 10 §4.7)
    reconcile(db, run_id)
    payload = full_estimate.from_engine(result, rule_version=rules["rule_version"], rate_card_version=card["rate_card_version"],
                                        settings=settings_of(rev), run_id=run_id, checks=engine_checks, params=rules["params"],
                                        adjustments=adjusted, include_contingency=rev.get("include_contingency", False))
    return {
        "run_id": run_id, "run_at": run["run_at"], "rule_version": rules["rule_version"], "rate_card_version": card["rate_card_version"],
        "input_hash": snapshot_hash, "status": "SUCCEEDED", "warnings": warnings + engine_checks,
        "scope_hours": totals["scope_hours"], "hours_by_role": totals["hours_by_role"], "hours_by_platform": totals["hours_by_platform"],
        "full_estimate": payload,
        "gates": gate_results,
        "adjusted_without_reason": adjusted_without_reason(lines),
        "dropped_adjustments": [{"row_key": g["row_key"], "week_no": g["week_no"], "hours": g["hours"], "reason": g["reason"]} for g in dropped],
        "dropped_timeline_adjustments": dropped_timeline,
    }


def reconcile(db, run_id) -> None:
    row = db.execute(
        """
        SELECT c.allocated_hours, c.revenue, c.cost, c.scope_hours,
               (SELECT sum(staffed_hours) FROM estimate.line_allocation WHERE run_id = c.run_id) AS line_staffed,
               (SELECT sum(revenue) FROM estimate.line_allocation WHERE run_id = c.run_id) AS line_revenue,
               (SELECT sum(cost) FROM estimate.line_allocation WHERE run_id = c.run_id) AS line_cost,
               (SELECT sum(resolved_hours) FROM estimate.line_allocation WHERE run_id = c.run_id) AS line_scope,
               (SELECT sum(hours) FROM estimate.role_allocation WHERE run_id = c.run_id) AS grid_hours,
               (SELECT sum(cost) FROM estimate.staffing_row WHERE run_id = c.run_id) AS row_cost
          FROM estimate.calculation_result c WHERE c.run_id = %s
        """, (run_id,)).fetchone()
    zero = Decimal(0)
    problems = []
    if (row["line_staffed"] or zero) != row["allocated_hours"]:
        problems.append(f"line staffed hours {row['line_staffed']} != staffed hours {row['allocated_hours']}")
    if (row["grid_hours"] or zero) != row["allocated_hours"]:
        problems.append(f"weekly grid {row['grid_hours']} != staffed hours {row['allocated_hours']}")
    if (row["line_revenue"] or zero) != row["revenue"]:
        problems.append(f"line revenue {row['line_revenue']} != revenue {row['revenue']}")
    if (row["line_cost"] or zero) != row["cost"] or (row["row_cost"] or zero) != row["cost"]:
        problems.append(f"line cost {row['line_cost']} / row cost {row['row_cost']} != cost {row['cost']}")
    if (row["line_scope"] or zero) != row["scope_hours"]:
        problems.append(f"line resolved hours {row['line_scope']} != scope hours {row['scope_hours']}")
    if problems:
        raise HTTPException(status_code=500, detail={"code": "CALCULATION_UNRECONCILED",
                                                     "rule": "The calculation did not reconcile and nothing was saved: " + "; ".join(problems)})


# ---------------- routes ----------------

@router.post("/revisions/{revision_id}/validate")
def validate_revision(revision_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    """The gates and the checks of the revision as it stands; it never refuses and writes nothing. When
    a gate fails there is no timeline, staffing plan or price to check, so no engine check is run
    (PLAN.md §52.4): `blocking` names the failing gates."""
    rev, _ = _revision_for(db, user, revision_id)
    lines = line_rows(db, revision_id)
    warnings = _warnings_for(lines)
    engine_checks, gate_results = [], []
    rules = active_rules(db)
    if rules is None:
        engine_checks.append({"source": "engine", "code": "NO_ACTIVE_RULES", "text": "No rule set is active; the engine checks could not run.", "lines": []})
    elif active_rate_card(db) is None:
        engine_checks.append({"source": "engine", "code": "NO_ACTIVE_RATE_CARD", "text": "No rate card is active; the engine checks could not run.", "lines": []})
    elif rules_need_publishing(rules):
        engine_checks.append({"source": "engine", "code": RULES_NEED_PUBLISHING, "text": rules_need_publishing(rules), "lines": []})
    else:
        gate_results = gates.of_revision(db, revision_id, rules["params"])
        if gates.all_pass(gate_results):
            result, _, _ = dry_run(db, rev)
            engine_checks = [{"source": "engine", "code": c.code, "text": c.text, "lines": [str(i) for i in c.lines]} for c in result.checks]
            engine_checks += result.adjustment_checks
    return {"revision_id": revision_id, "line_count": len(lines), "warnings": warnings, "engine_checks": engine_checks,
            "gates": gate_results, "blocking": gates.failing(gate_results),
            "adjusted_without_reason": adjusted_without_reason(lines)}


class CalculateSettings(BaseModel):
    """The four deal settings, chosen when the full estimate is produced (PLAN.md §52.5). The first
    Calculate of a revision carries all four; a later one may carry some or none and uses the
    stored ones. Size is never a setting: an unknown field is refused."""
    model_config = ConfigDict(extra="forbid")
    complexity: str | None = Field(None, pattern="^(Low|Medium|High)$")
    risk: str | None = Field(None, pattern="^(Low|Medium|High)$")
    new_logo: bool | None = None
    location: str | None = Field(None, pattern="^(Onshore|Nearshore|Offshore)$")


SETTING_COLUMNS = {"complexity": "overall_complexity", "risk": "risk_level", "new_logo": "new_logo", "location": "delivery_location"}


@router.post("/revisions/{revision_id}/calculate")
def calculate_revision(revision_id: UUID, body: CalculateSettings = CalculateSettings(), db=Depends(get_db), user: User = Depends(current_user)):  # noqa: B008
    rev, _ = _revision_for(db, user, revision_id, write=True)     # 1. the lock, the owner, the editable status
    sent = {SETTING_COLUMNS[k]: v for k, v in body.model_dump(exclude_none=True).items()}
    changed = {col: v for col, v in sent.items() if rev[col] != v}
    if changed:
        sets = ", ".join(f"{col} = %({col})s" for col in changed)  # fixed column names from SETTING_COLUMNS
        db.execute(f"UPDATE estimate.estimate_revision SET {sets} WHERE revision_id = %(rev)s", {**changed, "rev": revision_id})  # noqa: S608
        record_event(db, user.user_id, "SETTINGS_CHANGED", rev["estimate_id"], revision_id,
                     before={k: rev[k] for k in changed}, after=changed)
        record_audit(db, user.user_id, "UPDATE_SETTINGS", "estimate.estimate_revision", revision_id, changed)
        rev = {**rev, **changed}
    # gate G5: the four were chosen in this request, or the owner has calculated this revision before
    chosen = len(sent) == len(SETTING_COLUMNS) or gates.settings_were_chosen(db, revision_id)
    response = perform_calculation(db, rev, user.user_id, settings_chosen=chosen, settings_received=body.model_dump(exclude_none=True))
    response["full_estimate"] = full_estimate.visible_to(response["full_estimate"], user)
    return response


# ---------------- staffing adjustments (PLAN.md §52.16; document 09 TRD-V2-API-008) ----------------
#
# The owner of an editable revision sets the weekly hours of a row the rules produced: the whole
# row, a phase, a run of weeks or one week. No reason is asked. Each change that moves a cell
# recalculates the revision (a new run) and answers with the revision payload, so the screen never
# shows adjusted cells beside stale totals. Setting a week to the rules' own figure removes the
# adjustment. The preview route gives the totals of proposed adjustments and writes nothing.

PHASE_SCOPES = ("pre", "disc", "s0", "build", "uat", "train", "golive", "post", "after_build")
MAX_HOURS = Decimal("99999999.99")          # the column is numeric(10,2)


class AdjustmentSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_key: str
    hours: Decimal = Field(ge=0, le=MAX_HOURS)
    scope: Literal["row", "phase", "weeks", "week"]
    phase: str | None = None
    from_week: int | None = None
    to_week: int | None = None
    week_no: int | None = None


class ProposedCell(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_key: str
    week_no: int
    hours: Decimal = Field(ge=0, le=MAX_HOURS)


class AdjustmentPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adjustments: list[ProposedCell] = Field(default_factory=list, max_length=5000)


def rule_plan(db, rev: dict):
    """The plan the rules produce for the revision as it stands, before any adjustment: what a cell can be
    adjusted from. A scope that fails a gate has no plan (409 ESTIMATE_GATES_FAILED)."""
    rules, card = require_active_versions(db)
    gate_results = gates.of_revision(db, rev["revision_id"], rules["params"])
    if not gates.all_pass(gate_results):
        raise gates_failed(gate_results)
    result, _, _ = dry_run(db, rev, rules=rules, card=card, adjustment_rows=[])
    return result


def _row_of(plan, row_key: str):
    row = next((r for r in plan.rows if r.row_key == row_key), None)
    if row is None:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_STAFFING_ROW",
            "rule": f"The rules did not produce a staffing row {row_key!r} for this estimate. Only a row the rules produced can be adjusted; "
                    "a role cannot be added.",
            "rows": [r.row_key for r in plan.rows]})
    return row


def _outside(text: str) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": "WEEK_OUTSIDE_PROJECT", "rule": text})


def _weeks_of(body: AdjustmentSet, plan, row) -> list[int]:
    total = plan.derived["total_weeks"]
    if body.scope == "row":                     # the weeks in which the rules staff this row
        return [w for w, h in enumerate(row.weekly, 1) if h > 0]
    if body.scope == "phase":
        if body.phase not in PHASE_SCOPES:
            raise _outside(f"Name the phase: one of {', '.join(PHASE_SCOPES)}.")
        build = next(p for p in plan.phases if p.key == "build")
        if body.phase == "after_build":
            weeks = list(range(build.pos_end + 1, total + 1))
        else:
            phase = next(p for p in plan.phases if p.key == body.phase)
            weeks = list(range(phase.start, phase.end + 1)) if phase.weeks else []
        if not weeks:
            raise _outside(f"The phase {body.phase!r} has no weeks in this project.")
        return weeks
    if body.scope == "weeks":
        if body.from_week is None or body.to_week is None or not 1 <= body.from_week <= body.to_week <= total:
            raise _outside(f"A run of weeks needs from_week and to_week within the project's weeks 1 to {total}, in order.")
        return list(range(body.from_week, body.to_week + 1))
    if body.week_no is None or not 1 <= body.week_no <= total:
        raise _outside(f"A week is one of the project's weeks 1 to {total}.")
    return [body.week_no]


def _recalculated(db, user: User, revision_id, **extra) -> dict:
    """The revision recalculated on its adjustments as they now stand, and its payload."""
    rev = db.execute("SELECT * FROM estimate.estimate_revision WHERE revision_id = %s", (revision_id,)).fetchone()
    perform_calculation(db, rev, user.user_id)
    return _payload(db, user, revision_id, **extra)


def _payload(db, user: User, revision_id, **extra) -> dict:
    rev = db.execute("SELECT * FROM estimate.estimate_revision WHERE revision_id = %s", (revision_id,)).fetchone()
    return {**_revision_payload(db, rev, user), **extra}


@router.get("/revisions/{revision_id}/staffing-adjustments")
def list_staffing_adjustments(revision_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    """The revision's adjusted cells, each with the rules' own figure, and the rows that can be adjusted
    with what the rules gave them week by week (from the full estimate the revision payload serves)."""
    rev, _ = _revision_for(db, user, revision_id)
    payload = _revision_payload(db, rev, user)
    fe = payload["full_estimate"]
    rows = []
    if fe:
        adjusted = (fe.get("adjustments") or {}).get("rows", {})
        seen = set()
        for r in fe["rows"]:
            seen.add(r["row_key"])
            rule = adjusted.get(r["row_key"], {}).get("rule")
            rows.append({"row_key": r["row_key"], "staffing_role": r["staffing_role"], "platform_scope": r["platform_scope"],
                         "headcount": r["headcount"], "weekly_hours": r["weekly_hours"],
                         "rule_weekly_hours": rule["weekly_hours"] if rule else r["weekly_hours"], "adjusted": rule is not None})
        for key, a in adjusted.items():             # a row adjusted to zero in every week has left the plan but can be brought back
            if key not in seen:
                rows.append({"row_key": key, "staffing_role": a["staffing_role"], "platform_scope": a["platform_scope"], "headcount": None,
                             "weekly_hours": [0] * len(a["rule"]["weekly_hours"]), "rule_weekly_hours": a["rule"]["weekly_hours"], "adjusted": True})
    return {"revision_id": revision_id, "total_weeks": fe["derived"]["total_weeks"] if fe else None,
            "phases": fe["phases"] if fe else [], "rows": rows, "adjustments": payload["staffing_adjustments"]}


@router.put("/revisions/{revision_id}/staffing-adjustments")
def set_staffing_adjustments(revision_id: UUID, body: AdjustmentSet, db=Depends(get_db), user: User = Depends(current_user)):
    rev, _ = _revision_for(db, user, revision_id, write=True)
    plan = rule_plan(db, rev)
    row = _row_of(plan, body.row_key)
    weeks = _weeks_of(body, plan, row)
    hours = body.hours.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)        # as numeric(8,2) stores it
    saved = {a["week_no"]: a["hours"] for a in adjustments.rows_of(db, revision_id) if a["row_key"] == row.row_key}
    changed = 0
    for week in weeks:
        if hours == row.weekly[week - 1]:           # the rules' own figure: no adjustment
            if week in saved:
                db.execute("DELETE FROM estimate.staffing_adjustment WHERE revision_id = %s AND row_key = %s AND week_no = %s",
                           (revision_id, row.row_key, week))
                changed += 1
        elif saved.get(week) != hours:
            db.execute(
                """INSERT INTO estimate.staffing_adjustment (revision_id, row_key, week_no, hours, adjusted_by) VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (revision_id, row_key, week_no) DO UPDATE SET hours = EXCLUDED.hours, adjusted_by = EXCLUDED.adjusted_by, adjusted_at = now()""",
                (revision_id, row.row_key, week, hours, user.user_id))
            changed += 1
    if not changed:
        return _payload(db, user, revision_id, changed=0)
    record_audit(db, user.user_id, "ADJUST_STAFFING", "estimate.estimate_revision", revision_id,
                 {"row_key": row.row_key, "scope": body.scope, "phase": body.phase, "weeks": [weeks[0], weeks[-1]], "hours": str(hours), "cells": changed})
    return _recalculated(db, user, revision_id, changed=changed)


@router.delete("/revisions/{revision_id}/staffing-adjustments")
def clear_staffing_adjustments(revision_id: UUID, row_key: str | None = None, week_no: int | None = None,
                               from_week: int | None = None, to_week: int | None = None,
                               db=Depends(get_db), user: User = Depends(current_user)):
    """Back to the rules: one cell (row_key and week_no), a run of weeks of a row (from_week, to_week), a
    whole row (row_key alone) or every adjustment of the revision (nothing named)."""
    _revision_for(db, user, revision_id, write=True)
    if row_key is None and (week_no is not None or from_week is not None or to_week is not None):
        raise HTTPException(status_code=422, detail={"code": "ROW_REQUIRED", "rule": "Name the row whose week or weeks are to be cleared."})
    if (from_week is None) != (to_week is None):
        raise HTTPException(status_code=422, detail={"code": "WEEK_OUTSIDE_PROJECT", "rule": "A run of weeks needs both from_week and to_week."})
    where, params = ["revision_id = %s"], [revision_id]
    if row_key is not None:
        where.append("row_key = %s")
        params.append(row_key)
    if week_no is not None:
        where.append("week_no = %s")
        params.append(week_no)
    if from_week is not None:
        where.append("week_no BETWEEN %s AND %s")
        params += [from_week, to_week]
    cleared = db.execute(f"DELETE FROM estimate.staffing_adjustment WHERE {' AND '.join(where)}", params).rowcount  # noqa: S608 — fixed fragments
    if not cleared:
        return _payload(db, user, revision_id, cleared=0)
    record_audit(db, user.user_id, "CLEAR_STAFFING_ADJUSTMENTS", "estimate.estimate_revision", revision_id,
                 {"row_key": row_key, "week_no": week_no, "from_week": from_week, "to_week": to_week, "cells": cleared})
    return _recalculated(db, user, revision_id, cleared=cleared)


@router.post("/revisions/{revision_id}/staffing-adjustments/preview")
def preview_staffing_adjustments(revision_id: UUID, body: AdjustmentPreview, db=Depends(get_db), user: User = Depends(current_user)):
    """The totals the plan would have with these adjustments, for the screen's live figures. Nothing is
    written. The proposed cells lie over the saved ones (a proposed cell replaces the saved one for the
    same row and week); a proposed cell at the rules' own figure means no adjustment there. The margin
    cannot be worked out in a browser that holds no cost rate, which is why it comes from here:
    both margins for every estimator, cost only for ADMIN and MARGIN_VIEWER."""
    rev, _ = _revision_for(db, user, revision_id)
    plan = rule_plan(db, rev)
    total = plan.derived["total_weeks"]
    cells = {(a["row_key"], a["week_no"]): a["hours"] for a in adjustments.rows_of(db, revision_id)}
    for cell in body.adjustments:
        row = _row_of(plan, cell.row_key)
        if not 1 <= cell.week_no <= total:
            raise _outside(f"A week is one of the project's weeks 1 to {total}.")
        hours = cell.hours.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if hours == row.weekly[cell.week_no - 1]:
            cells.pop((cell.row_key, cell.week_no), None)
        else:
            cells[(cell.row_key, cell.week_no)] = hours
    proposed = [{"row_key": k, "week_no": w, "hours": h} for (k, w), h in sorted(cells.items())]
    result, rules, card = dry_run(db, rev, adjustment_rows=proposed)
    payload = full_estimate.visible_to(
        full_estimate.from_engine(result, rule_version=rules["rule_version"], rate_card_version=card["rate_card_version"],
                                  settings=settings_of(rev), params=rules["params"], adjustments=result.adjustments,
                                  include_contingency=rev["include_contingency"]), user)
    rule_rows = {r.row_key: r for r in plan.rows}
    rows = [{k: r[k] for k in ("row_key", "staffing_role", "platform_scope", "hours", "revenue", "cost", "weekly_hours") if k in r}
            | {"rule_hours": rule_rows[r["row_key"]].hours} for r in payload["rows"]]
    week_totals = [sum((Decimal(str(r["weekly_hours"][w])) for r in payload["rows"]), Decimal(0)) for w in range(total)]
    difference = (payload["adjustments"] or {}).get("difference") or {"staffed_hours": 0, "revenue": 0, **({"cost": 0} if full_estimate.can_view_margin(user) else {})}
    return {"revision_id": revision_id, "totals": payload["totals"], "rows": rows, "week_totals": week_totals, "difference": difference,
            "checks": [c for c in result.adjustment_checks], "include_contingency": bool(rev["include_contingency"]), "cells": len(proposed)}


# ---------------- timeline adjustments (PLAN.md §72) ----------------
#
# The owner of an editable, calculated revision lengthens or shortens a phase of the timeline the rules
# calculate: any phase in weeks, Build in sprints too. Each figure is the phase's whole difference from
# the calculated timeline, not a step: +1 sent twice is one week more; 0 returns it. A field left out of a
# call stays as it is on record. A reason is optional. Each change recalculates the revision in the same
# request (a new run on the adjusted timeline: the staffing plan, staffed hours, revenue, cost, contingency
# and margin), then the hand staffing adjustments are applied as always, each on the row and week it was
# made for. The answer is the revision payload, so no screen shows an adjusted timeline beside stale totals.

MAX_DELTA = 520                     # the storage bound of migration 0030, not a rule


class TimelineAdjustmentSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phase: str
    delta_weeks: int | None = Field(None, ge=-MAX_DELTA, le=MAX_DELTA)
    delta_sprints: int | None = Field(None, ge=-MAX_DELTA, le=MAX_DELTA)
    reason: str | None = Field(None, max_length=2000)


def _refused(problem: dict) -> HTTPException:
    return HTTPException(**problem)


def _require_calculated(db, revision_id) -> None:
    """A timeline is adjusted from a calculated one: the revision has a full estimate on record."""
    run = db.execute(
        """SELECT 1 FROM estimate.calculation_run cr JOIN estimate.calculation_result c ON c.run_id = cr.run_id
            WHERE cr.revision_id = %s AND cr.status = 'SUCCEEDED' AND c.total_weeks IS NOT NULL LIMIT 1""", (revision_id,)).fetchone()
    if run is None:
        raise HTTPException(status_code=409, detail={
            "code": "NOT_CALCULATED",
            "rule": "Calculate the full estimate first. A timeline can be adjusted only once the rules have calculated one."})


def calculated_plan(db, rev: dict):
    """The estimate the rules produce for the revision as it stands, with no adjustment of any kind: the
    timeline a phase is adjusted from. A scope that fails a gate has none (409 ESTIMATE_GATES_FAILED)."""
    rules, card = require_active_versions(db)
    gate_results = gates.of_revision(db, rev["revision_id"], rules["params"])
    if not gates.all_pass(gate_results):
        raise gates_failed(gate_results)
    result, _, _ = dry_run(db, rev, rules=rules, card=card, adjustment_rows=[], timeline_rows=[])
    return result, rules


def _timeline_recalculated(db, user: User, revision_id, **extra) -> dict:
    rev = db.execute("SELECT * FROM estimate.estimate_revision WHERE revision_id = %s", (revision_id,)).fetchone()
    done = perform_calculation(db, rev, user.user_id)
    return _payload(db, user, revision_id, **extra, dropped_adjustments=done["dropped_adjustments"],
                    dropped_timeline_adjustments=done["dropped_timeline_adjustments"])


@router.get("/revisions/{revision_id}/timeline-adjustments")
def list_timeline_adjustments(revision_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    """The eight phases with the weeks the rules calculate, the weeks now and the fewest each can be adjusted
    to, and the adjustments on record. `phases` is empty when the scope has no calculated timeline yet."""
    rev, _ = _revision_for(db, user, revision_id)
    payload = _revision_payload(db, rev, user)
    fe = payload["full_estimate"]
    phases, totals = [], None
    if fe:
        plan, rules = calculated_plan(db, rev)
        limit = timeline_adjustments.limits(plan.phases, rules["params"])
        saved = {a["phase"]: a for a in payload["timeline_adjustments"]}
        phases = [{"key": p["key"], "label": p["label"], "weeks": p["weeks"], "start_week": p["start_week"], "end_week": p["end_week"],
                   **limit[p["key"]], "delta_weeks": (saved.get(p["key"]) or {}).get("delta_weeks", 0),
                   "delta_sprints": ((saved.get(p["key"]) or {}).get("delta_sprints") or 0) if p["key"] == timeline_adjustments.BUILD else None}
                  for p in fe["phases"]]
        totals = {"calculated_total_weeks": plan.derived["total_weeks"], "total_weeks": fe["derived"]["total_weeks"],
                  "calculated_sprints": plan.derived["sprints"], "sprints": fe["derived"]["sprints"],
                  "sprint_length_weeks": rules["params"]["time"]["sprintLengthWeeks"]}
    return {"revision_id": revision_id, "phases": phases, "totals": totals, "adjustments": payload["timeline_adjustments"]}


@router.put("/revisions/{revision_id}/timeline-adjustments")
def set_timeline_adjustment(revision_id: UUID, body: TimelineAdjustmentSet, db=Depends(get_db), user: User = Depends(current_user)):
    rev, _ = _revision_for(db, user, revision_id, write=True)       # the lock, the owner, the editable status
    phase = body.phase.strip().lower()
    if phase not in timeline_adjustments.PHASE_KEYS:
        raise _refused(timeline_adjustments.problem_of((), {"phase": body.phase, "delta_weeks": 0, "delta_sprints": 0}, {}))
    if body.delta_sprints is not None and phase != timeline_adjustments.BUILD:
        raise HTTPException(status_code=422, detail={
            "code": "SPRINTS_ON_BUILD_ONLY",
            "rule": f"Sprints are adjusted on Build only. Change {timeline_adjustments.PHASE_LABELS[phase]} in weeks (delta_weeks)."})
    if body.delta_weeks is None and body.delta_sprints is None and body.reason is None:
        raise HTTPException(status_code=422, detail={
            "code": "NOTHING_TO_ADJUST",
            "rule": "Give delta_weeks (any phase) or delta_sprints (Build): the phase's whole difference from the calculated timeline."})
    _require_calculated(db, revision_id)
    plan, rules = calculated_plan(db, rev)                           # the gates, before anything is written
    saved = {a["phase"]: a for a in timeline_adjustments.rows_of(db, revision_id)}
    was = saved.get(phase)
    weeks = body.delta_weeks if body.delta_weeks is not None else (was["delta_weeks"] if was else 0)
    sprints = body.delta_sprints if body.delta_sprints is not None else (was["delta_sprints"] if was else 0)
    reason = (was["reason"] if was else None) if body.reason is None else (body.reason.strip() or None)
    now = {"phase": phase, "delta_weeks": weeks, "delta_sprints": sprints, "reason": reason}
    problem = timeline_adjustments.problem_of(plan.phases, now, rules["params"])
    if problem is None and (weeks or sprints):
        problem = timeline_adjustments.empty_problem(plan.phases, [now, *(a for k, a in saved.items() if k != phase)], rules["params"])
    if problem:
        raise _refused(problem)
    before = {"delta_weeks": was["delta_weeks"], "delta_sprints": was["delta_sprints"], "reason": was["reason"]} if was else None
    if not weeks and not sprints:                                    # back to the calculated length: no adjustment
        if was is None:
            return _payload(db, user, revision_id, changed=0)
        db.execute("DELETE FROM estimate.timeline_adjustment WHERE revision_id = %s AND phase_key = %s", (revision_id, phase))
        after = None
    else:
        after = {"delta_weeks": weeks, "delta_sprints": sprints, "reason": reason}
        if after == before:
            return _payload(db, user, revision_id, changed=0)
        db.execute(
            """INSERT INTO estimate.timeline_adjustment (revision_id, phase_key, delta_weeks, delta_sprints, reason, adjusted_by)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON CONFLICT (revision_id, phase_key) DO UPDATE SET delta_weeks = EXCLUDED.delta_weeks, delta_sprints = EXCLUDED.delta_sprints,
                   reason = EXCLUDED.reason, adjusted_by = EXCLUDED.adjusted_by, adjusted_at = now()""",
            (revision_id, phase, weeks, sprints, reason, user.user_id))
    record_audit(db, user.user_id, "ADJUST_TIMELINE", "estimate.estimate_revision", revision_id,
                 {"phase": phase, "before": before, "after": after})
    return _timeline_recalculated(db, user, revision_id, changed=1)


@router.delete("/revisions/{revision_id}/timeline-adjustments")
def clear_timeline_adjustments(revision_id: UUID, db=Depends(get_db), user: User = Depends(current_user)):
    """Back to the calculated timeline: every timeline adjustment of the revision is removed and it is recalculated."""
    _revision_for(db, user, revision_id, write=True)
    was = [{"phase": a["phase"], "delta_weeks": a["delta_weeks"], "delta_sprints": a["delta_sprints"], "reason": a["reason"]}
           for a in timeline_adjustments.rows_of(db, revision_id)]
    if not was:
        return _payload(db, user, revision_id, cleared=0)
    db.execute("DELETE FROM estimate.timeline_adjustment WHERE revision_id = %s", (revision_id,))
    record_audit(db, user.user_id, "CLEAR_TIMELINE_ADJUSTMENTS", "estimate.estimate_revision", revision_id, {"cleared": was})
    return _timeline_recalculated(db, user, revision_id, cleared=len(was))
