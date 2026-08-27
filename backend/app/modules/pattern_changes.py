"""The GSIM Steward's pattern-change queue (TRD-INT-023).

The nightly job (`app.jobs.insight_stats`) has always *detected* pattern changes
and written them to `insight.pattern_change` with their evidence. Nothing read
them, so nobody could act on one — which is the half of TRD-INT-023 that says
"reviewed or dismissed by the GSIM Steward". This is that half.

What a pattern change is not: an instruction. The job never changes GSIM hours
and neither does this queue. Reviewing a record says "I have seen this and acted
if it needed acting on"; dismissing it says "this is noise". Either way the
record and its evidence stay, so the next person can see what was decided.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles

router = APIRouter(tags=["pattern changes"])

STATUSES = ("OPEN", "REVIEWED", "DISMISSED")

# What each detection means, in the reviewer's language rather than the job's.
# The queue is only useful if the person reading it knows what to do about a row.
MEANING = {
    "GSIM_HOURS_CHANGED": "The master hours moved after estimates were built on the old ones. Saved revisions keep their snapshots — this is about whether the new hours are right for the next estimate.",
    "GSIM_ITEM_ADDED": "A Scope Item joined the library. It has no usage history yet, so nothing suggests it.",
    "GSIM_ITEM_RETIRED": "A Scope Item was retired while estimates still reference it. Their snapshots are untouched; new estimates cannot reach it.",
    "TIER_SHIFT": "Estimators are choosing a different complexity tier than they used to. Either the work changed or the tier hours describe it badly.",
    "QUANTITY_SHIFT": "The typical quantity for this item has moved. Often the Estimating Factor no longer matches how the work is counted.",
    "OVERRIDE_TREND": "Estimators keep adjusting this item in the same direction. That is the strongest signal the master hours need a look.",
    "COOCCURRENCE_SHIFT": "What this item is scoped alongside has changed. Usually a delivery pattern moved, sometimes a Group needs splitting.",
}


class Decision(BaseModel):
    decision: str = Field(pattern="^(REVIEWED|DISMISSED)$")


@router.get("/pattern-changes")
def list_pattern_changes(status: str | None = "OPEN", si_id: str | None = None, limit: int = 200,
                         db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    if status is not None and status not in STATUSES:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_STATUS", "rule": f"Status is one of {', '.join(STATUSES)}."})
    rows = db.execute(
        """
        SELECT p.change_id, p.detected_at, p.si_id, p.change_type, p.evidence, p.status,
               p.reviewed_by, p.reviewed_at,
               s.platform_name, s.group_name, s.template_name, s.lifecycle_status,
               s.level_1_hours, s.level_2_hours, s.level_3_hours
          FROM insight.pattern_change p
          LEFT JOIN gsim.scope_item s ON s.si_id = p.si_id
         WHERE (%(status)s::text IS NULL OR p.status = %(status)s)
           AND (%(si)s::text IS NULL OR p.si_id = %(si)s)
         ORDER BY p.status = 'OPEN' DESC, p.detected_at DESC
         LIMIT %(limit)s
        """,
        {"status": status, "si": si_id, "limit": min(limit, 500)},
    ).fetchall()
    counts = db.execute(
        "SELECT status, count(*) AS n FROM insight.pattern_change GROUP BY status"
    ).fetchall()
    return {
        "open": next((c["n"] for c in counts if c["status"] == "OPEN"), 0),
        "reviewed": next((c["n"] for c in counts if c["status"] == "REVIEWED"), 0),
        "dismissed": next((c["n"] for c in counts if c["status"] == "DISMISSED"), 0),
        "meanings": MEANING,
        "changes": [{**r, "meaning": MEANING.get(r["change_type"], "")} for r in rows],
    }


@router.post("/pattern-changes/{change_id}/decision")
def decide_pattern_change(change_id: int, body: Decision,
                          db=Depends(get_db), user: User = Depends(require_roles(*GOVERNED))):
    row = db.execute(
        """
        UPDATE insight.pattern_change
           SET status = %s, reviewed_by = %s, reviewed_at = now()
         WHERE change_id = %s AND status = 'OPEN'
        RETURNING *
        """,
        (body.decision, user.user_id, change_id),
    ).fetchone()
    if row is None:
        current = db.execute(
            "SELECT status FROM insight.pattern_change WHERE change_id = %s", (change_id,)
        ).fetchone()
        if current is None:
            raise HTTPException(status_code=404, detail={
                "code": "PATTERN_CHANGE_NOT_FOUND", "rule": "No such pattern change."})
        raise HTTPException(status_code=409, detail={
            "code": "ALREADY_DECIDED",
            "rule": f"This pattern change is already {current['status']}; a decision is made once."})
    record_audit(db, user.user_id, f"PATTERN_CHANGE_{body.decision}", "insight.pattern_change",
                 str(change_id), {"si_id": row["si_id"], "change_type": row["change_type"]})
    return row
