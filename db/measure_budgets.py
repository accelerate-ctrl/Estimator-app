#!/usr/bin/env python3
"""Print what each interaction actually costs, against the seeded database.

This script is the assertion: it exits non-zero when any interaction misses its
budget, and it prints every number so a regression is visible in the CI log
rather than only in a failure — "it got slower but still passes" is something a
person can see. First call and warm calls are reported separately: the first pays for the
connection and the plan, and no user ever sees only first calls.
"""
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
# This has to call the API as somebody, and the only way to be somebody without a
# verified Identity-Aware Proxy assertion in front of the service is the local
# dev-identity stub — which app.identity honours only when ESTIMATOR_ENV is
# "local". So this sets it, before app.config is imported, rather than inheriting
# whatever the caller had: an earlier version ran in CI with ESTIMATOR_ENV=ci and
# every measured call came back 401.
#
# The safety this script needs is not a mode name — it is "do not do this to a
# database anyone cares about", which is checked against the connection below.
os.environ["ESTIMATOR_ENV"] = "local"

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from app import config, db as db_module  # noqa: E402
from app.main import create_app  # noqa: E402

ACTOR = {"X-Dev-User": "budget@zennify.com"}

CALLS = [
    ("catalogue, first page", "/api/scope-items?limit=50", 1.0),
    ("Platform rail", "/api/scope-items?platform=Data Cloud&limit=50", 1.0),
    ("Capability rail (L1)", "/api/scope-items?l1=P4C1.4&limit=50", 1.0),
    ("Capability rail (L2)", "/api/scope-items?l2=P4C1.4.2&limit=50", 1.0),
    ("Offering rail", "/api/scope-items?offering=OFF-DMOD&limit=50", 1.0),
    ("search", "/api/scope-items?q=identity&limit=50", 1.0),
    ("catalogue at the API ceiling", "/api/scope-items?limit=500", 3.0),
    ("one item's trace", "/api/scope-items/SI-DC-037/capabilities", 1.0),
    ("Platform rail tree", "/api/scope-items/platforms", 1.0),
    ("Capability rail L1 list", "/api/capabilities/l1", 1.0),
    ("Offering rail list", "/api/offerings", 1.0),
    ("one item's offering decision", "/api/scope-items/SI-DC-037/offerings", 1.0),
    ("offering decisions worklist", "/api/offering-review/items?limit=50", 1.0),
    ("one offering decision with its evidence", "/api/offering-review/items/SI-DC-037", 1.0),
    # the v5.2 queues (0019, PLAN.md §32.5)
    ("the offering rulings card", "/api/offering-review/rulings", 1.0),
    ("not estimable, derived", "/api/offering-review/not-estimable", 1.0),
    ("the platform registry", "/api/admin/platforms", 1.0),
    ("Group review worklist", "/api/mapping/groups", 3.0),
    ("one Group with its evidence", "/api/mapping/groups/Data Cloud/Identity Resolution", 1.0),
    ("legal set (bridged Group)", "/api/capabilities/legal-set?platform=Data Cloud&group=Identity Resolution", 1.0),
    ("legal set (Platform fallback)", "/api/capabilities/legal-set?platform=Data Cloud&group=A New Group", 1.0),
    ("Data Quality", "/api/data-quality", 3.0),
    ("pattern-change queue", "/api/pattern-changes", 1.0),
    ("maintenance search", "/api/admin/scope-items?q=identity", 1.0),
    ("maintenance search, unfiltered", "/api/admin/scope-items?limit=200", 1.0),
    ("one item with its dependants", "/api/admin/scope-items/SI-DC-037", 1.0),
    ("one item's mapping and legal set", "/api/admin/scope-items/SI-DC-037/mapping", 1.0),
    ("the deletion record", "/api/admin/scope-items/deletions", 1.0),
    ("scouted candidates", "/api/candidates?scouted=true&limit=50", 1.0),
    ("what the scout is watching", "/api/scout/clusters?status=WATCHING&limit=100", 1.0),
]


