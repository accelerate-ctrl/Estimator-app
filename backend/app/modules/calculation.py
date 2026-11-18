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
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from ..db import get_db
from ..engine import run as run_engine
from ..events import record_audit, record_event
from ..factor import is_fixed_with_quantity
from ..identity import User, current_user
from ..snapshot import adjustment_rows, input_hash, input_snapshot, line_rows
from . import adjustments, full_estimate, gates
from .estimates import OFFERING_BUCKET_LABEL_SQL, OFFERING_BUCKET_SQL, _revision_for

router = APIRouter(tags=["calculation"])

TRIGGERS = ("USER", "RULE_PUBLISH", "RATE_CARD_PUBLISH")


def adjusted_without_reason(lines) -> int:
    """How many lines carry adjusted hours and no reason: a count for the checks (PLAN.md §52.8), not an error."""
    return sum(1 for line in lines if line["adjusted_hours"] is not None and not (line["adjustment_reason"] or "").strip())


def _warnings_for(lines) -> list[dict]:
    """The version 1 line warnings, unchanged in shape (TRD-V2-CAL-005)."""
    warnings = []
    for line in lines:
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
    """Why this rule set cannot be calculated on, or None when it can. A rule set published before
    the shared-role rounding has no `ratioRoles.bands` (PLAN.md §52.3): a published version is never
    edited, so it stays that way until an Administrator publishes a new one, and the engine cannot
    run on it. Every path to the engine passes through `require_active_versions`, so this is the
    one place the refusal is made — in the calculation module, never in the engine."""
    bands = ((rules.get("params") or {}).get("ratioRoles") or {}).get("bands")
    if isinstance(bands, list) and bands:
        return None
    return (f"The active rule set {rules['rule_version']} predates the shared-role rounding (it has no ratioRoles.bands), so no "
            "estimate can be calculated on it. An Administrator must publish a new rule-set version that carries them, "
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
    calculate's step 2, or the line's current hours for a dry run (`column='current'`)."""
    # ONE HOURS FIGURE (PLAN.md §52.10 row 1). A dry run used the unrounded tier hours × quantity while
    # Calculate used the stored numeric(10,2): 97.56 h × 4.10 previewed Small and calculated Medium.
    # Every path now uses the figure the line stores.
    hours = "(estimate.line_resolved_hours(l))::numeric(10,2)" if column == "current" else "l.resolved_hours"
    return [{"id": r["line_id"], "line_no": r["line_no"], "platform": r["snap_platform"], "role": r["snap_role"], "hours": r["hours"]}
            for r in db.execute(
                f"SELECT l.line_id, l.line_no, l.snap_platform, l.snap_role, coalesce({hours}, 0) AS hours "  # noqa: S608 — fixed fragments
                "FROM estimate.estimate_line l WHERE l.revision_id = %s ORDER BY l.line_no", (revision_id,)).fetchall()]


def dry_run(db, rev: dict, lines=None, deal: dict | None = None, rules=None, card=None):
    """The engine on the revision's current lines, then the revision's staffing adjustments (nothing
    written): Try changes, the publish impact preview and `validate`'s engine checks. The caller
    evaluates the gates first. The result carries `adjustments`, `dropped_adjustments` and
    `adjustment_checks` as Calculate would store them."""
    rules, card = require_active_versions(db, rules, card)
    lines = engine_lines(db, rev["revision_id"], column="current") if lines is None else lines
    result = run_engine(lines, deal or deal_of(rev), rules["params"], card["rates"])
    result.adjustments, result.dropped_adjustments, result.adjustment_checks = adjustments.apply(
        result, adjustments.rows_of(db, rev["revision_id"]), rules["params"])
    return result, rules, card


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
    result = run_engine(engine_lines(db, revision_id), deal_of(rev), rules["params"], card["rates"])
    adjusted, dropped, adjustment_checks = adjustments.apply(result, adjustments.rows_of(db, revision_id), rules["params"])
    for gone in dropped:                # an adjustment whose row or week the plan no longer has is dropped and listed
        db.execute("DELETE FROM estimate.staffing_adjustment WHERE revision_id = %s AND row_key = %s AND week_no = %s",
                   (revision_id, gone["row_key"], gone["week_no"]))
    # 4. stamp the versions and the derived size on the revision
    size = result.derived["size"]
    db.execute("UPDATE estimate.estimate_revision SET rule_version = %s, rate_card_version = %s, overall_size = %s WHERE revision_id = %s",
               (rules["rule_version"], card["rate_card_version"], size, revision_id))
    stamped = {**rev, "rule_version": rules["rule_version"], "rate_card_version": card["rate_card_version"], "overall_size": size}
    # 5. the input hash on the revision as stamped and the lines as resolved
    snapshot_hash = input_hash(input_snapshot(stamped, line_rows(db, revision_id), adjustment_rows(db, revision_id)))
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
                           FROM (SELECT snap_role AS role, sum(resolved_hours) AS hours
                                   FROM estimate.estimate_line WHERE revision_id = %(rev)s
                                  GROUP BY snap_role) r), '{}'::jsonb),
               coalesce((SELECT jsonb_object_agg(p.platform, p.hours)
                           FROM (SELECT snap_platform AS platform, sum(resolved_hours) AS hours
                                   FROM estimate.estimate_line WHERE revision_id = %(rev)s
                                  GROUP BY snap_platform) p), '{}'::jsonb),
               %(total_weeks)s, %(sprints)s, %(phases)s, %(staffed)s, %(revenue)s, %(cost)s, %(margin)s,
               %(build_hours)s, %(size)s, %(tier)s, %(builders)s, %(build_weeks)s, %(cont_pct)s, %(contingency)s, %(price)s,
               %(margin_bc)s, %(complexity)s, %(risk)s, %(new_logo)s, %(location)s, %(lanes)s, %(fact_record)s
          FROM estimate.estimate_line WHERE revision_id = %(rev)s
        RETURNING scope_hours, hours_by_role, hours_by_platform
        """,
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
         WHERE l.revision_id = %s ORDER BY l.line_no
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
