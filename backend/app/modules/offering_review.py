"""Productised Offering Mapping Review — the direct link (PLAN.md §31.2.5, §31.2.8).

One decision per Scope Item lives in mapping.scope_item_offering_link. This
module is how a person reviews it:

  GET  /offering-review/items                 the worklist, paged and filtered
  GET  /offering-review/items/{si_id}         one item: decision, secondary links,
                                              what the rule says, the catalogue's evidence
  POST /offering-review/items/{si_id}/decision  APPROVE or REJECT the row (and its secondary rows)
  POST /offering-review/items/{si_id}/confirm   a person stands behind an auto-linked row
  PUT  /offering-review/items/{si_id}         replace the decision with the SME's, with a reason
  POST /offering-review/bulk-approve          approve every PROPOSED row of a confidence band
  POST /offering-review/relink                re-run the linker on unconfirmed automatic rows
  GET  /offering-review/offerings             the eight offerings and their capabilities (picker)
  GET  /offering-review/rules                 the routing rules, as data

The database trigger (migration 0016) refuses an offering the item's Platform
does not allow and an offering that disagrees with the routing rule without a
stated override reason; errors.py surfaces both in the rule's own words.
Every decision is audited under the person's address.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from ..db import current_release_id, get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles
from ..offering_link import autolink, labels
from .scope_items import _like_escape

router = APIRouter(tags=["offering-review"])

REVIEWERS = GOVERNED   # the admin layer is the Administrator's (identity.GOVERNED)
DECIDABLE = ("PROPOSED", "IN_REVIEW")
STATES = ("PROPOSED", "APPROVED", "REJECTED", "UNCONFIRMED", "CAPABILITY_TO_CONFIRM", "PENDING_RULING")

DECISION_COLUMNS = """
  d.si_id, d.platform_name, d.group_name, d.template_name,
  d.link_status, d.gtm_offering_id, d.offering_name, d.capability_id, d.capability_name, d.capability_type,
  d.gap_cluster_id, d.gap_candidate_offering, d.confidence, d.method, d.rule_id, d.override_reason,
  d.mapping_version, d.rationale, d.capability_confirmed, d.mapping_status, d.origin,
  d.proposed_by, d.proposed_at, d.reviewed_by, d.reviewed_at, d.auto_unconfirmed,
  d.enables_offering_ids, d.also_delivers, d.delivers_offering_ids, d.routed_offering_id, d.routed_rule_id,
  d.gap_cluster_active, d.service_type, d.service_type_definition, d.decision_status, d.ruling_id, d.sme_check,
  d.detected_service_type, d.detected_service_rule_id
