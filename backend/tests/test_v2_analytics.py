"""ANA-001..009 of handoff_v2/docs/13 §8 and the Gate 4 proofs: the analytics basis, exactness
against independent SQL over estimate.* for every view, measure and filter combination, the
category buckets against the Results screen, the version 1 job outputs read as written, the
privacy scan, the measure gate, liveness, the insight rules, the CSVs, and the statistical rules
(Σ/Σ rates, median and IQR, suppression below n = 3, trend halves, share change in points,
outliers counted and never named).

Fixture: 12 estimates by 3 owners, built from golden-case lines and library items, with varied
settings, one archived, one with 2 revisions, custom lines repeated across 3 estimates. The v1
nightly job and the scout run inside the test transaction.
"""
import csv
import io
import itertools
import json
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from statistics import median

import pytest
from conftest import TESTER, grant, make_estimate
from app.engine import canon
from app.jobs import custom_scope_scout as scout
from app.jobs import insight_stats
from app.modules import analytics
from app.modules.estimates import _hours_by_offering

REPO = Path(__file__).resolve().parents[2]
GOLDEN = {c["id"]: c for c in json.loads((REPO / "handoff_v2" / "tests" / "v2_golden_cases.json").read_text())}
PARAMS = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())["params"]
OWNERS = [{"X-Dev-User": "ana.one@zennify.com"}, {"X-Dev-User": "ana.two@zennify.com"}, {"X-Dev-User": "ana.three@zennify.com"}]
MV = {"X-Dev-User": "ana.margin@zennify.com"}
FORBIDDEN_KEYS = {"estimate_name", "client_name", "owner_user_id", "email", "user_id", "actor", "created_by", "run_by", "owner_hash"}
VIEWS = ("overview", "offerings", "outside-offerings", "custom-scope", "estimating-behaviour", "delivery", "insights")


@pytest.fixture
def people(conn):
    for h in OWNERS:
        grant(conn, h["X-Dev-User"])
    grant(conn, MV["X-Dev-User"], "MARGIN_VIEWER")
    grant(conn, "ana.admin@zennify.com", "ADMIN")


def _settings(client, rev, headers, complexity="Medium", risk="Medium", new_logo=False, location="Onshore"):
    r = client.put(f"/api/revisions/{rev}/settings", headers=headers, json={
        "overall_complexity": complexity, "risk_level": risk, "new_logo": new_logo, "delivery_location": location})
    assert r.status_code == 200, r.text


def _golden_lines(client, rev, headers, case_id):
    for i, ln in enumerate(GOLDEN[case_id]["lines"], 1):
        r = client.post(f"/api/revisions/{rev}/lines/custom", headers=headers, json={
            "template_name": f"{case_id} line {i}", "platform": canon(ln["platform"], PARAMS), "role": ln["role"],
            "level_1_hours": ln["hours"], "level_2_hours": ln["hours"], "level_3_hours": ln["hours"],
            "selected_complexity": 2, "quantity": 1, "estimating_factor": "Fixed Estimate"})
        assert r.status_code == 201, r.text


def _library(client, rev, headers, si_id, qty=1, tier=2, adjusted=None):
    r = client.post(f"/api/revisions/{rev}/lines", headers=headers, json={"si_id": si_id, "quantity": qty, "selected_complexity": tier})
    assert r.status_code == 201, r.text
    if adjusted is not None:
        r = client.patch(f"/api/lines/{r.json()['line_id']}", headers=headers, json={"adjusted_hours": adjusted, "adjustment_reason": "client capped the effort"})
        assert r.status_code == 200, r.text


def _custom(client, rev, headers, name, platform="Data Cloud", role="Consultant", hours=12):
    r = client.post(f"/api/revisions/{rev}/lines/custom", headers=headers, json={
        "template_name": name, "platform": platform, "group": "Custom", "role": role, "description": "recurring custom scope",
        "level_1_hours": hours, "level_2_hours": hours, "level_3_hours": hours, "selected_complexity": 2, "quantity": 1,
        "estimating_factor": "Fixed Estimate"})
    assert r.status_code == 201, r.text


