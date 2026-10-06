"""The offering mapping's review queues beyond the decision itself (PLAN.md §32.4, §32.5, §33.4).

  GET  /offering-review/rulings                       the four rulings R1–R4: question, options, the rows waiting
  POST /offering-review/rulings/{ruling_id}           decide one ruling: changes ONLY its rows, sets them FINAL
  POST /offering-review/items/{si_id}/revert          an auto-approved row goes back to PROPOSED, with a note
  GET  /offering-review/reference-changes             what a later reference proposed against a reviewed decision
  POST /offering-review/reference-changes/{id}/apply  the reference's row replaces the decision (SME write, audited)
  POST /offering-review/reference-changes/{id}/decline
  GET  /offering-review/companions                    links the companion rules proposed, PROPOSED
  POST /offering-review/secondary/{link_id}/decision  APPROVE or REJECT one non-primary link
  GET  /offering-review/not-estimable                 targets no item delivers (capabilities and data products), and the newly estimable
  GET  /offering-review/service-rules                 the service rules, as data
  POST /offering-review/rules/{rule_id}/active        retire or restore a routing (R…) or service (S…) rule
  GET  /offering-review/disagreement                  where the offering layer's delivery-service list and the
                                                      capability side's SERVICE_ACTIVITY list differ (read only)

Every write is audited under the person's address; the database's own
triggers (0015, 0016) decide what is allowed and errors.py says it in their
words; the two relationship views are checked after every write. Nothing
here promotes a companion proposal: a person approves it. Nothing here writes
mapping.scope_item_classification: the capability side keeps its own list
(v5.5 reverses v5.2's Decision 1).
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles
from ..offering_link import autolink, integrity, resolver
from .offering_review import ENTITY, LINK_COLUMNS, LINK_FROM, _audit_detail

router = APIRouter(tags=["offering-review"])

REVIEWERS = GOVERNED

# The four rulings, as the workbook words them (Pending_Rulings sheet). Each
# option is a decision the Administrator can make for EVERY row of the ruling
# at once; the rows carrying the ruling_id are the only rows touched. R3
# changes offering rows only (v5.5): the capability side's SERVICE_ACTIVITY
# list is reported by the disagreement view, never written from here.
RULINGS = {
    "R1-INTEGRATION": {
        "question": "Keep MuleSoft/API integration builds under FSCP-04 (GTM wording), or track them as an integration-platform gap?",
        "options": {
            "KEEP": "Keep them productised as they stand (FSCP.C04 / SPOG.C06); the rows become FINAL.",
            "GAP": "Treat them as an integration-platform gap: each row becomes a GAP decision on the chosen active cluster (GC-INT unless another is named); the DELIVERS links are removed to the link history.",
        },
    },
    "R2-EXPERIENCE-CLOUD": {
        "question": "Keep generic Experience Cloud site build under DAO-01, or reclassify as setup work and track portal builds as a gap?",
        "options": {
            "KEEP": "Keep them productised under Digital Account Opening & Onboarding (DAO.C01); the rows become FINAL.",
            "ENABLING": "Reclassify as set-up work: each row becomes ENABLING, enabling DAO; the DELIVERS links are removed to the link history.",
            "GAP": "Track portal builds as a gap: each row becomes a GAP decision on the chosen active cluster (gap_cluster_id required).",
        },
    },
    "R3-GTM-SOLD-SERVICE": {
        "question": "Keep these service-type activities productised because the GTM doc sells them, or treat them as delivery services?",
        "options": {
            "KEEP": "Keep them productised; the rows become FINAL. The capability side's own SERVICE_ACTIVITY list is not touched: where the two lists still differ, the disagreement view reports it.",
            "RECLASSIFY": "Treat them as delivery services: each row becomes DELIVERY_SERVICE with the type its service rules give it (service_type names the fallback). Offering rows only; the capability side is reported, never written.",
        },
    },
    "R4-GTM-OVERLAP-PRIMARY": {
        "question": "Both offerings stay linked. Which is PRIMARY: the domain offering (current) or the Data Modernization / Contact Center alternative?",
        "options": {
            "KEEP": "The domain offering stays primary; the rows become FINAL. Membership is unchanged either way.",
            "SWAP": "The Data Modernization / Contact Center alternative becomes primary and the domain offering becomes a secondary DELIVERS link. Both links stay; attribution default and sort order change, membership does not. Where the platform guard does not allow the alternative as a primary offering for the item's Platform, that row is kept as it stands and the answer says so.",
        },
    },
}
ALTERNATIVES_R4 = ("OFF-DMOD", "OFF-CCM")


class RulingDecision(BaseModel):
    decision: str = Field(min_length=1)
    note: str = Field(min_length=1)
    gap_cluster_id: str | None = None
    service_type: str | None = None


class Note(BaseModel):
    note: str = Field(min_length=1)


class OptionalNote(BaseModel):
    note: str | None = None


class SecondaryDecision(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT)$")
    comment: str | None = None


class RuleActive(BaseModel):
    is_active: bool
    reason: str = Field(min_length=1)


def _actor(db, actor: str, reason: str) -> None:
    integrity.actor(db, actor, reason)


# ---------------- rulings ----------------

def _ruling_rows(db, ruling_id: str) -> list[dict]:
    return db.execute(
        """
        SELECT d.si_id, d.template_name, d.platform_name, d.group_name, d.link_status, d.offering_id, d.offering_id AS gtm_offering_id, d.offering_name,
               d.data_product_offering_id, d.data_product_offering_name,
               d.capability_id, d.capability_name, d.service_type, d.confidence, d.mapping_status, d.rationale, d.sme_check,
               d.delivers_offering_ids, d.detected_service_type,
               (SELECT jsonb_agg(jsonb_build_object('link_id', x.link_id, 'secondary_id', x.link_id, 'offering_id', x.offering_id, 'gtm_offering_id', x.offering_id,
                                                    'offering_name', o.offering_name, 'sub_offering_id', x.sub_offering_id, 'capability_id', x.capability_id,
                                                    'capability_name', k.capability_name, 'link_type', x.link_type,
                                                    'mapping_status', x.mapping_status) ORDER BY x.offering_id)
                  FROM offering.scope_item_link x
                  JOIN offering.offering o ON o.offering_id = x.offering_id
                  LEFT JOIN offering.offering_capability k ON k.capability_id = x.capability_id
                 WHERE x.si_id = d.si_id AND NOT x.is_primary AND x.mapping_status <> 'REJECTED') AS secondary,
               (SELECT c.classification FROM mapping.scope_item_classification c
                 WHERE c.si_id = d.si_id AND c.domain = 'CAPABILITY' AND c.mapping_status <> 'REJECTED') AS capability_classification
          FROM offering.v_scope_item_offering_decision d
         WHERE d.decision_status = 'PENDING_RULING' AND d.ruling_id = %s
         ORDER BY d.si_id
        """,
        (ruling_id,),
    ).fetchall()


@router.get("/offering-review/rulings")
def list_rulings(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The rulings the reference left to the business (D-M1): each with its
    question as the workbook words it, the options, and the rows waiting."""
    out = []
    decided = {r["ruling_id"]: r for r in db.execute(
        """SELECT entity_id AS ruling_id, max(occurred_at) AS decided_at, max(actor) AS decided_by,
                  max(detail->>'decision') AS decision, sum((detail->>'rows')::int) AS rows_final
             FROM audit.audit_event WHERE action = 'OFFERING_RULING_APPLIED' GROUP BY 1"""
    ).fetchall()}
    for rid, spec in RULINGS.items():
        rows = _ruling_rows(db, rid)
        out.append({"ruling_id": rid, "question": spec["question"], "options": spec["options"],
                    "pending": len(rows), "rows": rows,
                    "decided": decided.get(rid) is not None and not rows,
                    "decision": (decided.get(rid) or {}).get("decision"), "decided_by": (decided.get(rid) or {}).get("decided_by"),
                    "decided_at": (decided.get(rid) or {}).get("decided_at"), "rows_final": (decided.get(rid) or {}).get("rows_final") or 0})
    return {"rulings": out, "pending_rows": sum(r["pending"] for r in out),
            "pending_rulings": sum(1 for r in out if r["pending"])}


