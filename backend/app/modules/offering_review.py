"""Productised Offering Mapping Review (flow F12).

Membership is derived from the catalogue's Offering-to-L2 mapping through each
item's sub-capabilities; the only way commercial membership deviates is an
include/exclude exception with a rationale, and items that reach no offering
are classified. The effective offering view feeds the Offering rail the
moment an exception or classification is approved.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import current_release_id, get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles
from .mapping_review import DECIDABLE, _not_decidable, _status_for

router = APIRouter(tags=["offering-review"])

REVIEWERS = GOVERNED   # the admin layer is the Administrator's (identity.GOVERNED)

OFFERING_CLASSIFICATIONS = ("NO_CURRENT_OFFERING", "NOT_COMMERCIALLY_PACKAGED", "COMMERCIAL_EXCEPTION", "NO_MATCH")


class ExceptionProposal(BaseModel):
    si_id: str
    offering_id: str
    exception_type: str = Field(pattern="^(INCLUDE|EXCLUDE)$")
    rationale: str = Field(min_length=1)  # always with a rationale (PRD-BR-006)
    set_primary: bool = False


class OfferingClassificationProposal(BaseModel):
    si_id: str
    classification: str
    rationale: str | None = None


class Decision(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT)$")


@router.get("/offering-review/items")
def derived_offerings(si_id: str | None = None, unlinked_only: bool = False,
                      db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rel = current_release_id(db)
    if unlinked_only:
        items = db.execute("SELECT * FROM dq.v_items_without_offering ORDER BY si_id").fetchall()
        return {"release_id": rel, "items_without_offering": items}
    rows = db.execute(
        """
        SELECT d.si_id, d.offering_id, po.offering_name, d.overlap_sub_cap_ids, d.overlap_count,
               d.item_l2_count, d.alignment_status, d.is_primary,
               e.exception_type, e.mapping_status AS exception_status, e.rationale AS exception_rationale
          FROM mapping.v_scope_item_offering_derived d
          JOIN offref.productised_offering po ON po.release_id = d.release_id AND po.offering_id = d.offering_id
          LEFT JOIN mapping.scope_item_offering_exception e
            ON e.si_id = d.si_id AND e.release_id = d.release_id AND e.offering_id = d.offering_id
         WHERE d.release_id = %(rel)s AND (%(si)s::text IS NULL OR d.si_id = %(si)s)
         ORDER BY d.si_id, d.is_primary DESC, d.overlap_count DESC, d.offering_id
        """,
        {"rel": rel, "si": si_id},
    ).fetchall()
    return {"release_id": rel, "derived": rows}


@router.post("/mapping/offering-exceptions", status_code=201)
def propose_exception(body: ExceptionProposal,
                      db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rel = current_release_id(db)
    row = db.execute(
        """
        INSERT INTO mapping.scope_item_offering_exception
          (si_id, release_id, offering_id, exception_type, set_primary, rationale, mapping_status, proposed_by)
        VALUES (%s, %s, %s, %s, %s, %s, 'PROPOSED', %s)
        ON CONFLICT (si_id, release_id, offering_id) DO NOTHING RETURNING *
        """,
        (body.si_id, rel, body.offering_id, body.exception_type, body.set_primary,
         body.rationale, user.user_id),
    ).fetchone()
    if row is None:
        return db.execute(
            "SELECT * FROM mapping.scope_item_offering_exception WHERE si_id = %s AND release_id = %s AND offering_id = %s",
            (body.si_id, rel, body.offering_id),
        ).fetchone()
    record_audit(db, user.user_id, "PROPOSE_OFFERING_EXCEPTION", "mapping.scope_item_offering_exception",
                 f"{body.si_id}/{body.offering_id}", {"type": body.exception_type})
    return row


@router.post("/mapping/offering-exceptions/{si_id}/{offering_id}/decision")
def decide_exception(si_id: str, offering_id: str, body: Decision,
                     db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rel = current_release_id(db)
    row = db.execute(
        """
        UPDATE mapping.scope_item_offering_exception
           SET mapping_status = %(status)s, reviewed_by = %(actor)s, reviewed_at = now()
         WHERE si_id = %(si)s AND release_id = %(rel)s AND offering_id = %(off)s
           AND mapping_status::text = ANY(%(decidable)s)
        RETURNING *
        """,
        {"status": _status_for(body.decision), "actor": user.user_id,
         "si": si_id, "rel": rel, "off": offering_id, "decidable": list(DECIDABLE)},
    ).fetchone()
    if row is None:
        _not_decidable(db, "mapping.scope_item_offering_exception",
                       "si_id = %s AND release_id = %s AND offering_id = %s", (si_id, rel, offering_id))
    record_audit(db, user.user_id, f"OFFERING_EXCEPTION_{body.decision}",
                 "mapping.scope_item_offering_exception", f"{si_id}/{offering_id}", None)
    return row


@router.post("/mapping/offering-classifications", status_code=201)
def propose_offering_classification(body: OfferingClassificationProposal,
                                    db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    if body.classification not in OFFERING_CLASSIFICATIONS:
        raise HTTPException(status_code=422, detail={
            "code": "INVALID_CLASSIFICATION",
            "rule": f"Offering classifications are {', '.join(OFFERING_CLASSIFICATIONS)}."})
    row = db.execute(
        """
        INSERT INTO mapping.scope_item_classification (si_id, domain, classification, rationale, mapping_status, origin, proposed_by)
        VALUES (%s, 'OFFERING', %s, %s, 'PROPOSED', 'USER', %s)
        ON CONFLICT (si_id, domain) DO NOTHING RETURNING *
        """,
        (body.si_id, body.classification, body.rationale, user.user_id),
    ).fetchone()
    if row is None:
        return db.execute(
            "SELECT * FROM mapping.scope_item_classification WHERE si_id = %s AND domain = 'OFFERING'",
            (body.si_id,),
        ).fetchone()
    record_audit(db, user.user_id, "PROPOSE_OFFERING_CLASSIFICATION", "mapping.scope_item_classification",
                 f"{body.si_id}/OFFERING", {"classification": body.classification})
    return row


@router.post("/mapping/offering-classifications/{si_id}/decision")
def decide_offering_classification(si_id: str, body: Decision,
                                   db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    row = db.execute(
        """
        UPDATE mapping.scope_item_classification
           SET mapping_status = %(status)s, reviewed_by = %(actor)s, reviewed_at = now()
         WHERE si_id = %(si)s AND domain = 'OFFERING' AND mapping_status::text = ANY(%(decidable)s)
        RETURNING *
        """,
        {"status": _status_for(body.decision), "actor": user.user_id, "si": si_id, "decidable": list(DECIDABLE)},
    ).fetchone()
    if row is None:
        _not_decidable(db, "mapping.scope_item_classification", "si_id = %s AND domain = 'OFFERING'", (si_id,))
    record_audit(db, user.user_id, f"OFFERING_CLASSIFICATION_{body.decision}",
                 "mapping.scope_item_classification", f"{si_id}/OFFERING", None)
    return row


@router.get("/offering-review/offerings")
def offerings_for_picker(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The current release's offerings, for a picker: the exception form used
    to take an offering id as free text and answer a bare 404 for a typo."""
    rel = current_release_id(db)
    rows = db.execute(
        """SELECT o.offering_id, o.offering_name, o.tiers, o.source_status,
                  (SELECT count(*) FROM mapping.v_scope_item_offering v WHERE v.release_id = o.release_id AND v.offering_id = o.offering_id) AS item_count
             FROM offref.productised_offering o WHERE o.release_id = %s ORDER BY o.offering_name""", (rel,)).fetchall()
    return {"release_id": rel, "offerings": rows}