@pytest.fixture
def store(client, conn, people, approved):
    """The 12-estimate collective store. Returns the estimate ids by name. The offering decisions
    are approved first (the conftest fixture, rolled back): on a fresh database every decision is
    PROPOSED and a library line resolves NEW_ROW, so no line would carry an offering."""
    est = {}
    plan = [
        # name, owner, golden case, library items, settings, custom
        ("A1", 0, "G-LT01", ["SI-DC-037", "SI-DC-038"], dict(), ["Consent banner (acceptance)"]),
        ("A2", 0, "G-T02", ["SI-DC-037"], dict(complexity="High", risk="High", location="Offshore"), ["Consent banner (acceptance)"]),
        ("A3", 0, "G-T08", [], dict(location="Nearshore"), []),
        ("B1", 1, "G-LT01", ["SI-DC-037", "SI-DC-038"], dict(complexity="Low", risk="Low"), ["Consent banner (acceptance)"]),
        ("B2", 1, "G-MS01", [], dict(complexity="High"), []),
        ("B3", 1, "G-T02", ["SI-DC-038", "SI-FSC-001"], dict(location="Offshore", new_logo=True), []),
        ("B4", 1, "G-T03", [], dict(), []),
        ("C1", 2, "G-LT01", ["SI-DC-037"], dict(risk="High"), []),
        ("C2", 2, "G-T04", ["SI-DC-037", "SI-DC-038"], dict(complexity="High", location="Nearshore"), []),
        ("C3", 2, "G-T08", [], dict(complexity="Low"), []),
        ("ARCHIVED", 2, "G-T02", [], dict(), []),
        ("TWO_REVS", 0, "G-T02", ["SI-DC-037"], dict(), []),
    ]
    for name, owner, case, items, settings, customs in plan:
        h = OWNERS[owner]
        e, rev = make_estimate(client, name=f"analytics {name}", client_name=f"client {name}", headers=h)
        _golden_lines(client, rev, h, case)
        for si in items:
            # SI-DC-037 is overridden upward in every estimate that carries it (the v1 drift rule)
            _library(client, rev, h, si, adjusted=60 if si == "SI-DC-037" else None)
        for c in customs:
            _custom(client, rev, h, c)
        _settings(client, rev, h, **settings)
        assert client.post(f"/api/revisions/{rev}/calculate", headers=h).status_code == 200
        est[name] = {"estimate_id": e, "revision_id": rev, "owner": h}
    # one archived (left out of the basis), one with a second revision (the highest with a run counts)
    assert client.post(f"/api/estimates/{est['ARCHIVED']['estimate_id']}/archive", headers=OWNERS[2]).status_code in (200, 204), "archive"
    h = est["TWO_REVS"]["owner"]
    rev2 = client.post(f"/api/estimates/{est['TWO_REVS']['estimate_id']}/revisions", headers=h).json()["revision_id"]
    _library(client, rev2, h, "SI-FSC-001", qty=2)
    _settings(client, rev2, h, complexity="High")
    assert client.post(f"/api/revisions/{rev2}/calculate", headers=h).status_code == 200
    est["TWO_REVS"]["revision_2"] = rev2
    # the version 1 jobs, as the nightly run and the scout would run them
    conn.execute("RESET ROLE")
    conn.execute("SET ROLE estimator_sync")
    insight_stats.run_insight_stats(conn)
    conn.execute("RESET ROLE")
    conn.execute("SET ROLE estimator_app")
    scout.run_scout(conn)
    return est


def get(client, view, headers=TESTER, **q):
    r = client.get(f"/api/analytics/{view}", headers=headers, params={k: v for k, v in q.items() if v is not None})
    assert r.status_code == 200, (view, q, r.text)
    return r.json()


# ---------------- independent SQL (the exactness oracle, never the analytics views) ----------------