def _service_type_for(db, row: dict, fallback: str | None) -> str | None:
    """The type the service rules give an item once the GTM-sold exception is
    set aside: the first active non-exception rule that matches, else the
    caller's fallback."""
    hit = db.execute(
        """
        SELECT r.service_type FROM offering.service_rule r
         WHERE r.is_active AND r.service_type <> 'PRODUCTISED_SERVICE'
           AND (r.platform_regex IS NULL OR %(p)s ~ r.platform_regex)
           AND (r.group_regex IS NULL OR %(g)s ~* r.group_regex)
           AND (r.template_regex IS NULL OR %(t)s ~* r.template_regex)
           AND (r.exclude_regex IS NULL OR NOT (%(t)s ~* r.exclude_regex))
         ORDER BY r.priority LIMIT 1
        """,
        {"p": row["platform_name"], "g": row["group_name"], "t": row["template_name"]},
    ).fetchone()
    return hit["service_type"] if hit else fallback


RETURNING = "RETURNING si_id, status AS link_status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type"


def _finalise(db, si_id: str, actor: str, note: str, change: dict | None, ruling_id: str) -> dict:
    """Write one ruled row. `change` is None for KEEP (the decision stands, the
    row becomes FINAL); otherwise the decision becomes the person's (method
    SME, origin USER, APPROVED under their name) with the ruling in its words.
    A FINAL row names no ruling (0015 CHECK): which ruling decided it is on
    sme_check and in the audit ledger. The primary link follows by trigger."""
    if change is None:
        return db.execute(
            f"""
            UPDATE offering.scope_item_mapping
               SET decision_status = 'FINAL', ruling_id = NULL, sme_check = 'ruling ' || %(rid)s || ' KEEP: ' || %(note)s
             WHERE si_id = %(si)s AND ruling_id = %(rid)s AND decision_status = 'PENDING_RULING'
            {RETURNING}
            """,  # noqa: S608
            {"note": note, "si": si_id, "rid": ruling_id},
        ).fetchone()
    return db.execute(
        f"""
        UPDATE offering.scope_item_mapping
           SET status = %(ls)s, offering_id = %(off)s, sub_offering_id = %(dp)s, capability_id = %(cap)s, gap_cluster_id = %(gap)s,
               service_type = %(svc)s, method = 'SME', rule_id = NULL, override_reason = %(override)s,
               rationale = rationale || ' | ruling ' || %(rid)s || ': ' || %(note)s,
               decision_status = 'FINAL', ruling_id = NULL, sme_check = 'ruling ' || %(rid)s || ' ' || %(dec)s || ': ' || %(note)s,
               capability_confirmed = true,
               mapping_status = 'APPROVED', origin = 'USER', reviewed_by = %(actor)s, reviewed_at = now(),
               mapping_version = %(ver)s
         WHERE si_id = %(si)s AND ruling_id = %(rid)s AND decision_status = 'PENDING_RULING'
        {RETURNING}
        """,  # noqa: S608
        {"ls": change["link_status"], "off": change.get("offering_id"), "dp": change.get("sub_offering_id"), "cap": change.get("capability_id"),
         "gap": change.get("gap_cluster_id"), "svc": change.get("service_type"),
         "override": change.get("override_reason"), "rid": ruling_id, "dec": change.get("decision", ""), "note": note, "actor": actor,
         "ver": f"SME@{autolink.reference_version(db)}", "si": si_id},
    ).fetchone()


