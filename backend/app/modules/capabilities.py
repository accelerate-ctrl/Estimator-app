"""Capability rail reads: L1 list, L2 under an L1, items for an L2.

Counts are distinct Scope Item identifiers computed in SQL over
mapping.v_scope_item_capability — the same view the capability filter
function reads, so rail counts and filter results always agree.
"""
from fastapi import APIRouter, Depends

from ..db import current_release_id, get_db
from ..identity import current_user

router = APIRouter(tags=["capabilities"])


@router.get("/capabilities/l1")
def list_l1(db=Depends(get_db), user=Depends(current_user)):
    rel = current_release_id(db)
    rows = db.execute(
        """
        SELECT l1.l1_key, l1.l1_name, l1.category_code, l1.category_name, l1.pillar_code,
               coalesce(c.n, 0) AS item_count
          FROM capref.l1_capability l1
          LEFT JOIN (SELECT l1_key, count(DISTINCT si_id) AS n
                       FROM mapping.v_scope_item_capability WHERE release_id = %(rel)s GROUP BY l1_key) c
            USING (l1_key)
         WHERE l1.release_id = %(rel)s
         ORDER BY l1.l1_key
        """,
        {"rel": rel},
    ).fetchall()
    return {"release_id": rel, "l1": rows}


@router.get("/capabilities/l1/{l1_key}/l2")
def list_l2(l1_key: str, db=Depends(get_db), user=Depends(current_user)):
    rel = current_release_id(db)
    rows = db.execute(
        """
        SELECT s.sub_cap_id, s.sub_cap_name, s.source_status, coalesce(c.n, 0) AS item_count
          FROM capref.l2_subcapability s
          LEFT JOIN (SELECT sub_cap_id, count(DISTINCT si_id) AS n
                       FROM mapping.v_scope_item_capability WHERE release_id = %(rel)s GROUP BY sub_cap_id) c
            USING (sub_cap_id)
         WHERE s.release_id = %(rel)s AND s.l1_key = %(l1)s
         ORDER BY s.sub_cap_id
        """,
        {"rel": rel, "l1": l1_key},
    ).fetchall()
    return {"release_id": rel, "l1_key": l1_key, "l2": rows}


@router.get("/capabilities/l2/{sub_cap_id}/scope-items")
def items_for_l2(sub_cap_id: str, db=Depends(get_db), user=Depends(current_user)):
    rel = current_release_id(db)
    rows = db.execute(
        "SELECT si_id FROM mapping.filter_by_capability(%s, NULL, %s) ORDER BY si_id",
        (rel, sub_cap_id),
    ).fetchall()
    ids = [r["si_id"] for r in rows]
    return {"sub_cap_id": sub_cap_id, "total": len(ids), "si_ids": ids}
