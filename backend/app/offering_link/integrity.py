"""The relationship integrity every write path checks afterwards (PLAN.md §33.5, AC-N06).

0015's two views say whether the offering layer agrees with itself:
offering.v_mapping_link_mismatch (a primary link that disagrees with its
decision) and offering.v_relationship_violations (R1–R4 across tables). Both
must be empty after a load and after every save. One row of
v_relationship_violations is not a violation of a save but a worklist: a
PUBLISHED Scope Item with no decision in any state — the linker could not
place it and a person will (offering.v_dq_items_without_decision). The loader
reports those separately; here they are excluded for the same reason.
"""
from __future__ import annotations

from fastapi import HTTPException

WORKLIST = "published scope item has no offering decision"


def violations(db, si_id: str | None = None) -> list[dict]:
    rows = db.execute(
        """
        SELECT si_id, 'primary link disagrees with the decision row (mismatch view)' AS violation FROM offering.v_mapping_link_mismatch
         WHERE %(si)s::text IS NULL OR si_id = %(si)s
        UNION ALL
        SELECT si_id, violation FROM offering.v_relationship_violations
         WHERE violation <> %(worklist)s AND (%(si)s::text IS NULL OR si_id = %(si)s)
        ORDER BY 1, 2
        """,
        {"si": si_id, "worklist": WORKLIST},
    ).fetchall()
    return [dict(r) for r in rows]


def assert_clean(db, si_id: str | None = None, what: str = "this change") -> None:
    """Raise INTEGRITY_VIOLATION (409) if the layer no longer agrees with
    itself; the caller's transaction is rolled back by the handler and nothing
    is written. `si_id` narrows the check to one item's rows."""
    bad = violations(db, si_id)
    if bad:
        raise HTTPException(status_code=409, detail={
            "code": "INTEGRITY_VIOLATION",
            "rule": f"{what} would leave the offering layer inconsistent: " + "; ".join(f"{b['si_id']}: {b['violation']}" for b in bad[:5])
                    + (f" (+{len(bad) - 5} more)" if len(bad) > 5 else "") + ". Nothing was written.",
            "violations": bad[:50]})
