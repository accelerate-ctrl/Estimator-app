"""Offering rail reads: the 13 offerings with distinct item counts, and the
items for one offering via mapping.filter_by_offering."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..db import current_release_id, get_db
from ..identity import current_user

router = APIRouter(tags=["offerings"])


@router.get("/offerings")
def list_offerings(db=Depends(get_db), user=Depends(current_user)):
    rel = current_release_id(db)
    rows = db.execute(
        """
        SELECT o.offering_id, o.offering_name, o.category, o.wrap_around, o.status,
               o.source_status, coalesce(c.n, 0) AS item_count
          FROM offref.productised_offering o
          LEFT JOIN (SELECT offering_id, count(DISTINCT si_id) AS n
                       FROM mapping.v_scope_item_offering WHERE release_id = %(rel)s GROUP BY offering_id) c
            USING (offering_id)
         WHERE o.release_id = %(rel)s
         ORDER BY o.offering_id
        """,
        {"rel": rel},
    ).fetchall()
    return {"release_id": rel, "offerings": rows}


@router.get("/offerings/{offering_id}/scope-items")
def items_for_offering(offering_id: str, db=Depends(get_db), user=Depends(current_user)):
    rel = current_release_id(db)
    rows = db.execute(
        "SELECT si_id FROM mapping.filter_by_offering(%s, %s) ORDER BY si_id",
        (rel, offering_id),
    ).fetchall()
    ids = [r["si_id"] for r in rows]
    return {"offering_id": offering_id, "total": len(ids), "si_ids": ids}


class DeriveBody(BaseModel):
    sub_cap_ids: list[str] = Field(default_factory=list, max_length=64)


@router.post("/offerings/derive")
def derive_offerings(body: DeriveBody, db=Depends(get_db), user=Depends(current_user)):
    """The offerings a set of sub-capabilities reaches, computed the way the
    derived view computes them — through the catalogue's Offering-to-L2 matrix,
    ranked by how much of the set each offering covers. This is a preview for
    the Add-to-library form: nothing is tagged by hand, so the proposer sees
    what their capability choices imply before they make them.
    """
    if not body.sub_cap_ids:
        return {"offerings": []}
    rel = current_release_id(db)
    rows = db.execute(
        """
        SELECT m.offering_id, o.offering_name,
               count(DISTINCT m.sub_cap_id) AS overlap_count,
               array_agg(DISTINCT m.sub_cap_id ORDER BY m.sub_cap_id) AS overlap_sub_cap_ids
          FROM offref.offering_l2_link m
          JOIN offref.productised_offering o
            ON o.release_id = m.release_id AND o.offering_id = m.offering_id
         WHERE m.release_id = %(rel)s AND m.sub_cap_id = ANY(%(subs)s)
         GROUP BY m.offering_id, o.offering_name
         ORDER BY count(DISTINCT m.sub_cap_id) DESC, m.offering_id
        """,
        {"rel": rel, "subs": body.sub_cap_ids},
    ).fetchall()
    # the primary marker is a display order, and exactly the derived view's rule:
    # most overlap first, ties broken by offering_id — which is the order above
    primary = rows[0]["offering_id"] if rows else None
    return {"release_id": rel, "requested": len(body.sub_cap_ids),
            "offerings": [{**r, "is_primary": r["offering_id"] == primary} for r in rows]}
