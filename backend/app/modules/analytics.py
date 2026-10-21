"""Analytics — the collective store, live (handoff_v2/docs/09 §8, document 12 §5).

Seven routes behind six tabs, every figure computed at request time from the views of schema
`analytics` (document 10 §4.9) and version 1's insight tables, so recalculating an estimate
changes the next load (D23); every figure over lines is summed by PostgreSQL, never by reading
line rows into the process (NFR-003: 800 ms a view at 100,000 line facts). The same filters apply to every route (TRD-V2-INT-001); every
response carries its `basis` so the screen can say what it measured; no response carries an
estimate name, a client name, an owner or an email (BR-V2-37: aggregates only, and the count of
distinct owners where it matters).

Statistics follow the Gate 4 rules, stricter than document 12 §5.7 where they differ (D-2.0.1):
a rate is Σ/Σ with its n, never an average of ratios; a distribution is its median with the
interquartile range; a statistic over fewer than 3 estimates is suppressed (the n is shown, the
value is not); a trend compares the first and second half of the period only when each half has
at least 3 estimates, and a share change is stated in points; outliers are beyond 1.5 × IQR and
are counted, never named. Every insight states the threshold it applied.

`?format=csv&table=<key>` returns one table of the same response as text/csv (BR-V2-36,
ANA-009): the rows the screen shows, nothing recomputed.
"""
import csv
import io
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from statistics import median

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from ..db import get_db
from ..identity import User, current_user
from ..modules.full_estimate import can_view_margin

router = APIRouter(tags=["analytics"])

MEASURES = ("scope_hours", "staffed_hours", "revenue", "cost")
LOCATIONS = ("Onshore", "Nearshore", "Offshore")
COMPLEXITIES = ("Low", "Medium", "High")
BUCKETS = ("ENABLING", "DELIVERY_SERVICES", "NOT_PRODUCTISED", "NOT_RESOLVED")
BUCKET_LABELS = {"ENABLING": "Enabling (platform set-up)", "DELIVERY_SERVICES": "Delivery services",
                 "NOT_PRODUCTISED": "Offering gap (IP signal)", "NOT_RESOLVED": "Not resolved to an offering"}

# ---- the statistical rules of Gate 4 (R-9), the constants the insights name --------------------
MIN_N = 3                     # a statistic over fewer estimates is suppressed; an insight needs at least this many
MIN_N_PER_HALF = 3            # a trend compares halves only when each half has this many estimates
TREND_MIN_POINTS = 5          # a share change counts from this many percentage points
GAP_MIN_ESTIMATES = 3         # document 12 §5.7 says 2; the Gate 4 floor of 3 wins (D-2.0.1)
OUTSIDE_SHARE_MIN = 0.25      # scope outside the offerings is an insight from this share
RECURRING_MIN_OCCURRENCES = 3
RECURRING_MIN_ESTIMATES = 2
OUTLIER_IQR_FACTOR = Decimal("1.5")
TOP_SERIES = 4                # the categorical palette's validated slots; the rest fold into "Other"


# ---------------- filters and the basis ----------------

class Filters:
    def __init__(self, *, from_month, to_month, category, platform, location, complexity, measure, user: User):
        if measure not in MEASURES:
            raise HTTPException(status_code=422, detail={"code": "UNKNOWN_MEASURE", "rule": f"measure is one of {', '.join(MEASURES)}."})
        if measure == "cost" and not can_view_margin(user):
            raise HTTPException(status_code=403, detail={"code": "MEASURE_NOT_PERMITTED", "rule": "Cost is visible to Administrators and Margin Viewers only."})
        for name, value, allowed in (("location", location, LOCATIONS), ("complexity", complexity, COMPLEXITIES)):
            if value is not None and value not in allowed:
                raise HTTPException(status_code=422, detail={"code": "UNKNOWN_FILTER", "rule": f"{name} is one of {', '.join(allowed)}."})
        self.from_month = _month(from_month, "from")
        self.to_month = _month(to_month, "to")
        self.category = category or None
        self.platform = platform or None
        self.location = location
        self.complexity = complexity
        self.measure = measure
        self.mv = can_view_margin(user)

    def as_dict(self) -> dict:
        return {"from": self.from_month.isoformat() if self.from_month else None, "to": self.to_month.isoformat() if self.to_month else None,
                "category": self.category, "platform": self.platform, "location": self.location, "complexity": self.complexity,
                "measure": self.measure}


def _month(value: str | None, name: str) -> date | None:
    if not value:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}", value):
        raise HTTPException(status_code=422, detail={"code": "BAD_MONTH", "rule": f"{name} is a month written YYYY-MM."})
    return date(int(value[:4]), int(value[5:]), 1)


def filters(from_: str | None = Query(None, alias="from"), to: str | None = None, category: str | None = None,
            platform: str | None = None, location: str | None = None, complexity: str | None = None,
            measure: str = "scope_hours", user: User = Depends(current_user)) -> Filters:
    return Filters(from_month=from_, to_month=to, category=category, platform=platform, location=location, complexity=complexity,
                   measure=measure, user=user)


