"""The relationship integrity every write path checks afterwards, and the actor every write records (docs/qa/DEVIATIONS.md, D-29.1 and D-29.2).

0015's two views say whether the offering layer agrees with itself:
offering.v_mapping_link_mismatch (a primary link that disagrees with its
decision) and offering.v_relationship_violations (R1–R4 across tables). The
repository's own offering.v_integrity_violations (0016) is those two with the
one row kind that is a worklist, not a defect of a save, set aside: a
PUBLISHED Scope Item with no decision in any state, which publication leaves
behind when the linker cannot place an item and which
offering.v_dq_items_without_decision lists for a person. Every write path
calls `assert_clean` after its writes; the loader gates on the same view.

A link that no longer fits its decision is removed by the database to
offering.scope_item_link_history (0016), never silently: the trigger records
`offering.actor` and `offering.reason` from the transaction's settings, and
falls back to the database role. Every write endpoint therefore calls
`actor()` first, so no history row is ever signed by the application role.
"""
from __future__ import annotations

from fastapi import HTTPException

WORKLIST = "published scope item has no offering decision"   # the one row kind v_integrity_violations sets aside


def actor(db, user_id: str, reason: str) -> None:
    """Record who is writing and why, for the transaction: the link-history
    trigger signs removed rows with it."""
    db.execute("SELECT set_config('offering.actor', %s, true), set_config('offering.reason', %s, true)", (user_id, reason[:300]))


def violations(db, si_id: str | None = None) -> list[dict]:
    rows = db.execute(
        "SELECT si_id, violation, source FROM offering.v_integrity_violations WHERE %(si)s::text IS NULL OR si_id = %(si)s ORDER BY 1, 2",
        {"si": si_id},
    ).fetchall()
    return [dict(r) for r in rows]


def worklist(db) -> list[str]:
    """Published items with no decision in any state: a person's worklist, not a violation of a save."""
    return [r["si_id"] for r in db.execute("SELECT si_id FROM offering.v_dq_items_without_decision ORDER BY 1").fetchall()]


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