BASIS_ORACLE = """
WITH picked AS (
  SELECT DISTINCT ON (e.estimate_id) e.estimate_id, r.run_id, v.revision_id, e.owner_user_id, date_trunc('month', e.created_at)::date AS month,
         c.calc_delivery_location AS location, c.calc_complexity AS complexity, c.scope_hours, c.allocated_hours AS staffed_hours,
         c.revenue, c.cost, c.revenue_with_contingency, c.total_weeks, c.derived_size
    FROM estimate.estimate e
    JOIN estimate.estimate_revision v ON v.estimate_id = e.estimate_id
    JOIN estimate.calculation_run r ON r.revision_id = v.revision_id AND r.status = 'SUCCEEDED'
    JOIN estimate.calculation_result c ON c.run_id = r.run_id AND c.total_weeks IS NOT NULL
   WHERE e.status <> 'ARCHIVED'
   ORDER BY e.estimate_id, v.revision_no DESC, r.run_at DESC, r.run_id DESC
)
SELECT p.* FROM picked p
 WHERE (%(from)s::date IS NULL OR p.month >= %(from)s) AND (%(to)s::date IS NULL OR p.month <= %(to)s)
   AND (%(location)s::text IS NULL OR p.location = %(location)s) AND (%(complexity)s::text IS NULL OR p.complexity = %(complexity)s)
   AND EXISTS (SELECT 1 FROM estimate.line_allocation la WHERE la.run_id = p.run_id
                 AND (%(category)s::text IS NULL OR la.category = %(category)s) AND (%(platform)s::text IS NULL OR la.normalized_platform = %(platform)s))
"""
LINES_ORACLE = f"""
SELECT la.*, p.month, p.location, p.complexity, p.estimate_id AS est
  FROM ({BASIS_ORACLE}) p
  JOIN estimate.line_allocation la ON la.run_id = p.run_id
 WHERE (%(category)s::text IS NULL OR la.category = %(category)s) AND (%(platform)s::text IS NULL OR la.normalized_platform = %(platform)s)
"""


def oracle(conn, **f):
    params = {"from": None, "to": None, "location": None, "complexity": None, "category": None, "platform": None, **f}
    basis = conn.execute(BASIS_ORACLE, params).fetchall()
    lines = conn.execute(LINES_ORACLE, params).fetchall()
    return basis, lines


def s(x):
    return D(str(x)) if x is not None else None


def _numeric(text: str) -> bool:
    try:
        D(text)
        return True
    except Exception:
        return False


# ---------------- ANA-001 ----------------

def test_ana_001_the_basis_counts_eleven_estimates_and_the_highest_revision_with_a_run(client, conn, store):
    """The fixture adds 12 estimates, one archived: 11 join the basis beside whatever the database
    already held (the tests run on the gate database and on a developer's), each through its
    highest revision with a full run. The oracle is independent SQL over estimate.*."""
    body = get(client, "overview")
    basis, _ = oracle(conn)
    assert body["basis"]["estimates"] == len(basis) and body["basis"]["runs"] == len(basis)
    assert body["basis"]["owners"] == len({b["owner_user_id"] for b in basis}) >= 3
    active = conn.execute("SELECT (SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active) AS rules, "
                          "(SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active) AS card").fetchone()
    assert active["rules"] in body["basis"]["rule_versions"] and active["card"] in body["basis"]["rate_cards"]
    rows = conn.execute("SELECT estimate_id, revision_id FROM analytics.v_estimate_basis").fetchall()
    ours = {v["estimate_id"] for k, v in store.items() if k != "ARCHIVED"}
    assert len(ours) == 11 and ours <= {str(r["estimate_id"]) for r in rows}
    assert store["ARCHIVED"]["estimate_id"] not in {str(r["estimate_id"]) for r in rows}
    assert next(str(r["revision_id"]) for r in rows if str(r["estimate_id"]) == store["TWO_REVS"]["estimate_id"]) == store["TWO_REVS"]["revision_2"]


# ---------------- ANA-002: exactness per view × measure × filter ----------------

FILTER_GRID = list(itertools.product([None, "2026-10"], [None, "Onshore"], [None, "Medium"]))


