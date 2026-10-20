"""The `full_estimate` payload (handoff_v2/docs/09 §5.2) and its visibility rule (§7).

Built either from a stored run (what Results, the export, the connector and the console read)
or from an engine result that is not stored (Try changes, the publish impact preview). Both give
the same shape, so a screen cannot tell them apart. Cost, cost rates and margin before
contingency reach only ADMIN and MARGIN_VIEWER: `visible_to` strips them server-side
(TRD-V2-SEC-002, TRD-SEC-006); the gross margin stays for every estimator (BR-V2-07).
"""
from decimal import Decimal, ROUND_HALF_UP

from ..identity import User

MARGIN_VIEW = ("ADMIN", "MARGIN_VIEWER")
BASIS_POINT = Decimal("0.0001")
CENT = Decimal("0.01")


def can_view_margin(user: User | None) -> bool:
    return bool(user) and bool(user.roles & set(MARGIN_VIEW))


def q4(x):
    return None if x is None else Decimal(x).quantize(BASIS_POINT, rounding=ROUND_HALF_UP)


def q2(x):
    return None if x is None else Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def from_engine(result, *, rule_version, rate_card_version, settings: dict, run_id=None, stale=False, checks=None) -> dict:
    """The payload of an EngineResult (document 11 §11 → document 09 §5.2)."""
    rows = [{
        "row_key": r.row_key, "seq": r.seq, "role_key": r.role_key, "staffing_role": r.staffing_role, "priced_as": r.priced_as,
        "platform_scope": r.platform_scope, "row_type": r.row_type, "headcount": r.headcount, "hours": r.hours,
        "weekly_hours": list(r.weekly), "bill_rate": r.bill_rate, "revenue": q2(r.revenue), "cost_rate": r.cost_rate, "cost": q2(r.cost),
        "driver_line_ids": [str(ln.id) for ln in r.drivers],
    } for r in result.rows]
    t = result.totals
    return {
        "run_id": run_id, "rule_version": rule_version, "rate_card_version": rate_card_version, "stale": stale,
        "settings": dict(settings),
        "derived": {"size": result.derived["size"], "role_tier": result.derived["role_tier"], "builders": result.derived["builders"],
                    "sprints": result.derived["sprints"], "build_weeks": result.derived["build_weeks"],
                    "total_weeks": result.derived["total_weeks"], "largest_lane_hours": result.derived["largest_lane_hours"]},
        "phases": [{"key": p.key, "label": p.label, "seq": p.seq, "weeks": p.weeks, "start_week": p.start, "end_week": p.end}
                   for p in result.phases],
        "rows": rows,
        "lanes": [dict(l) for l in result.lanes],
        "lines": [{"line_id": str(l["id"]), "line_no": l["line_no"], "normalized_platform": l["normalized_platform"], "route": l["route"],
                   "scope_hours": l["hours"], "staffed_hours": l["staffed_hours"], "revenue": l["revenue"], "cost": l["cost"]}
                  for l in result.lines],
        "totals": {"scope_hours": t["scope_hours"], "build_hours": t["build_hours"], "staffed_hours": t["staffed_hours"],
                   "revenue": q2(t["revenue"]), "contingency_pct": t["contingency_pct"], "contingency": t["contingency"],
                   "revenue_with_contingency": t["revenue_with_contingency"], "cost": t["cost"],
                   "margin": q4(t["margin"]), "margin_before_contingency": q4(t["margin_before_contingency"])},
        "checks": checks if checks is not None else [{"code": c.code, "text": c.text, "lines": [str(i) for i in c.lines]} for c in result.checks],
    }


def from_run(db, run: dict, *, stale: bool) -> dict | None:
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
    warnings = run.get("warnings") or []
    checks = [w for w in warnings if isinstance(w, dict) and w.get("source") == "engine"]
    return {
        "run_id": run["run_id"], "rule_version": run["rule_version"], "rate_card_version": run["rate_card_version"], "stale": stale,
        "triggered_by": run.get("triggered_by"), "run_at": run.get("run_at"),
        "settings": {"complexity": c["calc_complexity"], "risk": c["calc_risk_level"], "new_logo": c["calc_new_logo"],
                     "location": c["calc_delivery_location"]},
        "derived": {"size": c["derived_size"], "role_tier": c["role_tier"], "builders": c["builders"], "sprints": c["sprints"],
                    "build_weeks": c["build_weeks"], "total_weeks": total_weeks},
        "phases": phases, "rows": rows, "lines": lines,
        "totals": {"scope_hours": c["scope_hours"], "build_hours": c["build_hours"], "staffed_hours": c["allocated_hours"],
                   "revenue": c["revenue"], "contingency_pct": c["contingency_pct"], "contingency": c["contingency"],
                   "revenue_with_contingency": c["revenue_with_contingency"], "cost": c["cost"], "margin": c["margin"],
                   "margin_before_contingency": c["margin_before_contingency"]},
        "checks": checks,
    }


COST_ROW_FIELDS = ("cost_rate", "cost", "margin")
COST_LINE_FIELDS = ("cost",)
COST_TOTAL_FIELDS = ("cost", "margin_before_contingency")


def visible_to(payload: dict | None, user: User | None) -> dict | None:
    """The payload as `user` may see it: cost, cost rates, the margin before contingency and any
    per-row margin are omitted (not blanked) for a viewer who is neither ADMIN nor MARGIN_VIEWER."""
    if payload is None or can_view_margin(user):
        return payload
    out = dict(payload)
    out["rows"] = [{k: v for k, v in r.items() if k not in COST_ROW_FIELDS} for r in payload.get("rows", [])]
    out["lines"] = [{k: v for k, v in l.items() if k not in COST_LINE_FIELDS} for l in payload.get("lines", [])]
    out["totals"] = {k: v for k, v in payload.get("totals", {}).items() if k not in COST_TOTAL_FIELDS}
    out["lanes"] = [dict(l) for l in payload.get("lanes", [])]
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
