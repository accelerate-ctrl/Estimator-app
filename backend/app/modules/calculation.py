"""Effort resolution and the calculation seam (version 1: hours only).

Rule "v1-hours-only": each line resolves through estimate.line_resolved_hours
(adjusted hours if present, else tier hours × quantity — the prototype's line
rule) and hours aggregate by role and by platform. Every run records the rule
version and a sha256 of its validated input snapshot: the same input always
produces the same hash and the same result (TRD-CAL-003). Timeline, staffing
and financial columns stay NULL until version 2 (TRD-CAL-005); the prototype
engine's defects DEF-01/DEF-02 are not reproduced (TRD-CAL-006).
"""
import hashlib
import json
from uuid import UUID

from fastapi import APIRouter, Depends
from psycopg.types.json import Jsonb

from ..db import get_db
from ..events import record_audit, record_event
from ..identity import User, require_roles
from .estimates import WRITERS, _revision_for

router = APIRouter(tags=["calculation"])

# the fields of the validated input snapshot: everything that determines hours
SNAPSHOT_LINE_FIELDS = (
    "line_no", "line_kind", "si_id",
    "snap_platform", "snap_group", "snap_template_name", "snap_role", "snap_estimating_factor",
    "snap_level_1_hours", "snap_level_2_hours", "snap_level_3_hours",
    "selected_complexity", "quantity", "adjusted_hours",
)
SETTINGS_FIELDS = ("overall_complexity", "overall_size", "risk_level", "new_logo", "delivery_location")


def _warnings_for(lines) -> list[dict]:
    warnings = []
    for line in lines:
        ref = {"line_no": line["line_no"], "si_id": line["si_id"], "template_name": line["snap_template_name"]}
        if line["snap_estimating_factor"] is None:
            warnings.append({**ref, "warning": "BLANK_ESTIMATING_FACTOR"})
        if line["line_kind"] == "CUSTOM":
            warnings.append({**ref, "warning": "CUSTOM_LINE"})
        if line["adjusted_hours"] is not None:
            warnings.append({**ref, "warning": "OVERRIDE_PRESENT",
                             "has_reason": line["adjustment_reason"] is not None})
    return warnings


def _input_snapshot(rev, lines) -> dict:
    return {
        "rule_version": rev["rule_version"],
        "capability_release_id": rev["capability_release_id"],
        "settings": {k: rev[k] for k in SETTINGS_FIELDS},
        "lines": [
            {k: line[k] for k in SNAPSHOT_LINE_FIELDS}
            for line in sorted(lines, key=lambda l: l["line_no"])
        ],
    }


def _input_hash(snapshot: dict) -> str:
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _lines(db, revision_id):
    return db.execute(
        """
        SELECT line_id, line_no, line_kind, si_id, snap_platform, snap_group, snap_template_name,
               snap_role, snap_estimating_factor, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
               selected_complexity, quantity, adjusted_hours, adjustment_reason
          FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no
        """,
        (revision_id,),
    ).fetchall()


@router.post("/revisions/{revision_id}/validate")
def validate_revision(revision_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*WRITERS))):
    rev, _ = _revision_for(db, user, revision_id)
    lines = _lines(db, revision_id)
    warnings = _warnings_for(lines)
    # v1 has no confirmed calculation rule that requires a missing value, so
    # nothing blocks (TRD-CAL-004)
    return {"revision_id": revision_id, "line_count": len(lines), "warnings": warnings, "blocking": []}


@router.post("/revisions/{revision_id}/calculate")
def calculate_revision(revision_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*WRITERS))):
    rev, _ = _revision_for(db, user, revision_id, write=True)
    lines = _lines(db, revision_id)
    warnings = _warnings_for(lines)
    snapshot = _input_snapshot(rev, lines)
    input_hash = _input_hash(snapshot)

    db.execute(
        "UPDATE estimate.estimate_line l SET resolved_hours = estimate.line_resolved_hours(l) WHERE l.revision_id = %s",
        (revision_id,),
    )
    run = db.execute(
        """
        INSERT INTO estimate.calculation_run (revision_id, rule_version, rate_card_version, input_hash, status, warnings, run_by)
        VALUES (%s, %s, NULL, %s, 'SUCCEEDED', %s, %s) RETURNING run_id, run_at
        """,
        (revision_id, rev["rule_version"], input_hash, Jsonb(warnings), user.user_id),
    ).fetchone()
    # aggregation stays in the database end to end; v2 columns (weeks, sprints,
    # phases, allocated/revenue/cost/margin) stay NULL
    totals = db.execute(
        """
        INSERT INTO estimate.calculation_result (run_id, scope_hours, hours_by_role, hours_by_platform)
        SELECT %(run)s,
               coalesce(sum(resolved_hours), 0),
               coalesce((SELECT jsonb_object_agg(r.role, r.hours)
                           FROM (SELECT snap_role AS role, sum(resolved_hours) AS hours
                                   FROM estimate.estimate_line WHERE revision_id = %(rev)s
                                  GROUP BY snap_role) r), '{}'::jsonb),
               coalesce((SELECT jsonb_object_agg(p.platform, p.hours)
                           FROM (SELECT snap_platform AS platform, sum(resolved_hours) AS hours
                                   FROM estimate.estimate_line WHERE revision_id = %(rev)s
                                  GROUP BY snap_platform) p), '{}'::jsonb)
          FROM estimate.estimate_line WHERE revision_id = %(rev)s
        RETURNING scope_hours, hours_by_role, hours_by_platform
        """,
        {"run": run["run_id"], "rev": revision_id},
    ).fetchone()
    if rev["status"] == "DRAFT":
        db.execute("UPDATE estimate.estimate_revision SET status = 'CALCULATED' WHERE revision_id = %s", (revision_id,))
    record_event(db, user.user_id, "CALCULATED", rev["estimate_id"], revision_id,
                 after={"run_id": str(run["run_id"]), "input_hash": input_hash, "scope_hours": str(totals["scope_hours"])})
    record_audit(db, user.user_id, "CALCULATE", "estimate.calculation_run", run["run_id"],
                 {"revision_id": str(revision_id), "input_hash": input_hash})
    return {
        "run_id": run["run_id"], "run_at": run["run_at"], "rule_version": rev["rule_version"],
        "input_hash": input_hash, "status": "SUCCEEDED", "warnings": warnings,
        "scope_hours": totals["scope_hours"], "hours_by_role": totals["hours_by_role"],
        "hours_by_platform": totals["hours_by_platform"],
    }
