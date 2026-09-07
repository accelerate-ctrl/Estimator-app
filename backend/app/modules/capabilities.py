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
    # Beside the capabilities, not inside them. A delivery or service activity
    # is real scope with real hours — Deployment, Discovery Workshops, Training —
    # and it belongs in an estimate; it simply does not deliver a capability and
    # is not obliged to. Someone filtering the capability rail should see it
    # named rather than find it missing, or worse, find it filed under a
    # capability it does not deliver (product owner, v1.4.0).
    service = db.execute(
        """
        SELECT count(*) FILTER (WHERE mapping_status = 'APPROVED') AS item_count,
               count(*) FILTER (WHERE mapping_status <> 'APPROVED') AS awaiting_review
          FROM mapping.v_delivery_service_item
        """
    ).fetchone()
    return {"release_id": rel, "l1": rows,
            "delivery_service": {"label": "Delivery & Service Activities",
                                 "note": "Work that is delivered rather than built. "
                                         "These carry hours and belong in an estimate; "
                                         "they carry no capability and no Productised Offering.",
                                 **service}}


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


@router.get("/capabilities/legal-set")
def legal_binding_set(platform: str, group: str | None = None,
                      db=Depends(get_db), user=Depends(current_user)):
    """The sub-capabilities a new Scope Item under (Platform, Group) may bind to.

    The prototype's picker calls this "the legal set fixed by the platform". The
    database is stricter than that, and in the right direction: an item is never
    linked wider than its own Group, so where the Group already has a bridge that
    bridge IS the legal set. A Group nobody has bridged yet falls back to the
    Platform's approved L3s, and those choices become the Group's proposed bridge
    when the item publishes.

    `in_group_default` marks the sub-capabilities the Group's approved rows
    already carry — what "Use group defaults" fills in.
    """
    rel = current_release_id(db)
    scoped = db.execute(
        """
        SELECT count(*) AS n,
               count(*) FILTER (WHERE mapping_status = 'APPROVED') AS approved
          FROM mapping.group_l4_link
         WHERE platform_name = %(p)s AND group_name = %(g)s AND release_id = %(rel)s
        """,
        {"p": platform, "g": group or "", "rel": rel},
    ).fetchone()
    scoped_to_group = scoped["n"] > 0
    source = "GROUP_BRIDGE" if scoped_to_group else "PLATFORM_L3"
    # One (sub-capability, L3) pair per row, from the Group's bridge where it has
    # one and from the catalogue's own L2-to-L3 pairs where it does not. Reading
    # the pairs rather than the 12,201 features keeps this inside the one-second
    # budget (TRD-PRF-001); a single witness feature per sub-capability is then
    # fetched laterally, which is what the picker actually shows.
    pairs_sql = (
        """SELECT DISTINCT l4.sub_cap_id, l4.l3_id
             FROM mapping.group_l4_link g
             JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
            WHERE g.platform_name = %(p)s AND g.group_name = %(g)s AND g.release_id = %(rel)s"""
        if scoped_to_group else
        """SELECT DISTINCT x.sub_cap_id, x.l3_id
             FROM capref.l2_l3_link x
             JOIN mapping.platform_l3_link b ON b.release_id = x.release_id AND b.l3_id = x.l3_id
              AND b.platform_name = %(p)s AND b.mapping_status = 'APPROVED'
            WHERE x.release_id = %(rel)s"""
    )
    rows = db.execute(
        f"""
        WITH pairs AS ({pairs_sql}),
        picked AS (SELECT sub_cap_id, min(l3_id) AS l3_id FROM pairs GROUP BY sub_cap_id),
        defaults AS (
          SELECT DISTINCT l4.sub_cap_id
            FROM mapping.group_l4_link g
            JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
           WHERE g.platform_name = %(p)s AND g.group_name = %(g)s AND g.release_id = %(rel)s
             AND g.mapping_status = 'APPROVED'
        )
        SELECT p.sub_cap_id, l2.sub_cap_name, l2.l1_key, l1.l1_name, p.l3_id,
               w.feature_name AS witness_feature, coalesce(w.n, 0) AS feature_count,
               EXISTS (SELECT 1 FROM defaults d WHERE d.sub_cap_id = p.sub_cap_id) AS in_group_default
          FROM picked p
          JOIN capref.l2_subcapability l2 ON l2.release_id = %(rel)s AND l2.sub_cap_id = p.sub_cap_id
          JOIN capref.l1_capability l1 ON l1.release_id = %(rel)s AND l1.l1_key = l2.l1_key
          LEFT JOIN LATERAL (
            SELECT f.feature_name, count(*) OVER () AS n
              FROM capref.l4_feature f
             WHERE f.release_id = %(rel)s AND f.sub_cap_id = p.sub_cap_id AND f.l3_id = p.l3_id
             ORDER BY f.feature_name LIMIT 1
          ) w ON true
         ORDER BY in_group_default DESC, l2.sub_cap_name
        """,
        {"p": platform, "g": group or "", "rel": rel},
    ).fetchall()
    return {"release_id": rel, "platform_name": platform, "group_name": group,
            "source": source, "is_new_group": not scoped_to_group,
            "group_bridge_approved": scoped["approved"] or 0,
            "sub_capabilities": rows}
