"""Nightly insight statistics and pattern-change detection (TRD-INT-020..023).

Computes, per Scope Item and per window (90 / 365 / all days): estimates
using it, distinct owners, tier shares, quantity median and 90th percentile,
override rate and median override ratio, and the hours-drift flag (a majority
of recent overrides pulling the same direction). Computes pair co-occurrence
within revisions with lift. Records pattern changes with their evidence for
the GSIM Steward's queue. The job reads the collective store and never
changes GSIM hours or any estimate (TRD-INT-022).

Runs on its own connection under the synchronisation/jobs role; the caller
owns the transaction.
"""
import json
import sys

from psycopg.types.json import Jsonb

WINDOWS = (90, 365, 0)  # 0 = all time

DRIFT_MIN_OVERRIDES = 3
SHIFT_TIER_THRESHOLD = 0.25
SHIFT_QTY_RATIO = 1.5
COOCCURRENCE_MIN_TOGETHER = 3
COOCCURRENCE_LIFT_SHIFT = 2.0


def compute_usage_stats(conn, window_days: int):
    rows = conn.execute(
        """
        WITH lines AS (
          -- ONE VOICE PER ESTIMATE, NOT ONE PER REVISION. This joined every
          -- revision of every estimate, so one person saving one estimate three
          -- times counted three times and was indistinguishable from three
          -- people agreeing — which is the opposite of what TRD-INT-022/024
          -- ask for, and the output goes straight to the Steward's queue as a
          -- case for changing the master's hours. Reproduced: one user, one
          -- estimate, three revisions, same override each time, raised an
          -- OVERRIDE_TREND with override_count 3 (PLAN.md §25).
          --
          -- The latest revision of each estimate is the estimate's current
          -- opinion; the superseded ones are drafts of it.
          SELECT l.si_id, e.estimate_id, e.owner_user_id, l.selected_complexity, l.quantity,
                 l.adjusted_hours,
                 CASE l.selected_complexity WHEN 1 THEN l.snap_level_1_hours
                      WHEN 2 THEN l.snap_level_2_hours ELSE l.snap_level_3_hours END * l.quantity AS tier_hours
            FROM estimate.estimate_line l
            JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
            JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
           WHERE l.si_id IS NOT NULL
             AND r.revision_id = (SELECT lr.revision_id
                                    FROM estimate.estimate_revision lr
                                   WHERE lr.estimate_id = e.estimate_id
                                   ORDER BY lr.revision_no DESC LIMIT 1)
             AND (%(w)s = 0 OR r.created_at >= now() - make_interval(days => %(w)s))
        )
        SELECT si_id,
               count(DISTINCT estimate_id) AS estimates_using,
               count(DISTINCT owner_user_id) AS distinct_owners,
               avg((selected_complexity = 1)::int)::numeric(5,4) AS tier_1_share,
               avg((selected_complexity = 2)::int)::numeric(5,4) AS tier_2_share,
               avg((selected_complexity = 3)::int)::numeric(5,4) AS tier_3_share,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY quantity) AS quantity_p50,
               percentile_cont(0.9) WITHIN GROUP (ORDER BY quantity) AS quantity_p90,
               avg((adjusted_hours IS NOT NULL)::int)::numeric(5,4) AS override_rate,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY adjusted_hours / nullif(tier_hours, 0))
                 FILTER (WHERE adjusted_hours IS NOT NULL) AS override_ratio_p50,
               count(*) FILTER (WHERE adjusted_hours IS NOT NULL) AS override_count,
               count(*) FILTER (WHERE adjusted_hours IS NOT NULL AND adjusted_hours > tier_hours) AS overrides_up,
               count(*) FILTER (WHERE adjusted_hours IS NOT NULL AND adjusted_hours < tier_hours) AS overrides_down
          FROM lines GROUP BY si_id
        """,
        {"w": window_days},
    ).fetchall()
    inserted = 0
    for r in rows:
        drift = r["override_count"] >= DRIFT_MIN_OVERRIDES and (
            max(r["overrides_up"], r["overrides_down"]) / r["override_count"] > 0.5
        )
        conn.execute(
            """
            INSERT INTO insight.scope_item_usage_stats
              (si_id, computed_at, window_days, estimates_using, distinct_owners,
               tier_1_share, tier_2_share, tier_3_share, quantity_p50, quantity_p90,
               override_rate, override_ratio_p50, hours_drift_flag)
            VALUES (%(si_id)s, clock_timestamp(), %(w)s, %(estimates_using)s, %(distinct_owners)s,
                    %(tier_1_share)s, %(tier_2_share)s, %(tier_3_share)s, %(quantity_p50)s, %(quantity_p90)s,
                    %(override_rate)s, %(override_ratio_p50)s, %(drift)s)
            """,
            {**r, "w": window_days, "drift": drift},
        )
        inserted += 1
        if drift:
            _record_change(conn, r["si_id"], "OVERRIDE_TREND", {
                "window_days": window_days, "override_count": r["override_count"],
                "up": r["overrides_up"], "down": r["overrides_down"],
                "override_ratio_p50": str(r["override_ratio_p50"]),
            })
    return inserted


