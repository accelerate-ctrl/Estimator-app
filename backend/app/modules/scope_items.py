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
from ..offering_link.labels import decision_label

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
# absence, or the review state of the Group's bridge rows. The _SET variant
# reads the set-based list query's aliases instead of the trace view's columns.
# A delivery service is ONE kind of Scope Item, recorded on each rail on its
# own screen (SERVICE_ACTIVITY on the capability side, status DELIVERY_SERVICE
# on the offering side; PLAN.md §36). The card says DELIVERY_SERVICE only when
# both rails say so; a capability-side classification the offering side does
# not share prints as SERVICE_ACTIVITY, so a productised item is never
# labelled a delivery service, and `delivery_service_agreement` names which
# side disagrees (offering.v_delivery_service_disagreement lists them).
LINKAGE_STATUS_SET = """
  CASE WHEN kc.classification = 'SERVICE_ACTIVITY' AND d.link_status = 'DELIVERY_SERVICE' THEN 'DELIVERY_SERVICE'
       WHEN kc.classification = 'SERVICE_ACTIVITY' THEN 'SERVICE_ACTIVITY'
       WHEN kc.classification = 'NO_CAPABILITY_LINK' THEN 'NO_CAPABILITY_LINK'
       WHEN cap.sub_cap_ids IS NOT NULL THEN 'APPROVED'
       WHEN EXISTS (SELECT 1 FROM mapping.group_l4_link g
                     WHERE g.platform_name = t.platform_name AND g.group_name = t.group_name
                       AND g.release_id = rel.release_id AND g.mapping_status = 'STALE') THEN 'STALE'
       -- narrowing a release left behind (0022 v_scope_item_feature: no silent inheritance while it is pending)
       WHEN EXISTS (SELECT 1 FROM dq.v_items_narrowing_pending np WHERE np.si_id = t.si_id) THEN 'STALE'
       WHEN EXISTS (SELECT 1 FROM mapping.group_l4_link g
                     WHERE g.platform_name = t.platform_name AND g.group_name = t.group_name
                       AND g.release_id = rel.release_id AND g.mapping_status IN ('PROPOSED','IN_REVIEW')) THEN 'PROPOSED'
       ELSE 'NONE' END
"""
DELIVERY_SERVICE_AGREEMENT = """
  CASE WHEN kc.classification = 'SERVICE_ACTIVITY' AND d.link_status = 'DELIVERY_SERVICE' THEN 'BOTH'
       WHEN kc.classification = 'SERVICE_ACTIVITY' THEN 'CAPABILITY_ONLY'
       WHEN d.link_status = 'DELIVERY_SERVICE' THEN 'OFFERING_ONLY'
       ELSE NULL END
"""
RAIL_SQL = {
    "all": "SELECT si_id FROM mapping.filter_by_platform(NULL, NULL)",
    "platform": "SELECT si_id FROM mapping.filter_by_platform(%(platform)s, %(group)s)",
    "capability": "SELECT si_id FROM mapping.filter_by_capability(%(rel)s, %(l1)s, %(l2)s)",
    # an offering id, or a Data Modernization data-product id (the drill, PLAN.md §33.4)
    "offering": "SELECT si_id FROM offering.filter_by_offering(%(offering)s) UNION SELECT si_id FROM offering.filter_by_data_product(%(offering)s)",
    # The fourth thing you can ask the catalogue for. A delivery or service
    # activity is not a capability and is not obliged to become one, so it sits
    # beside the capability rail rather than inside it, and it is named rather
    # than left to be discovered as an absence (product owner, v1.4.0).
    "delivery_service": "SELECT si_id FROM mapping.filter_delivery_service()",
}


