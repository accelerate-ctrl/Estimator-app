"""Offering rail reads: the 13 offerings with distinct item counts, and the
items for one offering via mapping.filter_by_offering."""
from fastapi import APIRouter, Depends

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