def compute_cooccurrence(conn, window_days: int):
    all_rows = conn.execute(
        """
        -- Members of an ESTIMATE, not of a revision, for the same reason the
        -- usage statistics count estimates: three saves of one estimate is one
        -- person putting two items together once, and COOCCURRENCE_MIN_TOGETHER
        -- is meant to mean "three times", not "three saves" (PLAN.md §25).
        WITH members AS (
          SELECT DISTINCT r.estimate_id, l.si_id
            FROM estimate.estimate_line l
            JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
           WHERE l.si_id IS NOT NULL
             AND r.revision_id = (SELECT lr.revision_id
                                    FROM estimate.estimate_revision lr
                                   WHERE lr.estimate_id = r.estimate_id
                                   ORDER BY lr.revision_no DESC LIMIT 1)
             AND (%(w)s = 0 OR r.created_at >= now() - make_interval(days => %(w)s))
        ),
        totals AS (SELECT count(DISTINCT estimate_id) AS estimates FROM members),
        per_item AS (SELECT si_id, count(*) AS n FROM members GROUP BY si_id)
        SELECT a.si_id AS si_id_a, b.si_id AS si_id_b, count(*) AS together,
               (count(*)::numeric * t.estimates) / (pa.n * pb.n) AS lift
          FROM members a
          JOIN members b ON b.estimate_id = a.estimate_id AND a.si_id < b.si_id
          JOIN per_item pa ON pa.si_id = a.si_id
          JOIN per_item pb ON pb.si_id = b.si_id
          CROSS JOIN totals t
         GROUP BY a.si_id, b.si_id, pa.n, pb.n, t.estimates
        """,
        {"w": window_days},
    ).fetchall()
    rows = [r for r in all_rows if r["together"] >= COOCCURRENCE_MIN_TOGETHER]
    for r in rows:
        conn.execute(
            """
            INSERT INTO insight.scope_item_cooccurrence
              (si_id_a, si_id_b, window_days, computed_at, revisions_together, lift)
            VALUES (%(si_id_a)s, %(si_id_b)s, %(w)s, clock_timestamp(), %(together)s, %(lift)s)
            """,
            {**r, "w": window_days},
        )
    return len(rows)


def detect_cooccurrence_shifts(conn):
    """A pair whose recent lift moved far from its long-run lift (TRD-INT-023)."""
    rows = conn.execute(
        """
        WITH latest AS (
          SELECT DISTINCT ON (si_id_a, si_id_b, window_days) *
            FROM insight.scope_item_cooccurrence
           WHERE window_days IN (90, 0)
           ORDER BY si_id_a, si_id_b, window_days, computed_at DESC
        )
        SELECT r.si_id_a, r.si_id_b, r.lift AS lift_90, a.lift AS lift_all
          FROM latest r JOIN latest a ON a.si_id_a = r.si_id_a AND a.si_id_b = r.si_id_b AND a.window_days = 0
         WHERE r.window_days = 90 AND r.lift > 0 AND a.lift > 0
        """
    ).fetchall()
    recorded = 0
    for r in rows:
        ratio = float(r["lift_90"]) / float(r["lift_all"])
        if ratio > COOCCURRENCE_LIFT_SHIFT or ratio < 1 / COOCCURRENCE_LIFT_SHIFT:
            _record_change(conn, r["si_id_a"], "COOCCURRENCE_SHIFT", {
                "with": r["si_id_b"], "lift_90d": str(r["lift_90"]), "lift_all_time": str(r["lift_all"]),
            })
            recorded += 1
    return recorded


