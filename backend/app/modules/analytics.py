"""Analytics — the collective store, live (handoff_v2/docs/09 §8, document 12 §5).

Seven routes behind six tabs, every figure computed at request time from the views of schema
`analytics` (document 10 §4.9) and version 1's insight tables, so recalculating an estimate
changes the next load (D23). The same filters apply to every route (TRD-V2-INT-001); every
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
# an estimate is in the basis when it has at least one line fact the line filters keep
BASIS_SQL = f"""
  SELECT b.* FROM analytics.v_estimate_basis b
   WHERE {ESTIMATE_WHERE}
     AND EXISTS (SELECT 1 FROM analytics.v_line_fact f WHERE f.estimate_id = b.estimate_id AND {LINE_WHERE})
"""
LINES_SQL = f"""
  SELECT f.* FROM analytics.v_line_fact f
   WHERE {LINE_WHERE}
"""


def _params(fl: Filters) -> dict:
    return {"from": fl.from_month, "to": fl.to_month, "location": fl.location, "complexity": fl.complexity,
            "category": fl.category, "platform": fl.platform}


def basis_rows(db, fl: Filters) -> list[dict]:
    return db.execute(BASIS_SQL, _params(fl)).fetchall()


def line_rows(db, fl: Filters) -> list[dict]:
    return db.execute(LINES_SQL, _params(fl)).fetchall()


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


def _group(rows, key, measure):
    out: dict = {}
    for r in rows:
        k = key(r)
        g = out.setdefault(k, {"value": D0, "lines": 0, "estimates": set()})
        g["value"] += measure_of(r, measure)
        g["lines"] += 1
        g["estimates"].add(r["estimate_id"])
    return out


def _months_between(rows) -> list[str]:
    return sorted({r["created_month"].isoformat()[:7] for r in rows})


def _halves(months: list[str]) -> tuple[set, set]:
    mid = len(months) // 2
    return set(months[:mid]), set(months[mid:])


def category_label(r: dict) -> str:
    return r["category_label"] or BUCKET_LABELS.get(r["category"], r["category"])


def category_kind(c: str) -> str:
    return c if c in BUCKETS else "OFFERING"


def top_series(groups: dict, measure_total: Decimal, limit: int = TOP_SERIES) -> list:
    """The categorical slots in fixed order by entity: the top `limit` by measure over the whole
    period, the rest folded into Other. The order is fixed by the unfiltered ranking so a series
    keeps its slot (and its colour) when the months are filtered (dataviz: colour follows the entity)."""
    ranked = sorted(groups.items(), key=lambda kv: (-kv[1]["value"], kv[0]))
    return [k for k, _ in ranked[:limit]]


# ---------------- the views ----------------

def _by_category(lines: list[dict], measure: str) -> tuple[list[dict], Decimal]:
    groups = _group(lines, lambda r: r["category"], measure)
    labels = {r["category"]: category_label(r) for r in lines}
    total = sum((g["value"] for g in groups.values()), D0)
    rows = [{"category": c, "label": labels[c], "kind": category_kind(c), "value": g["value"], "lines": g["lines"],
             "estimates": len(g["estimates"]), "share": share(g["value"], total)}
            for c, g in groups.items()]
    rows.sort(key=lambda r: (0 if r["kind"] == "OFFERING" else 1, -r["value"], r["label"]))
    return rows, total


def _mix_by_month(lines: list[dict], measure: str, only_offerings: bool) -> dict:
    pool = [r for r in lines if (category_kind(r["category"]) == "OFFERING")] if only_offerings else lines
    groups = _group(pool, lambda r: r["category"], measure)
    labels = {r["category"]: category_label(r) for r in pool}
    keep = top_series(groups, sum((g["value"] for g in groups.values()), D0))
    months = _months_between(lines)
    by_month: dict = {m: {} for m in months}
    for r in pool:
        m = r["created_month"].isoformat()[:7]
        key = r["category"] if r["category"] in keep else "OTHER"
        by_month[m][key] = by_month[m].get(key, D0) + measure_of(r, measure)
    series = [{"key": k, "label": labels[k]} for k in keep] + ([{"key": "OTHER", "label": "Other"}] if any("OTHER" in v for v in by_month.values()) else [])
    return {"months": months, "series": series,
            "rows": [{"month": m, **{s["key"]: by_month[m].get(s["key"], D0) for s in series}} for m in months]}


def overview(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    lines = line_rows(db, fl)
    by_category, total = _by_category(lines, fl.measure)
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
        "mix_by_month": _mix_by_month(lines, fl.measure, only_offerings=False),
    }


def _growth(lines: list[dict], measure: str) -> dict | None:
    """TRD-V2-INT-003: the offering with the largest change in share between the first and the
    second half of the filtered months, each half with at least MIN_N_PER_HALF estimates; the
    change in points. None when the halves are too small."""
    months = _months_between(lines)
    if len(months) < 2:
        return None
    first, second = _halves(months)
    def half(rows):
        off = [r for r in rows if category_kind(r["category"]) == "OFFERING"]
        total = sum((measure_of(r, measure) for r in rows), D0)
        return _group(off, lambda r: r["category"], measure), total, len({r["estimate_id"] for r in rows})
    g1, t1, n1 = half([r for r in lines if r["created_month"].isoformat()[:7] in first])
    g2, t2, n2 = half([r for r in lines if r["created_month"].isoformat()[:7] in second])
    if n1 < MIN_N_PER_HALF or n2 < MIN_N_PER_HALF or t1 == 0 or t2 == 0:
        return {"suppressed": True, "estimates_first": n1, "estimates_second": n2, "threshold": MIN_N_PER_HALF}
    labels = {r["category"]: category_label(r) for r in lines}
    best = None
    for c in set(g1) | set(g2):
        s1 = share(g1[c]["value"], t1) if c in g1 else D0
        s2 = share(g2[c]["value"], t2) if c in g2 else D0
        change = q2((s2 - s1) * 100)
        row = {"offering_id": c, "label": labels[c], "first_share": s1, "second_share": s2, "change_points": change,
               "estimates_first": n1, "estimates_second": n2, "months_first": sorted(first), "months_second": sorted(second)}
        if best is None or abs(change) > abs(best["change_points"]):
            best = row
    return {**best, "suppressed": False} if best else None


def offerings(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    lines = line_rows(db, fl)
    by_category, total = _by_category(lines, fl.measure)
    ranked = [r for r in by_category if r["kind"] == "OFFERING"]
    estimated = {r["category"] for r in ranked}
    not_estimated = db.execute(
        "SELECT offering_id, offering_name AS label FROM offering.offering WHERE offering_level = 'OFFERING' AND status = 'PRODUCTISED' "
        "ORDER BY offering_name").fetchall() if _has_column(db, "offering", "offering", "status") else db.execute(
        "SELECT offering_id, offering_name AS label FROM offering.offering WHERE offering_level = 'OFFERING' ORDER BY offering_name").fetchall()
    by_platform = _group([r for r in lines if category_kind(r["category"]) == "OFFERING"], lambda r: (r["category"], r["normalized_platform"]), fl.measure)
    labels = {r["category"]: category_label(r) for r in lines}
    return {
        "basis": basis_of(db, fl, basis),
        "ranked": [{"offering_id": r["category"], **{k: r[k] for k in ("label", "value", "lines", "estimates", "share")}} for r in ranked],
        "trend": _mix_by_month(lines, fl.measure, only_offerings=True),
        "by_platform": [{"offering_id": c, "label": labels[c], "platform": p, "value": g["value"], "estimates": len(g["estimates"])}
                        for (c, p), g in sorted(by_platform.items(), key=lambda kv: (kv[0][0], -kv[1]["value"]))],
        "not_estimated": [o for o in not_estimated if o["offering_id"] not in estimated],
        "growth": _growth(lines, fl.measure),
    }


def _has_column(db, schema, table, column) -> bool:
    return db.execute("SELECT 1 FROM information_schema.columns WHERE table_schema = %s AND table_name = %s AND column_name = %s",
                      (schema, table, column)).fetchone() is not None


def outside_offerings(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    lines = line_rows(db, fl)
    by_category, total = _by_category(lines, fl.measure)
    inside = sum((r["value"] for r in by_category if r["kind"] == "OFFERING"), D0)
    bucket = {b: next((r for r in by_category if r["category"] == b), None) for b in BUCKETS}
    nr = [r for r in lines if r["category"] == "NOT_RESOLVED"]
    nr_custom = [r for r in nr if r["line_kind"] == "CUSTOM"]
    nr_library = [r for r in nr if r["line_kind"] != "CUSTOM"]
    def block(rows):
        return {"value": sum((measure_of(r, fl.measure) for r in rows), D0), "lines": len(rows), "estimates": len({r["estimate_id"] for r in rows})}
    enabling = _group([r for r in lines if r["category"] == "ENABLING"], lambda r: r["normalized_platform"], fl.measure)
    services = _group([r for r in lines if r["category"] == "DELIVERY_SERVICES"], lambda r: r["service_type"] or "UNSPECIFIED", fl.measure)
    gaps = _group([r for r in lines if r["category"] == "NOT_PRODUCTISED"], lambda r: r["gap_cluster_id"] or "UNCLUSTERED", fl.measure)
    gap_labels = {g["gap_cluster_id"]: g["label"] for g in db.execute("SELECT gap_cluster_id, label FROM offering.gap_cluster").fetchall()} \
        if _has_column(db, "offering", "gap_cluster", "label") else {}
    return {
        "basis": basis_of(db, fl, basis),
        "summary": {"total": total, "inside": inside, "inside_share": share(inside, total), "outside": total - inside, "outside_share": share(total - inside, total),
                    **{b.lower(): (bucket[b]["value"] if bucket[b] else D0) for b in BUCKETS},
                    "not_resolved_custom": block(nr_custom)["value"], "not_resolved_library": block(nr_library)["value"]},
        "enabling_by_platform": [{"platform": p, "value": g["value"], "lines": g["lines"], "estimates": len(g["estimates"])}
                                 for p, g in sorted(enabling.items(), key=lambda kv: -kv[1]["value"])],
        "delivery_by_type": [{"service_type": t, "value": g["value"], "lines": g["lines"], "estimates": len(g["estimates"])}
                             for t, g in sorted(services.items(), key=lambda kv: -kv[1]["value"])],
        "gaps_by_cluster": [{"gap_cluster_id": c, "label": gap_labels.get(c, c), "value": g["value"], "lines": g["lines"], "estimates": len(g["estimates"])}
                            for c, g in sorted(gaps.items(), key=lambda kv: -kv[1]["value"])],
        "custom_scope": {"custom": block(nr_custom), "library": block(nr_library)},
    }


def custom_scope(db, fl: Filters) -> dict:
    """TRD-V2-INT-004: the scout's clusters as written by the v1 job, with their members' measure
    from the basis lines (custom lines only); v2 does not cluster by itself."""
    basis = basis_rows(db, fl)
    lines = {r["line_id"]: r for r in line_rows(db, fl) if r["line_kind"] == "CUSTOM"}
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
    members = db.execute("SELECT cluster_id, line_id FROM govern.scout_cluster_line").fetchall()
    by_cluster: dict = {}
    for m in members:
        by_cluster.setdefault(m["cluster_id"], []).append(m["line_id"])
    out = []
    for c in clusters:
        rows = [lines[i] for i in by_cluster.get(c["cluster_id"], []) if i in lines]
        out.append({**{k: c[k] for k in c.keys()}, "cluster_id": str(c["cluster_id"]), "candidate_id": str(c["candidate_id"]) if c["candidate_id"] else None,
                    "occurrences": c["lines_count"], "in_basis": {"lines": len(rows), "estimates": len({r["estimate_id"] for r in rows}),
                                                                    "value": sum((measure_of(r, fl.measure) for r in rows), D0)},
                    "recurring": c["lines_count"] >= RECURRING_MIN_OCCURRENCES and c["estimates_count"] >= RECURRING_MIN_ESTIMATES})
    return {"basis": basis_of(db, fl, basis), "clusters": out,
            "thresholds": {"occurrences": RECURRING_MIN_OCCURRENCES, "estimates": RECURRING_MIN_ESTIMATES}}


def estimating_behaviour(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    lines = line_rows(db, fl)
    tiers: dict = {}
    for r in lines:
        t = tiers.setdefault(r["normalized_platform"], {"lines": 0, "tier_1": 0, "tier_2": 0, "tier_3": 0, "adjusted": 0, "estimates": set()})
        t["lines"] += 1
        t[f"tier_{r['selected_complexity']}"] += 1
        t["adjusted"] += 1 if r["is_adjusted"] else 0
        t["estimates"].add(r["estimate_id"])
    tier_mix = [{"platform": p, "lines": t["lines"], "estimates": len(t["estimates"]),
                 "tier_1": t["tier_1"], "tier_2": t["tier_2"], "tier_3": t["tier_3"],
                 "tier_1_share": suppress(len(t["estimates"]), share(t["tier_1"], t["lines"])),
                 "tier_2_share": suppress(len(t["estimates"]), share(t["tier_2"], t["lines"])),
                 "tier_3_share": suppress(len(t["estimates"]), share(t["tier_3"], t["lines"])),
                 "adjusted": t["adjusted"], "adjusted_share": suppress(len(t["estimates"]), share(t["adjusted"], t["lines"])),
                 "suppressed": len(t["estimates"]) < MIN_N}
                for p, t in sorted(tiers.items(), key=lambda kv: -kv[1]["lines"])]
    adjusted_ids = [r["line_id"] for r in lines if r["is_adjusted"]]
    reasons = db.execute(
        "SELECT btrim(adjustment_reason) AS reason, count(*) AS n FROM estimate.estimate_line WHERE line_id = ANY(%s) AND adjustment_reason IS NOT NULL "
        "GROUP BY 1 ORDER BY n DESC, 1", (adjusted_ids,)).fetchall() if adjusted_ids else []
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
    used_by_platform: dict = {}
    used_ids = set()
    for r in lines:
        if r["si_id"]:
            used_by_platform.setdefault(r["snap_platform"], set()).add(r["si_id"])
            used_ids.add(r["si_id"])
    coverage = [{"platform": p["platform_name"], "published": p["n"], "used": len(used_by_platform.get(p["platform_name"], set())),
                 "coverage": share(len(used_by_platform.get(p["platform_name"], set())), p["n"])} for p in sorted(published, key=lambda x: x["platform_name"])]
    never = db.execute("SELECT si_id, template_name, platform_name FROM gsim.scope_item WHERE NOT (si_id = ANY(%s)) "
                       + ("AND lifecycle_status = 'PUBLISHED' " if _has_column(db, "gsim", "scope_item", "lifecycle_status") else "")
                       + "ORDER BY platform_name, si_id", (list(used_ids),)).fetchall()
    return {"basis": basis_of(db, fl, basis), "tier_mix": tier_mix, "adjustment_reasons": reasons,
            "drift": [{**r, "change_id": r["change_id"]} for r in drift], "drift_rule": "v1: at least 3 overrides, max(up, down) ÷ overrides > 0.5",
            "scoped_together": together, "library_coverage": coverage, "never_scoped": never, "never_scoped_count": len(never)}


def delivery(db, fl: Filters) -> dict:
    basis = basis_rows(db, fl)
    staffing = db.execute(
        f"SELECT s.* FROM analytics.v_staffing_fact s WHERE s.estimate_id IN (SELECT b.estimate_id FROM ({BASIS_SQL}) b)", _params(fl)).fetchall()
    weeks = [r["total_weeks"] for r in basis]
    hist: dict = {}
    for w in weeks:
        hist[w] = hist.get(w, 0) + 1
    by_role: dict = {}
    for s in staffing:
        g = by_role.setdefault(s["staffing_role"], {"hours": D0, "revenue": D0, "cost": D0, "estimates": set()})
        g["hours"] += dec(s["hours"]); g["revenue"] += dec(s["revenue"]); g["cost"] += dec(s["cost"]); g["estimates"].add(s["estimate_id"])
    def role_row(role, g):
        row = {"staffing_role": role, "estimates": len(g["estimates"]), "staffed_hours": g["hours"], "revenue": g["revenue"]}
        if fl.mv:
            row["cost"] = g["cost"]
            row["margin"] = suppress(len(g["estimates"]), ratio(g["revenue"] - g["cost"], g["revenue"]))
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
        "by_role": [role_row(role, g) for role, g in sorted(by_role.items(), key=lambda kv: -kv[1]["hours"])],
        "by_size": dim("derived_size"), "by_location": dim("delivery_location"),
        "revenue_per_scope_hour": {"ratio": ratio(total_rev, total_scope), "n": len(basis), "revenue": total_rev, "scope_hours": total_scope,
                                   **{k: v for k, v in quartiles(per_estimate).items() if k != "n"}, "outliers": outliers(per_estimate)},
    }


def insights(db, fl: Filters) -> dict:
    """Document 12 §5.7, under the Gate 4 thresholds; each insight states its numbers and the rule."""
    basis = basis_rows(db, fl)
    lines = line_rows(db, fl)
    out = []
    n = len(basis)
    by_category, total = _by_category(lines, fl.measure)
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
    g = _growth(lines, fl.measure)
    if g and not g.get("suppressed") and abs(g["change_points"]) >= TREND_MIN_POINTS:
        word = "fastest-growing" if g["change_points"] > 0 else "fastest-declining"
        out.append({"id": "growth", "tab": "offerings", "title": f"{g['label']} is the {word} offering",
                    "text": f"{g['label']}'s share of {unit} moved from {_pct(g['first_share'])} in the first half of the period to {_pct(g['second_share'])} "
                            f"in the second: {g['change_points']:+} points ({g['estimates_first']} and {g['estimates_second']} estimates).",
                    "rule": "change in share between the first and the second half of the period's months",
                    "threshold": f"at least {MIN_N_PER_HALF} estimates in each half and a change of at least {TREND_MIN_POINTS} points", "numbers": g})
    # largest offering gap
    gaps = _group([r for r in lines if r["category"] == "NOT_PRODUCTISED"], lambda r: r["gap_cluster_id"] or "UNCLUSTERED", fl.measure)
    if gaps:
        c, gg = max(gaps.items(), key=lambda kv: kv[1]["value"])
        if len(gg["estimates"]) >= GAP_MIN_ESTIMATES:
            out.append({"id": "largest_gap", "tab": "outside", "title": f"{c} is the largest offering gap",
                        "text": f"Gap cluster {c} carries {_fmt(gg['value'], fl.measure)} {unit} in {len(gg['estimates'])} estimates: work no productised offering covers.",
                        "rule": "the NOT_PRODUCTISED gap cluster with the largest measure", "threshold": f"at least {GAP_MIN_ESTIMATES} estimates (document 12 says 2; the Gate 4 floor of {MIN_N} applies)",
                        "numbers": {"gap_cluster_id": c, "value": gg["value"], "estimates": len(gg["estimates"])}})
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