# the estimate-level predicate and the line-level predicate, bound the same way everywhere
ESTIMATE_WHERE = """
      (%(from)s::date IS NULL OR b.created_month >= %(from)s)
  AND (%(to)s::date IS NULL OR b.created_month <= %(to)s)
  AND (%(location)s::text IS NULL OR b.delivery_location = %(location)s)
  AND (%(complexity)s::text IS NULL OR b.complexity = %(complexity)s)
"""
LINE_WHERE = """
      (%(from)s::date IS NULL OR f.created_month >= %(from)s)
  AND (%(to)s::date IS NULL OR f.created_month <= %(to)s)
  AND (%(location)s::text IS NULL OR f.delivery_location = %(location)s)
  AND (%(complexity)s::text IS NULL OR f.complexity = %(complexity)s)
  AND (%(category)s::text IS NULL OR f.category = %(category)s)
  AND (%(platform)s::text IS NULL OR f.normalized_platform = %(platform)s)
"""
# The line facts never enter the process: at 2,000 estimates the basis carries 100,000 of them and
# NFR-003 gives each view 800 ms (Gate 5 measured 4 s with the rows read into Python). Every figure
# over lines is a GROUP BY in PostgreSQL — exact numeric sums, exact distinct counts — one scan of
# the filtered facts per view through GROUPING SETS (`facts_by`); only the basis (one row per
# estimate, without its JSON columns) is read as rows.
#
# An estimate is in the basis when its run has at least one line the line filters keep. The
# month, location and complexity of a line fact are its estimate's, so inside the EXISTS only the
# category and platform filters remain, probed on `line_allocation(run_id, …)` (the earlier EXISTS
# over `v_line_fact` re-derived the basis per estimate: a 6 s nested loop).
BASIS_COLUMNS = ("b.estimate_id, b.owner_user_id, b.estimate_status, b.created_at, b.created_month, b.revision_id, b.revision_no, "
                 "b.revision_status, b.run_id, b.run_at, b.rule_version, b.rate_card_version, b.triggered_by, b.complexity, b.risk_level, "
                 "b.new_logo, b.delivery_location, b.scope_hours, b.build_hours, b.derived_size, b.role_tier, b.builders, b.sprints, "
                 "b.build_weeks, b.total_weeks, b.staffed_hours, b.revenue, b.contingency_pct, b.contingency, b.revenue_with_contingency, "
                 "b.cost, b.margin, b.margin_before_contingency")
BASIS_SQL = f"""
  SELECT {BASIS_COLUMNS} FROM analytics.v_estimate_basis b
   WHERE {ESTIMATE_WHERE}
     AND EXISTS (SELECT 1 FROM estimate.line_allocation la
                  WHERE la.run_id = b.run_id
                    AND (%(category)s::text IS NULL OR la.category = %(category)s)
                    AND (%(platform)s::text IS NULL OR la.normalized_platform = %(platform)s))
"""
FACTS_SQL = f"""
  SELECT f.* FROM analytics.v_line_fact f
   WHERE {LINE_WHERE}
"""
# the columns a grouping set may name, in the fixed order `grouping()` reads them
GROUP_KEYS = ("category", "created_month", "normalized_platform", "snap_platform", "line_kind", "service_type", "gap_cluster_id")


def _params(fl: Filters) -> dict:
    return {"from": fl.from_month, "to": fl.to_month, "location": fl.location, "complexity": fl.complexity,
            "category": fl.category, "platform": fl.platform}


def basis_rows(db, fl: Filters) -> list[dict]:
    return db.execute(BASIS_SQL, _params(fl)).fetchall()


def facts_by(db, fl: Filters, *sets: tuple) -> dict:
    """The filtered line facts summed for each grouping set in one scan: Σ of the four measures,
    the line count and the count of distinct estimates, with the set's keys (and the category's
    label). Returns {set: rows}. A key that is NULL in the data stays NULL; `grouping()` tells a
    NULL key from a key the set does not carry."""
    keys = [k for k in GROUP_KEYS if any(k in s for s in sets)]
    assert all(set(s) <= set(keys) for s in sets) and len({tuple(sorted(s)) for s in sets}) == len(sets)
    rows = db.execute(f"""
      SELECT {', '.join(keys)}, grouping({', '.join(keys)}) AS gset, max(category_label) AS category_label,
             sum(scope_hours) AS scope_hours, sum(staffed_hours) AS staffed_hours, sum(revenue) AS revenue, sum(cost) AS cost,
             count(*) AS lines, count(DISTINCT estimate_id) AS estimates
        FROM ({FACTS_SQL}) f
       GROUP BY GROUPING SETS ({', '.join('(' + ', '.join(s) + ')' for s in sets)})""", _params(fl)).fetchall()
    masks = {sum(1 << (len(keys) - 1 - i) for i, k in enumerate(keys) if k not in s): s for s in sets}
    out = {s: [] for s in sets}
    for r in rows:
        out[masks[r["gset"]]].append(r)
    return out


def basis_of(db, fl: Filters, rows: list[dict] | None = None) -> dict:
    rows = basis_rows(db, fl) if rows is None else rows
    return {
        "estimates": len(rows), "runs": len({r["run_id"] for r in rows}), "owners": len({r["owner_user_id"] for r in rows}),
        "rule_versions": sorted({r["rule_version"] for r in rows}), "rate_cards": sorted({r["rate_card_version"] for r in rows if r["rate_card_version"]}),
        "as_of": datetime.now(timezone.utc), "filters": fl.as_dict(), "measure": fl.measure,
        "months": sorted({r["created_month"].isoformat()[:7] for r in rows}),
    }


# ---------------- statistics helpers ----------------

D0 = Decimal(0)


def dec(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x)) if x is not None else D0


def q4(x) -> Decimal | None:
    return None if x is None else Decimal(x).quantize(Decimal("0.0001"))


def q2(x) -> Decimal | None:
    return None if x is None else Decimal(x).quantize(Decimal("0.01"))


def ratio(num, den) -> Decimal | None:
    """Σ/Σ, never an average of ratios; None when the denominator is 0."""
    num, den = dec(num), dec(den)
    return None if den == 0 else q4(num / den)


def quartiles(values: list) -> dict | None:
    """Median and interquartile range (the halves' medians), suppressed below MIN_N."""
    vals = sorted(dec(v) for v in values)
    n = len(vals)
    if n < MIN_N:
        return {"n": n, "suppressed": True, "median": None, "q1": None, "q3": None, "min": None, "max": None}
    half = n // 2
    lower = vals[:half]
    upper = vals[half + 1:] if n % 2 else vals[half:]
    return {"n": n, "suppressed": False, "median": q2(median(vals)), "q1": q2(median(lower)), "q3": q2(median(upper)),
            "min": q2(vals[0]), "max": q2(vals[-1])}


