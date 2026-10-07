"""Productised Offering Mapping Review — the decision row (PLAN.md §31.2.5, §31.2.8, §33.4).

One decision per Scope Item lives in offering.scope_item_mapping; the database
keeps its PRIMARY link row in offering.scope_item_link in step (0016). This
module is how a person reviews the decision:

  GET  /offering-review/items                 the worklist, paged and filtered
  GET  /offering-review/items/{si_id}         one item: decision, its other links,
                                              what the rule says, the catalogue's evidence
  GET  /offering-review/items/{si_id}/trace   the traceability rows (0015 v_scope_item_offering_trace)
  GET  /offering-review/traceability          the mapping of record beside the catalogue, counted by verdict (0019 v_rail_agreement); ?verdict= lists items
  GET  /offering-review/alignment             the catalogue aligned to the offerings, evaluated per Scope Item (0020 v_scope_item_alignment)
  POST /offering-review/alignment             align: approved commercial inclusions for every offering of record the matrix does not reach
  GET  /offering-review/gaps                  the gap register and the catalogue offering coverage (0016 v_gap_register, v_catalogue_offering_coverage)
  POST /offering-review/items/{si_id}/decision  APPROVE or REJECT the row (and its other links)
  POST /offering-review/items/{si_id}/confirm   a person stands behind an auto-linked row
  PUT  /offering-review/items/{si_id}         replace the decision with the SME's, with a reason
  POST /offering-review/bulk-approve          approve every PROPOSED row of a confidence band
  POST /offering-review/relink                re-run the linker on unconfirmed automatic rows
  GET  /offering-review/offerings             the eight offerings, their capabilities and data products (picker)
  GET  /offering-review/rules                 the routing rules, as data
  GET  /offering-review/route                 what the rules say for a Platform / Group / Template

Three fields, apart: the offering, the data-product offering (Data
Modernization only) and the capability. The database refuses an offering the
item's Platform does not allow, an offering outside its stack, and an
offering that disagrees with the routing rule without a stated override
reason; errors.py surfaces each in the rule's own words. After every write the
two relationship views are checked (INTEGRITY_VIOLATION rolls the write back).
Every decision is audited under the person's address.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from ..db import current_release_id, get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles
from ..offering_link import alignment, autolink, integrity, labels, resolver
from .scope_items import _like_escape

router = APIRouter(tags=["offering-review"])

REVIEWERS = GOVERNED   # the admin layer is the Administrator's (identity.GOVERNED)
DECIDABLE = ("PROPOSED", "IN_REVIEW")
STATES = ("PROPOSED", "APPROVED", "REJECTED", "UNCONFIRMED", "CAPABILITY_TO_CONFIRM", "PENDING_RULING")
DMOD = "OFF-DMOD"
DMOD_CAPABILITY = "OFF-DMOD.C01"
ENTITY = "offering.scope_item_mapping"

DECISION_COLUMNS = """
  d.si_id, d.platform_name, d.group_name, d.template_name,
  d.link_status, d.offering_id, d.offering_id AS gtm_offering_id, d.offering_name,
  d.data_product_offering_id, d.data_product_offering_name, d.data_product_category,
  d.capability_id, d.capability_name,
  d.gap_cluster_id, d.gap_candidate_offering, d.confidence, d.method, d.rule_id, d.override_reason,
  d.mapping_version, d.rationale, d.capability_confirmed, d.mapping_status, d.origin,
  d.proposed_by, d.proposed_at, d.reviewed_by, d.reviewed_at, d.auto_unconfirmed,
  d.enables_offering_ids, d.also_delivers, d.delivers_offering_ids, d.routed_offering_id, d.routed_rule_id,
  d.gap_cluster_active, d.service_type, d.service_type_definition, d.decision_status, d.ruling_id, d.sme_check,
  d.detected_service_type, d.detected_service_rule_id, d.catalogue_offering_id
"""
LINK_COLUMNS = """
  l.link_id, l.link_id AS secondary_id, l.si_id, l.offering_id, l.offering_id AS gtm_offering_id, o.offering_name,
  l.sub_offering_id, l.sub_offering_id AS data_product_offering_id, so.offering_name AS data_product_offering_name,
  l.capability_id, c.capability_name, l.link_type, l.is_primary, l.confidence, l.mapping_status, l.origin,
  l.proposed_by, l.proposed_at, l.reviewed_by, l.reviewed_at, l.rationale, l.mapping_version
"""
LINK_FROM = """
  FROM offering.scope_item_link l
  JOIN offering.offering o ON o.offering_id = l.offering_id
  LEFT JOIN offering.offering so ON so.offering_id = l.sub_offering_id
  LEFT JOIN offering.offering_capability c ON c.capability_id = l.capability_id