def detect_master_changes(conn):
    """An item whose current GSIM hours differ from its most recent line
    snapshot has changed underneath its usage; items added since the last
    successful run, and items retired, are recorded too.

    RETIRED has no "since": it re-reads every retired item each night and leans
    on _record_change's dedupe, which is cheap and idempotent. ADDED does have
    one, because "every PUBLISHED item" on a first run would announce the whole
    catalogue."""
    changed = conn.execute(
        """
        SELECT s.si_id,
               ARRAY[s.level_1_hours, s.level_2_hours, s.level_3_hours] AS current_hours,
               ARRAY[l.snap_level_1_hours, l.snap_level_2_hours, l.snap_level_3_hours] AS last_snapshot
          FROM gsim.scope_item s
          JOIN LATERAL (
            SELECT x.snap_level_1_hours, x.snap_level_2_hours, x.snap_level_3_hours
              FROM estimate.estimate_line x
              JOIN estimate.estimate_revision r ON r.revision_id = x.revision_id
             WHERE x.si_id = s.si_id ORDER BY r.created_at DESC LIMIT 1
          ) l ON true
         WHERE (s.level_1_hours, s.level_2_hours, s.level_3_hours)
               IS DISTINCT FROM (l.snap_level_1_hours, l.snap_level_2_hours, l.snap_level_3_hours)
        """
    ).fetchall()
    for r in changed:
        _record_change(conn, r["si_id"], "GSIM_HOURS_CHANGED", {
            "current_hours": [str(h) for h in r["current_hours"]],
            "last_line_snapshot": [str(h) for h in r["last_snapshot"]],
        })
    retired = conn.execute(
        "SELECT si_id FROM gsim.scope_item WHERE lifecycle_status = 'RETIRED'"
    ).fetchall()
    for r in retired:
        _record_change(conn, r["si_id"], "GSIM_ITEM_RETIRED", {})

    # GSIM_ITEM_ADDED was in the pattern_change CHECK constraint, had a label in
    # PatternChanges.tsx and an explanation in modules/pattern_changes, and NO
    # CODE ANYWHERE WROTE IT — an unreachable status in a governance table, and
    # this function's own docstring claiming otherwise. A Scope Item published
    # into the library never reached the Steward's queue (TRD-INT-023,
    # PLAN.md §25).
    #
    # "Since the last run" is the previous SUCCEEDED insight-nightly, which is
    # what govern.job_run is for. With no previous run there is no "since", so
    # nothing is reported rather than every item in the catalogue being
    # announced as new on the first night.
    # THE WATERMARK IS THE PREVIOUS RUN'S START, NOT ITS FINISH, and the
    # evidence is the item's own created_at rather than the watermark. Both
    # corrections matter and neither is cosmetic (PLAN.md §25.6):
    #
    #   finish → start. This query runs third of five steps, and finished_at is
    #   written after the last of them. An item created between this query and
    #   that write was invisible to this run AND excluded by the next run's
    #   `created_at > finished_at` — missed for ever, silently. A run's
    #   started_at is always before anything it could have seen.
    #
    #   watermark → created_at in the evidence. _record_change dedupes on
    #   `status = 'OPEN' OR evidence = %s::jsonb`, so putting the MOVING
    #   watermark in the evidence meant a failed run left the watermark in
    #   place, the next run re-detected the same items with a different
    #   `since`, and a Steward who had already dismissed one got a duplicate —
    #   the very duplication the advisory lock above exists to prevent.
    last_run = conn.execute(
        """SELECT max(started_at) AS at FROM govern.job_run
            WHERE job_name = 'insight-nightly' AND status = 'SUCCEEDED'"""
    ).fetchone()["at"]
    added = []
    if last_run is not None:
        added = conn.execute(
            """SELECT si_id, created_at FROM gsim.scope_item
                WHERE lifecycle_status = 'PUBLISHED' AND created_at > %s""",
            (last_run,)).fetchall()
        for r in added:
            _record_change(conn, r["si_id"], "GSIM_ITEM_ADDED", {"created_at": str(r["created_at"])})
    return len(changed) + len(retired) + len(added)