@router.get("/scope-items")
def list_scope_items(
    platform: str | None = None,
    group: str | None = Query(None),
    l1: str | None = None,
    l2: str | None = None,
    offering: str | None = None,
    delivery_service: bool = False,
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
        ("delivery_service", delivery_service),
    ) if used]
    if len(rails) > 1:
        raise HTTPException(
            status_code=422,
            detail={"code": "ONE_RAIL_AT_A_TIME", "rule": "Filter by one rail: Platform, Capability, Offering or Delivery & Service."},
        )
    rail = rails[0] if rails else "all"

    params = {"platform": platform, "group": group, "l1": l1, "l2": l2,
              "offering": offering, "q": _like_escape(q), "limit": limit, "offset": offset}
    if rail in ("capability", "offering"):
        params["rel"] = current_release_id(db)

    ids = RAIL_SQL[rail]
    total = db.execute(
        f"""
        SELECT count(*) AS n FROM ({ids}) ids
          JOIN gsim.scope_item t ON t.si_id = ids.si_id AND t.lifecycle_status = 'PUBLISHED'
         WHERE true {SEARCH_CLAUSE}
        """,
        params,
    ).fetchone()["n"]
    return {"total": total, "items": _select_items(db, ids, params), "rail": rail}


def _select_items(db, ids_sql: str, params: dict):
    # The linkage columns come from the derived views, and those views are the
    # expensive part of this query — v_scope_item_offering alone is ~230ms over
    # the whole master. So the page is chosen FIRST and the views are restricted
    # to it: 40 items rather than 387, evaluated once each rather than once per
    # row per column. Before this the Offering rail took 1.67s against a
    # one-second budget (TRD-PRF-001); it is a tenth of that now.
    return db.execute(
        f"""
        WITH ids AS ({ids_sql}),
        rel AS (SELECT release_id, release_label FROM capref.capability_release WHERE is_current),
        page AS (
          SELECT t.si_id
            FROM gsim.scope_item t
            JOIN ids ON ids.si_id = t.si_id
           WHERE t.lifecycle_status = 'PUBLISHED' {SEARCH_CLAUSE}
           ORDER BY lower(t.template_name) COLLATE "C", t.si_id LIMIT %(limit)s OFFSET %(offset)s   -- alphabetical on every rail, the same on every locale (PLAN.md §44)
        ),
        cap AS (
          SELECT c.si_id, array_agg(DISTINCT c.l1_key) AS l1_keys,
                 array_agg(DISTINCT c.sub_cap_id) AS sub_cap_ids, array_agg(DISTINCT c.sub_cap_name) AS sub_cap_names,
                 array_agg(DISTINCT c.l3_id) AS l3_ids
            FROM mapping.v_scope_item_capability c JOIN rel ON rel.release_id = c.release_id
           WHERE c.si_id IN (SELECT si_id FROM page)
           GROUP BY c.si_id),
        -- the sub-capability the card names (PLAN.md §47): the item's sub-capability that the
        -- primary offering's effective matrix lists; where several, the one with the most L4
        -- feature evidence for the item. Read from views that exist; the rest are in the pane.
        aligned AS (
          SELECT DISTINCT ON (c.si_id) c.si_id, c.sub_cap_id AS aligned_sub_cap_id, c.sub_cap_name AS aligned_sub_cap_name
            FROM mapping.v_scope_item_capability c JOIN rel ON rel.release_id = c.release_id
            LEFT JOIN offering.v_scope_item_offering_decision dd ON dd.si_id = c.si_id
            LEFT JOIN mapping.v_offering_matrix m
              ON m.release_id = c.release_id AND m.sub_cap_id = c.sub_cap_id AND m.offering_id = dd.catalogue_offering_id
           WHERE c.si_id IN (SELECT si_id FROM page)
           ORDER BY c.si_id, (m.sub_cap_id IS NOT NULL) DESC, cardinality(c.evidence_features) DESC, c.sub_cap_id),
        l4s AS (
          SELECT f.si_id, array_agg(DISTINCT f.l4_key) AS l4_keys
            FROM mapping.v_scope_item_feature f JOIN rel ON rel.release_id = f.release_id
           WHERE f.si_id IN (SELECT si_id FROM page)
           GROUP BY f.si_id),
        -- the direct, reviewed decision (schema offering, PLAN.md §33): the
        -- primary offering first, then the offerings the item also delivers
        off AS (
          SELECT o.si_id,
                 array_agg(o.offering_id ORDER BY o.is_primary DESC, o.offering_id) AS offering_ids,
                 max(o.offering_id) FILTER (WHERE o.is_primary) AS primary_offering_id,
                 max(o.offering_name) FILTER (WHERE o.is_primary) AS primary_offering_name,
                 max(o.capability_id) FILTER (WHERE o.is_primary) AS primary_capability_id,
                 max(o.capability_name) FILTER (WHERE o.is_primary) AS primary_capability_name,
                 max(o.data_product_offering_id) FILTER (WHERE o.is_primary) AS primary_data_product_offering_id,
                 max(o.data_product_offering_name) FILTER (WHERE o.is_primary) AS primary_data_product_offering_name
            FROM offering.v_rail o
           WHERE o.si_id IN (SELECT si_id FROM page)
           GROUP BY o.si_id)
        SELECT t.si_id, t.platform_name, t.group_name, t.template_name, t.description, t.assumptions,
               t.estimating_factor, t.role_name, t.level_1_hours, t.level_2_hours, t.level_3_hours,
               t.scoping_guidance, t.scoping_questions, rel.release_id, rel.release_label,
               cap.l1_keys, cap.sub_cap_ids, cap.sub_cap_names, cap.l3_ids, l4s.l4_keys,
               aligned.aligned_sub_cap_id, aligned.aligned_sub_cap_name,
               off.offering_ids, off.primary_offering_id, off.primary_offering_name,
               off.primary_capability_id, off.primary_capability_name,
               off.primary_data_product_offering_id, off.primary_data_product_offering_name,
               d.link_status AS offering_link_status, d.mapping_status AS offering_link_state,
               d.gap_candidate_offering, d.enables_offering_ids, d.capability_confirmed, d.auto_unconfirmed, d.service_type,
               d.offering_name AS decision_offering_name, d.capability_name AS decision_capability_name,
               d.offering_id AS decision_offering_id, d.data_product_offering_id AS decision_data_product_offering_id,
               d.data_product_offering_name AS decision_data_product_offering_name, d.gap_cluster_id,
               kc.classification AS capability_classification, ko.classification AS offering_classification,
               {LINKAGE_STATUS_SET} AS linkage_status, {DELIVERY_SERVICE_AGREEMENT} AS delivery_service_agreement
          FROM page
          JOIN gsim.scope_item t ON t.si_id = page.si_id
          CROSS JOIN rel
          LEFT JOIN cap ON cap.si_id = t.si_id
          LEFT JOIN aligned ON aligned.si_id = t.si_id
          LEFT JOIN l4s ON l4s.si_id = t.si_id
          LEFT JOIN off ON off.si_id = t.si_id
          LEFT JOIN offering.v_scope_item_offering_decision d ON d.si_id = t.si_id
          LEFT JOIN mapping.scope_item_classification kc
            ON kc.si_id = t.si_id AND kc.domain = 'CAPABILITY' AND kc.mapping_status = 'APPROVED'
          LEFT JOIN mapping.scope_item_classification ko
            ON ko.si_id = t.si_id AND ko.domain = 'OFFERING' AND ko.mapping_status = 'APPROVED'
         ORDER BY lower(t.template_name) COLLATE "C", t.si_id
        """,
        params,
    ).fetchall()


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
    rows = _select_items(
        db, "SELECT %(one_si)s::text AS si_id",
        {"one_si": si_id, "q": None, "limit": 1, "offset": 0},
    )
    if not rows:
        raise HTTPException(status_code=404, detail={"code": "SCOPE_ITEM_NOT_FOUND", "rule": f"No published Scope Item {si_id}."})
    return rows[0]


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
    """The item's offering membership (schema offering, PLAN.md §33): the approved
    offerings it BUILDS a capability of (primary first — `offerings`, also
    `builds`), the offerings its set-up work ENABLES (`enables`), the decision
    row in whatever state it is in with the label the screens print, and —
    under catalogue_alignment — the offerings of record it delivers, the
    sub-capabilities it addresses, whether the catalogue's own derivation reaches
    every offering of record (offering_reach) and whether those sub-capabilities
    are ones the offering's catalogue matrix lists (accuracy) (PLAN.md §37, §38:
    the decision is the mapping of record; the catalogue is aligned to it)."""
    rows = db.execute(
        """
        SELECT o.offering_id, o.offering_id AS gtm_offering_id, o.offering_name, o.short_code, o.is_primary,
               o.capability_id, o.capability_name, o.capability_ids,
               o.data_product_offering_id, o.data_product_offering_name, o.data_product_offering_ids,
               o.confidence, o.method, o.rule_id, o.capability_confirmed, o.auto_unconfirmed, o.mapping_basis
          FROM offering.v_rail o
         WHERE o.si_id = %s
         ORDER BY o.is_primary DESC, o.offering_id
        """,
        (si_id,),
    ).fetchall()
    decision = db.execute(
        """
        SELECT d.link_status, d.offering_id, d.offering_id AS gtm_offering_id, d.offering_name,
               d.data_product_offering_id, d.data_product_offering_name, d.capability_id, d.capability_name,
               d.gap_cluster_id, d.gap_candidate_offering, d.confidence, d.method, d.rule_id, d.override_reason,
               d.rationale, d.capability_confirmed, d.mapping_status, d.origin, d.reviewed_by, d.auto_unconfirmed,
               d.enables_offering_ids, d.also_delivers, d.delivers_offering_ids, d.routed_offering_id, d.routed_rule_id,
               d.service_type, d.service_type_definition, d.decision_status, d.ruling_id, d.gap_cluster_active, d.catalogue_offering_id,
               (SELECT array_agg(g.offering_name ORDER BY g.offering_name) FROM offering.offering g
                 WHERE g.offering_id = ANY(coalesce(d.enables_offering_ids, ARRAY[]::text[]))) AS enables_offering_names
          FROM offering.v_scope_item_offering_decision d WHERE d.si_id = %s
        """,
        (si_id,),
    ).fetchone()
    enables = db.execute(
        """
        SELECT DISTINCT m.offering_id, m.offering_id AS gtm_offering_id, o.offering_name, o.short_code
          FROM offering.v_membership m JOIN offering.offering o ON o.offering_id = m.offering_id
         WHERE m.si_id = %s AND m.link_type = 'ENABLES' ORDER BY o.offering_name
        """,
        (si_id,),
    ).fetchall()
    # the mapping of record beside the catalogue for this item (0019
    # offering.v_rail_agreement, PLAN.md §37): the decision is the link; the
    # alignment says whether the catalogue's own derivation agrees yet
    alignment = db.execute(
        """
        SELECT a.verdict, a.catalogue_offering_id, a.catalogue_reaches, a.catalogue_reaches_contracted, a.catalogue_reaches_uncontracted,
               a.catalogue_platform_declared, a.capability_reached, a.sub_capabilities,
               x.offerings_of_record, x.catalogue_twins, x.sub_cap_ids, x.sub_cap_names, x.sub_caps_in_matrix, x.sub_caps_outside_matrix,
               x.twins_reached_by_matrix, x.twins_reached_by_exception, x.twins_unreached, x.offering_reach, x.accuracy
          FROM offering.v_rail_agreement a
          JOIN offering.v_scope_item_alignment x ON x.si_id = a.si_id
         WHERE a.si_id = %s
        """,
        (si_id,),
    ).fetchone()
    if alignment is not None:
        # the catalogue offerings tied at the top of the derivation (0024, PLAN.md §45): the
        # catalogue cannot tell them apart and says so; the mapping of record is the link
        alignment = {**alignment, "catalogue_tied": [r["offering_id"] for r in db.execute(
            """SELECT d.offering_id FROM mapping.v_scope_item_offering_derived d
                JOIN capref.capability_release r ON r.release_id = d.release_id AND r.is_current
               WHERE d.si_id = %s AND d.alignment_status = 'MULTIPLE_CANDIDATES' ORDER BY d.offering_id""", (si_id,)).fetchall()]}
    return {"si_id": si_id, "offerings": rows, "builds": rows, "enables": enables,
            "decision": ({**decision, "label": decision_label(decision)} if decision else None),
            "catalogue_alignment": alignment}
