"""The staffing plan adjusted by hand (PLAN.md §52.16, decision D31; handoff_v2/docs/09 §4.2).

The engine produces the plan from the rules and is never changed by an adjustment. The
adjustments of a revision (estimate.staffing_adjustment, one row per adjusted cell: staffing row ×
week) are applied here, after the engine, to the engine's result:

  - the adjusted week's hours become the adjusted value; the row's hours are the sum of its weeks,
    its revenue hours × the run's bill rate and its cost hours × the run's cost rate, to the cent
    as the engine prices a row;
  - the estimate's staffed hours, revenue, cost, contingency (the run's percentage on revenue) and
    both margins are recomputed from the adjusted rows by the engine's own totals function;
  - the line trace is shared again among each row's driving lines, in the row's own proportions,
    by the engine's own trace (document 11 §10: 6 decimals, the residual to the driver with the
    most hours), so line totals still equal the estimate totals;
  - a row at zero in every week drops out of the plan and of the totals; its entry stays in the
    fact record, marked `adjusted_to_zero`.

Only rows the rules produced can be adjusted, in weeks the plan has: an adjustment whose row or
week does not exist in the rules' plan is not applied and is reported, so the caller can drop and
list it. The rules' own figures for every adjusted row, and the rules' totals, are returned so
that they can be kept with the run ("the rules gave").
"""
from decimal import Decimal
from types import SimpleNamespace

from ..engine.facts import number
from ..engine.staffing import q2, totals_of
from ..engine.trace import trace

ZERO = Decimal(0)
ROW_NOT_IN_PLAN = "ROW_NOT_IN_PLAN"
WEEK_NOT_IN_PLAN = "WEEK_NOT_IN_PLAN"


def rows_of(db, revision_id) -> list[dict]:
    """The revision's adjustments, in a fixed order (they are part of the input hash)."""
    return db.execute(
        "SELECT row_key, week_no, hours, adjusted_by, adjusted_at FROM estimate.staffing_adjustment WHERE revision_id = %s ORDER BY row_key, week_no",
        (revision_id,)).fetchall()


def apply(result, adjustments, params: dict) -> tuple[dict | None, list[dict], list[dict]]:
    """Apply `adjustments` to the EngineResult in place. Returns (summary, dropped, checks):
    `summary` is None when nothing was applied, else what was applied with the rules' own figures;
    `dropped` lists the adjustments that have no cell in the rules' plan; `checks` are the two
    reports of PLAN.md §52.16 (the plan has hand adjustments; a role taken above the weekly maximum)."""
    total_weeks = result.derived["total_weeks"]
    by_key = {r.row_key: r for r in result.rows}
    applied, dropped = [], []
    for a in adjustments:
        if a["row_key"] not in by_key:
            dropped.append({"row_key": a["row_key"], "week_no": a["week_no"], "hours": a["hours"], "reason": ROW_NOT_IN_PLAN})
        elif not 1 <= a["week_no"] <= total_weeks:
            dropped.append({"row_key": a["row_key"], "week_no": a["week_no"], "hours": a["hours"], "reason": WEEK_NOT_IN_PLAN})
        else:
            applied.append(a)
    if not applied:
        return None, dropped, []

    rule_totals = dict(result.totals)
    rule_rows = {}
    weekly_max = Decimal(str(params["rounding"]["max"]))                        # P5
    above = {}
    cells = []
    for a in applied:
        row = by_key[a["row_key"]]
        if row.row_key not in rule_rows:
            rule_rows[row.row_key] = {"staffing_role": row.staffing_role, "platform_scope": row.platform_scope,
                                      "rule": {"hours": row.hours, "revenue": row.revenue, "cost": row.cost, "weekly_hours": list(row.weekly)},
                                      "adjusted_weeks": []}
        hours = Decimal(str(a["hours"]))
        rule_hours = rule_rows[row.row_key]["rule"]["weekly_hours"][a["week_no"] - 1]
        cells.append({"row_key": row.row_key, "week_no": a["week_no"], "hours": hours, "rule_hours": rule_hours})
        row.weekly[a["week_no"] - 1] = hours
        rule_rows[row.row_key]["adjusted_weeks"].append(a["week_no"])
        if hours > weekly_max * Decimal(row.headcount):
            above.setdefault(row.row_key, []).append(a["week_no"])
    for key in rule_rows:
        row = by_key[key]
        row.hours = sum(row.weekly, ZERO)
        row.revenue = q2(row.hours * row.bill_rate)                             # as the engine prices a row (document 11 §8)
        row.cost = q2(row.hours * row.cost_rate)
        rule_rows[key]["adjusted"] = {"hours": row.hours, "revenue": row.revenue, "cost": row.cost}
    result.rows[:] = [r for r in result.rows if r.hours > 0]                    # a row at zero in every week drops out

    totals = totals_of(result.rows, result.totals["contingency_pct"])
    result.totals.update(totals)
    # the line trace again, by the engine's own rule, over the adjusted rows
    lines = [SimpleNamespace(id=l["id"], line_no=l["line_no"], hours=l["hours"]) for l in result.lines]
    alloc = trace(result.rows, lines)
    for l in result.lines:
        l.update(alloc[l["id"]])
    # the facts of every row the rules produced are kept, a row adjusted to zero in every week included: it
    # has left the plan, and its entry says so, so the description can still tell what the rules produced
    kept = {r.row_key for r in result.rows}
    result.fact_record = {**result.fact_record,
                          "rows": [e if e["key"] in kept else {**e, "adjusted_to_zero": True} for e in result.fact_record["rows"]]}

    def plain(node):
        if isinstance(node, dict):
            return {k: plain(v) for k, v in node.items()}
        if isinstance(node, list):
            return [plain(v) for v in node]
        return number(node) if isinstance(node, Decimal) else node

    summary = plain({
        "applied": cells,
        "rows": rule_rows,
        "rule_totals": {k: rule_totals[k] for k in ("staffed_hours", "revenue", "contingency", "revenue_with_contingency", "cost")},
        "difference": {k: result.totals[k] - rule_totals[k] for k in ("staffed_hours", "revenue", "cost")},
    })
    names = ", ".join(f"{rule_rows[k]['staffing_role']} ({rule_rows[k]['platform_scope']})" for k in rule_rows)
    checks = [{"source": "adjustment", "code": "STAFFING_ADJUSTED", "lines": [],
               "text": f"The staffing plan has hand adjustments: {len(cells)} week(s) on {len(rule_rows)} row(s): {names}."}]
    if above:
        over = "; ".join(f"{rule_rows[k]['staffing_role']} ({rule_rows[k]['platform_scope']}) in week {', '.join(str(w) for w in sorted(ws))}"
                         for k, ws in above.items())
        checks.append({"source": "adjustment", "code": "ADJUSTED_ABOVE_WEEKLY_MAXIMUM", "lines": [],
                       "text": f"A hand adjustment takes a role above the weekly maximum of {params['rounding']['max']} hours a person: {over}."})
    return summary, dropped, checks