"""


class Decision(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT)$")
    comment: str | None = None


class SmeDecision(BaseModel):
    """The reviewer's own decision, replacing whatever stood. A productised row
    names an offering and a capability; a gap row names an active cluster; a
    delivery service names its service type; an enabling row names none. The reason is required; the override reason only when
    the offering disagrees with the routing rule (the trigger says when)."""
    link_status: str = Field(pattern="^(PRODUCTISED|ENABLING|GAP|DELIVERY_SERVICE)$")
    gtm_offering_id: str | None = None
    capability_id: str | None = None
    gap_cluster_id: str | None = None
    service_type: str | None = None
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


# ---------------- the worklist ----------------

@router.get("/offering-review/items")
def list_decisions(state: str | None = None, link_status: str | None = None, confidence: str | None = None,
                   platform: str | None = None, offering: str | None = None, origin: str | None = None,
                   q: str | None = None, si_id: str | None = None,
                   limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                   db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Every published item's decision, paged server-side (PLAN.md §19.3):
    `total` for the filters, `counts` by state for the tabs. `state` is one of
    PROPOSED, APPROVED, REJECTED, UNCONFIRMED (approved by the linker, not yet
    by a person), CAPABILITY_TO_CONFIRM (offering approved, capability waits),
    PENDING_RULING (the reference left it to a business ruling, R1–R4)."""
    if state is not None and state not in STATES:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_STATE", "rule": f"state is one of {', '.join(STATES)}."})
    like = f"%{_like_escape((q or '').strip().lower())}%" if (q or "").strip() else None
    where = """
        WHERE (%(si)s::text IS NULL OR d.si_id = %(si)s)
          AND (%(ls)s::text IS NULL OR d.link_status = %(ls)s)
          AND (%(conf)s::text IS NULL OR d.confidence = %(conf)s)
          AND (%(platform)s::text IS NULL OR d.platform_name = %(platform)s)
          AND (%(offering)s::text IS NULL OR d.gtm_offering_id = %(offering)s)
          AND (%(origin)s::text IS NULL OR d.origin = %(origin)s)
          AND (%(like)s::text IS NULL OR lower(d.template_name) LIKE %(like)s OR lower(d.si_id) LIKE %(like)s
               OR lower(coalesce(d.offering_name, '')) LIKE %(like)s OR lower(coalesce(d.capability_name, '')) LIKE %(like)s)
          AND (%(state)s::text IS NULL
               OR (%(state)s = 'PROPOSED' AND d.mapping_status IN ('PROPOSED','IN_REVIEW'))
               OR (%(state)s = 'APPROVED' AND d.mapping_status = 'APPROVED')
               OR (%(state)s = 'REJECTED' AND d.mapping_status = 'REJECTED')
               OR (%(state)s = 'UNCONFIRMED' AND d.mapping_status = 'APPROVED' AND d.auto_unconfirmed)
               OR (%(state)s = 'CAPABILITY_TO_CONFIRM' AND d.mapping_status = 'APPROVED' AND NOT d.capability_confirmed)
               OR (%(state)s = 'PENDING_RULING' AND d.decision_status = 'PENDING_RULING'))
    """
    params = {"si": si_id, "ls": link_status, "conf": confidence, "platform": platform, "offering": offering,
              "origin": origin, "like": like, "state": state, "limit": limit, "offset": offset}
    total = db.execute(f"SELECT count(*) AS n FROM mapping.v_scope_item_offering_decision d {where}", params).fetchone()["n"]  # noqa: S608
    rows = db.execute(
        f"SELECT {DECISION_COLUMNS} FROM mapping.v_scope_item_offering_decision d {where} ORDER BY d.si_id LIMIT %(limit)s OFFSET %(offset)s",  # noqa: S608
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
               count(*) FILTER (WHERE mapping_status IN ('PROPOSED','IN_REVIEW') AND confidence = 'H') AS proposed_h,
               count(*) FILTER (WHERE mapping_status IN ('PROPOSED','IN_REVIEW') AND confidence = 'M') AS proposed_m,
               count(*) FILTER (WHERE mapping_status IN ('PROPOSED','IN_REVIEW') AND confidence = 'L') AS proposed_l
          FROM mapping.v_scope_item_offering_decision
        """
    ).fetchone()
    return {"total": total, "limit": limit, "offset": offset, "items": [_with_label(r) for r in rows], "counts": counts}


@router.get("/offering-review/items/{si_id}")
def one_decision(si_id: str, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    d = db.execute(f"SELECT {DECISION_COLUMNS} FROM mapping.v_scope_item_offering_decision d WHERE d.si_id = %s", (si_id,)).fetchone()
    if d is None:
        raise HTTPException(status_code=404, detail={"code": "SCOPE_ITEM_NOT_FOUND", "rule": f"No published Scope Item {si_id}."})
    secondary = db.execute(
        """
        SELECT x.secondary_id, x.gtm_offering_id, o.offering_name, x.capability_id, c.capability_name, x.link_type,
               x.confidence, x.mapping_status::text AS mapping_status, x.origin::text AS origin, x.reviewed_by, x.rationale
          FROM mapping.scope_item_offering_link_secondary x
          JOIN offref.gtm_offering o ON o.gtm_offering_id = x.gtm_offering_id
          LEFT JOIN offref.gtm_offering_capability c ON c.capability_id = x.capability_id
         WHERE x.si_id = %s ORDER BY x.link_type, x.gtm_offering_id, x.capability_id
        """,
        (si_id,),
    ).fetchall()
    rel = current_release_id(db)
    # the catalogue's own derivation, as evidence: what the sub-capability
    # matrix reaches for this item, by its Tab 10 codes
    evidence = db.execute(
        """
        SELECT v.offering_id AS catalogue_offering_id, po.offering_name, v.mapping_basis::text AS basis,
               v.overlap_count, v.item_l2_count, v.alignment_status::text AS alignment_status,
               g.gtm_offering_id
          FROM mapping.v_scope_item_offering v
          JOIN offref.productised_offering po ON po.release_id = v.release_id AND po.offering_id = v.offering_id
          LEFT JOIN offref.gtm_offering g ON g.catalogue_offering_id = v.offering_id
         WHERE v.si_id = %s AND v.release_id = %s
         ORDER BY v.overlap_count DESC, v.offering_id
        """,
        (si_id, rel),
    ).fetchall()
    return {**_with_label(d), "secondary": secondary, "catalogue_evidence": evidence}


# ---------------- decisions ----------------

def _approve_item(db, si_id: str, actor: str, comment: str | None = None) -> dict:
    row = db.execute(
        """
        UPDATE mapping.scope_item_offering_link
           SET mapping_status = 'APPROVED', reviewed_by = %(actor)s, reviewed_at = now(), capability_confirmed = true
         WHERE si_id = %(si)s AND mapping_status::text = ANY(%(decidable)s)
        RETURNING si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, confidence, method
        """,
        {"actor": actor, "si": si_id, "decidable": list(DECIDABLE)},
    ).fetchone()
    if row is None:
        return None
    db.execute(
        """
        UPDATE mapping.scope_item_offering_link_secondary
           SET mapping_status = 'APPROVED', reviewed_by = %s, reviewed_at = now()
         WHERE si_id = %s AND mapping_status::text = ANY(%s)
        """,
        (actor, si_id, list(DECIDABLE)),
    )
    record_audit(db, actor, "OFFERING_LINK_APPROVE", "mapping.scope_item_offering_link", si_id,
                 {k: v for k, v in row.items() if k != "si_id"} | ({"comment": comment} if comment else {}))
    return row


@router.post("/offering-review/items/{si_id}/decision")
def decide(si_id: str, body: Decision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    if body.decision == "APPROVE":
        row = _approve_item(db, si_id, user.user_id, body.comment)
    else:
        row = db.execute(
            """
            UPDATE mapping.scope_item_offering_link
               SET mapping_status = 'REJECTED', reviewed_by = %(actor)s, reviewed_at = now()
             WHERE si_id = %(si)s AND mapping_status::text = ANY(%(decidable)s)
            RETURNING si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id
            """,
            {"actor": user.user_id, "si": si_id, "decidable": list(DECIDABLE)},
        ).fetchone()
        if row is not None:
            db.execute(
                "UPDATE mapping.scope_item_offering_link_secondary SET mapping_status = 'REJECTED', reviewed_by = %s, reviewed_at = now() WHERE si_id = %s AND mapping_status::text = ANY(%s)",
                (user.user_id, si_id, list(DECIDABLE)))
            record_audit(db, user.user_id, "OFFERING_LINK_REJECT", "mapping.scope_item_offering_link", si_id,
                         {k: v for k, v in row.items() if k != "si_id"} | ({"comment": body.comment} if body.comment else {}))
    if row is None:
        current = db.execute("SELECT mapping_status::text AS s FROM mapping.scope_item_offering_link WHERE si_id = %s", (si_id,)).fetchone()
        if current is None:
            raise HTTPException(status_code=404, detail={"code": "NO_OFFERING_DECISION", "rule": f"{si_id} has no offering decision to decide on."})
        raise HTTPException(status_code=409, detail={
            "code": "DECISION_NOT_PENDING", "rule": f"{si_id}'s offering decision is {current['s']}, not awaiting a decision. Replace it with your own (PUT) instead."})
    return one_decision(si_id, db, user)


@router.post("/offering-review/items/{si_id}/confirm")
def confirm(si_id: str, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """A person stands behind an automatic row: reviewed_by becomes the
    person, the capability counts as confirmed. The method stays as written,
    so the history says it was automatic."""
    row = db.execute(
        """
        UPDATE mapping.scope_item_offering_link
           SET reviewed_by = %s, reviewed_at = now(), capability_confirmed = true
         WHERE si_id = %s AND mapping_status = 'APPROVED' AND (reviewed_by = 'autolink' OR NOT capability_confirmed)
        RETURNING si_id, link_status, gtm_offering_id, capability_id, method
        """,
        (user.user_id, si_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={
            "code": "NOTHING_TO_CONFIRM", "rule": f"{si_id} has no automatic or unconfirmed decision to confirm."})
    db.execute(
        "UPDATE mapping.scope_item_offering_link_secondary SET reviewed_by = %s, reviewed_at = now() WHERE si_id = %s AND reviewed_by = 'autolink'",
        (user.user_id, si_id))
    record_audit(db, user.user_id, "OFFERING_LINK_CONFIRM", "mapping.scope_item_offering_link", si_id,
                 {k: v for k, v in row.items() if k != "si_id"})
    return one_decision(si_id, db, user)


@router.put("/offering-review/items/{si_id}")
def replace(si_id: str, body: SmeDecision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The reviewer's decision replaces what stood — reference, automatic or
    an earlier SME's — in place, APPROVED, method SME, with the reason. The
    previous row goes into the audit detail as `before`. The database refuses
    a platform-forbidden offering, and a rule disagreement without
    override_reason, in those words."""
    before = db.execute("SELECT * FROM mapping.scope_item_offering_link WHERE si_id = %s", (si_id,)).fetchone()
    if db.execute("SELECT 1 FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail={"code": "SCOPE_ITEM_NOT_FOUND", "rule": f"No Scope Item {si_id}."})
    version = f"SME@{autolink.reference_version(db)}"
    params = {"si": si_id, "ls": body.link_status, "off": body.gtm_offering_id, "cap": body.capability_id,
              "gap": body.gap_cluster_id, "svc": body.service_type, "conf": body.confidence, "reason": body.reason.strip(),
              "override": (body.override_reason or "").strip() or None, "actor": user.user_id, "ver": version}
    if before is None:
        row = db.execute(
            """
            INSERT INTO mapping.scope_item_offering_link
              (si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, service_type, confidence, method, override_reason,
               mapping_version, rationale, capability_confirmed, mapping_status, origin, proposed_by, reviewed_by, reviewed_at)
            VALUES (%(si)s, %(ls)s, %(off)s, %(cap)s, %(gap)s, %(svc)s, %(conf)s, 'SME', %(override)s, %(ver)s, %(reason)s, true,
                    'APPROVED', 'USER', %(actor)s, %(actor)s, now())
            RETURNING *
            """, params).fetchone()
    else:
        row = db.execute(
            """
            UPDATE mapping.scope_item_offering_link
               SET link_status = %(ls)s, gtm_offering_id = %(off)s, capability_id = %(cap)s, gap_cluster_id = %(gap)s,
                   service_type = %(svc)s, confidence = %(conf)s, method = 'SME', rule_id = NULL, override_reason = %(override)s,
                   mapping_version = %(ver)s, rationale = %(reason)s, capability_confirmed = true,
                   decision_status = 'FINAL',
                   mapping_status = 'APPROVED', origin = 'USER', reviewed_by = %(actor)s, reviewed_at = now()
             WHERE si_id = %(si)s
            RETURNING *
            """, params).fetchone()
    # the secondary rows follow the decision: the kind that fits the new
    # status is approved along with it (a reviewer asked for this item whole),
    # the kind that no longer fits is rejected, never deleted
    autolink.sync_secondary(db, si_id, body.link_status, user.user_id)
    db.execute(
        "UPDATE mapping.scope_item_offering_link_secondary SET mapping_status = 'APPROVED', reviewed_by = %s, reviewed_at = now() WHERE si_id = %s AND mapping_status::text = ANY(%s)",
        (user.user_id, si_id, list(DECIDABLE)))
    detail = {"after": {k: str(v) for k, v in row.items() if k in ("link_status", "gtm_offering_id", "capability_id", "gap_cluster_id", "service_type", "confidence", "rule_id")},
              "reason": body.reason.strip(), "override_reason": params["override"]}
    if before is not None:
        detail["before"] = {k: str(v) for k, v in before.items()
                            if k in ("link_status", "gtm_offering_id", "capability_id", "gap_cluster_id", "service_type", "confidence", "method", "origin", "mapping_status", "reviewed_by")}
    record_audit(db, user.user_id, "OFFERING_LINK_SME", "mapping.scope_item_offering_link", si_id, detail)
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
        SELECT l.si_id FROM mapping.scope_item_offering_link l
          JOIN gsim.scope_item s ON s.si_id = l.si_id
         WHERE l.mapping_status::text = ANY(%(decidable)s) AND l.confidence = ANY(%(bands)s)
           AND (%(ls)s::text IS NULL OR l.link_status = %(ls)s)
           AND (%(platform)s::text IS NULL OR s.platform_name = %(platform)s)
         ORDER BY l.si_id
        """,
        {"decidable": list(DECIDABLE), "bands": bands, "ls": body.link_status, "platform": body.platform},
    ).fetchall()
    approved = [r["si_id"] for r in rows if _approve_item(db, r["si_id"], user.user_id, f"bulk approve {','.join(bands)}") is not None]
    record_audit(db, user.user_id, "OFFERING_LINK_BULK_APPROVE", "mapping.scope_item_offering_link", ",".join(bands),
                 {"confidence": bands, "link_status": body.link_status, "platform": body.platform, "approved": len(approved)})
    return {"approved": len(approved), "si_ids": approved}


@router.post("/offering-review/relink")
def relink(body: Relink, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Re-run the linker on rows a person has NOT stood behind — automatic rows
    still reviewed by 'autolink', and PROPOSED automatic suggestions — after a
    rule or the approved precedent changed. A row a person confirmed or wrote
    is never rewritten. Each changed row says what it was."""
    targets = db.execute(
        """
        SELECT l.si_id, l.link_status, l.gtm_offering_id, l.capability_id, l.gap_cluster_id, l.mapping_status::text AS mapping_status
          FROM mapping.scope_item_offering_link l
         WHERE l.origin = 'AUTOLINK' AND (l.reviewed_by = 'autolink' OR l.mapping_status IN ('PROPOSED','IN_REVIEW'))
           AND (%(ids)s::text[] IS NULL OR l.si_id = ANY(%(ids)s))
         ORDER BY l.si_id
        """,
        {"ids": body.si_ids},
    ).fetchall()
    linker = autolink.AutoLinker.from_db(db)
    changed, unchanged = [], 0
    for t in targets:
        item = db.execute("SELECT platform_name, group_name, template_name, description FROM gsim.scope_item WHERE si_id = %s", (t["si_id"],)).fetchone()
        sg = linker.link(db, item["platform_name"], item["group_name"], item["template_name"], item["description"])
        if sg.status is None:
            continue
        same = (sg.status, sg.offering_id, sg.capability_id, sg.gap_cluster_id) == (t["link_status"], t["gtm_offering_id"], t["capability_id"], t["gap_cluster_id"])
        if same:
            unchanged += 1
            continue
        was = labels.decision_label({"link_status": t["link_status"], "gtm_offering_id": t["gtm_offering_id"], "capability_id": t["capability_id"],
                                     "gap_cluster_id": t["gap_cluster_id"], "mapping_status": "APPROVED"})
        if sg.status == "PRODUCTISED" and not sg.offering_id:
            continue   # productised work no rule routes: the row stays as it is for a person
        # the same write policy as publication (D-B1): a suggestion stays
        # PROPOSED; anything at or above the offering threshold is approved
        # under 'autolink' for a person to confirm
        new_state = "PROPOSED" if sg.action == "REVIEW" else "APPROVED"
        db.execute(
            """
            UPDATE mapping.scope_item_offering_link
               SET link_status = %(ls)s, gtm_offering_id = %(off)s, capability_id = %(cap)s, gap_cluster_id = %(gap)s,
                   confidence = %(conf)s, method = %(method)s, rule_id = NULL,
                   rationale = %(reason)s, capability_confirmed = %(confirmed)s, mapping_status = %(state)s,
                   mapping_version = %(ver)s,
                   reviewed_by = CASE WHEN %(state)s = 'APPROVED' THEN 'autolink' ELSE NULL END,
                   reviewed_at = CASE WHEN %(state)s = 'APPROVED' THEN now() ELSE NULL END
             WHERE si_id = %(si)s
            """,
            {"ls": sg.status, "off": sg.offering_id, "cap": sg.capability_id, "gap": sg.gap_cluster_id,
             "conf": autolink.confidence_band(sg.confidence), "method": sg.action if sg.action != "REVIEW" else "AUTO_LINK",
             "reason": f"{sg.reason}; was: {was}", "confirmed": sg.action != "AUTO_OFFERING_CONFIRM_CAPABILITY",
             "state": new_state, "ver": f"{autolink.LINKER_VERSION}@{autolink.reference_version(db)}", "si": t["si_id"]},
        )
        if sg.status != t["link_status"]:
            autolink.sync_secondary(db, t["si_id"], sg.status, autolink.AUTOLINK_ACTOR, nearest_si_id=sg.nearest_si_id,
                                    mapping_status=new_state, reviewed_by=("autolink" if new_state == "APPROVED" else None))
        changed.append({"si_id": t["si_id"], "was": was, "now": sg.as_dict()})
    record_audit(db, user.user_id, "OFFERING_LINK_RELINK", "mapping.scope_item_offering_link", "unconfirmed",
                 {"considered": len(targets), "changed": [c["si_id"] for c in changed], "unchanged": unchanged})
    return {"considered": len(targets), "changed": changed, "unchanged": unchanged}


# ---------------- reference reads ----------------

@router.get("/offering-review/offerings")
def offerings_for_picker(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The eight offerings with their capabilities, for the SME form's pickers;
    and the gap clusters. Offerings are never typed by hand."""
    offerings = db.execute(
        """
        SELECT o.gtm_offering_id AS offering_id, o.offering_name, o.short_code, o.catalogue_offering_id,
               (SELECT count(DISTINCT si_id) FROM mapping.v_scope_item_offering_link v WHERE v.gtm_offering_id = o.gtm_offering_id) AS item_count,
               (SELECT count(*) FROM mapping.scope_item_offering_link l WHERE l.gtm_offering_id = o.gtm_offering_id AND l.mapping_status IN ('PROPOSED','IN_REVIEW')) AS pending_count,
               (SELECT jsonb_agg(jsonb_build_object('capability_id', k.capability_id, 'capability_name', k.capability_name, 'capability_type', k.capability_type) ORDER BY k.capability_id)
                  FROM offref.gtm_offering_capability k WHERE k.gtm_offering_id = o.gtm_offering_id) AS capabilities
          FROM offref.gtm_offering o ORDER BY o.offering_name
        """
    ).fetchall()
    gaps = db.execute("SELECT gap_cluster_id, candidate_offering, finding, is_active, retired_version FROM mapping.offering_gap_cluster ORDER BY is_active DESC, gap_cluster_id").fetchall()
    guard = db.execute("SELECT platform_name, array_agg(gtm_offering_id ORDER BY gtm_offering_id) AS offering_ids FROM mapping.offering_platform_guard GROUP BY platform_name ORDER BY platform_name").fetchall()
    stack = db.execute("SELECT gsim_platform AS platform_name, array_agg(gtm_offering_id ORDER BY gtm_offering_id) AS offering_ids FROM mapping.v_offering_tech_stack GROUP BY gsim_platform ORDER BY gsim_platform").fetchall()
    types = db.execute("SELECT service_type, definition FROM offref.gtm_service_type ORDER BY service_type").fetchall()
    return {"offerings": offerings, "gap_clusters": gaps, "platform_guard": guard, "tech_stack": stack, "service_types": types}


@router.get("/offering-review/rules")
def routing_rules(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rows = db.execute(
        """
        SELECT r.rule_id, r.priority, r.platform_regex, r.group_regex, r.template_regex, r.gtm_offering_id, o.offering_name,
               r.rationale, r.is_active, r.source_version,
               (SELECT count(*) FROM mapping.scope_item_offering_link l WHERE l.rule_id = r.rule_id) AS decisions_citing
          FROM mapping.offering_routing_rule r JOIN offref.gtm_offering o ON o.gtm_offering_id = r.gtm_offering_id
         ORDER BY r.priority
        """
    ).fetchall()
    return {"rules": rows}


@router.get("/offering-review/route")
def route_preview(platform: str, group: str = "", template: str = "",
                  db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    row = db.execute("SELECT gtm_offering_id, rule_id FROM mapping.route_offering(%s, %s, %s)", (platform, group, template)).fetchone()
    return {"platform": platform, "group": group, "template": template, **row}


def jsonb(value):   # kept for callers that need to store a decision snapshot
    return Jsonb(value)