@pytest.mark.parametrize("measure", ["scope_hours", "staffed_hours", "revenue", "cost"])
def test_ana_002_every_figure_equals_independent_sql(client, conn, store, measure):
    headers = MV
    for from_, location, complexity in FILTER_GRID:
        q = dict(measure=measure, location=location, complexity=complexity)
        if from_:
            q["from"] = from_
        basis, lines = oracle(conn, **{"from": date(2026, 10, 1) if from_ else None, "location": location, "complexity": complexity})
        col = {"scope_hours": "resolved_hours", "staffed_hours": "staffed_hours", "revenue": "revenue", "cost": "cost"}[measure]
        # overview
        ov = get(client, "overview", headers, **q)
        assert ov["basis"]["estimates"] == len(basis)
        assert s(ov["kpis"]["scope_hours"]) == sum((s(b["scope_hours"]) for b in basis), D(0))
        assert s(ov["kpis"]["staffed_hours"]) == sum((s(b["staffed_hours"]) for b in basis), D(0))
        assert s(ov["kpis"]["revenue_with_contingency"]) == sum((s(b["revenue_with_contingency"]) for b in basis), D(0))
        assert s(ov["kpis"]["cost"]) == sum((s(b["cost"]) for b in basis), D(0))
        by_cat = {}
        for l in lines:
            by_cat[l["category"]] = by_cat.get(l["category"], D(0)) + s(l[col])
        assert {r["category"]: s(r["value"]) for r in ov["by_category"]} == by_cat
        assert s(ov["kpis"]["measure_total"]) == sum(by_cat.values(), D(0))
        inside = sum((v for c, v in by_cat.items() if c not in analytics.BUCKETS), D(0))
        assert s(ov["kpis"]["inside_offerings"]) == inside
        if len(basis) >= 3:
            weeks = sorted(b["total_weeks"] for b in basis)
            assert s(ov["kpis"]["median_weeks"]) == D(str(median(weeks)))
        else:
            assert ov["kpis"]["weeks_suppressed"] is True and ov["kpis"]["median_weeks"] is None
        # offerings
        of = get(client, "offerings", headers, **q)
        assert {r["offering_id"]: s(r["value"]) for r in of["ranked"]} == {c: v for c, v in by_cat.items() if c not in analytics.BUCKETS}
        for r in of["ranked"]:
            assert r["estimates"] == len({l["est"] for l in lines if l["category"] == r["offering_id"]})
        trend = {(row["month"], k): s(v) for row in of["trend"]["rows"] for k, v in row.items() if k != "month"}
        keep = [sr["key"] for sr in of["trend"]["series"]]
        for (m, k), v in trend.items():
            if k == "OTHER":
                expect = sum((s(l[col]) for l in lines if l["month"].isoformat()[:7] == m and l["category"] not in analytics.BUCKETS and l["category"] not in keep), D(0))
            else:
                expect = sum((s(l[col]) for l in lines if l["month"].isoformat()[:7] == m and l["category"] == k), D(0))
            assert v == expect, (m, k)
        # outside the offerings
        oo = get(client, "outside-offerings", headers, **q)
        for bucket in analytics.BUCKETS:
            assert s(oo["summary"][bucket.lower()]) == by_cat.get(bucket, D(0))
        assert s(oo["summary"]["not_resolved_custom"]) == sum((s(l[col]) for l in lines if l["category"] == "NOT_RESOLVED" and l["line_kind"] == "CUSTOM"), D(0))
        en = {}
        for l in lines:
            if l["category"] == "ENABLING":
                en[l["normalized_platform"]] = en.get(l["normalized_platform"], D(0)) + s(l[col])
        assert {r["platform"]: s(r["value"]) for r in oo["enabling_by_platform"]} == en
        # delivery
        de = get(client, "delivery", headers, **q)
        assert de["duration"]["n"] == len(basis)
        assert {h["weeks"]: h["estimates"] for h in de["duration"]["histogram"]} == {w: sum(1 for b in basis if b["total_weeks"] == w) for w in {b["total_weeks"] for b in basis}}
        run_ids = [b["run_id"] for b in basis]
        roles = conn.execute("SELECT staffing_role, sum(hours) AS h, sum(revenue) AS r, sum(cost) AS c, count(DISTINCT run_id) AS n FROM estimate.staffing_row "
                             "WHERE run_id = ANY(%s) GROUP BY 1", (run_ids,)).fetchall() if run_ids else []
        assert {r["staffing_role"]: (s(r["staffed_hours"]), s(r["revenue"]), s(r["cost"])) for r in de["by_role"]} == {r["staffing_role"]: (s(r["h"]), s(r["r"]), s(r["c"])) for r in roles}
        for r in de["by_role"]:
            n = next(x["n"] for x in roles if x["staffing_role"] == r["staffing_role"])
            if n >= 3:
                assert s(r["margin"]) == ((s(r["revenue"]) - s(r["cost"])) / s(r["revenue"])).quantize(D("0.0001")) if s(r["revenue"]) else r["margin"] is None
            else:
                assert r["margin"] is None
        for key in ("by_location", "by_size"):
            for row in de[key]:
                grp = [b for b in basis if (b["location"] if key == "by_location" else b["derived_size"]) == row["delivery_location" if key == "by_location" else "derived_size"]]
                assert row["estimates"] == len(grp)
                assert s(row["revenue_with_contingency"]) == sum((s(b["revenue_with_contingency"]) for b in grp), D(0))
                if len(grp) >= 3:
                    assert s(row["revenue_per_scope_hour"]) == (sum((s(b["revenue_with_contingency"]) for b in grp), D(0)) / sum((s(b["scope_hours"]) for b in grp), D(0))).quantize(D("0.0001"))
                else:
                    assert row["revenue_per_scope_hour"] is None and row["suppressed"] is True
        rps = de["revenue_per_scope_hour"]
        tot_r, tot_s = sum((s(b["revenue_with_contingency"]) for b in basis), D(0)), sum((s(b["scope_hours"]) for b in basis), D(0))
        assert s(rps["ratio"]) == (tot_r / tot_s).quantize(D("0.0001")) if tot_s else rps["ratio"] is None
        # estimating behaviour
        be = get(client, "estimating-behaviour", headers, **q)
        tm = {}
        for l in lines:
            t = tm.setdefault(l["normalized_platform"], [0, 0, 0, 0, set()])
            t[l["selected_complexity"] - 1] += 1
            t[3] += 1 if l["is_adjusted"] else 0
            t[4].add(l["est"])
        assert {r["platform"]: (r["tier_1"], r["tier_2"], r["tier_3"], r["adjusted"]) for r in be["tier_mix"]} == {p: tuple(t[:4]) for p, t in tm.items()}
        for r in be["tier_mix"]:
            assert (r["adjusted_share"] is None) == (len(tm[r["platform"]][4]) < 3)