def outliers(values: list) -> dict:
    """Beyond 1.5 × IQR, counted and never named; suppressed below MIN_N."""
    q = quartiles(values)
    if q["suppressed"]:
        return {"n": q["n"], "suppressed": True, "count": None, "low": None, "high": None}
    iqr = q["q3"] - q["q1"]
    low, high = q["q1"] - OUTLIER_IQR_FACTOR * iqr, q["q3"] + OUTLIER_IQR_FACTOR * iqr
    return {"n": q["n"], "suppressed": False, "count": sum(1 for v in values if dec(v) < low or dec(v) > high), "low": q2(low), "high": q2(high)}


def share(part, whole) -> Decimal | None:
    return ratio(part, whole)


def suppress(n: int, value):
    """A statistic over fewer than MIN_N estimates is not shown."""
    return None if n < MIN_N else value


def measure_of(row: dict, measure: str) -> Decimal:
    return dec(row[measure])


def _ym(r: dict) -> str:
    return r["created_month"].isoformat()[:7]


def _months(groups: dict) -> list[str]:
    return sorted({_ym(r) for r in groups[("created_month",)]})


def _halves(months: list[str]) -> tuple[set, set]:
    mid = len(months) // 2
    return set(months[:mid]), set(months[mid:])


def category_label(r: dict) -> str:
    return r["category_label"] or BUCKET_LABELS.get(r["category"], r["category"])


def category_kind(c: str) -> str:
    return c if c in BUCKETS else "OFFERING"


def _labels(groups: dict) -> dict:
    return {r["category"]: category_label(r) for r in groups[("category",)]}


def top_series(values: dict, limit: int = TOP_SERIES) -> list:
    """The categorical slots in fixed order by entity: the top `limit` by measure over the whole
    period, the rest folded into Other. The order is fixed by the unfiltered ranking so a series
    keeps its slot (and its colour) when the months are filtered (dataviz: colour follows the entity)."""
    ranked = sorted(values.items(), key=lambda kv: (-kv[1], kv[0]))
    return [k for k, _ in ranked[:limit]]


# ---------------- the views ----------------

def _by_category(groups: dict, measure: str) -> tuple[list[dict], Decimal]:
    rows = groups[("category",)]
    total = sum((measure_of(r, measure) for r in rows), D0)
    out = [{"category": r["category"], "label": category_label(r), "kind": category_kind(r["category"]), "value": measure_of(r, measure),
            "lines": r["lines"], "estimates": r["estimates"], "share": share(measure_of(r, measure), total)} for r in rows]
    out.sort(key=lambda r: (0 if r["kind"] == "OFFERING" else 1, -r["value"], r["label"]))
    return out, total


def _mix_by_month(groups: dict, measure: str, only_offerings: bool) -> dict:
    """Needs the sets (category,), (category, created_month) and (created_month,)."""
    def kept(c):
        return category_kind(c) == "OFFERING" if only_offerings else True
    values = {r["category"]: measure_of(r, measure) for r in groups[("category",)] if kept(r["category"])}
    labels = _labels(groups)
    keep = top_series(values)
    months = _months(groups)
    by_month: dict = {m: {} for m in months}
    for r in groups[("category", "created_month")]:
        if kept(r["category"]):
            key = r["category"] if r["category"] in keep else "OTHER"
            by_month[_ym(r)][key] = by_month[_ym(r)].get(key, D0) + measure_of(r, measure)
    series = [{"key": k, "label": labels[k]} for k in keep] + ([{"key": "OTHER", "label": "Other"}] if any("OTHER" in v for v in by_month.values()) else [])
    return {"months": months, "series": series,
            "rows": [{"month": m, **{s["key"]: by_month[m].get(s["key"], D0) for s in series}} for m in months]}


MIX_SETS = (("category",), ("category", "created_month"), ("created_month",))