def detect_behaviour_shifts(conn):
    """Material shifts between the 90-day and 365-day windows of this run."""
    rows = conn.execute(
        """
        WITH latest AS (
          SELECT DISTINCT ON (si_id, window_days) *
            FROM insight.scope_item_usage_stats
           WHERE window_days IN (90, 365)
           ORDER BY si_id, window_days, computed_at DESC
        )
        SELECT s.si_id,
               s.tier_1_share AS s1_90, s.tier_2_share AS s2_90, s.tier_3_share AS s3_90,
               y.tier_1_share AS s1_365, y.tier_2_share AS s2_365, y.tier_3_share AS s3_365,
               s.quantity_p50 AS q_90, y.quantity_p50 AS q_365
          FROM latest s JOIN latest y ON y.si_id = s.si_id AND y.window_days = 365
         WHERE s.window_days = 90
        """
    ).fetchall()
    recorded = 0
    for r in rows:
        shifts = [abs(float(r[f"s{t}_90"] or 0) - float(r[f"s{t}_365"] or 0)) for t in (1, 2, 3)]
        if max(shifts) > SHIFT_TIER_THRESHOLD:
            _record_change(conn, r["si_id"], "TIER_SHIFT", {
                "tier_shares_90d": [str(r["s1_90"]), str(r["s2_90"]), str(r["s3_90"])],
                "tier_shares_365d": [str(r["s1_365"]), str(r["s2_365"]), str(r["s3_365"])],
            })
            recorded += 1
        q90, q365 = float(r["q_90"] or 0), float(r["q_365"] or 0)
        if q365 > 0 and (q90 / q365 > SHIFT_QTY_RATIO or (q90 > 0 and q365 / q90 > SHIFT_QTY_RATIO)):
            _record_change(conn, r["si_id"], "QUANTITY_SHIFT",
                           {"quantity_p50_90d": str(q90), "quantity_p50_365d": str(q365)})
            recorded += 1
    return recorded


def _record_change(conn, si_id, change_type, evidence):
    # never duplicate an OPEN record, and never re-open a reviewed or dismissed
    # one for the SAME evidence — only genuinely new evidence re-queues an item
    exists = conn.execute(
        """
        SELECT 1 FROM insight.pattern_change
         WHERE si_id = %s AND change_type = %s
           AND (status = 'OPEN' OR evidence = %s::jsonb)
        """,
        (si_id, change_type, Jsonb(evidence)),
    ).fetchone()
    if exists:
        return
    conn.execute(
        "INSERT INTO insight.pattern_change (si_id, change_type, evidence) VALUES (%s, %s, %s)",
        (si_id, change_type, Jsonb(evidence)),
    )


# One arbitrary but fixed key for the advisory lock. Advisory locks are keyed by
# a bigint and nothing else uses this one.
INSIGHT_LOCK_KEY = 0x1E51_6947


class AlreadyRunning(RuntimeError):
    """Another run of this job holds the lock.

    A REFUSAL IS NOT A FAILURE. Raising a bare RuntimeError made
    register.recorded close the run FAILED and the console answer 500 — and
    because the loser always has the LATER started_at, that FAILED row won
    _job_health's DISTINCT ON and the Overview reported insight-nightly as
    failed even though the run that held the lock went on to succeed. Which is
    precisely the distinction console.run_job's own docstring draws for
    PRODUCTION_ONLY: settle the refusal before a run exists (PLAN.md §25.6)."""