# ---------------- ANA-003 ----------------

def test_ana_003_the_category_buckets_equal_the_results_screen(client, conn, store):
    for name, e in store.items():
        rev = e.get("revision_2", e["revision_id"])
        screen = {r["bucket"]: s(r["hours"]) for r in _hours_by_offering(conn, rev) if s(r["hours"]) != 0}
        fact = conn.execute("SELECT la.category, sum(la.resolved_hours) AS h FROM estimate.line_allocation la JOIN estimate.calculation_run cr ON cr.run_id = la.run_id "
                            "WHERE cr.revision_id = %s AND cr.run_id = (SELECT run_id FROM estimate.calculation_run WHERE revision_id = %s ORDER BY run_at DESC, run_id DESC LIMIT 1) GROUP BY 1",
                            (rev, rev)).fetchall()
        assert {f["category"]: s(f["h"]) for f in fact} == screen, name


# ---------------- ANA-004 ----------------

def test_ana_004_drift_lift_and_recurring_items_are_the_v1_job_outputs(client, conn, store):
    be = get(client, "estimating-behaviour")
    flagged = conn.execute("SELECT si_id, window_days, override_rate, override_ratio_p50, estimates_using FROM insight.scope_item_usage_stats s "
                           "WHERE hours_drift_flag AND computed_at = (SELECT max(computed_at) FROM insight.scope_item_usage_stats x WHERE x.si_id = s.si_id AND x.window_days = s.window_days)").fetchall()
    assert flagged, "the fixture overrides SI-DC-037 upward in 6 estimates: the v1 rule must flag it"
    assert {(r["si_id"], r["window_days"], s(r["override_rate"])) for r in be["drift"]} == {(r["si_id"], r["window_days"], s(r["override_rate"])) for r in flagged}
    assert any(r["si_id"] == "SI-DC-037" for r in be["drift"])
    open_change = conn.execute("SELECT change_id FROM insight.pattern_change WHERE si_id = 'SI-DC-037' AND change_type = 'OVERRIDE_TREND' AND status = 'OPEN'").fetchone()
    assert open_change is not None and any(r["change_id"] == open_change["change_id"] for r in be["drift"] if r["si_id"] == "SI-DC-037")
    pairs = conn.execute("SELECT si_id_a, si_id_b, revisions_together, lift FROM insight.scope_item_cooccurrence c WHERE window_days = 0 "
                         "AND computed_at = (SELECT max(computed_at) FROM insight.scope_item_cooccurrence x WHERE x.si_id_a = c.si_id_a AND x.si_id_b = c.si_id_b AND x.window_days = 0)").fetchall()
    assert pairs and {(p["si_id_a"], p["si_id_b"], p["revisions_together"], s(p["lift"])) for p in be["scoped_together"]} <= {(p["si_id_a"], p["si_id_b"], p["revisions_together"], s(p["lift"])) for p in pairs}
    assert any(p["si_id_a"] == "SI-DC-037" and p["si_id_b"] == "SI-DC-038" and p["revisions_together"] >= 3 for p in be["scoped_together"])
    cs = get(client, "custom-scope")
    clusters = conn.execute("SELECT cluster_id, lines_count, estimates_count, owners_count, status FROM govern.scout_cluster").fetchall()
    assert {(c["cluster_id"], c["occurrences"], c["estimates_count"]) for c in cs["clusters"]} == {(str(c["cluster_id"]), c["lines_count"], c["estimates_count"]) for c in clusters}
    banner = next(c for c in cs["clusters"] if "consent banner" in (c["template_name"] or "").lower())
    assert banner["occurrences"] == 3 and banner["estimates_count"] == 3 and banner["owners_count"] == 2 and banner["recurring"] is True
    assert banner["in_basis"]["estimates"] == 3 and s(banner["in_basis"]["value"]) == 36


