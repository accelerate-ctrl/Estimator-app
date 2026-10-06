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
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