@router.post("/offering-review/rulings/{ruling_id}")
def apply_ruling(ruling_id: str, body: RulingDecision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Decide one ruling for every row still carrying it. Only those rows
    change; each is audited on its own (OFFERING_LINK_RULED) and the ruling
    once (OFFERING_RULING_APPLIED). Lines in editable revisions of a changed
    item are re-resolved; frozen revisions keep theirs. The database refuses a
    result that breaks a rule, in the rule's words, and nothing is written."""
    spec = RULINGS.get(ruling_id)
    if spec is None:
        raise HTTPException(status_code=404, detail={"code": "UNKNOWN_RULING", "rule": f"No ruling {ruling_id}. The rulings are {', '.join(RULINGS)}."})
    decision = body.decision.upper()
    if decision not in spec["options"]:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_RULING_OPTION",
                                                     "rule": f"{ruling_id} is decided as one of {', '.join(spec['options'])}."})
    rows = _ruling_rows(db, ruling_id)
    if not rows:
        raise HTTPException(status_code=409, detail={"code": "RULING_ALREADY_DECIDED", "rule": f"No row is waiting on {ruling_id}; it was decided already."})
    note = body.note.strip()
    actor = user.user_id
    _actor(db, actor, f"ruling {ruling_id} {decision}: {note}")
    gap = body.gap_cluster_id
    if decision == "GAP":
        gap = gap or ("GC-INT" if ruling_id == "R1-INTEGRATION" else None)
        if not gap:
            raise HTTPException(status_code=422, detail={"code": "GAP_CLUSTER_REQUIRED", "rule": "A GAP ruling names the active gap cluster the items fall under."})
        active = db.execute("SELECT 1 FROM offering.gap_cluster WHERE gap_cluster_id = %s AND is_active", (gap,)).fetchone()
        if active is None:
            raise HTTPException(status_code=422, detail={"code": "GAP_CLUSTER_RETIRED", "rule": f"Gap cluster {gap} is not an active cluster; a new gap decision names an active one."})
    if decision == "RECLASSIFY":
        missing = [r["si_id"] for r in rows if _service_type_for(db, r, body.service_type) is None]
        if missing:
            raise HTTPException(status_code=422, detail={
                "code": "SERVICE_TYPE_REQUIRED",
                "rule": f"No service rule names a type for {', '.join(missing)} once the GTM-sold exception is set aside; pass service_type as the fallback."})
        if body.service_type and db.execute("SELECT 1 FROM offering.service_type WHERE service_type = %s", (body.service_type,)).fetchone() is None:
            raise HTTPException(status_code=422, detail={"code": "UNKNOWN_SERVICE_TYPE", "rule": f"{body.service_type} is not one of the eight service types."})

    changed, kept, kept_by_guard = [], [], []
    version = f"SME@{autolink.reference_version(db)}"
    for r in rows:
        before = {k: r[k] for k in ("link_status", "offering_id", "data_product_offering_id", "capability_id", "service_type", "mapping_status")}
        change = None
        if decision == "KEEP":
            pass
        elif decision == "GAP":
            change = {"link_status": "GAP", "gap_cluster_id": gap}
        elif decision == "ENABLING":
            change = {"link_status": "ENABLING"}
        elif decision == "RECLASSIFY":
            change = {"link_status": "DELIVERY_SERVICE", "service_type": _service_type_for(db, r, body.service_type)}
        elif decision == "SWAP":
            alt = next((x for x in (r["secondary"] or []) if x["link_type"] == "DELIVERS" and x["offering_id"] in ALTERNATIVES_R4), None)
            if alt is None:
                raise HTTPException(status_code=409, detail={
                    "code": "NO_ALTERNATIVE_LINK", "rule": f"{r['si_id']} has no Data Modernization or Contact Center DELIVERS link to make primary."})
            # the platform guard (derived from the routing rules, 0016) decides what may be a PRIMARY
            # offering for the item's Platform; a secondary link needs only the stack. Where the
            # guard does not allow the alternative as primary, the row is kept and says so.
            allowed = db.execute("SELECT offering.platform_allowed(%s, %s) AS ok", (r["platform_name"], alt["offering_id"])).fetchone()["ok"]
            if not allowed:
                kept_by_guard.append({"si_id": r["si_id"], "platform": r["platform_name"], "alternative": alt["offering_id"],
                                      "why": f"{alt['offering_id']} is not allowed as a primary offering for platform {r['platform_name']}; both links stay, the domain offering stays primary"})
            else:
                change = {"link_status": "PRODUCTISED", "offering_id": alt["offering_id"], "sub_offering_id": alt["sub_offering_id"],
                          "capability_id": alt["capability_id"], "override_reason": f"ruling {ruling_id}: {note}", "swap_with": alt}
                # both links stay: the old primary is re-labelled BEFORE the decision moves, so the
                # database keeps it as the secondary DELIVERS link instead of removing it to history
                db.execute(
                    """UPDATE offering.scope_item_link
                          SET rationale = 'was primary until ruling ' || %s || ': ' || %s, reviewed_by = %s, reviewed_at = now()
                        WHERE si_id = %s AND is_primary""",
                    (ruling_id, note, actor, r["si_id"]))
        if change is not None:
            change["decision"] = decision
        row = _finalise(db, r["si_id"], actor, note, change, ruling_id)
        if change is None:
            kept.append(r["si_id"])
        else:
            if change["link_status"] == "ENABLING" and before["offering_id"]:
                # set-up work for the offering the row was productised under (R2: Digital Account Opening)
                db.execute(
                    """INSERT INTO offering.scope_item_link
                         (si_id, offering_id, link_type, confidence, is_primary, mapping_version, mapping_status, origin, proposed_by, reviewed_by, reviewed_at, rationale)
                       VALUES (%s, %s, 'ENABLES', 'H', false, %s, 'APPROVED', 'USER', %s, %s, now(), %s)
                       ON CONFLICT (si_id, offering_id, COALESCE(sub_offering_id, ''), COALESCE(capability_id, ''), link_type) DO UPDATE
                         SET mapping_status = 'APPROVED', reviewed_by = EXCLUDED.reviewed_by, reviewed_at = now()""",
                    (r["si_id"], before["offering_id"], version, actor, actor, f"ruling {ruling_id}"))
            resolver.resolve_editable_revisions_for_item(db, r["si_id"])
            changed.append(r["si_id"])
        record_audit(db, actor, "OFFERING_LINK_RULED", ENTITY, r["si_id"],
                     {"ruling_id": ruling_id, "decision": decision, "note": note, "before": before,
                      "after": {k: row[k] for k in ("link_status", "offering_id", "sub_offering_id", "capability_id", "gap_cluster_id", "service_type")}})

    record_audit(db, actor, "OFFERING_RULING_APPLIED", ENTITY, ruling_id,
                 {"decision": decision, "note": note, "rows": len(rows), "changed": changed, "kept": kept, "kept_by_guard": kept_by_guard,
                  "gap_cluster_id": gap if decision == "GAP" else None})
    integrity.assert_clean(db, None, f"ruling {ruling_id}")
    return {"ruling_id": ruling_id, "decision": decision, "rows": len(rows), "changed": changed, "kept": kept,
            "kept_by_guard": kept_by_guard, "classification_changes": []}


