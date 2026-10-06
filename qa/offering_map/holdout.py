#!/usr/bin/env python3
"""AC-B07 — the blind hold-out accuracy gates for the offering auto-linker (contract AC-20..AC-22; schema offering).

Each of the 387 reference decisions (v5.5 data: 257 productised, 70 enabling,
35 delivery services, 25 gaps) is hidden in turn and the item is linked as if
new, twice: (a) with its Group still in the precedent set, (b) with its whole
Group removed. A TARGET is a capability or, for Data Modernization, a data
product under its one capability. The gates:

  AC-20  auto-saved links with the wrong offering = 0 in both runs
  AC-21  auto-saved status + offering precision >= 97 % (a) and >= 95 % (b)
  AC-22  full AUTO_LINK precision (status, offering, an acceptable target)
         >= 95 %, and >= 35 % of items auto-saved in (a)

Runs against the seeded database (every reference row is used as precedent
whatever its review state — this measures the algorithm against the
contract, exactly as the contract's own test_05 did). Five to ten minutes;
run before a release that touches the rules or the reference, and record the
figures in BUILD_LOG (PLAN.md §31.6 D-B6).

    PGPASSWORD=pg .venv/bin/python qa/offering_map/holdout.py
"""
import json
import os
import sys
import time
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.offering_link import autolink, services  # noqa: E402

GATES = {"wrong_offering_auto": 0, "auto_precision_known": 0.97, "auto_precision_new_group": 0.95,
         "full_auto_link_precision_known": 0.95, "auto_share_known": 0.35}


def conninfo() -> str:
    return os.environ.get("DATABASE_URL") or (
        f"host={os.environ.get('PGHOST', 'localhost')} port={os.environ.get('PGPORT', '5432')} "
        f"dbname={os.environ.get('PGDATABASE', 'estimator')} user={os.environ.get('PGUSER', 'postgres')} "
        f"password={os.environ.get('PGPASSWORD', 'pg')}")


def run(conn, mode: str, ref, targets, gaps, ok_targets, service_types, specific_rules, deliverers) -> dict:
    rows = []
    for i, t in enumerate(ref):
        if mode == "known":
            train = ref[:i] + ref[i + 1:]
        else:
            train = [r for r in ref if (r["group_name"] != t["group_name"] or r["platform"] != t["platform"])]
        # the target precedent counts of THIS training set: a target only the
        # held-out item delivers is a cold start, as it would be live
        held = {t["si_id"]} if mode == "known" else {r["si_id"] for r in ref} - {r["si_id"] for r in train}
        target_count = {}
        for target_id, items in deliverers.items():
            n = len(items - held)
            if n:
                target_count[target_id] = n
        o = autolink.AutoLinker(train, targets, gaps, service_types, target_count, specific_rules).link(
            conn, t["platform"], t["group_name"], t["template_name"], t["description"])
        so = (o.status == t["status"]
              and (t["status"] != "PRODUCTISED" or o.offering_id == t["offering_id"])
              and (t["status"] != "GAP" or o.gap_cluster_id == t["gap_cluster_id"]))
        tgt = t["status"] != "PRODUCTISED" or o.target_id in ok_targets.get(t["si_id"], set())
        wrong_off = t["status"] == "PRODUCTISED" and o.status == "PRODUCTISED" and o.offering_id != t["offering_id"]
        rows.append({"action": o.action, "status_offering_ok": so, "full_ok": so and tgt, "wrong_offering": wrong_off})
    auto = [r for r in rows if r["action"] != "REVIEW"]
    full = [r for r in rows if r["action"] == "AUTO_LINK"]
    return {
        "items": len(rows),
        "auto_saved": len(auto), "auto_share": round(len(auto) / len(rows), 3),
        "auto_saved_status_offering_precision": round(sum(r["status_offering_ok"] for r in auto) / max(len(auto), 1), 4),
        "auto_link_full_precision": round(sum(r["full_ok"] for r in full) / max(len(full), 1), 4),
        "auto_links_with_wrong_offering": sum(1 for r in auto if r["wrong_offering"]),
        "review_share": round(sum(1 for r in rows if r["action"] == "REVIEW") / len(rows), 3),
    }


def main() -> int:
    started = time.time()
    with psycopg.connect(conninfo(), row_factory=dict_row) as conn:
        ref = autolink.AutoLinker.precedent_rows(conn, statuses=("PROPOSED", "IN_REVIEW", "APPROVED"))
        targets = autolink.AutoLinker.target_rows(conn)
        gaps = autolink.AutoLinker.gap_rows(conn)
        service_types = services.service_types(conn)
        specific_rules = autolink.AutoLinker.specific_rule_ids(conn)
        ok_targets: dict[str, set] = {}
        deliverers: dict[str, set] = {}
        for r in conn.execute(
            "SELECT si_id, coalesce(sub_offering_id, capability_id) AS target_id FROM offering.scope_item_link WHERE link_type = 'DELIVERS'"
        ).fetchall():
            ok_targets.setdefault(r["si_id"], set()).add(r["target_id"])
            deliverers.setdefault(r["target_id"], set()).add(r["si_id"])
        if len(ref) != 387:
            print(f"ABORT: expected 387 reference decisions, found {len(ref)}", file=sys.stderr)
            return 1
        extra = (service_types, specific_rules, deliverers)
        results = {"known_group": run(conn, "known", ref, targets, gaps, ok_targets, *extra),
                   "new_group": run(conn, "new", ref, targets, gaps, ok_targets, *extra)}
    k, n = results["known_group"], results["new_group"]
    gates = {
        "AC-20 no auto-link to a wrong offering (both runs)": k["auto_links_with_wrong_offering"] == 0 and n["auto_links_with_wrong_offering"] == 0,
        "AC-21 auto-saved status+offering precision >= 0.97 (known group)": k["auto_saved_status_offering_precision"] >= GATES["auto_precision_known"],
        "AC-21 auto-saved status+offering precision >= 0.95 (new group)": n["auto_saved_status_offering_precision"] >= GATES["auto_precision_new_group"],
        "AC-22 full AUTO_LINK precision >= 0.95 (known group)": k["auto_link_full_precision"] >= GATES["full_auto_link_precision_known"],
        "AC-22 >= 35% of items auto-saved (known group)": k["auto_share"] >= GATES["auto_share_known"],
    }
    out = {"results": results, "gates": gates, "all_pass": all(gates.values()), "seconds": round(time.time() - started, 1),
           "thresholds": {"auto": autolink.auto_threshold(), "offering": autolink.offering_threshold()}, "targets": len(targets)}
    print(json.dumps(out, indent=1))
    return 0 if out["all_pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