def main() -> int:
    """Measured the way production runs, and only that way.

    An earlier version of this measured through the contract tests' fixture: one
    long-lived transaction with the whole linkage approved inside it and no
    statistics. The numbers were meaningless — `limit=500` swung between 0.25s
    and 18s there while the same call is a steady 0.14s against a committed
    database. So this commits the approval, analyses, and then measures through
    the application's own connection pool, one connection per request, exactly as
    the deployed service does.

    That makes it destructive: it approves every linkage row. It is meant for a
    scratch database — CI runs it on the one `make db-gate` just built — and it
    refuses to run against anything that looks like production.
    """
    host = os.environ.get("PGHOST", "localhost")
    if host not in ("localhost", "127.0.0.1", "::1") and not os.environ.get("ESTIMATOR_BUDGETS_ALLOW_REMOTE"):
        print(f"refusing: PGHOST={host!r} is not a local scratch database. This approves every linkage row "
              "and analyses four tables; set ESTIMATOR_BUDGETS_ALLOW_REMOTE=1 only if you mean it.",
              file=sys.stderr)
        return 2

    con = psycopg.connect(config.conninfo(), row_factory=dict_row)
    con.autocommit = True
    con.execute("INSERT INTO auth.app_user (user_id, email) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                ("budget@zennify.com", "budget@zennify.com"))
    con.execute("INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s, 'ADMIN', 'budget') "
                "ON CONFLICT DO NOTHING", ("budget@zennify.com",))
    # the rails are read in their approved state, which is the state that costs
    for statement in ("UPDATE mapping.platform_l3_link SET mapping_status='APPROVED'",
                      "UPDATE mapping.group_l4_link SET mapping_status='APPROVED'",
                      "UPDATE mapping.scope_item_feature_link SET mapping_status='APPROVED'",
                      "UPDATE mapping.scope_item_classification SET mapping_status='APPROVED'",
                      "ANALYZE"):
        con.execute(statement)
    con.close()

    app = create_app()

    print(f"{'interaction':<32} {'first':>8} {'median':>8} {'slowest':>8} {'budget':>8}  verdict")
    print("-" * 82)
    over = []
    with TestClient(app) as client:
        for name, url, budget in CALLS:
            timings = []
            for _ in range(4):
                started = time.perf_counter()
                r = client.get(url, headers=ACTOR)
                timings.append(time.perf_counter() - started)
                if r.status_code != 200:
                    print(f"{name:<32} {'':>8} {'':>8} {'':>8} {'':>8}  HTTP {r.status_code}")
                    over.append(name)
                    break
            else:
                warm = timings[1:]
                verdict = "ok" if max(warm) < budget else "OVER BUDGET"
                if verdict != "ok":
                    over.append(name)
                print(f"{name:<32} {timings[0]:>7.3f}s {statistics.median(warm):>7.3f}s "
                      f"{max(warm):>7.3f}s {budget:>7.1f}s  {verdict}")
    print("-" * 82)
    print(f"{len(CALLS) - len(over)} of {len(CALLS)} interactions inside budget (TRD-PRF-001)")
    over += measure_v2(app)
    return 1 if over else 0


# ---------------------------------------------------------------------------------------------
# Version 2 budgets (handoff_v2/docs/13 §12): calculate, Try changes, publish, analytics.
#
# Built the way the application builds them — through the API and the engine, never by writing
# synthetic facts — on the scratch database this script already assumes. The fixture sizes are
# the budgets' own: a 300-line revision that spreads over 60+ weeks, 500 open revisions with a run
# for the publish, and 2,000 estimates with 100,000 line facts for the analytics views. The
# analytics fixture takes a few minutes to calculate; ESTIMATOR_BUDGETS_SMALL=1 scales it down
# for a quick local run (the verdicts then say so and do not count).
# ---------------------------------------------------------------------------------------------

V2_ACTOR = {"X-Dev-User": "budget@zennify.com"}
V2 = [
    ("NFR-001", "calculate, 300 lines over 60+ weeks", 1.5),
    ("NFR-004", "Try changes on that revision", 0.7),
    ("NFR-002", "publish recalculating 500 open revisions", 60.0),
]
ANALYTICS_VIEWS = ("overview", "offerings", "outside-offerings", "custom-scope", "estimating-behaviour", "delivery", "insights")


def _p95(values):
    values = sorted(values)
    return values[max(0, int(round(0.95 * len(values))) - 1)]


def measure_v2(app) -> list:
    import json as _json
    small = bool(os.environ.get("ESTIMATOR_BUDGETS_SMALL"))
    scale = 0.05 if small else 1.0
    con = psycopg.connect(config.conninfo(), row_factory=dict_row)
    con.autocommit = True
    items = con.execute("SELECT si_id FROM gsim.scope_item ORDER BY si_id").fetchall()
    ids = [r["si_id"] for r in items]
    over = []
    print()
    print(f"{'version 2 (doc 13 §12)':<44} {'p95':>8} {'budget':>8}  verdict" + ("   [SMALL fixture: verdicts not counted]" if small else ""))
    print("-" * 82)
    with TestClient(app) as client:
        def estimate(name, n_lines, location="Onshore", quantity=1):
            est = client.post("/api/estimates", headers=V2_ACTOR, json={"estimate_name": name, "client_name": "budget"}).json()
            rev = est["revisions"][0]["revision_id"]
            for i in range(n_lines):
                r = client.post(f"/api/revisions/{rev}/lines", headers=V2_ACTOR, json={"si_id": ids[i % len(ids)], "quantity": quantity})
                assert r.status_code == 201, r.text
            r = client.put(f"/api/revisions/{rev}/settings", headers=V2_ACTOR,
                           json={"overall_complexity": "Medium", "risk_level": "Medium", "new_logo": False, "delivery_location": location})
            assert r.status_code == 200, r.text
            return est["estimate_id"], rev

        def chosen(rev):
            """The four deal settings as Calculate must carry them on a revision's first calculation
            (PLAN.md §52.5, gate G5): the ones `estimate` saved."""
            saved = client.get(f"/api/revisions/{rev}", headers=V2_ACTOR).json()
            return {"complexity": saved["overall_complexity"], "risk": saved["risk_level"], "new_logo": saved["new_logo"],
                    "location": saved["delivery_location"]}

        # NFR-001 / NFR-004: a 300-line revision (quantity 3 so the lanes run past 60 weeks)
        _, big = estimate("budget 300 lines", 300, quantity=3)
        times = []
        big_settings = chosen(big)                  # read outside the timed call
        for _ in range(5):
            started = time.perf_counter()
            r = client.post(f"/api/revisions/{big}/calculate", headers=V2_ACTOR, json=big_settings)
            times.append(time.perf_counter() - started)
            assert r.status_code == 200, r.text
        weeks = r.json()["full_estimate"]["derived"]["total_weeks"]
        results = {"NFR-001": (_p95(times), f"{weeks} weeks, {len(r.json()['full_estimate']['rows'])} rows")}
        times = []
        for _ in range(5):
            started = time.perf_counter()
            r = client.post(f"/api/revisions/{big}/try", headers=V2_ACTOR, json={"complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"})
            times.append(time.perf_counter() - started)
            assert r.status_code == 200, r.text
        results["NFR-004"] = (_p95(times), "")

        # NFR-002: 500 open revisions with a run, then a publish of a changed draft
        n_open = int(500 * scale) or 25
        for i in range(n_open):
            _, rev = estimate(f"budget open {i}", 12, location=("Onshore", "Nearshore", "Offshore")[i % 3])
            assert client.post(f"/api/revisions/{rev}/calculate", headers=V2_ACTOR, json=chosen(rev)).status_code == 200
        draft = client.post("/api/admin/estimating/rules/draft", headers=V2_ACTOR)
        assert draft.status_code == 201, draft.text
        params = draft.json()["draft"]["params"]
        params["ratioRoles"]["projectManagerPct"] = 0.3
        assert client.put("/api/admin/estimating/rules/draft", headers=V2_ACTOR, json={"params": params}).status_code == 200
        started = time.perf_counter()
        r = client.post("/api/admin/estimating/rules/draft/publish", headers=V2_ACTOR, json={"change_note": "budget: P8 0.30"})
        elapsed = time.perf_counter() - started
        assert r.status_code == 200, r.text
        recalculated = r.json()["recalculated"]
        results["NFR-002"] = (elapsed * (500 / recalculated if small and recalculated else 1), f"{recalculated} recalculated in {elapsed:.1f}s" + (" (scaled to 500)" if small else ""))

        for key, label, budget in V2:
            p95, note = results[key]
            verdict = "ok" if p95 < budget else "OVER BUDGET"
            if verdict != "ok" and not small:
                over.append(key)
            print(f"{key + ' ' + label:<44} {p95:>7.3f}s {budget:>7.1f}s  {verdict}  {note}")

        # NFR-003: the analytics views at 2,000 estimates and 100,000 line facts (50 lines each)
        n_est = int(2000 * scale) or 40
        have = con.execute("SELECT count(*) AS n FROM analytics.v_estimate_basis").fetchone()["n"]
        per = 50
        print(f"{'building the analytics fixture':<44} {n_est} estimates × {per} lines (have {have})")
        for i in range(max(0, n_est - have)):
            _, rev = estimate(f"budget analytics {i}", per, location=("Onshore", "Nearshore", "Offshore")[i % 3])
            assert client.post(f"/api/revisions/{rev}/calculate", headers=V2_ACTOR, json=chosen(rev)).status_code == 200
        facts = con.execute("SELECT count(*) AS n FROM analytics.v_line_fact").fetchone()["n"]
        basis = con.execute("SELECT count(*) AS n FROM analytics.v_estimate_basis").fetchone()["n"]
        con.execute("ANALYZE")
        for view in ANALYTICS_VIEWS:
            times = []
            for _ in range(6):
                started = time.perf_counter()
                r = client.get(f"/api/analytics/{view}?measure=revenue", headers=V2_ACTOR)
                times.append(time.perf_counter() - started)
                assert r.status_code == 200, (view, r.text[:200])
            p95 = _p95(times[1:])
            verdict = "ok" if p95 < 0.8 else "OVER BUDGET"
            if verdict != "ok" and not small:
                over.append(f"NFR-003 {view}")
            print(f"{'NFR-003 analytics ' + view:<44} {p95:>7.3f}s {0.8:>7.1f}s  {verdict}  {basis} estimates, {facts} line facts")
    con.close()
    print("-" * 82)
    print(_json.dumps({"v2_over_budget": over, "analytics_basis": basis, "line_facts": facts}, indent=1))
    return over


if __name__ == "__main__":
    sys.exit(main())