"""
AUDIT_FIELDS = ("link_status", "status", "offering_id", "sub_offering_id", "capability_id", "gap_cluster_id", "service_type",
                "confidence", "method", "rule_id", "origin", "mapping_status", "reviewed_by")


class Decision(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT)$")
    comment: str | None = None


class SmeDecision(BaseModel):
    """The reviewer's own decision, replacing whatever stood. A productised row
    names an offering and a capability — for Data Modernization the data-product
    offering, whose capability is the one Data Modernization capability; a gap
    row names an active cluster; a delivery service names its service type; an
    enabling row names the offerings its set-up work enables. The reason is
    required; the override reason only when the offering disagrees with the
    routing rule (the trigger says when)."""
    link_status: str = Field(pattern="^(PRODUCTISED|ENABLING|GAP|DELIVERY_SERVICE)$")
    gtm_offering_id: str | None = None
    data_product_offering_id: str | None = None
    capability_id: str | None = None
    gap_cluster_id: str | None = None
    service_type: str | None = None
    enables_offering_ids: list[str] | None = None
    confidence: str = Field("H", pattern="^(H|M|L)$")
    reason: str = Field(min_length=1)
    override_reason: str | None = None


class BulkApprove(BaseModel):
    confidence: list[str] = Field(min_length=1, max_length=3)
    link_status: str | None = Field(None, pattern="^(PRODUCTISED|ENABLING|GAP|DELIVERY_SERVICE)$")
    platform: str | None = None


class Relink(BaseModel):
    si_ids: list[str] | None = None


def _with_label(row: dict) -> dict:
    return {**row, "label": labels.decision_label(row)}


def _audit_detail(row: dict | None) -> dict:
    return {k: (str(v) if v is not None else None) for k, v in (row or {}).items() if k in AUDIT_FIELDS}


def _other_links(db, si_id: str) -> list[dict]:
    return db.execute(
        f"SELECT {LINK_COLUMNS} {LINK_FROM} WHERE l.si_id = %s AND NOT l.is_primary ORDER BY l.link_type, l.offering_id, l.sub_offering_id, l.capability_id",  # noqa: S608
        (si_id,)).fetchall()


# ---------------- the worklist ----------------

@router.get("/offering-review/items")
def list_decisions(state: str | None = None, link_status: str | None = None, confidence: str | None = None,
                   platform: str | None = None, offering: str | None = None, data_product: str | None = None, origin: str | None = None,
                   q: str | None = None, si_id: str | None = None,
                   limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                   db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Every published item's decision, paged server-side (PLAN.md §19.3):
    `total` for the filters, `counts` by state for the tabs. `state` is one of
    PROPOSED, APPROVED, REJECTED, UNCONFIRMED (approved by the linker, not yet
    by a person), CAPABILITY_TO_CONFIRM (offering approved, capability — or
    data product — waits), PENDING_RULING (the reference left it to a business
    ruling, R1–R4). `data_product` narrows Data Modernization to one data product."""
    if state is not None and state not in STATES:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_STATE", "rule": f"state is one of {', '.join(STATES)}."})
    like = f"%{_like_escape((q or '').strip().lower())}%" if (q or "").strip() else None
    where = """
        WHERE (%(si)s::text IS NULL OR d.si_id = %(si)s)
          AND (%(ls)s::text IS NULL OR d.link_status = %(ls)s)
          AND (%(conf)s::text IS NULL OR d.confidence = %(conf)s)
          AND (%(platform)s::text IS NULL OR d.platform_name = %(platform)s)
          AND (%(offering)s::text IS NULL OR d.offering_id = %(offering)s)
          AND (%(dp)s::text IS NULL OR d.data_product_offering_id = %(dp)s)
          AND (%(origin)s::text IS NULL OR d.origin = %(origin)s)
          AND (%(like)s::text IS NULL OR lower(d.template_name) LIKE %(like)s OR lower(d.si_id) LIKE %(like)s
               OR lower(coalesce(d.offering_name, '')) LIKE %(like)s OR lower(coalesce(d.capability_name, '')) LIKE %(like)s
               OR lower(coalesce(d.data_product_offering_name, '')) LIKE %(like)s)
          AND (%(state)s::text IS NULL
               OR (%(state)s = 'PROPOSED' AND d.mapping_status IN ('PROPOSED','IN_REVIEW'))
               OR (%(state)s = 'APPROVED' AND d.mapping_status = 'APPROVED')
               OR (%(state)s = 'REJECTED' AND d.mapping_status = 'REJECTED')
               OR (%(state)s = 'UNCONFIRMED' AND d.mapping_status = 'APPROVED' AND d.auto_unconfirmed)
               OR (%(state)s = 'CAPABILITY_TO_CONFIRM' AND d.mapping_status = 'APPROVED' AND NOT d.capability_confirmed)
               OR (%(state)s = 'PENDING_RULING' AND d.decision_status = 'PENDING_RULING'))
    """
    params = {"si": si_id, "ls": link_status, "conf": confidence, "platform": platform, "offering": offering, "dp": data_product,
              "origin": origin, "like": like, "state": state, "limit": limit, "offset": offset}
    total = db.execute(f"SELECT count(*) AS n FROM offering.v_scope_item_offering_decision d {where}", params).fetchone()["n"]  # noqa: S608
    rows = db.execute(
        f"SELECT {DECISION_COLUMNS} FROM offering.v_scope_item_offering_decision d {where} ORDER BY d.si_id LIMIT %(limit)s OFFSET %(offset)s",  # noqa: S608
        params).fetchall()
    counts = db.execute(
        """
        SELECT count(*) FILTER (WHERE mapping_status IN ('PROPOSED','IN_REVIEW')) AS proposed,
               count(*) FILTER (WHERE mapping_status = 'APPROVED') AS approved,
               count(*) FILTER (WHERE mapping_status = 'REJECTED') AS rejected,
               count(*) FILTER (WHERE mapping_status = 'APPROVED' AND auto_unconfirmed) AS unconfirmed,
               count(*) FILTER (WHERE mapping_status = 'APPROVED' AND NOT capability_confirmed) AS capability_to_confirm,
               count(*) FILTER (WHERE link_status IS NULL) AS undecided,
               count(*) FILTER (WHERE decision_status = 'PENDING_RULING') AS pending_ruling,
               count(*) FILTER (WHERE link_status = 'DELIVERY_SERVICE') AS delivery_service,
               count(*) FILTER (WHERE offering_id = 'OFF-DMOD') AS data_modernization,
               count(*) FILTER (WHERE mapping_status IN ('PROPOSED','IN_REVIEW') AND confidence = 'H') AS proposed_h,
               count(*) FILTER (WHERE mapping_status IN ('PROPOSED','IN_REVIEW') AND confidence = 'M') AS proposed_m,
               count(*) FILTER (WHERE mapping_status IN ('PROPOSED','IN_REVIEW') AND confidence = 'L') AS proposed_l
          FROM offering.v_scope_item_offering_decision
        """
    ).fetchone()
    return {"total": total, "limit": limit, "offset": offset, "items": [_with_label(r) for r in rows], "counts": counts}


