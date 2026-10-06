"""Offering rail reads: the eight Productised Offerings with distinct item
counts, Data Modernization's twenty-one data-product offerings, the items for
one offering (or one data product) via offering.filter_by_offering /
filter_by_data_product, and a preview of how a new Scope Item would be linked.

The offerings are offering.offering — the eight Zennify sells, by their GTM
Positioning names, with the data products under Data Modernization — and
membership is the direct, reviewed decision in offering.scope_item_mapping
and its approved links (migrations 0015 + 0016, PLAN.md §33). The catalogue's
13-row Tab 10 projection and its sub-capability derivation are no longer what
the rail reads; they are evidence on Offering Mapping Review.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import get_db
from ..identity import current_user
from ..offering_link import autolink, routing

router = APIRouter(tags=["offerings"])

DMOD = "OFF-DMOD"


@router.get("/offerings")
def list_offerings(db=Depends(get_db), user=Depends(current_user)):
    rows = db.execute(
        """
        SELECT o.offering_id, o.offering_id AS gtm_offering_id, o.offering_name, o.short_code, x.catalogue_offering_id, o.description,
               (SELECT string_agg(p.platform_name, '; ' ORDER BY p.platform_name) FROM offering.offering_platform_stack s
                  JOIN offering.platform_registry p ON p.platform_id = s.platform_id WHERE s.offering_id = o.offering_id) AS tech_stack,
               coalesce(c.n, 0) AS item_count,
               (SELECT count(*) FROM offering.offering_capability k WHERE k.offering_id = o.offering_id) AS capability_count,
               (SELECT count(*) FROM offering.offering d WHERE d.parent_offering_id = o.offering_id) AS data_product_count,
               (SELECT count(DISTINCT m.si_id) FROM offering.v_membership m
                 WHERE m.offering_id = o.offering_id AND m.link_type = 'ENABLES') AS enabling_count,
               (SELECT count(*) FROM offering.v_not_estimable n WHERE n.offering_id = o.offering_id AND n.target_type = 'CAPABILITY') AS capabilities_not_estimable,
               (SELECT count(*) FROM offering.v_not_estimable n WHERE n.offering_id = o.offering_id AND n.target_type = 'DATA_PRODUCT_OFFERING') AS data_products_not_estimable
          FROM offering.offering o
          LEFT JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = o.offering_id
          LEFT JOIN (SELECT offering_id, count(DISTINCT si_id) AS n FROM offering.v_rail GROUP BY offering_id) c ON c.offering_id = o.offering_id
         WHERE o.offering_level = 'OFFERING'
         ORDER BY o.offering_name
        """
    ).fetchall()
    return {"offerings": rows}


@router.get("/offerings/{offering_id}/capabilities")
def offering_capabilities(offering_id: str, db=Depends(get_db), user=Depends(current_user)):
    """The GTM capabilities of one offering with the number of published items
    approved as building each. Data Modernization has one capability; its
    data products are listed by /offerings/OFF-DMOD/data-products."""
    rows = db.execute(
        """
        SELECT k.capability_id, k.capability_name, k.description,
               (SELECT count(DISTINCT v.si_id) FROM offering.v_membership v WHERE v.capability_id = k.capability_id AND v.link_type = 'DELIVERS') AS item_count
          FROM offering.offering_capability k
         WHERE k.offering_id = %s ORDER BY k.capability_id
        """,
        (offering_id,),
    ).fetchall()
    return {"offering_id": offering_id, "capabilities": rows}


@router.get("/offerings/{offering_id}/data-products")
def offering_data_products(offering_id: str, db=Depends(get_db), user=Depends(current_user)):
    """The data-product offerings housed under one offering (Data Modernization's
    twenty-one; every other offering has none), each with the published items
    approved as building it and whether it is estimable yet."""
    if db.execute("SELECT 1 FROM offering.offering WHERE offering_id = %s AND offering_level = 'OFFERING'", (offering_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail={"code": "UNKNOWN_OFFERING", "rule": f"{offering_id} is not one of the eight productised offerings."})
    rows = db.execute(
        """
        SELECT d.offering_id AS data_product_offering_id, d.offering_id, d.offering_name, d.short_code, d.category, d.description,
               d.parent_offering_id, k.capability_id, k.capability_name,
               (SELECT count(DISTINCT v.si_id) FROM offering.v_membership v WHERE v.sub_offering_id = d.offering_id AND v.link_type = 'DELIVERS') AS item_count,
               NOT EXISTS (SELECT 1 FROM offering.v_not_estimable n WHERE n.target_id = d.offering_id) AS estimable,
               w.draft_offering_id, w.draft_offering_name, w.draft_status
          FROM offering.offering d
          LEFT JOIN offering.offering_capability k ON k.offering_id = d.parent_offering_id
          LEFT JOIN offering.data_product_draft_crosswalk w ON w.offering_id = d.offering_id
         WHERE d.parent_offering_id = %s
         ORDER BY d.offering_id
        """,
        (offering_id,),
    ).fetchall()
    return {"offering_id": offering_id, "data_products": rows, "count": len(rows)}


@router.get("/offerings/{offering_id}/scope-items")
def items_for_offering(offering_id: str, include_enabling: bool = False, data_product: str | None = None,
                       db=Depends(get_db), user=Depends(current_user)):
    """Every Scope Item approved as BUILDING a target of this offering — its
    primary or a secondary DELIVERS link (membership is every link, PLAN.md
    §32.4). With data_product, only the items building that data product of
    Data Modernization. With include_enabling, the items whose set-up work
    ENABLES the offering as well, listed separately."""
    if data_product:
        ids = [r["si_id"] for r in db.execute("SELECT si_id FROM offering.filter_by_data_product(%s) ORDER BY si_id", (data_product,)).fetchall()]
    else:
        ids = [r["si_id"] for r in db.execute("SELECT si_id FROM offering.filter_by_offering(%s) ORDER BY si_id", (offering_id,)).fetchall()]
    out = {"offering_id": offering_id, "data_product_offering_id": data_product, "total": len(ids), "si_ids": ids, "builds": ids}
    if include_enabling:
        enables = [r["si_id"] for r in db.execute(
            "SELECT DISTINCT si_id FROM offering.v_membership WHERE offering_id = %s AND link_type = 'ENABLES' ORDER BY si_id",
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
    rule's offering and the auto-linker's status, data product and capability
    — without writing anything. The Add-to-library form and the custom line
    show it so the proposer sees what their words imply before anyone decides.
    The offering comes from the rule; nothing here is tagged by hand."""
    offering, rule = routing.route(db, body.platform, body.group, body.template_name)
    linker = autolink.cached_linker(db)
    sg = linker.link(db, body.platform, body.group, body.template_name, body.description)
    names = {r["offering_id"]: r["offering_name"] for r in db.execute("SELECT offering_id, offering_name FROM offering.offering").fetchall()}
    cap = db.execute("SELECT capability_name FROM offering.offering_capability WHERE capability_id = %s",
                     (sg.capability_id,)).fetchone() if sg.capability_id else None
    svc = db.execute("SELECT definition FROM offering.service_type WHERE service_type = %s",
                     (sg.service_type,)).fetchone() if sg.service_type else None
    gap = db.execute("SELECT candidate_offering FROM offering.gap_cluster WHERE gap_cluster_id = %s",
                     (sg.gap_cluster_id,)).fetchone() if sg.gap_cluster_id else None
    return {
        **sg.as_dict(),
        # the routing rule's own answer, whatever the linker decided (a delivery
        # service's rule_id above is its SERVICE rule; the routing rule is here)
        "routed_offering_id": offering, "routed_offering_name": names.get(offering), "routing_rule_id": rule,
        "offering_name": names.get(sg.offering_id),
        "data_product_offering_name": names.get(sg.sub_offering_id),
        "capability_name": cap["capability_name"] if cap else None,
        "gap_candidate_offering": gap["candidate_offering"] if gap else None,
        "service_type_definition": svc["definition"] if svc else None,
        "precedent_items": len(linker.ref),
        "note": "A preview. Nothing is recorded until the Scope Item is published; the offering always comes from the routing rule.",
    }
