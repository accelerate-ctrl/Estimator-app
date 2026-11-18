"""The one-off backfill (handoff_v2/docs/10 §6, BR-V2-43, TRD-V2-OPS-001).

When the version 2 seed activates `v2.0.0` on a database that already holds estimates, every
open revision with a calculation run has a version 1 run — hours only. This command gives each of
them a full estimate through the same code a publication uses (`estimating_admin.recalculate`:
the open revisions locked in revision_id order, `perform_calculation` with
`triggered_by = 'RULE_PUBLISH'`, one `RECALCULATE_ON_PUBLISH` audit row each carrying the reason),
in one transaction, as the application role. Frozen revisions keep what they were calculated on;
a cleared revision (a run, no lines) is skipped, as a publication skips it.

    python -m app.jobs.recalculate_open --reason BACKFILL [--only-outdated] [--dry-run]

It is not a scheduled job: it is not in `_register.JOBS` and writes no `govern.job_run` row,
because it runs once per environment, by hand, after the first version 2 deployment (RUNBOOK §9),
and `estimator_sync` cannot write `estimate` (grant check G6). Its output is pasted into
RUNBOOK.md / BUILD_LOG.md for the environment.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import psycopg
from psycopg.rows import dict_row

from .. import channel, config
from ..modules import calculation, estimating_admin

ACTOR = "job:recalculate-open"
REASONS = ("BACKFILL", "REPAIR")


def recalculate_open(conn, *, reason: str, only_outdated: bool = False, actor: str = ACTOR) -> dict:
    """Steps 2–5 of document 10 §6 on the active versions, inside the caller's transaction."""
    rules_row, card = calculation.require_active_versions(conn)
    rules = {"rule_version": rules_row["rule_version"], "params": rules_row["params"]}
    revs = estimating_admin.open_revisions(conn)
    if only_outdated:
        revs = [r for r in revs if r["rule_version"] != rules["rule_version"] or r["rate_card_version"] != card["rate_card_version"]]
    started = time.perf_counter()
    # a revision that fails a gate cannot be priced: it is skipped, counted and listed, as a publish
    # does (PLAN.md §52.4, §52.11); its earlier full estimate is withdrawn by the revision payload's
    # own rule once its run is on superseded versions, and nothing stored is touched
    _passing, gate_failures = estimating_admin.split_by_gates(conn, revs, rules)
    done = estimating_admin.recalculate(conn, revs, actor, triggered_by="RULE_PUBLISH", rules=rules, card=card, reason=reason)
    skipped = estimating_admin.skipped_counts(conn)
    basis = conn.execute("SELECT count(*) AS n FROM analytics.v_estimate_basis").fetchone()["n"]
    expected = conn.execute(
        """SELECT count(DISTINCT e.estimate_id) AS n
             FROM estimate.estimate e
             JOIN LATERAL (SELECT r.revision_id FROM estimate.estimate_revision r WHERE r.estimate_id = e.estimate_id ORDER BY r.revision_no DESC LIMIT 1) l ON true
            WHERE e.status <> 'ARCHIVED' AND EXISTS (SELECT 1 FROM estimate.calculation_run cr WHERE cr.revision_id = l.revision_id)
              AND EXISTS (SELECT 1 FROM estimate.estimate_line x WHERE x.revision_id = l.revision_id)""").fetchone()["n"]
    return {"job": "recalculate-open", "reason": reason, "rule_version": rules["rule_version"], "rate_card_version": card["rate_card_version"],
            "recalculated": len(done), "revisions": [str(d["revision_id"]) for d in done], **skipped,
            "skipped_gates": len(gate_failures),
            "gate_failures": [{"revision_id": str(f["revision_id"]), "estimate_id": str(f["estimate_id"]), "estimate_name": f["estimate_name"],
                               "owner": f["owner"], "failing": f["failing"]} for f in gate_failures],
            "dropped_adjustments": [{**x, "revision_id": str(x["revision_id"])} for d in done for x in d["dropped_adjustments"]],
            "seconds": round(time.perf_counter() - started, 3),
            # the OPS check of document 13 §13: every non-archived estimate whose latest revision had a run has a full run
            "estimates_with_a_full_run": basis, "estimates_expected": expected, "complete": basis >= expected}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recalculate every open revision on the active rule set and rate card (version 2 backfill).")
    parser.add_argument("--reason", required=True, choices=REASONS, help="why: BACKFILL after the first version 2 deployment, REPAIR otherwise")
    parser.add_argument("--only-outdated", action="store_true", help="only the open revisions not on the active versions")
    parser.add_argument("--dry-run", action="store_true", help="recalculate, report, and roll back")
    args = parser.parse_args(argv)
    channel.set_channel("job")                      # the audit rows say the command wrote them, not a browser
    with psycopg.connect(config.conninfo(), row_factory=dict_row) as conn:
        conn.execute("SET ROLE estimator_app")
        try:
            result = recalculate_open(conn, reason=args.reason, only_outdated=args.only_outdated)
        except Exception as e:  # one transaction: nothing is half-written
            conn.rollback()
            print(json.dumps({"job": "recalculate-open", "reason": args.reason, "failed": str(e)}, default=str, indent=1))
            return 1
        if args.dry_run:
            conn.rollback()
            result["dry_run"] = True
        else:
            conn.commit()
    print(json.dumps(result, default=str, indent=1))
    if not result["complete"]:
        print(f"{result['estimates_expected'] - result['estimates_with_a_full_run']} estimate(s) still lack a full run: a frozen latest revision keeps "
              "its version 1 run and is not recalculated (BR-V2-22)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