@router.get("/offering-review/items/{si_id}")
def one_decision(si_id: str, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    d = db.execute(f"SELECT {DECISION_COLUMNS} FROM offering.v_scope_item_offering_decision d WHERE d.si_id = %s", (si_id,)).fetchone()  # noqa: S608
    if d is None:
        raise HTTPException(status_code=404, detail={"code": "SCOPE_ITEM_NOT_FOUND", "rule": f"No published Scope Item {si_id}."})
    secondary = _other_links(db, si_id)
    rel = current_release_id(db)
    # the catalogue's own derivation, as evidence: what the sub-capability
    # matrix reaches for this item, by its Tab 10 codes (read, never written)
    evidence = db.execute(
        """
        SELECT v.offering_id AS catalogue_offering_id, po.offering_name, v.mapping_basis::text AS basis,
               v.overlap_count, v.item_l2_count, v.alignment_status::text AS alignment_status,
               x.offering_id AS gtm_offering_id
          FROM mapping.v_scope_item_offering v
          JOIN offref.productised_offering po ON po.release_id = v.release_id AND po.offering_id = v.offering_id
          LEFT JOIN offering.offering_catalogue_crosswalk x ON x.catalogue_offering_id = v.offering_id
         WHERE v.si_id = %s AND v.release_id = %s
         ORDER BY v.overlap_count DESC, v.offering_id
        """,
        (si_id, rel),
    ).fetchall()
    return {**_with_label(d), "secondary": secondary, "links": secondary, "catalogue_evidence": evidence,
            "integrity": integrity.violations(db, si_id)}


@router.get("/offering-review/items/{si_id}/trace")
def trace(si_id: str, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Scope Item -> productised offering (-> data-product offering for Data
    Modernization) + capability -> capability-catalogue offering, one row per
    link, whatever its review state (0015 v_scope_item_offering_trace), with
    the state beside it. Offering and capability are separate columns and
    never stand in for each other."""
    rows = db.execute(
        """
        SELECT t.si_id, t.template_name, t.is_primary, t.link_type, t.offering_id, t.offering_id AS gtm_offering_id, t.offering_name,
               t.data_product_offering_id, t.data_product_offering_name, t.capability_id, t.capability_name, t.catalogue_offering_id,
               l.mapping_status, l.origin, l.confidence, l.link_id,
               (a.si_id IS NOT NULL) AS reaches_rail
          FROM offering.v_scope_item_offering_trace t
          JOIN offering.scope_item_link l ON l.si_id = t.si_id AND l.offering_id = t.offering_id AND l.link_type = t.link_type
           AND l.sub_offering_id IS NOT DISTINCT FROM t.data_product_offering_id AND l.capability_id IS NOT DISTINCT FROM t.capability_id
          LEFT JOIN offering.v_scope_item_offering_trace_approved a ON a.si_id = t.si_id AND a.offering_id = t.offering_id AND a.link_type = t.link_type
           AND a.data_product_offering_id IS NOT DISTINCT FROM t.data_product_offering_id AND a.capability_id IS NOT DISTINCT FROM t.capability_id
         WHERE t.si_id = %s
         ORDER BY t.is_primary DESC, t.link_type, t.offering_id, t.data_product_offering_id, t.capability_id
        """,
        (si_id,),
    ).fetchall()
    if not rows and db.execute("SELECT 1 FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail={"code": "SCOPE_ITEM_NOT_FOUND", "rule": f"No Scope Item {si_id}."})
    return {"si_id": si_id, "trace": rows, "links": len(rows)}


VERDICTS = {
    "ALIGNED": "productised; the catalogue's sub-capability derivation reaches the decided offering's catalogue twin for this item",
    "CATALOGUE_TO_ALIGN": "productised; the catalogue's derivation reaches other catalogue offerings only — the decision is the link, the catalogue bridges are the steward's worklist to align",
    "CATALOGUE_UNMAPPED": "productised; the catalogue's derivation reaches no catalogue offering for this item (no capability, or none its matrix covers) — a bridge to add later",
    "GAP": "an IP signal: work the team delivers that no productised offering covers",
    "NOT_APPLICABLE": "enabling or delivery-service row: not a claim about a built capability",
    "NO_DECISION": "published item with no decision in any state (the reviewer's worklist)",
}
AGREEMENT_COLUMNS = """a.si_id, a.platform_name, a.group_name, a.template_name, a.link_status, a.mapping_status,
       a.offering_id, a.offering_id AS gtm_offering_id, a.data_product_offering_id, a.capability_id, a.gap_cluster_id, a.service_type,
       a.catalogue_offering_id, a.catalogue_reaches, a.catalogue_reaches_contracted, a.catalogue_reaches_uncontracted,
       a.catalogue_platform_declared, a.catalogue_first, a.catalogue_first_is_tie_break,
       a.sub_capabilities, a.l3_platforms, a.capability_reached, a.capability_classification, a.verdict"""


@router.get("/offering-review/traceability")
def traceability(verdict: str | None = None, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                 db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The offering mapping of record beside the catalogue (0019 offering.v_rail_agreement,
    PLAN.md §37): for every published Scope Item, the reviewed offering decision
    and whether the Capability Catalogue's own sub-capability derivation aligns
    with it. The decision is the link; where the catalogue reads differently it
    is the catalogue steward's worklist, never a doubt about the decision. Without `verdict`, the counts (all rows and approved
    rows) and the definitions; with it, the items of that verdict, paged."""
    if verdict is not None:
        if verdict not in VERDICTS:
            raise HTTPException(status_code=422, detail={"code": "UNKNOWN_VERDICT", "rule": f"verdict must be one of {', '.join(VERDICTS)}."})
        total = db.execute("SELECT count(*) AS n FROM offering.v_rail_agreement a WHERE a.verdict = %s", (verdict,)).fetchone()["n"]
        items = db.execute(
            f"SELECT {AGREEMENT_COLUMNS} FROM offering.v_rail_agreement a WHERE a.verdict = %s ORDER BY a.si_id LIMIT %s OFFSET %s",  # noqa: S608
            (verdict, limit, offset)).fetchall()
        return {"verdict": verdict, "meaning": VERDICTS[verdict], "total": total, "limit": limit, "offset": offset, "items": items}
    counts = db.execute(
        """SELECT verdict, count(*) AS items, count(*) FILTER (WHERE mapping_status = 'APPROVED') AS approved_items,
                  count(*) FILTER (WHERE capability_reached) AS capability_reached
             FROM offering.v_rail_agreement GROUP BY verdict""").fetchall()
    by = {c["verdict"]: c for c in counts}
    published = sum(c["items"] for c in counts)
    return {
        "published": published,
        "verdicts": [{"verdict": v, "meaning": VERDICTS[v], "items": by.get(v, {}).get("items", 0),
                      "approved_items": by.get(v, {}).get("approved_items", 0),
                      "capability_reached": by.get(v, {}).get("capability_reached", 0)} for v in VERDICTS],
        "tie_break_first_picks": db.execute("SELECT count(*) AS n FROM offering.v_rail_agreement WHERE catalogue_first_is_tie_break").fetchone()["n"],
        "note": ("The reviewed decision in offering.scope_item_mapping is the mapping of record: the Scope Item's link to a productised "
                 "offering through its offering capability or data product. The capability catalogue is reached through the reviewed "
                 "Platform and Group bridges; where its own derivation reaches other offerings or none (CATALOGUE_TO_ALIGN, "
                 "CATALOGUE_UNMAPPED) the catalogue bridges are aligned to the decision later, never the other way round. A GAP is an IP "
                 "signal. The derivation's first pick among tied candidates is an alphabetical tie-break and is printed for the record only."),
    }


@router.get("/offering-review/gaps")
def gaps(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The gap register (0019 offering.v_gap_register): every gap cluster with
    the items decided to it, the estimate lines in live revisions that resolved
    to it with their hours, what the catalogue reaches for those items (the
    steward's note, not a verdict) and a hint when the candidate offering is
    already a catalogue offering by name — each gap is an IP signal; and
    the catalogue offering coverage (offering.v_catalogue_offering_coverage):
    which of the catalogue's productised offerings the contract carries and
    where an uncontracted offering's items were decided instead. What the team
    builds that no productised offering covers (PLAN.md §35)."""
    register = db.execute(
        """SELECT gap_cluster_id, candidate_offering, finding, is_active, retired_version, source_version, item_count, si_ids,
                  catalogue_reaches, catalogue_offering_named_alike, estimates, estimate_lines, estimate_hours
             FROM offering.v_gap_register ORDER BY is_active DESC, estimate_hours DESC, item_count DESC, gap_cluster_id""").fetchall()
    coverage = db.execute(
        """SELECT catalogue_offering_id, offering_name, catalogue_status, contract_offering_id, is_contracted, items_reached, items_first_pick,
                  items_decided, first_pick_productised_elsewhere, first_pick_enabling, first_pick_delivery_service, first_pick_gap
             FROM offering.v_catalogue_offering_coverage ORDER BY is_contracted, items_first_pick DESC, catalogue_offering_id""").fetchall()
    return {
        "gaps": register,
        "catalogue_coverage": coverage,
        "totals": {
            "gap_items": sum(g["item_count"] for g in register if g["is_active"]),
            "gap_estimate_lines": sum(g["estimate_lines"] for g in register),
            "gap_estimate_hours": sum(g["estimate_hours"] for g in register),
            "catalogue_offerings": len(coverage),
            "catalogue_offerings_uncontracted": sum(1 for c in coverage if not c["is_contracted"]),
        },
        "note": ("Every gap is an IP signal: work the team delivers that no productised offering covers. What the catalogue reaches "
                 "for a gap's items is printed for the catalogue steward and never softens the signal. Estimate figures count lines "
                 "in revisions that are not superseded; hours only."),
    }


# ---------------- the catalogue aligned to the offerings (PLAN.md §38) ----------------

ACCURACY = {
    "SUPPORTED": "every sub-capability the item addresses is one its offering's catalogue matrix lists",
    "PARTIAL": "some of the sub-capabilities the item addresses are in the matrix, some are not — the matrix is the steward's worklist",
    "UNSUPPORTED": "the item addresses sub-capabilities, none of which the offering's catalogue matrix lists",
    "NO_SUB_CAPABILITY": "the item addresses no sub-capability on the capability rail (classified, or not yet bridged)",
    "NOT_APPLICABLE": "not an approved productised decision",
}
REACH = {
    "MATRIX": "the catalogue's own derivation reaches every offering of record through the sub-capability matrix",
    "EXCEPTION": "reached through an approved commercial inclusion written by the alignment — the catalogue aligned to the offering of record",
    "NONE": "an offering of record the catalogue does not reach yet — run the alignment",
}
ALIGNMENT_COLUMNS = """a.si_id, a.platform_name, a.group_name, a.template_name, a.link_status, a.mapping_status,
       a.offering_id, a.data_product_offering_id, a.capability_id, a.offerings_of_record, a.catalogue_twins,
       a.sub_cap_ids, a.sub_cap_names, a.sub_capabilities, a.matrix_reaches, a.exception_reaches,
       a.twins_reached_by_matrix, a.twins_reached_by_exception, a.twins_unreached,
       a.sub_caps_in_matrix, a.sub_caps_outside_matrix, a.is_of_record, a.offering_reach, a.accuracy"""


class AlignRequest(BaseModel):
    dry_run: bool = False
    note: str | None = Field(default=None, max_length=500)


def _alignment_rows(db) -> list[dict]:
    # one pass over the view: it rests on the catalogue's derivation, which costs seconds in the
    # approved state, so the totals, the count and the page are all cut from this one fetch
    return db.execute(f"SELECT {ALIGNMENT_COLUMNS} FROM offering.v_scope_item_alignment a ORDER BY a.si_id").fetchall()  # noqa: S608


def _alignment_summary(db, rows: list[dict] | None = None) -> dict:
    rows = _alignment_rows(db) if rows is None else rows
    of_record = [r for r in rows if r["is_of_record"]]
    per_offering = db.execute(
        """SELECT offering_id, offering_name, catalogue_offering_id, items, supported, partial, unsupported, no_sub_capability,
                  reached_by_matrix, reached_by_exception, unreached, accuracy_pct, sub_caps_outside_matrix
             FROM offering.v_alignment_summary ORDER BY items DESC, offering_id""").fetchall()
    totals = {"items": len(of_record),
              **{k.lower(): sum(1 for r in of_record if r["accuracy"] == k) for k in ("SUPPORTED", "PARTIAL", "UNSUPPORTED", "NO_SUB_CAPABILITY")},
              "reached_by_matrix": sum(1 for r in of_record if r["offering_reach"] == "MATRIX"),
              "reached_by_exception": sum(1 for r in of_record if r["offering_reach"] == "EXCEPTION"),
              "unreached": sum(1 for r in of_record if r["offering_reach"] == "NONE")}
    totals["accuracy_pct"] = round(100.0 * totals["supported"] / totals["items"], 1) if totals["items"] else None
    return {"per_offering": per_offering, "totals": totals}


@router.get("/offering-review/alignment")
def catalogue_alignment(offering: str | None = None, accuracy: str | None = None, reach: str | None = None, si_id: str | None = None,
                        limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                        db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The catalogue aligned to the productised offerings, evaluated per Scope
    Item (0020 offering.v_scope_item_alignment, PLAN.md §38): for every published
    item, the offerings of record it delivers, the sub-capabilities it addresses,
    whether the catalogue's own derivation reaches every offering of record
    (offering_reach) and whether the sub-capabilities are ones the offering's
    catalogue matrix lists (accuracy). The summary counts per offering of record;
    the items are paged and filterable."""
    if accuracy is not None and accuracy not in ACCURACY:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_ACCURACY", "rule": f"accuracy must be one of {', '.join(ACCURACY)}."})
    if reach is not None and reach not in REACH:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_REACH", "rule": f"reach must be one of {', '.join(REACH)}."})
    rows = _alignment_rows(db)
    hits = [r for r in rows
            if (not offering or offering in r["offerings_of_record"]) and (not accuracy or r["accuracy"] == accuracy)
            and (not reach or r["offering_reach"] == reach) and (not si_id or r["si_id"] == si_id)]
    total, items = len(hits), hits[offset:offset + limit]
    pending = alignment.plan(db)
    return {
        **_alignment_summary(db, rows),
        "to_align": {"write": len(pending["write"]), "re_approve": len(pending["re_approve"]), "retire": len(pending["retire"])},
        "accuracy_meanings": ACCURACY, "reach_meanings": REACH,
        "total": total, "limit": limit, "offset": offset, "items": items,
        "note": ("The offering decision is the mapping of record. Aligning the catalogue writes an approved commercial inclusion "
                 "(mapping.scope_item_offering_exception) for every offering of record the catalogue's sub-capability matrix does "
                 "not reach, under the reviewer's name. The accuracy is measured, never changed: a sub-capability the item addresses "
                 "that the offering's matrix does not list is the catalogue steward's adjustment, made later."),
    }


@router.post("/offering-review/alignment")
def align_catalogue(body: AlignRequest, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Align the catalogue to the offerings of record (PLAN.md §38): one approved
    INCLUDE exception per approved DELIVERS link whose catalogue twin the matrix
    does not reach, written under the caller's name with the offering of record
    as the rationale; exceptions this aligner wrote for links no longer of
    record are retired. Idempotent. `dry_run` reports without writing."""
    result = alignment.align(db, user.user_id, dry_run=body.dry_run)
    if not body.dry_run:
        integrity.assert_clean(db, None, "the catalogue alignment")
        record_audit(db, user.user_id, "ALIGN_CATALOGUE_TO_OFFERINGS", "mapping.scope_item_offering_exception", f"release {result['release_id']}",
                     {"written": len(result["written"]), "re_approved": len(result["re_approved"]), "retired": len(result["retired"]),
                      "si_ids": sorted({w.split("→")[0] for w in result["written"] + result["re_approved"] + result["retired"]}),
                      "note": body.note})
    return {**result, **_alignment_summary(db)}


# ---------------- decisions ----------------

def _approve_item(db, si_id: str, actor: str, comment: str | None = None) -> dict | None:
    integrity.actor(db, actor, "approved on Offering Mapping Review" + (f": {comment}" if comment else ""))
    row = db.execute(
        """
        UPDATE offering.scope_item_mapping
           SET mapping_status = 'APPROVED', reviewed_by = %(actor)s, reviewed_at = now(), capability_confirmed = true
         WHERE si_id = %(si)s AND mapping_status = ANY(%(decidable)s)
        RETURNING si_id, status AS link_status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type, confidence, method
        """,
        {"actor": actor, "si": si_id, "decidable": list(DECIDABLE)},
    ).fetchone()
    if row is None:
        return None
    db.execute(
        """
        UPDATE offering.scope_item_link
           SET mapping_status = 'APPROVED', reviewed_by = %s, reviewed_at = now()
         WHERE si_id = %s AND NOT is_primary AND mapping_status = ANY(%s)
        """,
        (actor, si_id, list(DECIDABLE)),
    )
    record_audit(db, actor, "OFFERING_LINK_APPROVE", ENTITY, si_id,
                 _audit_detail(row) | ({"comment": comment} if comment else {}))
    integrity.assert_clean(db, si_id, "approving this decision")
    # lines of this item in DRAFT / CALCULATED revisions follow the decision now, not at the next header change
    resolver.resolve_editable_revisions_for_item(db, si_id)
    return row


@router.post("/offering-review/items/{si_id}/decision")
def decide(si_id: str, body: Decision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    if body.decision == "APPROVE":
        row = _approve_item(db, si_id, user.user_id, body.comment)
    else:
        integrity.actor(db, user.user_id, "rejected on Offering Mapping Review" + (f": {body.comment}" if body.comment else ""))
        row = db.execute(
            """
            UPDATE offering.scope_item_mapping
               SET mapping_status = 'REJECTED', reviewed_by = %(actor)s, reviewed_at = now()
             WHERE si_id = %(si)s AND mapping_status = ANY(%(decidable)s)
            RETURNING si_id, status AS link_status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type
            """,
            {"actor": user.user_id, "si": si_id, "decidable": list(DECIDABLE)},
        ).fetchone()
        if row is not None:
            db.execute(
                "UPDATE offering.scope_item_link SET mapping_status = 'REJECTED', reviewed_by = %s, reviewed_at = now() WHERE si_id = %s AND NOT is_primary AND mapping_status = ANY(%s)",
                (user.user_id, si_id, list(DECIDABLE)))
            record_audit(db, user.user_id, "OFFERING_LINK_REJECT", ENTITY, si_id,
                         _audit_detail(row) | ({"comment": body.comment} if body.comment else {}))
            integrity.assert_clean(db, si_id, "rejecting this decision")
            resolver.resolve_editable_revisions_for_item(db, si_id)
    if row is None:
        current = db.execute("SELECT mapping_status AS s FROM offering.scope_item_mapping WHERE si_id = %s", (si_id,)).fetchone()
        if current is None:
            raise HTTPException(status_code=404, detail={"code": "NO_OFFERING_DECISION", "rule": f"{si_id} has no offering decision to decide on."})
        raise HTTPException(status_code=409, detail={
            "code": "DECISION_NOT_PENDING", "rule": f"{si_id}'s offering decision is {current['s']}, not awaiting a decision. Replace it with your own (PUT) instead."})
    return one_decision(si_id, db, user)


@router.post("/offering-review/items/{si_id}/confirm")
def confirm(si_id: str, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """A person stands behind an automatic row: reviewed_by becomes the
    person, the capability (or the data product) counts as confirmed. The
    method stays as written, so the history says it was automatic."""
    integrity.actor(db, user.user_id, "confirmed an automatic decision")
    row = db.execute(
        """
        UPDATE offering.scope_item_mapping
           SET reviewed_by = %s, reviewed_at = now(), capability_confirmed = true
         WHERE si_id = %s AND mapping_status = 'APPROVED' AND (reviewed_by = 'autolink' OR NOT capability_confirmed)
        RETURNING si_id, status AS link_status, offering_id, sub_offering_id, capability_id, method
        """,
        (user.user_id, si_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={
            "code": "NOTHING_TO_CONFIRM", "rule": f"{si_id} has no automatic or unconfirmed decision to confirm."})
    db.execute(
        "UPDATE offering.scope_item_link SET reviewed_by = %s, reviewed_at = now() WHERE si_id = %s AND NOT is_primary AND reviewed_by = 'autolink'",
        (user.user_id, si_id))
    record_audit(db, user.user_id, "OFFERING_LINK_CONFIRM", ENTITY, si_id, _audit_detail(row))
    return one_decision(si_id, db, user)


def _shape(body: SmeDecision) -> dict:
    """The three fields as the database expects them: Data Modernization names
    a data product and its one capability; every other offering a capability."""
    off, dp, cap = body.gtm_offering_id, body.data_product_offering_id, body.capability_id
    if body.link_status != "PRODUCTISED":
        if off or dp or cap:
            raise HTTPException(status_code=422, detail={
                "code": "OFFERING_LINK_SHAPE",
                "rule": "A productised decision names an offering and a capability (for Data Modernization, a data product); a gap, enabling or "
                        "delivery-service decision names none of them."})
        return {"off": None, "dp": None, "cap": None}
    if off == DMOD:
        if not dp:
            raise HTTPException(status_code=422, detail={
                "code": "DATA_PRODUCT_REQUIRED",
                "rule": "A Data Modernization decision names the data-product offering the item builds (OFF-DMOD-D01 … D21); its capability is Data Modernization."})
        cap = cap or DMOD_CAPABILITY
    elif dp:
        raise HTTPException(status_code=422, detail={
            "code": "DATA_PRODUCT_NOT_OF_OFFERING",
            "rule": f"Only Data Modernization has data-product offerings; {off or 'this offering'} is described by a capability."})
    return {"off": off, "dp": dp, "cap": cap}


def _write_enables(db, si_id: str, offering_ids: list[str], actor: str, version: str, rationale: str) -> int:
    n = 0
    for oid in dict.fromkeys(offering_ids):
        n += db.execute(
            """
            INSERT INTO offering.scope_item_link
              (si_id, offering_id, link_type, confidence, is_primary, mapping_version, mapping_status, origin, proposed_by, reviewed_by, reviewed_at, rationale)
            VALUES (%s, %s, 'ENABLES', 'H', false, %s, 'APPROVED', 'USER', %s, %s, now(), %s)
            ON CONFLICT (si_id, offering_id, COALESCE(sub_offering_id, ''), COALESCE(capability_id, ''), link_type) DO UPDATE
               SET mapping_status = 'APPROVED', reviewed_by = EXCLUDED.reviewed_by, reviewed_at = now()
            """,
            (si_id, oid, version, actor, actor, rationale)).rowcount
    return n


@router.put("/offering-review/items/{si_id}")
def replace(si_id: str, body: SmeDecision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The reviewer's decision replaces what stood — reference, automatic or
    an earlier SME's — in place, APPROVED, method SME, with the reason. The
    previous row goes into the audit detail as `before`. The database refuses
    a platform-forbidden offering, an offering outside the stack, and a rule
    disagreement without override_reason, in those words; the primary link
    follows the decision by trigger, and links that no longer fit go to the
    link history."""
    before = db.execute("SELECT * FROM offering.scope_item_mapping WHERE si_id = %s", (si_id,)).fetchone()
    if db.execute("SELECT 1 FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail={"code": "SCOPE_ITEM_NOT_FOUND", "rule": f"No Scope Item {si_id}."})
    shape = _shape(body)
    version = f"SME@{autolink.reference_version(db)}"
    integrity.actor(db, user.user_id, f"replaced by the reviewer: {body.reason.strip()[:200]}")
    params = {"si": si_id, "ls": body.link_status, "off": shape["off"], "dp": shape["dp"], "cap": shape["cap"],
              "gap": body.gap_cluster_id, "svc": body.service_type, "conf": body.confidence, "reason": body.reason.strip(),
              "override": (body.override_reason or "").strip() or None, "actor": user.user_id, "ver": version}
    if before is None:
        row = db.execute(
            """
            INSERT INTO offering.scope_item_mapping
              (si_id, status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type, confidence, method, override_reason,
               decision_status, mapping_version, rationale, capability_confirmed, mapping_status, origin, proposed_by, reviewed_by, reviewed_at)
            VALUES (%(si)s, %(ls)s, %(off)s, %(dp)s, %(cap)s, %(gap)s, %(svc)s, %(conf)s, 'SME', %(override)s, 'FINAL', %(ver)s, %(reason)s, true,
                    'APPROVED', 'USER', %(actor)s, %(actor)s, now())
            RETURNING *
            """, params).fetchone()
    else:
        row = db.execute(
            """
            UPDATE offering.scope_item_mapping
               SET status = %(ls)s, offering_id = %(off)s, sub_offering_id = %(dp)s, capability_id = %(cap)s, gap_cluster_id = %(gap)s,
                   service_type = %(svc)s, confidence = %(conf)s, method = 'SME', rule_id = NULL, override_reason = %(override)s,
                   mapping_version = %(ver)s, rationale = %(reason)s, capability_confirmed = true,
                   decision_status = 'FINAL', ruling_id = NULL,
                   mapping_status = 'APPROVED', origin = 'USER', reviewed_by = %(actor)s, reviewed_at = now()
             WHERE si_id = %(si)s
            RETURNING *
            """, params).fetchone()
    # the links of the kind that fits the new status are approved along with
    # it (a reviewer asked for this item whole); the kind that no longer fits
    # was removed to history by the database when the decision was written
    db.execute(
        "UPDATE offering.scope_item_link SET mapping_status = 'APPROVED', reviewed_by = %s, reviewed_at = now() WHERE si_id = %s AND NOT is_primary AND mapping_status = ANY(%s)",
        (user.user_id, si_id, list(DECIDABLE)))
    enables_written = 0
    if body.link_status == "ENABLING":
        if body.enables_offering_ids:
            enables_written = _write_enables(db, si_id, body.enables_offering_ids, user.user_id, version, f"reviewer: {body.reason.strip()[:200]}")
        has = db.execute("SELECT 1 FROM offering.scope_item_link WHERE si_id = %s AND link_type = 'ENABLES' AND mapping_status = 'APPROVED'", (si_id,)).fetchone()
        if has is None:
            raise HTTPException(status_code=422, detail={
                "code": "ENABLES_REQUIRED",
                "rule": "An enabling decision names the offering(s) its set-up work enables (enables_offering_ids); the item's Platform must be in each one's tech stack."})
    detail = {"after": _audit_detail(row), "reason": body.reason.strip(), "override_reason": params["override"], "enables_written": enables_written}
    if before is not None:
        detail["before"] = _audit_detail(before)
    record_audit(db, user.user_id, "OFFERING_LINK_SME", ENTITY, si_id, detail)
    integrity.assert_clean(db, si_id, "this decision")
    resolver.resolve_editable_revisions_for_item(db, si_id)
    return one_decision(si_id, db, user)


@router.post("/offering-review/bulk-approve")
def bulk_approve(body: BulkApprove, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Approve every PROPOSED decision of the given confidence band(s), each
    audited on its own — the way the 387 reference rows are taken on
    (PLAN.md §31.2.6): High, then Medium, then the Low rows singly."""
    bands = sorted(set(body.confidence))
    if any(b not in ("H", "M", "L") for b in bands):
        raise HTTPException(status_code=422, detail={"code": "BAD_CONFIDENCE", "rule": "confidence is H, M or L."})
    rows = db.execute(
        """
        SELECT m.si_id FROM offering.scope_item_mapping m
          JOIN gsim.scope_item s ON s.si_id = m.si_id
         WHERE m.mapping_status = ANY(%(decidable)s) AND m.confidence = ANY(%(bands)s)
           AND (%(ls)s::text IS NULL OR m.status = %(ls)s)
           AND (%(platform)s::text IS NULL OR s.platform_name = %(platform)s)
         ORDER BY m.si_id
        """,
        {"decidable": list(DECIDABLE), "bands": bands, "ls": body.link_status, "platform": body.platform},
    ).fetchall()
    approved = [r["si_id"] for r in rows if _approve_item(db, r["si_id"], user.user_id, f"bulk approve {','.join(bands)}") is not None]
    record_audit(db, user.user_id, "OFFERING_LINK_BULK_APPROVE", ENTITY, ",".join(bands),
                 {"confidence": bands, "link_status": body.link_status, "platform": body.platform, "approved": len(approved)})
    integrity.assert_clean(db, None, "this bulk approval")
    return {"approved": len(approved), "si_ids": approved}


@router.post("/offering-review/relink")
def relink(body: Relink, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Re-run the linker on rows a person has NOT stood behind — automatic rows
    still reviewed by 'autolink', and PROPOSED automatic suggestions — after a
    rule or the approved precedent changed. A row a person confirmed or wrote
    is never rewritten. Each changed row says what it was."""
    targets = db.execute(
        """
        SELECT m.si_id, m.status AS link_status, m.offering_id, m.sub_offering_id, m.capability_id, m.gap_cluster_id, m.mapping_status
          FROM offering.scope_item_mapping m
         WHERE m.origin = 'AUTOLINK' AND (m.reviewed_by = 'autolink' OR m.mapping_status IN ('PROPOSED','IN_REVIEW'))
           AND (%(ids)s::text[] IS NULL OR m.si_id = ANY(%(ids)s))
         ORDER BY m.si_id
        """,
        {"ids": body.si_ids},
    ).fetchall()
    linker = autolink.AutoLinker.from_db(db)
    integrity.actor(db, user.user_id, "re-linked after a rule or precedent change")
    changed, unchanged = [], 0
    for t in targets:
        item = db.execute("SELECT platform_name, group_name, template_name, description FROM gsim.scope_item WHERE si_id = %s", (t["si_id"],)).fetchone()
        sg = linker.link(db, item["platform_name"], item["group_name"], item["template_name"], item["description"])
        if sg.status is None:
            continue
        same = (sg.status, sg.offering_id, sg.sub_offering_id, sg.capability_id, sg.gap_cluster_id) == \
               (t["link_status"], t["offering_id"], t["sub_offering_id"], t["capability_id"], t["gap_cluster_id"])
        if same:
            unchanged += 1
            continue
        was = labels.decision_label({"link_status": t["link_status"], "gtm_offering_id": t["offering_id"], "data_product_offering_id": t["sub_offering_id"],
                                     "capability_id": t["capability_id"], "gap_cluster_id": t["gap_cluster_id"], "mapping_status": "APPROVED"})
        if sg.status == "PRODUCTISED" and not sg.offering_id:
            continue   # productised work no rule routes: the row stays as it is for a person
        # the same write policy as publication (D-B1): a suggestion stays
        # PROPOSED; anything at or above the offering threshold is approved
        # under 'autolink' for a person to confirm
        new_state = "PROPOSED" if sg.action == "REVIEW" else "APPROVED"
        version = f"{autolink.LINKER_VERSION}@{autolink.reference_version(db)}"
        db.execute(
            """
            UPDATE offering.scope_item_mapping
               SET status = %(ls)s, offering_id = %(off)s, sub_offering_id = %(dp)s, capability_id = %(cap)s, gap_cluster_id = %(gap)s,
                   service_type = %(svc)s, confidence = %(conf)s, method = %(method)s, rule_id = NULL,
                   rationale = %(reason)s, capability_confirmed = %(confirmed)s, mapping_status = %(state)s,
                   mapping_version = %(ver)s,
                   reviewed_by = CASE WHEN %(state)s = 'APPROVED' THEN 'autolink' ELSE NULL END,
                   reviewed_at = CASE WHEN %(state)s = 'APPROVED' THEN now() ELSE NULL END
             WHERE si_id = %(si)s
            """,
            {"ls": sg.status, "off": sg.offering_id, "dp": sg.sub_offering_id, "cap": sg.capability_id, "gap": sg.gap_cluster_id, "svc": sg.service_type,
             "conf": autolink.confidence_band(sg.confidence), "method": sg.action if sg.action != "REVIEW" else "AUTO_LINK",
             "reason": f"{sg.reason}; was: {was}", "confirmed": sg.action != "AUTO_OFFERING_CONFIRM_CAPABILITY",
             "state": new_state, "ver": version, "si": t["si_id"]},
        )
        if sg.status == "ENABLING":
            autolink.ensure_enables(db, t["si_id"], autolink.AUTOLINK_ACTOR, nearest_si_id=sg.nearest_si_id, version=version,
                                    mapping_status=new_state, reviewed_by=("autolink" if new_state == "APPROVED" else None),
                                    fallback_offering_id=sg.routed_offering_id)
        changed.append({"si_id": t["si_id"], "was": was, "now": sg.as_dict()})
    record_audit(db, user.user_id, "OFFERING_LINK_RELINK", ENTITY, "unconfirmed",
                 {"considered": len(targets), "changed": [c["si_id"] for c in changed], "unchanged": unchanged})
    integrity.assert_clean(db, None, "re-linking")
    for c in changed:
        resolver.resolve_editable_revisions_for_item(db, c["si_id"])
    return {"considered": len(targets), "changed": changed, "unchanged": unchanged}


# ---------------- reference reads ----------------

@router.get("/offering-review/offerings")
def offerings_for_picker(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The eight offerings with their capabilities — and, for Data
    Modernization, its twenty-one data-product offerings — for the SME form's
    pickers; the gap clusters; the platform guard and the stack. Offerings are
    never typed by hand."""
    offerings = db.execute(
        """
        SELECT o.offering_id, o.offering_id AS gtm_offering_id, o.offering_name, o.short_code, x.catalogue_offering_id,
               (SELECT count(DISTINCT si_id) FROM offering.v_rail v WHERE v.offering_id = o.offering_id) AS item_count,
               (SELECT count(*) FROM offering.scope_item_mapping m WHERE m.offering_id = o.offering_id AND m.mapping_status IN ('PROPOSED','IN_REVIEW')) AS pending_count,
               (SELECT jsonb_agg(jsonb_build_object('capability_id', k.capability_id, 'capability_name', k.capability_name) ORDER BY k.capability_id)
                  FROM offering.offering_capability k WHERE k.offering_id = o.offering_id) AS capabilities,
               (SELECT jsonb_agg(jsonb_build_object('offering_id', d.offering_id, 'offering_name', d.offering_name, 'category', d.category) ORDER BY d.offering_id)
                  FROM offering.offering d WHERE d.parent_offering_id = o.offering_id) AS data_products
          FROM offering.offering o LEFT JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = o.offering_id
         WHERE o.offering_level = 'OFFERING' ORDER BY o.offering_name
        """
    ).fetchall()
    gaps = db.execute("SELECT gap_cluster_id, candidate_offering, finding, is_active, retired_version FROM offering.gap_cluster ORDER BY is_active DESC, gap_cluster_id").fetchall()
    guard = db.execute("SELECT platform_name, array_agg(offering_id ORDER BY offering_id) AS offering_ids FROM offering.v_platform_guard GROUP BY platform_name ORDER BY platform_name").fetchall()
    stack = db.execute("SELECT gsim_platform AS platform_name, array_agg(offering_id ORDER BY offering_id) AS offering_ids FROM offering.offering_tech_stack GROUP BY gsim_platform ORDER BY gsim_platform").fetchall()
    types = db.execute("SELECT service_type, definition FROM offering.service_type ORDER BY service_type").fetchall()
    return {"offerings": offerings, "gap_clusters": gaps, "platform_guard": guard, "tech_stack": stack, "service_types": types}


@router.get("/offering-review/rules")
def routing_rules(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rows = db.execute(
        """
        SELECT r.rule_id, r.priority, r.platform_regex, r.group_regex, r.template_regex, r.offering_id, r.offering_id AS gtm_offering_id, o.offering_name,
               r.rationale, r.is_active, r.source_version,
               (SELECT count(*) FROM offering.scope_item_mapping m WHERE m.rule_id = r.rule_id) AS decisions_citing
          FROM offering.routing_rule r JOIN offering.offering o ON o.offering_id = r.offering_id
         ORDER BY r.priority
        """
    ).fetchall()
    return {"rules": rows}


@router.get("/offering-review/route")
def route_preview(platform: str, group: str = "", template: str = "",
                  db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    row = db.execute("SELECT offering_id, offering_id AS gtm_offering_id, rule_id FROM offering.route_offering(%s, %s, %s)", (platform, group, template)).fetchone()
    return {"platform": platform, "group": group, "template": template, **row}


def jsonb(value):   # kept for callers that need to store a decision snapshot
    return Jsonb(value)
