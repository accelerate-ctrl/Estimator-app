"""The validated input snapshot of a revision, and its hash.

A calculation run records a sha256 of everything that decides its hours, so the
same input always reproduces the same result (TRD-CAL-003) and a run can be
proven to have calculated exactly the lines as they stand — which is how the
export refuses a workbook whose figures no longer match its lines.

That proof is not the export's alone: any screen showing a total needs to know
whether the run behind it still describes the lines in front of it. So the
snapshot lives here, and calculation, export and the revision payload all read
the one definition rather than three that could drift apart.
"""
import hashlib
import json

# the fields of the validated input snapshot: everything that decides the hours
SNAPSHOT_LINE_FIELDS = (
    "line_no", "line_kind", "si_id",
    "snap_platform", "snap_group", "snap_template_name", "snap_role", "snap_estimating_factor",
    "snap_level_1_hours", "snap_level_2_hours", "snap_level_3_hours",
    "selected_complexity", "quantity", "adjusted_hours",
)
SETTINGS_FIELDS = ("overall_complexity", "overall_size", "risk_level", "new_logo", "delivery_location")


def line_rows(db, revision_id):
    return db.execute(
        """
        SELECT line_id, line_no, line_kind, si_id, snap_platform, snap_group, snap_template_name,
               snap_role, snap_estimating_factor, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
               selected_complexity, quantity, adjusted_hours, adjustment_reason
          FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no
        """,
        (revision_id,),
    ).fetchall()


def input_snapshot(rev, lines) -> dict:
    snapshot = {
        "rule_version": rev["rule_version"],
        "capability_release_id": rev["capability_release_id"],
        "settings": {k: rev[k] for k in SETTINGS_FIELDS},
        "lines": [
            {k: line[k] for k in SNAPSHOT_LINE_FIELDS}
            for line in sorted(lines, key=lambda l: l["line_no"])
        ],
    }
    # version 2 (handoff_v2/docs/10 §7): the rate card decides the money, so it is part of the
    # input — but only once a revision carries one. Every version 1 run keeps its hash, and a v1
    # revision does not read as stale merely because version 2 shipped (TRD-V2-CAL-006).
    if rev.get("rate_card_version") is not None:
        snapshot["rate_card_version"] = rev["rate_card_version"]
    return snapshot


def input_hash(snapshot: dict) -> str:
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()