def overview(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    groups = facts_by(db, fl, *MIX_SETS)
    by_category, total = _by_category(groups, fl.measure)
    inside = sum((r["value"] for r in by_category if r["kind"] == "OFFERING"), D0)
    weeks = quartiles([r["total_weeks"] for r in basis])
    return {
        "basis": basis_of(db, fl, basis),
        "kpis": {"estimates": len(basis), "owners": len({r["owner_user_id"] for r in basis}),
                 "scope_hours": sum((dec(r["scope_hours"]) for r in basis), D0), "staffed_hours": sum((dec(r["staffed_hours"]) for r in basis), D0),
                 "revenue_with_contingency": sum((dec(r["revenue_with_contingency"]) for r in basis), D0),
                 "cost": sum((dec(r["cost"]) for r in basis), D0) if fl.mv else None,
                 "median_weeks": weeks["median"], "weeks_q1": weeks["q1"], "weeks_q3": weeks["q3"], "weeks_n": weeks["n"], "weeks_suppressed": weeks["suppressed"],
                 "measure_total": total, "inside_offerings": inside, "outside_offerings": total - inside,
                 "inside_share": share(inside, total), "outside_share": share(total - inside, total)},
        "by_category": by_category,
        "mix_by_month": _mix_by_month(groups, fl.measure, only_offerings=False),
    }


def _growth(groups: dict, measure: str) -> dict | None:
    """TRD-V2-INT-003: the offering with the largest change in share between the first and the
    second half of the filtered months, each half with at least MIN_N_PER_HALF estimates; the
    change in points. None when the halves are too small. An estimate has one created month, so
    the estimates of a half are the sum of its months' distinct counts."""
    months = _months(groups)
    if len(months) < 2:
        return None
    first, second = _halves(months)
    def half(ms):
        rows = [r for r in groups[("category", "created_month")] if _ym(r) in ms]
        off: dict = {}
        for r in rows:
            if category_kind(r["category"]) == "OFFERING":
                off[r["category"]] = off.get(r["category"], D0) + measure_of(r, measure)
        total = sum((measure_of(r, measure) for r in rows), D0)
        return off, total, sum(r["estimates"] for r in groups[("created_month",)] if _ym(r) in ms)
    g1, t1, n1 = half(first)
    g2, t2, n2 = half(second)
    if n1 < MIN_N_PER_HALF or n2 < MIN_N_PER_HALF or t1 == 0 or t2 == 0:
        return {"suppressed": True, "estimates_first": n1, "estimates_second": n2, "threshold": MIN_N_PER_HALF}
    labels = _labels(groups)
    best = None
    for c in set(g1) | set(g2):
        s1 = share(g1[c], t1) if c in g1 else D0
        s2 = share(g2[c], t2) if c in g2 else D0
        change = q2((s2 - s1) * 100)
        row = {"offering_id": c, "label": labels[c], "first_share": s1, "second_share": s2, "change_points": change,
               "estimates_first": n1, "estimates_second": n2, "months_first": sorted(first), "months_second": sorted(second)}
        if best is None or abs(change) > abs(best["change_points"]):
            best = row
    return {**best, "suppressed": False} if best else None


def offerings(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    groups = facts_by(db, fl, *MIX_SETS, ("category", "normalized_platform"))
    by_category, total = _by_category(groups, fl.measure)
    ranked = [r for r in by_category if r["kind"] == "OFFERING"]
    estimated = {r["category"] for r in ranked}
    not_estimated = db.execute(
        "SELECT offering_id, offering_name AS label FROM offering.offering WHERE offering_level = 'OFFERING' AND status = 'PRODUCTISED' "
        "ORDER BY offering_name").fetchall() if _has_column(db, "offering", "offering", "status") else db.execute(
        "SELECT offering_id, offering_name AS label FROM offering.offering WHERE offering_level = 'OFFERING' ORDER BY offering_name").fetchall()
    labels = _labels(groups)
    by_platform = [r for r in groups[("category", "normalized_platform")] if category_kind(r["category"]) == "OFFERING"]
    by_platform.sort(key=lambda r: (r["category"], -measure_of(r, fl.measure), r["normalized_platform"] or ""))
    return {
        "basis": basis_of(db, fl, basis),
        "ranked": [{"offering_id": r["category"], **{k: r[k] for k in ("label", "value", "lines", "estimates", "share")}} for r in ranked],
        "trend": _mix_by_month(groups, fl.measure, only_offerings=True),
        "by_platform": [{"offering_id": r["category"], "label": labels[r["category"]], "platform": r["normalized_platform"],
                         "value": measure_of(r, fl.measure), "estimates": r["estimates"]} for r in by_platform],
        "not_estimated": [o for o in not_estimated if o["offering_id"] not in estimated],
        "growth": _growth(groups, fl.measure),
    }


_COLUMNS: dict = {}


def _has_column(db, schema, table, column) -> bool:
    """The catalogue does not change while the service runs (migrations precede a deployment)."""
    key = (schema, table, column)
    if key not in _COLUMNS:
        _COLUMNS[key] = db.execute("SELECT 1 FROM information_schema.columns WHERE table_schema = %s AND table_name = %s AND column_name = %s",
                                   key).fetchone() is not None
    return _COLUMNS[key]


def _ranked(rows: list[dict], key, measure: str, label=None) -> list[dict]:
    """Group rows of one set by `key`, largest measure first."""
    out = [{"key": key(r), "value": measure_of(r, measure), "lines": r["lines"], "estimates": r["estimates"]} for r in rows]
    out.sort(key=lambda g: (-g["value"], str(g["key"])))
    return out


def outside_offerings(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    groups = facts_by(db, fl, ("category",), ("category", "line_kind"), ("category", "normalized_platform"),
                      ("category", "service_type"), ("category", "gap_cluster_id"))
    by_category, total = _by_category(groups, fl.measure)
    inside = sum((r["value"] for r in by_category if r["kind"] == "OFFERING"), D0)
    bucket = {b: next((r for r in by_category if r["category"] == b), None) for b in BUCKETS}
    def block(rows):
        return {"value": sum((measure_of(r, fl.measure) for r in rows), D0), "lines": sum(r["lines"] for r in rows), "estimates": sum(r["estimates"] for r in rows)}
    nr = [r for r in groups[("category", "line_kind")] if r["category"] == "NOT_RESOLVED"]      # line_kind is GSIM or CUSTOM: one row each
    nr_custom = [r for r in nr if r["line_kind"] == "CUSTOM"]
    nr_library = [r for r in nr if r["line_kind"] != "CUSTOM"]
    enabling = _ranked([r for r in groups[("category", "normalized_platform")] if r["category"] == "ENABLING"], lambda r: r["normalized_platform"], fl.measure)
    services = _ranked([r for r in groups[("category", "service_type")] if r["category"] == "DELIVERY_SERVICES"], lambda r: r["service_type"] or "UNSPECIFIED", fl.measure)
    gaps = _ranked([r for r in groups[("category", "gap_cluster_id")] if r["category"] == "NOT_PRODUCTISED"], lambda r: r["gap_cluster_id"] or "UNCLUSTERED", fl.measure)
    gap_labels = {g["gap_cluster_id"]: g["label"] for g in db.execute("SELECT gap_cluster_id, label FROM offering.gap_cluster").fetchall()} \
        if _has_column(db, "offering", "gap_cluster", "label") else {}
    return {
        "basis": basis_of(db, fl, basis),
        "summary": {"total": total, "inside": inside, "inside_share": share(inside, total), "outside": total - inside, "outside_share": share(total - inside, total),
                    **{b.lower(): (bucket[b]["value"] if bucket[b] else D0) for b in BUCKETS},
                    "not_resolved_custom": block(nr_custom)["value"], "not_resolved_library": block(nr_library)["value"]},
        "enabling_by_platform": [{"platform": g["key"], "value": g["value"], "lines": g["lines"], "estimates": g["estimates"]} for g in enabling],
        "delivery_by_type": [{"service_type": g["key"], "value": g["value"], "lines": g["lines"], "estimates": g["estimates"]} for g in services],
        "gaps_by_cluster": [{"gap_cluster_id": g["key"], "label": gap_labels.get(g["key"], g["key"]), "value": g["value"], "lines": g["lines"], "estimates": g["estimates"]} for g in gaps],
        "custom_scope": {"custom": block(nr_custom), "library": block(nr_library)},
    }


def custom_scope(db, fl: Filters) -> dict:
    """TRD-V2-INT-004: the scout's clusters as written by the v1 job, with their members' measure
    from the basis lines (custom lines only); v2 does not cluster by itself."""
    basis = basis_rows(db, fl)
    clusters = db.execute(
        """SELECT c.cluster_id, c.platform_name, c.group_name_norm, c.template_name_norm, c.status, c.estimates_count, c.owners_count, c.lines_count,
                  c.matched_si_id, si.template_name AS matched_template_name, c.candidate_id, cand.status AS candidate_status, cand.published_si_id,
                  c.first_seen_at, c.last_seen_at,
                  m.snap_template_name AS template_name, m.snap_group AS group_name, m.snap_role AS role_name, m.snap_description AS description,
                  m.snap_estimating_factor AS estimating_factor, m.snap_level_1_hours AS level_1_hours, m.snap_level_2_hours AS level_2_hours,
                  m.snap_level_3_hours AS level_3_hours
             FROM govern.scout_cluster c
             LEFT JOIN estimate.estimate_line m ON m.line_id = c.medoid_line_id
             LEFT JOIN govern.scope_item_candidate cand ON cand.candidate_id = c.candidate_id
             LEFT JOIN gsim.scope_item si ON si.si_id = c.matched_si_id
            ORDER BY c.estimates_count DESC, c.lines_count DESC, c.template_name_norm""").fetchall()
    # each cluster's members among the basis's custom lines (a line is in one basis run)
    in_basis = {r["cluster_id"]: r for r in db.execute(
        f"""SELECT m.cluster_id, count(*) AS lines, count(DISTINCT f.estimate_id) AS estimates,
                   sum(f.scope_hours) AS scope_hours, sum(f.staffed_hours) AS staffed_hours, sum(f.revenue) AS revenue, sum(f.cost) AS cost
              FROM govern.scout_cluster_line m
              JOIN ({FACTS_SQL}) f ON f.line_id = m.line_id AND f.line_kind = 'CUSTOM'
             GROUP BY m.cluster_id""", _params(fl)).fetchall()}
    out = []
    for c in clusters:
        b = in_basis.get(c["cluster_id"])
        out.append({**{k: c[k] for k in c.keys()}, "cluster_id": str(c["cluster_id"]), "candidate_id": str(c["candidate_id"]) if c["candidate_id"] else None,
                    "occurrences": c["lines_count"],
                    "in_basis": {"lines": b["lines"] if b else 0, "estimates": b["estimates"] if b else 0, "value": measure_of(b, fl.measure) if b else D0},
                    "recurring": c["lines_count"] >= RECURRING_MIN_OCCURRENCES and c["estimates_count"] >= RECURRING_MIN_ESTIMATES})
    return {"basis": basis_of(db, fl, basis), "clusters": out,
            "thresholds": {"occurrences": RECURRING_MIN_OCCURRENCES, "estimates": RECURRING_MIN_ESTIMATES}}


def estimating_behaviour(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    tiers = db.execute(
        f"""SELECT f.normalized_platform AS platform, count(*) AS lines, count(DISTINCT f.estimate_id) AS estimates,
                   count(*) FILTER (WHERE f.selected_complexity = 1) AS tier_1, count(*) FILTER (WHERE f.selected_complexity = 2) AS tier_2,
                   count(*) FILTER (WHERE f.selected_complexity = 3) AS tier_3, count(*) FILTER (WHERE f.is_adjusted) AS adjusted
              FROM ({FACTS_SQL}) f
             GROUP BY 1 ORDER BY lines DESC, 1""", _params(fl)).fetchall()
    tier_mix = [{"platform": t["platform"], "lines": t["lines"], "estimates": t["estimates"],
                 "tier_1": t["tier_1"], "tier_2": t["tier_2"], "tier_3": t["tier_3"],
                 "tier_1_share": suppress(t["estimates"], share(t["tier_1"], t["lines"])),
                 "tier_2_share": suppress(t["estimates"], share(t["tier_2"], t["lines"])),
                 "tier_3_share": suppress(t["estimates"], share(t["tier_3"], t["lines"])),
                 "adjusted": t["adjusted"], "adjusted_share": suppress(t["estimates"], share(t["adjusted"], t["lines"])),
                 "suppressed": t["estimates"] < MIN_N}
                for t in tiers]
    reasons = db.execute(
        f"""SELECT btrim(l.adjustment_reason) AS reason, count(*) AS n
              FROM estimate.estimate_line l
             WHERE l.adjustment_reason IS NOT NULL AND l.line_id IN (SELECT f.line_id FROM ({FACTS_SQL}) f WHERE f.is_adjusted)
             GROUP BY 1 ORDER BY n DESC, 1""", _params(fl)).fetchall()
    # hours drift and scoped together: the v1 job's outputs, read as written (TRD-V2-INT-005/006)
    drift = db.execute(
        """SELECT s.si_id, i.template_name, i.platform_name, s.window_days, s.estimates_using, s.distinct_owners, s.override_rate, s.override_ratio_p50,
                  s.computed_at, p.change_id, p.status AS change_status, p.evidence
             FROM insight.scope_item_usage_stats s
             JOIN gsim.scope_item i ON i.si_id = s.si_id
             LEFT JOIN LATERAL (SELECT change_id, status, evidence FROM insight.pattern_change pc
                                 WHERE pc.si_id = s.si_id AND pc.change_type = 'OVERRIDE_TREND' ORDER BY pc.status = 'OPEN' DESC, pc.detected_at DESC LIMIT 1) p ON true
            WHERE s.hours_drift_flag
              -- the job stamps each row with its own clock, so "latest" is per item and window
              AND s.computed_at = (SELECT max(computed_at) FROM insight.scope_item_usage_stats x WHERE x.si_id = s.si_id AND x.window_days = s.window_days)
            ORDER BY s.window_days, s.override_rate DESC NULLS LAST, s.si_id""").fetchall()
    together = db.execute(
        """SELECT c.si_id_a, a.template_name AS template_a, c.si_id_b, b.template_name AS template_b, c.window_days, c.revisions_together, c.lift
             FROM insight.scope_item_cooccurrence c
             JOIN gsim.scope_item a ON a.si_id = c.si_id_a JOIN gsim.scope_item b ON b.si_id = c.si_id_b
            WHERE c.window_days = 0
              AND c.computed_at = (SELECT max(computed_at) FROM insight.scope_item_cooccurrence x WHERE x.si_id_a = c.si_id_a AND x.si_id_b = c.si_id_b AND x.window_days = 0)
            ORDER BY c.lift DESC NULLS LAST, c.revisions_together DESC, c.si_id_a, c.si_id_b LIMIT 50""").fetchall()
    published = db.execute("SELECT platform_name, count(*) AS n FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED' GROUP BY 1").fetchall() \
        if _has_column(db, "gsim", "scope_item", "lifecycle_status") else db.execute("SELECT platform_name, count(*) AS n FROM gsim.scope_item GROUP BY 1").fetchall()
    used = db.execute(f"SELECT f.snap_platform, array_agg(DISTINCT f.si_id) AS si_ids FROM ({FACTS_SQL}) f WHERE f.si_id IS NOT NULL GROUP BY 1",
                      _params(fl)).fetchall()
    used_by_platform = {u["snap_platform"]: set(u["si_ids"]) for u in used}
    used_ids = set().union(*used_by_platform.values()) if used_by_platform else set()
    coverage = [{"platform": p["platform_name"], "published": p["n"], "used": len(used_by_platform.get(p["platform_name"], set())),
                 "coverage": share(len(used_by_platform.get(p["platform_name"], set())), p["n"])} for p in sorted(published, key=lambda x: x["platform_name"])]
    never = db.execute("SELECT si_id, template_name, platform_name FROM gsim.scope_item WHERE NOT (si_id = ANY(%s)) "
                       + ("AND lifecycle_status = 'PUBLISHED' " if _has_column(db, "gsim", "scope_item", "lifecycle_status") else "")
                       + "ORDER BY platform_name, si_id", (sorted(used_ids),)).fetchall()
    return {"basis": basis_of(db, fl, basis), "tier_mix": tier_mix, "adjustment_reasons": reasons,
            "drift": [{**r, "change_id": r["change_id"]} for r in drift], "drift_rule": "v1: at least 3 overrides, max(up, down) ÷ overrides > 0.5",
            "scoped_together": together, "library_coverage": coverage, "never_scoped": never, "never_scoped_count": len(never)}


def delivery(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    by_role = db.execute(
        f"""SELECT s.staffing_role, sum(s.hours) AS hours, sum(s.revenue) AS revenue, sum(s.cost) AS cost, count(DISTINCT b.estimate_id) AS estimates
              FROM ({BASIS_SQL}) b JOIN estimate.staffing_row s ON s.run_id = b.run_id
             GROUP BY 1 ORDER BY hours DESC, 1""", _params(fl)).fetchall()
    weeks = [r["total_weeks"] for r in basis]
    hist: dict = {}
    for w in weeks:
        hist[w] = hist.get(w, 0) + 1
    def role_row(g):
        row = {"staffing_role": g["staffing_role"], "estimates": g["estimates"], "staffed_hours": dec(g["hours"]), "revenue": dec(g["revenue"])}
        if fl.mv:
            row["cost"] = dec(g["cost"])
            row["margin"] = suppress(g["estimates"], ratio(dec(g["revenue"]) - dec(g["cost"]), g["revenue"]))
        return row
    def dim(key):
        groups: dict = {}
        for r in basis:
            g = groups.setdefault(r[key], {"estimates": 0, "scope_hours": D0, "staffed_hours": D0, "revenue": D0, "cost": D0, "weeks": []})
            g["estimates"] += 1; g["scope_hours"] += dec(r["scope_hours"]); g["staffed_hours"] += dec(r["staffed_hours"])
            g["revenue"] += dec(r["revenue_with_contingency"]); g["cost"] += dec(r["cost"]); g["weeks"].append(r["total_weeks"])
        out = []
        for k, g in sorted(groups.items(), key=lambda kv: str(kv[0])):
            q = quartiles(g["weeks"])
            row = {key: k, "estimates": g["estimates"], "scope_hours": g["scope_hours"], "staffed_hours": g["staffed_hours"],
                   "revenue_with_contingency": g["revenue"], "median_weeks": q["median"], "weeks_q1": q["q1"], "weeks_q3": q["q3"],
                   "revenue_per_scope_hour": suppress(g["estimates"], ratio(g["revenue"], g["scope_hours"])), "suppressed": g["estimates"] < MIN_N}
            if fl.mv:
                row["cost"] = g["cost"]
                row["margin"] = suppress(g["estimates"], ratio(g["revenue"] - g["cost"], g["revenue"]))
            out.append(row)
        return out
    total_rev = sum((dec(r["revenue_with_contingency"]) for r in basis), D0)
    total_scope = sum((dec(r["scope_hours"]) for r in basis), D0)
    per_estimate = [dec(r["revenue_with_contingency"]) / dec(r["scope_hours"]) for r in basis if dec(r["scope_hours"]) > 0]
    return {
        "basis": basis_of(db, fl, basis),
        "duration": {**quartiles(weeks), "histogram": [{"weeks": w, "estimates": n} for w, n in sorted(hist.items())]},
        "scope_vs_weeks": [{"scope_hours": r["scope_hours"], "staffed_hours": r["staffed_hours"], "total_weeks": r["total_weeks"],
                            "size": r["derived_size"], "location": r["delivery_location"], "complexity": r["complexity"]} for r in basis],
        "by_role": [role_row(g) for g in by_role],
        "by_size": dim("derived_size"), "by_location": dim("delivery_location"),
        "revenue_per_scope_hour": {"ratio": ratio(total_rev, total_scope), "n": len(basis), "revenue": total_rev, "scope_hours": total_scope,
                                   **{k: v for k, v in quartiles(per_estimate).items() if k != "n"}, "outliers": outliers(per_estimate)},
    }


def insights(db, fl: Filters) -> dict:
    """Document 12 §5.7, under the Gate 4 thresholds; each insight states its numbers and the rule."""
    basis = basis_rows(db, fl)
    groups = facts_by(db, fl, *MIX_SETS, ("category", "gap_cluster_id"))
    out = []
    n = len(basis)
    by_category, total = _by_category(groups, fl.measure)
    unit = {"scope_hours": "scope hours", "staffed_hours": "staffed hours", "revenue": "revenue", "cost": "cost"}[fl.measure]
    # most delivered offering
    ranked = [r for r in by_category if r["kind"] == "OFFERING"]
    if ranked and ranked[0]["estimates"] >= MIN_N:
        top = ranked[0]
        out.append({"id": "most_delivered", "tab": "offerings", "title": f"{top['label']} is the most delivered offering",
                    "text": f"{top['label']} is the most delivered offering: {_fmt(top['value'], fl.measure)} {unit} in {top['estimates']} estimates "
                            f"({_pct(top['share'])} of {unit}).",
                    "rule": "largest share of the measure among the offerings in the period", "threshold": f"at least {MIN_N} estimates",
                    "numbers": {"offering_id": top["category"], "value": top["value"], "estimates": top["estimates"], "share": top["share"]}})
    # fastest-growing / declining
    g = _growth(groups, fl.measure)
    if g and not g.get("suppressed") and abs(g["change_points"]) >= TREND_MIN_POINTS:
        word = "fastest-growing" if g["change_points"] > 0 else "fastest-declining"
        out.append({"id": "growth", "tab": "offerings", "title": f"{g['label']} is the {word} offering",
                    "text": f"{g['label']}'s share of {unit} moved from {_pct(g['first_share'])} in the first half of the period to {_pct(g['second_share'])} "
                            f"in the second: {g['change_points']:+} points ({g['estimates_first']} and {g['estimates_second']} estimates).",
                    "rule": "change in share between the first and the second half of the period's months",
                    "threshold": f"at least {MIN_N_PER_HALF} estimates in each half and a change of at least {TREND_MIN_POINTS} points", "numbers": g})
    # largest offering gap
    gaps = _ranked([r for r in groups[("category", "gap_cluster_id")] if r["category"] == "NOT_PRODUCTISED"], lambda r: r["gap_cluster_id"] or "UNCLUSTERED", fl.measure)
    if gaps:
        gg = gaps[0]
        c = gg["key"]
        if gg["estimates"] >= GAP_MIN_ESTIMATES:
            out.append({"id": "largest_gap", "tab": "outside", "title": f"{c} is the largest offering gap",
                        "text": f"Gap cluster {c} carries {_fmt(gg['value'], fl.measure)} {unit} in {gg['estimates']} estimates: work no productised offering covers.",
                        "rule": "the NOT_PRODUCTISED gap cluster with the largest measure", "threshold": f"at least {GAP_MIN_ESTIMATES} estimates (document 12 says 2; the Gate 4 floor of {MIN_N} applies)",
                        "numbers": {"gap_cluster_id": c, "value": gg["value"], "estimates": gg["estimates"]}})
    # scope outside the offerings
    inside = sum((r["value"] for r in by_category if r["kind"] == "OFFERING"), D0)
    outside_share = share(total - inside, total)
    if outside_share is not None and outside_share >= Decimal(str(OUTSIDE_SHARE_MIN)) and n >= MIN_N:
        out.append({"id": "outside", "tab": "outside", "title": f"{_pct(outside_share)} of {unit} falls outside the offerings",
                    "text": f"{_fmt(total - inside, fl.measure)} of {_fmt(total, fl.measure)} {unit} ({_pct(outside_share)}) is enabling work, delivery services, offering gaps or unresolved scope, across {n} estimates.",
                    "rule": "share of the measure outside the productised offerings", "threshold": f"at least {int(OUTSIDE_SHARE_MIN * 100)} % and {MIN_N} estimates",
                    "numbers": {"outside": total - inside, "total": total, "share": outside_share, "estimates": n}})
    # recurring custom items
    rec = db.execute("SELECT count(*) AS n, coalesce(sum(lines_count), 0) AS lines FROM govern.scout_cluster WHERE lines_count >= %s AND estimates_count >= %s "
                     "AND status IN ('WATCHING', 'PROPOSED')", (RECURRING_MIN_OCCURRENCES, RECURRING_MIN_ESTIMATES)).fetchone()
    if rec["n"] > 0:
        out.append({"id": "recurring", "tab": "custom", "title": f"{rec['n']} custom {'item recurs' if rec['n'] == 1 else 'items recur'} across estimates and {'is' if rec['n'] == 1 else 'are'} not in the library",
                    "text": f"{rec['n']} scouted cluster(s) with at least {RECURRING_MIN_OCCURRENCES} occurrences in at least {RECURRING_MIN_ESTIMATES} estimates ({rec['lines']} lines in all) are not library items yet.",
                    "rule": "scout clusters still open, by occurrences and estimates", "threshold": f"at least {RECURRING_MIN_OCCURRENCES} occurrences in {RECURRING_MIN_ESTIMATES} estimates",
                    "numbers": {"clusters": rec["n"], "lines": rec["lines"]}})
    # library hours under pressure
    pressure = db.execute("SELECT count(*) AS n FROM insight.pattern_change WHERE change_type = 'OVERRIDE_TREND' AND status = 'OPEN'").fetchone()["n"]
    if pressure > 0:
        out.append({"id": "drift", "tab": "behaviour", "title": f"{pressure} library {'item is' if pressure == 1 else 'items are'} overridden the same way",
                    "text": f"{pressure} open OVERRIDE_TREND pattern change(s): items whose overrides pull the same direction in most uses (the version 1 drift rule), waiting on Pattern changes.",
                    "rule": "open OVERRIDE_TREND pattern changes written by the nightly job", "threshold": "v1: at least 3 overrides, max(up, down) ÷ overrides > 0.5",
                    "numbers": {"open": pressure}})
    # estimates on older rules
    older = db.execute(
        """SELECT count(*) AS n FROM estimate.estimate_revision r JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
            WHERE r.status IN ('DRAFT', 'CALCULATED') AND e.status <> 'ARCHIVED'
              AND EXISTS (SELECT 1 FROM estimate.calculation_run cr WHERE cr.revision_id = r.revision_id)
              AND EXISTS (SELECT 1 FROM estimate.estimate_line l WHERE l.revision_id = r.revision_id)
              AND (r.rule_version IS DISTINCT FROM (SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active)
                   OR r.rate_card_version IS DISTINCT FROM (SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active))""").fetchone()["n"]
    if older > 0:
        out.append({"id": "older_rules", "tab": "overview", "title": f"{older} open {'estimate is' if older == 1 else 'estimates are'} on older rules",
                    "text": f"{older} open revision(s) were calculated on a rule set or rate card that is no longer active; a publication or their owner's recalculation updates them.",
                    "rule": "open revisions whose versions are not the active ones", "threshold": "more than 0", "numbers": {"open_revisions": older}})
    # revenue per scope hour
    per_estimate = [dec(r["revenue_with_contingency"]) / dec(r["scope_hours"]) for r in basis if dec(r["scope_hours"]) > 0]
    q = quartiles(per_estimate)
    if not q["suppressed"]:
        o = outliers(per_estimate)
        total_rev = sum((dec(r["revenue_with_contingency"]) for r in basis), D0)
        total_scope = sum((dec(r["scope_hours"]) for r in basis), D0)
        out.append({"id": "revenue_per_scope_hour", "tab": "delivery", "title": f"Revenue per scope hour: median ${q['median']}, {o['count']} estimate(s) beyond 1.5 × IQR",
                    "text": f"Across {q['n']} estimates the median revenue with contingency per scope hour is ${q['median']} (interquartile range ${q['q1']} to ${q['q3']}); "
                            f"the pooled rate is ${ratio(total_rev, total_scope)} per hour; {o['count']} estimate(s) lie beyond 1.5 × IQR and are counted, not named.",
                    "rule": "median and interquartile range across estimates; the pooled rate is Σ revenue ÷ Σ scope hours", "threshold": f"at least {MIN_N} estimates; outliers beyond 1.5 × IQR",
                    "numbers": {"n": q["n"], "median": q["median"], "q1": q["q1"], "q3": q["q3"], "pooled": ratio(total_rev, total_scope), "outliers": o["count"]}})
    return {"basis": basis_of(db, fl, basis), "insights": out,
            "thresholds": {"min_estimates": MIN_N, "min_per_half": MIN_N_PER_HALF, "trend_points": TREND_MIN_POINTS, "gap_estimates": GAP_MIN_ESTIMATES,
                           "outside_share": OUTSIDE_SHARE_MIN, "recurring_occurrences": RECURRING_MIN_OCCURRENCES, "recurring_estimates": RECURRING_MIN_ESTIMATES,
                           "outlier_iqr_factor": str(OUTLIER_IQR_FACTOR)}}


def _fmt(v, measure: str) -> str:
    v = dec(v)
    return f"${v:,.2f}" if measure in ("revenue", "cost") else f"{v:,.0f}" if v == v.to_integral_value() else f"{v:,.2f}"


def _pct(s) -> str:
    return "—" if s is None else f"{dec(s) * 100:.0f} %"


VIEWS = {"overview": overview, "offerings": offerings, "outside-offerings": outside_offerings, "custom-scope": custom_scope,
         "estimating-behaviour": estimating_behaviour, "delivery": delivery, "insights": insights}


def _csv(rows: list, table: str) -> Response:
    buf = io.StringIO()
    if not rows:
        buf.write("")
    else:
        keys = []
        for r in rows:
            for k in r.keys():
                if k not in keys:
                    keys.append(k)
        w = csv.DictWriter(buf, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if v is None else v.isoformat() if isinstance(v, (datetime, date)) else v) for k, v in r.items()})
    return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{table}.csv"'})


def _table(payload: dict, table: str) -> list:
    node = payload
    for part in table.split("."):
        node = node.get(part) if isinstance(node, dict) else None
        if node is None:
            raise HTTPException(status_code=404, detail={"code": "NO_SUCH_TABLE", "rule": f"The view has no table {table!r}."})
    if isinstance(node, dict) and "rows" in node:
        node = node["rows"]
    if not isinstance(node, list):
        raise HTTPException(status_code=404, detail={"code": "NO_SUCH_TABLE", "rule": f"{table!r} is not a table of this view."})
    return [r if isinstance(r, dict) else {"value": r} for r in node]


@router.get("/analytics/{view}")
def analytics_view(view: str, fl: Filters = Depends(filters), format: str | None = None, table: str | None = None, db=Depends(get_db)):
    fn = VIEWS.get(view)
    if fn is None:
        raise HTTPException(status_code=404, detail={"code": "NO_SUCH_VIEW", "rule": f"Analytics views are {', '.join(VIEWS)}."})
    payload = fn(db, fl)
    if format == "csv":
        if not table:
            raise HTTPException(status_code=422, detail={"code": "TABLE_REQUIRED", "rule": "Name the table to download (table=…)."})
        return _csv(_table(payload, table), table.replace(".", "-"))
    return payload