def try_lock(conn) -> bool:
    """Take the run lock, or report that someone else has it.

    A SESSION lock, not a transaction one, and that is the whole point.
    register.recorded COMMITS the RUNNING row before the job body starts, and a
    commit releases every transaction-scoped advisory lock — so a lock taken
    before that commit protects nothing, and one taken after it leaves a window
    where two callers have both already been told they may proceed. A session
    lock spans the commit and is released explicitly below, or by the
    connection closing if the process dies (PLAN.md §25.6).

    Exposed so a caller can settle the refusal BEFORE opening a register row,
    which is the difference between "this job refused" and "this job failed"."""
    return conn.execute(
        "SELECT pg_try_advisory_lock(%s) AS got", (INSIGHT_LOCK_KEY,)).fetchone()["got"]


def release_lock(conn) -> None:
    conn.execute("SELECT pg_advisory_unlock(%s)", (INSIGHT_LOCK_KEY,))


def run_insight_stats(conn, holds_lock: bool = False) -> dict:
    """The nightly statistics, one run at a time.

    NOTHING SERIALISED THIS BEFORE. Cloud Run's :run starts an execution
    unconditionally, so the console's "Run now" and the scheduled firing
    overlapped freely — and so did Cloud Run's automatic retries, which used to
    be three (see infra/modules/estimator/main.tf). _record_change dedupes with
    a SELECT-then-INSERT against a table with no unique index, so two runs in
    flight each saw "no OPEN row" and both inserted: duplicate OPEN pattern
    changes for the same (si_id, change_type), which the function's own comment
    promises never happens. The Steward then saw the same change twice and
    reviewing one left the other open. usage_stats doubled too (PLAN.md §25).

    A transaction-scoped advisory lock is the right shape here: it is released
    when the transaction ends however it ends, including a killed process, so a
    crashed run cannot wedge the next one the way a lock table would."""
    # `holds_lock` is for a caller that already took it to settle the refusal
    # before opening a register row — it releases what it took.
    took = False
    if not holds_lock:
        if not try_lock(conn):
            raise AlreadyRunning(
                "another insight-nightly run is already in progress; this one is standing down "
                "rather than duplicating its work")
        took = True
    try:
        stats = {f"usage_stats_{w or 'all'}": compute_usage_stats(conn, w) for w in WINDOWS}
        stats.update({f"cooccurrence_{w or 'all'}": compute_cooccurrence(conn, w) for w in WINDOWS})
        stats["master_changes"] = detect_master_changes(conn)
        stats["behaviour_shifts"] = detect_behaviour_shifts(conn)
        stats["cooccurrence_shifts"] = detect_cooccurrence_shifts(conn)
        # the custom-scope scout (0017, PLAN.md §31.3): an insight over the
        # collective store, so it runs here, under this lock, after the counts
        from . import custom_scope_scout
        stats["custom_scope_scout"] = custom_scope_scout.run_scout(conn)
        return stats
    finally:
        if took:
            release_lock(conn)


def main() -> int:
    from ._signals import stop_on_sigterm
    stop_on_sigterm()
    import psycopg
    from psycopg.rows import dict_row

    from .. import config
    from . import _register as register

    import sys
    with psycopg.connect(config.conninfo(), row_factory=dict_row) as conn:
        conn.execute("SET ROLE estimator_sync")
        conn.commit()
        # settled BEFORE a run exists: a scheduled firing that meets the console's or the scout's lock
        # used to write a FAILED row (the latest, so the card said failed) and exit non-zero; a refusal
        # is not a failure (AlreadyRunning's docstring; QA 2026-10-07, PLAN.md §41 J1)
        if not try_lock(conn):
            print("another insight-nightly or custom-scope-scout run holds the lock; standing down", file=sys.stderr)
            return 0
        try:
            with register.recorded(conn, "insight-nightly", "job:insight-nightly") as run:
                result = run_insight_stats(conn, holds_lock=True)
                run["summary"] = result
        finally:
            release_lock(conn)
    print(json.dumps(result, default=str, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