# ---------------- ANA-005: privacy ----------------

def _keys_and_values(obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.append(("key", k))
            _keys_and_values(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys_and_values(v, out)
    else:
        out.append(("value", obj))


def test_ana_005_no_response_names_an_estimate_a_client_an_owner_or_an_email(client, conn, store):
    names = {f"analytics {n}" for n in store} | {f"client {n}" for n in store} | {h["X-Dev-User"] for h in OWNERS} | {"ana.one", "ana.two", "ana.three"}
    for view in VIEWS:
        for headers in (TESTER, MV):
            body = get(client, view, headers)
            found: list = []
            _keys_and_values(body, found)
            keys = {k for kind, k in found if kind == "key"}
            assert not (keys & FORBIDDEN_KEYS), (view, keys & FORBIDDEN_KEYS)
            for kind, v in found:
                if kind == "value" and isinstance(v, str):
                    assert not any(n in v for n in names), (view, v)
                    assert "@" not in v or v.count("@") == 0, (view, v)


# ---------------- ANA-006: the measure gate ----------------

def test_ana_006_cost_is_a_margin_viewers_measure(client, conn, store):
    r = client.get("/api/analytics/overview", headers=TESTER, params={"measure": "cost"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "MEASURE_NOT_PERMITTED"
    basis, lines = oracle(conn)
    body = get(client, "overview", MV, measure="cost")
    assert s(body["kpis"]["measure_total"]) == sum((s(l["cost"]) for l in lines), D(0))
    plain = get(client, "overview", TESTER)
    assert plain["kpis"]["cost"] is None
    de = get(client, "delivery", TESTER)
    assert all("cost" not in r and "margin" not in r for r in de["by_role"])
    de_mv = get(client, "delivery", MV)
    assert all("cost" in r for r in de_mv["by_role"])


# ---------------- ANA-007: live ----------------

def test_ana_007_recalculating_one_estimate_changes_the_figures_on_the_next_request(client, conn, store):
    before = get(client, "delivery")
    by_loc = {r["delivery_location"]: r["estimates"] for r in before["by_location"]}
    e = store["A1"]
    # a new revision, so the basis picks it by revision number: inside one test transaction every run
    # shares the transaction clock, which is what the view orders same-revision runs by in production
    rev2 = client.post(f"/api/estimates/{e['estimate_id']}/revisions", headers=e["owner"]).json()["revision_id"]
    _settings(client, rev2, e["owner"], location="Offshore")
    assert client.post(f"/api/revisions/{rev2}/calculate", headers=e["owner"]).status_code == 200
    after = {r["delivery_location"]: r["estimates"] for r in get(client, "delivery")["by_location"]}
    assert after.get("Onshore", 0) == by_loc.get("Onshore", 0) - 1 and after.get("Offshore", 0) == by_loc.get("Offshore", 0) + 1


# ---------------- ANA-008: insights fire only when their rule holds, with the view's numbers ----------------

def test_ana_008_insights_state_their_numbers_and_fire_only_when_the_rule_holds(client, conn, store):
    ins = get(client, "insights")
    by_id = {i["id"]: i for i in ins["insights"]}
    ov = get(client, "overview")
    of = get(client, "offerings")
    top = of["ranked"][0]
    assert "most_delivered" in by_id and by_id["most_delivered"]["numbers"]["offering_id"] == top["offering_id"]
    assert s(by_id["most_delivered"]["numbers"]["value"]) == s(top["value"]) and by_id["most_delivered"]["numbers"]["estimates"] == top["estimates"] >= 3
    assert f"{top['estimates']} estimates" in by_id["most_delivered"]["text"] and "rule" in by_id["most_delivered"]
    # the whole fixture sits in one month: no trend can be stated, so no growth insight
    assert "growth" not in by_id and (of["growth"] is None or of["growth"].get("suppressed"))
    # outside share
    share = s(ov["kpis"]["outside_share"])
    assert ("outside" in by_id) == (share is not None and share >= D("0.25"))
    if "outside" in by_id:
        assert s(by_id["outside"]["numbers"]["share"]) == share
    # recurring custom items: the consent banner cluster (3 occurrences, 3 estimates)
    assert "recurring" in by_id and by_id["recurring"]["numbers"]["clusters"] >= 1
    # library hours under pressure: the open OVERRIDE_TREND on SI-DC-037
    assert "drift" in by_id and by_id["drift"]["numbers"]["open"] >= 1
    # nothing is on older rules
    assert "older_rules" not in by_id
    # revenue per scope hour: median and IQR across 11 estimates, outliers counted not named
    r = by_id["revenue_per_scope_hour"]
    de = get(client, "delivery")
    assert r["numbers"]["n"] == de["basis"]["estimates"] >= 11 and s(r["numbers"]["median"]) == s(de["revenue_per_scope_hour"]["median"]) and r["numbers"]["outliers"] == de["revenue_per_scope_hour"]["outliers"]["count"]
    assert "estimate_name" not in json.dumps(ins)
    # the rule and the threshold are stated on every insight
    for i in ins["insights"]:
        assert i["rule"] and i["threshold"] and i["title"] and i["text"]
    # with a filter that leaves fewer than 3 estimates, the share-based insights are silent
    few = get(client, "insights", location="Nearshore")
    assert few["basis"]["estimates"] < 3 and not any(i["id"] in ("most_delivered", "outside", "revenue_per_scope_hour") for i in few["insights"])


# ---------------- ANA-009: the CSV equals the response's rows ----------------

def test_ana_009_the_csv_of_each_table_equals_the_responses_rows(client, conn, store):
    tables = {"overview": ["by_category", "mix_by_month"], "offerings": ["ranked", "by_platform", "not_estimated", "trend"],
              "outside-offerings": ["enabling_by_platform", "delivery_by_type", "gaps_by_cluster"], "custom-scope": ["clusters"],
              "estimating-behaviour": ["tier_mix", "adjustment_reasons", "drift", "scoped_together", "library_coverage", "never_scoped"],
              "delivery": ["by_role", "by_size", "by_location", "scope_vs_weeks", "duration.histogram"], "insights": ["insights"]}
    for view, names in tables.items():
        body = get(client, view, MV, measure="revenue")
        for t in names:
            r = client.get(f"/api/analytics/{view}", headers=MV, params={"measure": "revenue", "format": "csv", "table": t})
            assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv"), (view, t, r.text[:200])
            rows = list(csv.DictReader(io.StringIO(r.text)))
            node = body
            for part in t.split("."):
                node = node[part]
            if isinstance(node, dict) and "rows" in node:
                node = node["rows"]
            assert len(rows) == len(node), (view, t)
            for got, want in zip(rows, node):
                for k, v in want.items():
                    if isinstance(v, (dict, list)):
                        continue
                    if v is None:
                        assert got[k] == "", (view, t, k, got[k])
                    elif isinstance(v, bool):
                        assert got[k] == str(v), (view, t, k, got[k], v)
                    elif isinstance(v, (int, float)) or _numeric(got[k]):
                        assert D(got[k]) == D(str(v)), (view, t, k, got[k], v)
                    else:
                        assert got[k] == str(v), (view, t, k, got[k], v)
    r = client.get("/api/analytics/overview", headers=TESTER, params={"format": "csv", "table": "nope"})
    assert r.status_code == 404


# ---------------- Gate 4: the statistical rules ----------------

def test_gate4_rates_are_sums_over_sums_and_distributions_are_median_with_iqr(client, conn, store):
    de = get(client, "delivery", MV)
    basis, _ = oracle(conn)
    per = sorted(s(b["revenue_with_contingency"]) / s(b["scope_hours"]) for b in basis)
    rps = de["revenue_per_scope_hour"]
    assert s(rps["ratio"]) != (sum(per, D(0)) / len(per)).quantize(D("0.0001")) or len(set(per)) == 1, "Σ/Σ, not the mean of ratios"
    assert s(rps["median"]) == D(str(median(per))).quantize(D("0.01"))
    half = len(per) // 2
    assert s(rps["q1"]) == D(str(median(per[:half]))).quantize(D("0.01")) and s(rps["q3"]) == D(str(median(per[half + 1:] if len(per) % 2 else per[half:]))).quantize(D("0.01"))
    o = rps["outliers"]
    iqr = s(rps["q3"]) - s(rps["q1"])
    assert o["count"] == sum(1 for v in per if v < s(rps["q1"]) - D("1.5") * iqr or v > s(rps["q3"]) + D("1.5") * iqr)
    assert set(o.keys()) == {"n", "suppressed", "count", "low", "high"}      # counted, never named


def test_gate4_suppression_never_below_three_and_the_thresholds_are_stated(client, conn, store):
    assert analytics.MIN_N == 3 and analytics.MIN_N_PER_HALF == 3 and analytics.GAP_MIN_ESTIMATES >= 3
    de = get(client, "delivery", MV, complexity="Low")        # two estimates (B1, C3)
    assert de["basis"]["estimates"] == 2
    assert de["duration"]["suppressed"] is True and de["duration"]["median"] is None and de["duration"]["n"] == 2
    assert all(r["revenue_per_scope_hour"] is None and r["margin"] is None and r["suppressed"] for r in de["by_location"])
    assert de["revenue_per_scope_hour"]["ratio"] is not None            # the pooled Σ/Σ is a sum, not a statistic over estimates
    ins = get(client, "insights", complexity="Low")
    assert ins["insights"] == [] or all(i["id"] in ("recurring", "drift") for i in ins["insights"])
    assert ins["thresholds"]["min_estimates"] == 3


def test_gate4_a_trend_needs_three_estimates_in_each_half_and_speaks_in_points(client, conn, store):
    # the fixture's estimates share one created month: the halves cannot both hold 3, so the trend is suppressed and says so
    of = get(client, "offerings")
    assert of["growth"] is None or (of["growth"]["suppressed"] is True and of["growth"]["threshold"] == 3)
    # spread the estimates over two months (an earlier month for half of them) and the trend speaks in points
    ids = [v["estimate_id"] for k, v in sorted(store.items()) if k != "ARCHIVED"][:5]
    conn.execute("UPDATE estimate.estimate SET created_at = created_at - interval '40 days' WHERE estimate_id = ANY(%s::uuid[])", (ids,))
    of = get(client, "offerings")
    g = of["growth"]
    assert g is not None and g["suppressed"] is False and g["estimates_first"] >= 3 and g["estimates_second"] >= 3
    assert s(g["change_points"]) == ((s(g["second_share"]) - s(g["first_share"])) * 100).quantize(D("0.01"))
    assert len(g["months_first"]) >= 1 and len(g["months_second"]) >= 1 and set(g["months_first"]).isdisjoint(g["months_second"])
    ins = get(client, "insights")
    fired = next((i for i in ins["insights"] if i["id"] == "growth"), None)
    assert (fired is not None) == (abs(s(g["change_points"])) >= analytics.TREND_MIN_POINTS)
