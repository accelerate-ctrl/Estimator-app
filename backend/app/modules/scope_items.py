"""GSIM catalogue reads: the three filters, cards and the trace.

Item sets come from the database filter functions (mapping.filter_by_platform /
filter_by_capability / filter_by_offering) and card data from
mapping.v_scope_item_trace; counts are computed here in SQL over the same
views the functions read, never by the interface (TRD-API-005).
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Query

from ..db import current_release_id, get_db
from ..identity import current_user

router = APIRouter(tags=["scope-items"])


def _like_escape(q: str | None) -> str | None:
    # %, _ and \ are LIKE metacharacters; searches are for literal text
    return re.sub(r"([\\%_])", r"\\\1", q) if q else None

SEARCH_CLAUSE = """
  AND (%(q)s::text IS NULL
       OR t.template_name ILIKE '%%' || %(q)s || '%%'
       OR coalesce(t.description, '') ILIKE '%%' || %(q)s || '%%'
       OR coalesce(t.scoping_guidance, '') ILIKE '%%' || %(q)s || '%%'
       OR coalesce(t.scoping_questions, '') ILIKE '%%' || %(q)s || '%%')
"""

# Badge for the card's linkage strip: approved linkage, an explicit reviewed
# absence, or the review state of the Group's bridge rows.
LINKAGE_STATUS = """
  CASE WHEN t.capability_classification = 'NO_CAPABILITY_LINK' THEN 'NO_CAPABILITY_LINK'
       WHEN t.sub_cap_ids IS NOT NULL THEN 'APPROVED'
       WHEN EXISTS (SELECT 1 FROM mapping.group_l4_link g
                     WHERE g.platform_name = t.platform_name AND g.group_name = t.group_name
                       AND g.release_id = t.release_id AND g.mapping_status = 'STALE') THEN 'STALE'
       WHEN EXISTS (SELECT 1 FROM mapping.group_l4_link g
                     WHERE g.platform_name = t.platform_name AND g.group_name = t.group_name
                       AND g.release_id = t.release_id AND g.mapping_status IN ('PROPOSED','IN_REVIEW')) THEN 'PROPOSED'
       ELSE 'NONE' END
"""

TRACE_COLUMNS = """
  t.si_id, t.platform_name, t.group_name, t.template_name, t.description, t.assumptions,
  t.estimating_factor, t.role_name, t.level_1_hours, t.level_2_hours, t.level_3_hours,
  t.scoping_guidance, t.scoping_questions, t.release_id, t.release_label,
  t.l1_keys, t.sub_cap_ids, t.l3_ids, t.l4_keys, t.offering_ids, t.primary_offering_id,
  t.capability_classification, t.offering_classification
"""

RAIL_SQL = {
    "all": "SELECT si_id FROM mapping.filter_by_platform(NULL, NULL)",
    "platform": "SELECT si_id FROM mapping.filter_by_platform(%(platform)s, %(group)s)",
    "capability": "SELECT si_id FROM mapping.filter_by_capability(%(rel)s, %(l1)s, %(l2)s)",
    "offering": "SELECT si_id FROM mapping.filter_by_offering(%(rel)s, %(offering)s)",
}


@router.get("/scope-items")
def list_scope_items(
    platform: str | None = None,
    group: str | None = Query(None),
    l1: str | None = None,
    l2: str | None = None,
    offering: str | None = None,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    user=Depends(current_user),
):
    rails = [r for r, used in (
        ("platform", platform or group),
        ("capability", l1 or l2),
        ("offering", offering),
    ) if used]
    if len(rails) > 1:
        raise HTTPException(
            status_code=422,
            detail={"code": "ONE_RAIL_AT_A_TIME", "rule": "Filter by one rail: Platform, Capability or Offering."},
        )
    rail = rails[0] if rails else "all"

    params = {"platform": platform, "group": group, "l1": l1, "l2": l2,
              "offering": offering, "q": _like_escape(q), "limit": limit, "offset": offset}
    if rail in ("capability", "offering"):
        params["rel"] = current_release_id(db)

    ids = RAIL_SQL[rail]
    total = db.execute(
        f"SELECT count(*) AS n FROM ({ids}) ids JOIN mapping.v_scope_item_trace t USING (si_id) WHERE true {SEARCH_CLAUSE}",
        params,
    ).fetchone()["n"]
    items = db.execute(
        f"""
        SELECT {TRACE_COLUMNS}, {LINKAGE_STATUS} AS linkage_status
          FROM ({ids}) ids JOIN mapping.v_scope_item_trace t USING (si_id)
         WHERE true {SEARCH_CLAUSE}
         ORDER BY t.si_id LIMIT %(limit)s OFFSET %(offset)s
        """,
        params,
    ).fetchall()
    return {"total": total, "items": items, "rail": rail}


@router.get("/scope-items/platforms")
def platform_rail(db=Depends(get_db), user=Depends(current_user)):
    rows = db.execute(
        """
        SELECT platform_name, group_name, count(*) AS item_count
          FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED'
         GROUP BY platform_name, group_name ORDER BY platform_name, group_name
        """
    ).fetchall()
    platforms: dict[str, dict] = {}
    for r in rows:
        p = platforms.setdefault(r["platform_name"], {"platform_name": r["platform_name"], "item_count": 0, "groups": []})
        p["item_count"] += r["item_count"]
        p["groups"].append({"group_name": r["group_name"], "item_count": r["item_count"]})
    return {"platforms": list(platforms.values())}


@router.get("/scope-items/{si_id}")
def get_scope_item(si_id: str, db=Depends(get_db), user=Depends(current_user)):
    row = db.execute(
        f"SELECT {TRACE_COLUMNS}, {LINKAGE_STATUS} AS linkage_status FROM mapping.v_scope_item_trace t WHERE t.si_id = %s",
        (si_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "SCOPE_ITEM_NOT_FOUND", "rule": f"No published Scope Item {si_id}."})
    return row


@router.get("/scope-items/{si_id}/capabilities")
def get_scope_item_capabilities(si_id: str, db=Depends(get_db), user=Depends(current_user)):
    rows = db.execute(
        """
        SELECT c.sub_cap_id, c.sub_cap_name, c.l1_key, c.l1_name,
               c.l3_id, c.l3_platform_name, c.evidence_features,
               CASE WHEN c.item_narrowed THEN 'ITEM_SUBSET' ELSE 'GROUP_INHERITED' END AS basis,
               c.release_id
          FROM mapping.v_scope_item_capability c
          JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current
         WHERE c.si_id = %s ORDER BY c.sub_cap_id
        """,
        (si_id,),
    ).fetchall()
    return {"si_id": si_id, "capabilities": rows}


@router.get("/scope-items/{si_id}/offerings")
def get_scope_item_offerings(si_id: str, db=Depends(get_db), user=Depends(current_user)):
    rows = db.execute(
        """
        SELECT o.offering_id, po.offering_name, o.mapping_basis, o.overlap_sub_cap_ids,
               o.overlap_count, o.item_l2_count, o.alignment_status, o.is_primary
          FROM mapping.v_scope_item_offering o
          JOIN capref.capability_release r ON r.release_id = o.release_id AND r.is_current
          JOIN offref.productised_offering po ON po.release_id = o.release_id AND po.offering_id = o.offering_id
         WHERE o.si_id = %s
         ORDER BY o.is_primary DESC, o.overlap_count DESC, o.offering_id
        """,
        (si_id,),
    ).fetchall()
    return {"si_id": si_id, "offerings": rows}