# ---------------- the auto-approved queue: revert ----------------

@router.post("/offering-review/items/{si_id}/revert")
def revert(si_id: str, body: Note, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """An automatic decision a person does NOT stand behind goes back to
    PROPOSED — off every rail — with the person's note on the row. The
    linker's suggestion stays on it for the reviewer who replaces it."""
    _actor(db, user.user_id, f"reverted an automatic decision: {body.note.strip()}")
    row = db.execute(
        """
        UPDATE offering.scope_item_mapping
           SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL,
               rationale = coalesce(rationale, '') || ' | reverted by ' || %(actor)s || ': ' || %(note)s
         WHERE si_id = %(si)s AND mapping_status = 'APPROVED' AND reviewed_by = 'autolink'
        RETURNING si_id, status AS link_status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type, method
        """,
        {"actor": user.user_id, "note": body.note.strip(), "si": si_id},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={"code": "NOTHING_TO_REVERT", "rule": f"{si_id} has no automatic decision awaiting confirmation."})
    db.execute(
        "UPDATE offering.scope_item_link SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL WHERE si_id = %s AND NOT is_primary AND reviewed_by = 'autolink'",
        (si_id,))
    resolver.resolve_editable_revisions_for_item(db, si_id)
    record_audit(db, user.user_id, "OFFERING_LINK_REVERT", ENTITY, si_id, _audit_detail(row) | {"note": body.note.strip()})
    integrity.assert_clean(db, si_id, "reverting this decision")
    return {"si_id": si_id, "mapping_status": "PROPOSED", **{k: v for k, v in row.items() if k != "si_id"}}


# ---------------- the sync ledger ----------------

LEDGER_COLUMNS = """
  c.change_id, c.si_id, s.template_name, s.platform_name, s.group_name, c.source_version, c.field_changes,
  c.previous, c.proposed, c.status, c.created_at, c.decided_by, c.decided_at, c.note
"""


@router.get("/offering-review/reference-changes")
def list_reference_changes(status: str = "PENDING", db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """A later version of the reference disagreed with a decision a person had
    approved or touched (D-M4): the proposal waits here; the decision stands."""
    if status not in ("PENDING", "APPLIED", "DECLINED", "SUPERSEDED", "ALL"):
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_STATE", "rule": "status is PENDING, APPLIED, DECLINED, SUPERSEDED or ALL."})
    rows = db.execute(
        f"""SELECT {LEDGER_COLUMNS} FROM offering.reference_change c JOIN gsim.scope_item s ON s.si_id = c.si_id
             WHERE (%(st)s = 'ALL' OR c.status = %(st)s) ORDER BY c.status = 'PENDING' DESC, c.created_at DESC, c.change_id DESC""",  # noqa: S608
        {"st": status}).fetchall()
    return {"changes": rows, "pending": sum(1 for r in rows if r["status"] == "PENDING")}


def _ledger_row(db, change_id: int) -> dict:
    row = db.execute(f"SELECT {LEDGER_COLUMNS} FROM offering.reference_change c JOIN gsim.scope_item s ON s.si_id = c.si_id WHERE c.change_id = %s",  # noqa: S608
                     (change_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "NO_SUCH_CHANGE", "rule": f"No reference change {change_id}."})
    if row["status"] != "PENDING":
        raise HTTPException(status_code=409, detail={"code": "CHANGE_NOT_PENDING", "rule": f"Reference change {change_id} is {row['status']}, not pending."})
    return row


@router.post("/offering-review/reference-changes/{change_id}/apply")
def apply_reference_change(change_id: int, body: OptionalNote, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """The reference's row replaces the decision — the SME-replace write,
    trigger-checked, audited OFFERING_LINK_REFERENCE_APPLIED — and the item's
    lines in editable revisions are re-resolved; frozen ones keep theirs."""
    c = _ledger_row(db, change_id)
    p = c["proposed"]
    before = db.execute("SELECT * FROM offering.scope_item_mapping WHERE si_id = %s", (c["si_id"],)).fetchone()
    note = (body.note or "").strip() or None
    _actor(db, user.user_id, f"reference change {change_id} ({c['source_version']}) applied")
    status = p.get("status") or p.get("link_status")
    row = db.execute(
        f"""
        UPDATE offering.scope_item_mapping
           SET status = %(ls)s, offering_id = %(off)s, sub_offering_id = %(dp)s, capability_id = %(cap)s, gap_cluster_id = %(gap)s,
               service_type = %(svc)s, confidence = %(conf)s, method = 'SME', rule_id = NULL, override_reason = NULL,
               mapping_version = %(ver)s, rationale = %(reason)s, capability_confirmed = true,
               decision_status = %(dec)s, ruling_id = %(rid)s,
               mapping_status = 'APPROVED', origin = 'USER', reviewed_by = %(actor)s, reviewed_at = now()
         WHERE si_id = %(si)s
        {RETURNING}
        """,  # noqa: S608
        {"ls": status, "off": p.get("offering_id") or p.get("gtm_offering_id"), "dp": p.get("sub_offering_id"), "cap": p.get("capability_id"),
         "gap": p.get("gap_cluster_id"), "svc": p.get("service_type"), "conf": p.get("confidence") or "M", "ver": f"SME@{c['source_version']}",
         "reason": (p.get("rationale") or f"reference {c['source_version']} applied") + (f" | {note}" if note else ""),
         "dec": p.get("decision_status") or "FINAL", "rid": p.get("ruling_id"), "actor": user.user_id, "si": c["si_id"]},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={"code": "NO_OFFERING_DECISION", "rule": f"{c['si_id']} has no decision row to replace."})
    db.execute(
        "UPDATE offering.scope_item_link SET mapping_status = 'APPROVED', reviewed_by = %s, reviewed_at = now() WHERE si_id = %s AND NOT is_primary AND mapping_status IN ('PROPOSED','IN_REVIEW') AND origin = 'REFERENCE'",
        (user.user_id, c["si_id"]))
    n = resolver.resolve_editable_revisions_for_item(db, c["si_id"])
    db.execute("UPDATE offering.reference_change SET status = 'APPLIED', decided_by = %s, decided_at = now(), note = %s WHERE change_id = %s",
               (user.user_id, note, change_id))
    record_audit(db, user.user_id, "OFFERING_LINK_REFERENCE_APPLIED", ENTITY, c["si_id"],
                 {"change_id": change_id, "source_version": c["source_version"], "field_changes": c["field_changes"],
                  "before": _audit_detail(before), "after": _audit_detail(row), "lines_re_resolved": n, "note": note})
    integrity.assert_clean(db, c["si_id"], "applying this reference change")
    return {"change_id": change_id, "si_id": c["si_id"], "status": "APPLIED", "lines_re_resolved": n}


@router.post("/offering-review/reference-changes/{change_id}/decline")
def decline_reference_change(change_id: int, body: Note, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    c = _ledger_row(db, change_id)
    db.execute("UPDATE offering.reference_change SET status = 'DECLINED', decided_by = %s, decided_at = now(), note = %s WHERE change_id = %s",
               (user.user_id, body.note.strip(), change_id))
    record_audit(db, user.user_id, "OFFERING_LINK_REFERENCE_DECLINED", ENTITY, c["si_id"],
                 {"change_id": change_id, "source_version": c["source_version"], "field_changes": c["field_changes"], "note": body.note.strip()})
    return {"change_id": change_id, "si_id": c["si_id"], "status": "DECLINED"}


# ---------------- companion proposals and the other links ----------------

@router.get("/offering-review/companions")
def list_companions(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Links the companion rules proposed for new items (AC-M11): PROPOSED,
    origin AUTOLINK, waiting for a person. Approving one makes the item a
    member of that offering (or data product); the database checks the stack."""
    rows = db.execute(
        f"""
        SELECT {LINK_COLUMNS}, s.template_name, s.platform_name, s.group_name,
               m.status AS primary_status, m.offering_id AS primary_offering_id, m.sub_offering_id AS primary_data_product_offering_id,
               m.capability_id AS primary_capability_id
          {LINK_FROM}
          JOIN gsim.scope_item s ON s.si_id = l.si_id
          LEFT JOIN offering.scope_item_mapping m ON m.si_id = l.si_id
         WHERE l.mapping_status = 'PROPOSED' AND l.origin = 'AUTOLINK' AND NOT l.is_primary
         ORDER BY l.proposed_at DESC, l.si_id, l.offering_id
        """  # noqa: S608
    ).fetchall()
    return {"proposals": rows, "pending": len(rows)}


@router.post("/offering-review/secondary/{link_id}/decision")
def decide_secondary(link_id: int, body: SecondaryDecision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    status = "APPROVED" if body.decision == "APPROVE" else "REJECTED"
    _actor(db, user.user_id, f"link {body.decision.lower()}d" + (f": {body.comment}" if body.comment else ""))
    row = db.execute(
        """
        UPDATE offering.scope_item_link
           SET mapping_status = %s, reviewed_by = %s, reviewed_at = now()
         WHERE link_id = %s AND NOT is_primary AND mapping_status IN ('PROPOSED','IN_REVIEW')
        RETURNING link_id, link_id AS secondary_id, si_id, offering_id, offering_id AS gtm_offering_id, sub_offering_id, capability_id, link_type, origin
        """,
        (status, user.user_id, link_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={"code": "SECONDARY_NOT_PENDING", "rule": f"Link {link_id} is not a non-primary link awaiting a decision."})
    resolver.resolve_editable_revisions_for_item(db, row["si_id"])
    record_audit(db, user.user_id, f"OFFERING_SECONDARY_{body.decision}", "offering.scope_item_link", str(link_id),
                 {k: v for k, v in row.items() if k not in ("link_id", "secondary_id")} | ({"comment": body.comment} if body.comment else {}))
    integrity.assert_clean(db, row["si_id"], "this link decision")
    return {**row, "mapping_status": status}


# ---------------- not estimable ----------------

@router.get("/offering-review/not-estimable")
def not_estimable(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Targets no Scope Item delivers — capabilities of the seven offerings
    and data products of Data Modernization — derived from the links, never
    stored (0015 v_not_estimable: 10 + 13 in v5.5), and the ones whose first
    approved link is under thirty days old."""
    rows = db.execute(
        """SELECT n.target_id, n.target_type, n.offering_id, n.offering_id AS gtm_offering_id, o.offering_name, n.target_name,
                  CASE WHEN n.target_type = 'CAPABILITY' THEN n.target_id END AS capability_id,
                  CASE WHEN n.target_type = 'DATA_PRODUCT_OFFERING' THEN n.target_id END AS data_product_offering_id
             FROM offering.v_not_estimable n JOIN offering.offering o ON o.offering_id = n.offering_id
            ORDER BY n.offering_id, n.target_type, n.target_id""").fetchall()
    newly = db.execute("SELECT * FROM offering.v_newly_estimable ORDER BY first_approved_at DESC").fetchall()
    total = db.execute("SELECT count(*) AS n FROM offering.v_target").fetchone()["n"]
    return {"not_estimable": rows, "count": len(rows),
            "capabilities_not_estimable": sum(1 for r in rows if r["target_type"] == "CAPABILITY"),
            "data_products_not_estimable": sum(1 for r in rows if r["target_type"] == "DATA_PRODUCT_OFFERING"),
            "targets": total, "capabilities": total, "newly_estimable": newly}


# ---------------- the rules ----------------

@router.get("/offering-review/service-rules")
def service_rules(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rows = db.execute(
        """
        SELECT r.rule_id, r.priority, r.platform_regex, r.group_regex, r.template_regex, r.exclude_regex, r.service_type,
               t.definition AS service_type_definition, r.rationale, r.is_active, r.source_version,
               (SELECT count(*) FROM offering.scope_item_mapping m WHERE m.status = 'DELIVERY_SERVICE' AND m.service_type = r.service_type) AS decisions_of_type
          FROM offering.service_rule r LEFT JOIN offering.service_type t ON t.service_type = r.service_type
         ORDER BY r.priority
        """
    ).fetchall()
    types = db.execute("SELECT service_type, definition FROM offering.service_type ORDER BY service_type").fetchall()
    gate = db.execute("SELECT * FROM offering.rules_reproduce_reference()").fetchone()
    return {"rules": rows, "service_types": types, "reference_gate": gate}


@router.post("/offering-review/rules/{rule_id}/active")
def set_rule_active(rule_id: str, body: RuleActive, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Retire or restore one rule — a routing rule (R…) or a service rule
    (S…). The database refuses the change when the active rules would no
    longer reproduce the reference (AC-M09), in those words."""
    _actor(db, user.user_id, f"rule {rule_id} {'restored' if body.is_active else 'retired'}: {body.reason.strip()}")
    table = "offering.routing_rule" if rule_id.startswith("R") else "offering.service_rule" if rule_id.startswith("S") else None
    if table is None:
        raise HTTPException(status_code=404, detail={"code": "UNKNOWN_RULE", "rule": f"{rule_id} is neither a routing rule (R…) nor a service rule (S…)."})
    row = db.execute(f"UPDATE {table} SET is_active = %s WHERE rule_id = %s RETURNING rule_id, is_active", (body.is_active, rule_id)).fetchone()  # noqa: S608
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "UNKNOWN_RULE", "rule": f"No rule {rule_id}."})
    record_audit(db, user.user_id, "OFFERING_RULE_ACTIVE", table, rule_id, {"is_active": body.is_active, "reason": body.reason.strip()})
    return {**row, "reference_gate": db.execute("SELECT * FROM offering.rules_reproduce_reference()").fetchone()}


# ---------------- the two lists for delivery services (v5.5: reported, never aligned by code) ----------------

@router.get("/offering-review/disagreement")
def disagreement(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Where the offering layer's own delivery-service list (status
    DELIVERY_SERVICE) and the capability side's SERVICE_ACTIVITY classification
    differ (0015 v_delivery_service_disagreement, read only): 12 offering-only
    and 4 capability-only rows in v5.5. Each side is decided on its own screen;
    nothing here writes either."""
    rows = db.execute(
        """
        SELECT v.si_id, s.template_name, s.platform_name, s.group_name,
               v.offering_side_delivery_service, v.capability_side_service_activity, v.capability_side_status,
               m.service_type, m.mapping_status AS offering_side_status, m.status AS link_status, m.offering_id, m.offering_id AS gtm_offering_id,
               m.ruling_id, m.decision_status
          FROM offering.v_delivery_service_disagreement v
          JOIN gsim.scope_item s ON s.si_id = v.si_id
          LEFT JOIN offering.scope_item_mapping m ON m.si_id = v.si_id
         ORDER BY v.offering_side_delivery_service DESC, v.si_id
        """
    ).fetchall()
    return {"rows": rows,
            "offering_only": [r for r in rows if r["offering_side_delivery_service"] and not r["capability_side_service_activity"]],
            "capability_only": [r for r in rows if r["capability_side_service_activity"] and not r["offering_side_delivery_service"]],
            "count": len(rows),
            "note": "The offering layer keeps its own list of delivery services; the capability side keeps its SERVICE_ACTIVITY list. "
                    "Neither is written from the other: an Administrator decides each on its own review screen."}
