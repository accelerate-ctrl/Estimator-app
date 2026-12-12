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
               snap_role, chosen_role, snap_estimating_factor, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
               selected_complexity, quantity, adjusted_hours, adjustment_reason, story_name, snap_description
          FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no
        """,
        (revision_id,),
    ).fetchall()


def input_snapshot(rev, lines, adjustments=None, timeline=None) -> dict:
    snapshot = {
        "rule_version": rev["rule_version"],
        "capability_release_id": rev["capability_release_id"],
        "settings": {k: rev[k] for k in SETTINGS_FIELDS},
        "lines": [
            # the role chosen on the estimate for a library line (migration 0028) decides the hours too, so it is
            # part of the input, but only when there is one: a line with the library's role keeps the hash it had
            {**{k: line[k] for k in SNAPSHOT_LINE_FIELDS}, **({"chosen_role": line["chosen_role"]} if line.get("chosen_role") else {})}
            for line in sorted(lines, key=lambda l: l["line_no"])
        ],
    }
    # version 2 (handoff_v2/docs/10 §7): the rate card decides the money, so it is part of the
    # input — but only once a revision carries one. Every version 1 run keeps its hash, and a v1
    # revision does not read as stale merely because version 2 shipped (TRD-V2-CAL-006).
    if rev.get("rate_card_version") is not None:
        snapshot["rate_card_version"] = rev["rate_card_version"]
    # the staffing adjustments (PLAN.md §52.16) shape the stored plan, so the adjusted cells are part
    # of the input — but only when there are any, so a revision without adjustments keeps the hash
    # it always had. The "Include contingency" tick is not here: it changes what is shown, not what
    # is calculated (§52.7).
    if adjustments:
        snapshot["staffing_adjustments"] = [[a["row_key"], int(a["week_no"]), f"{a['hours']:.2f}"]
                                            for a in sorted(adjustments, key=lambda a: (a["row_key"], a["week_no"]))]
    # the timeline adjustments (PLAN.md §72) shape the plan too: each adjusted phase's whole difference, in
    # the order of the phases — again only when there are any, so every other revision keeps its hash.
    # The reason is part of it: it decides no figure, but the run's description states it, so a run made before
    # the reason changed is not the run that describes the revision as it stands.
    if timeline:
        snapshot["timeline_adjustments"] = [[t["phase"], int(t["delta_weeks"]), int(t["delta_sprints"]), t.get("reason") or ""] for t in timeline]
    return snapshot


def timeline_rows(db, revision_id):
    """The revision's timeline adjustments, for the snapshot, in the order of the phases."""
    order = ("pre", "disc", "s0", "build", "uat", "train", "golive", "post")
    rows = db.execute("SELECT phase_key AS phase, delta_weeks, delta_sprints, reason FROM estimate.timeline_adjustment WHERE revision_id = %s",
                      (revision_id,)).fetchall()
    return sorted(rows, key=lambda r: order.index(r["phase"]))


def adjustment_rows(db, revision_id):
    """The revision's staffing adjustments, for the snapshot."""
    return db.execute("SELECT row_key, week_no, hours FROM estimate.staffing_adjustment WHERE revision_id = %s ORDER BY row_key, week_no",
                      (revision_id,)).fetchall()


def input_hash(snapshot: dict) -> str:
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()
