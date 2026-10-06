"""Offering rail reads: the eight Productised Offerings with distinct item
counts, the items for one offering via mapping.filter_by_offering_link, and a
preview of how a new Scope Item would be linked.

The offerings are offref.gtm_offering — the eight Zennify sells, by their GTM
Positioning names — and membership is the direct, reviewed decision in
mapping.scope_item_offering_link (migration 0016, PLAN.md §31.2). The
catalogue's 13-row Tab 10 projection and its sub-capability derivation are no
longer what the rail reads; they are evidence on Offering Mapping Review.
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..db import get_db
from ..identity import current_user
from ..offering_link import autolink, routing

router = APIRouter(tags=["offerings"])


@router.get("/offerings")
def list_offerings(db=Depends(get_db), user=Depends(current_user)):
    rows = db.execute(
        """
        SELECT o.gtm_offering_id AS offering_id, o.offering_name, o.short_code, o.catalogue_offering_id, o.tech_stack,
               coalesce(c.n, 0) AS item_count,
               (SELECT count(*) FROM offref.gtm_offering_capability k WHERE k.gtm_offering_id = o.gtm_offering_id) AS capability_count,
               (SELECT count(DISTINCT m.si_id) FROM mapping.v_scope_item_offering_membership m
                 WHERE m.gtm_offering_id = o.gtm_offering_id AND m.link_type = 'ENABLES') AS enabling_count,
               (SELECT count(*) FROM mapping.v_capability_not_estimable n WHERE n.gtm_offering_id = o.gtm_offering_id) AS capabilities_not_estimable
          FROM offref.gtm_offering o
          LEFT JOIN (SELECT gtm_offering_id, count(DISTINCT si_id) AS n
                       FROM mapping.v_scope_item_offering_link GROUP BY gtm_offering_id) c
            ON c.gtm_offering_id = o.gtm_offering_id
         ORDER BY o.offering_name
        """
    ).fetchall()
    return {"offerings": rows}


@router.get("/offerings/{offering_id}/capabilities")
def offering_capabilities(offering_id: str, db=Depends(get_db), user=Depends(current_user)):
    rows = db.execute(
        """
        SELECT k.capability_id, k.capability_name, k.capability_type, k.description,
               (SELECT count(*) FROM mapping.v_scope_item_offering_link v
                 WHERE v.gtm_offering_id = k.gtm_offering_id AND k.capability_id = ANY(v.capability_ids)) AS item_count
          FROM offref.gtm_offering_capability k
         WHERE k.gtm_offering_id = %s ORDER BY k.capability_id
        """,
        (offering_id,),
    ).fetchall()
    return {"offering_id": offering_id, "capabilities": rows}


@router.get("/offerings/{offering_id}/scope-items")
def items_for_offering(offering_id: str, include_enabling: bool = False, db=Depends(get_db), user=Depends(current_user)):
    """Every Scope Item approved as BUILDING a capability of this offering —
    its primary or a secondary DELIVERS link (membership is every link,
    PLAN.md §32.4). With include_enabling, the items whose set-up work ENABLES
    it as well, listed separately."""
    ids = [r["si_id"] for r in db.execute(
        "SELECT si_id FROM mapping.filter_by_offering_link(%s) ORDER BY si_id", (offering_id,)
    ).fetchall()]
    out = {"offering_id": offering_id, "total": len(ids), "si_ids": ids, "builds": ids}
    if include_enabling:
        enables = [r["si_id"] for r in db.execute(
            "SELECT DISTINCT si_id FROM mapping.v_scope_item_offering_membership WHERE gtm_offering_id = %s AND link_type = 'ENABLES' ORDER BY si_id",
            (offering_id,)).fetchall()]
        out["enables"] = enables
        out["total_with_enabling"] = len(set(ids) | set(enables))
    return out


class PreviewBody(BaseModel):
    platform: str = Field(min_length=1)
    group: str = Field(min_length=1)
    template_name: str = Field(min_length=1)
    description: str | None = None


@router.post("/offerings/preview-link")
def preview_link(body: PreviewBody, db=Depends(get_db), user=Depends(current_user)):
    """How a Scope Item with these four fields WOULD be linked — the routing
    rule's offering and the auto-linker's status and capability — without
    writing anything. The Add-to-library form and the custom line show it so
    the proposer sees what their words imply before anyone decides. The
    offering comes from the rule; nothing here is tagged by hand."""
    offering, rule = routing.route(db, body.platform, body.group, body.template_name)
    linker = autolink.cached_linker(db)
    sg = linker.link(db, body.platform, body.group, body.template_name, body.description)
    names = {}
    if sg.offering_id or offering:
        names = {r["gtm_offering_id"]: r["offering_name"] for r in db.execute(
            "SELECT gtm_offering_id, offering_name FROM offref.gtm_offering").fetchall()}
    cap = db.execute("SELECT capability_name FROM offref.gtm_offering_capability WHERE capability_id = %s",
                     (sg.capability_id,)).fetchone() if sg.capability_id else None
    svc = db.execute("SELECT definition FROM offref.gtm_service_type WHERE service_type = %s",
                     (sg.service_type,)).fetchone() if sg.service_type else None
    gap = db.execute("SELECT candidate_offering FROM mapping.offering_gap_cluster WHERE gap_cluster_id = %s",
                     (sg.gap_cluster_id,)).fetchone() if sg.gap_cluster_id else None
    return {
        **sg.as_dict(),
        # the routing rule's own answer, whatever the linker decided (a delivery
        # service's rule_id above is its SERVICE rule; the routing rule is here)
        "routed_offering_id": offering, "routed_offering_name": names.get(offering), "routing_rule_id": rule,
        "offering_name": names.get(sg.offering_id),
        "capability_name": cap["capability_name"] if cap else None,
        "gap_candidate_offering": gap["candidate_offering"] if gap else None,
        "service_type_definition": svc["definition"] if svc else None,
        "precedent_items": len(linker.ref),
        "note": "A preview. Nothing is recorded until the Scope Item is published; the offering always comes from the routing rule.",
    }
