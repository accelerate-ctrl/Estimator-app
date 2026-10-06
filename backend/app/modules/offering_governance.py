"""The v5.2 offering mapping's review queues beyond the decision itself (PLAN.md §32.4, §32.5).

  GET  /offering-review/rulings                       the four rulings R1–R4: question, options, the rows waiting
  POST /offering-review/rulings/{ruling_id}           decide one ruling: changes ONLY its rows, sets them FINAL
  POST /offering-review/items/{si_id}/revert          an auto-approved row goes back to PROPOSED, with a note
  GET  /offering-review/reference-changes             what a later reference proposed against a reviewed decision
  POST /offering-review/reference-changes/{id}/apply  the reference's row replaces the decision (SME write, audited)
  POST /offering-review/reference-changes/{id}/decline
  GET  /offering-review/companions                    secondary links the companion rules proposed, PROPOSED
  POST /offering-review/secondary/{id}/decision       APPROVE or REJECT one secondary link
  GET  /offering-review/not-estimable                 capabilities no approved item reaches, and the newly estimable
  GET  /offering-review/service-rules                 the service rules, as data
  POST /offering-review/rules/{rule_id}/active        retire or restore a routing (R…) or service (S…) rule
  GET  /offering-review/alignment                     delivery services with no capability classification
  POST /offering-review/alignment/propose             propose SERVICE_ACTIVITY for them (one list, D-M5)

Every write is audited under the person's address; the database's own
triggers (0016, 0019) decide what is allowed and errors.py says it in their
words. Nothing here promotes a companion proposal: a person approves it.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles
from ..offering_link import autolink, resolver

router = APIRouter(tags=["offering-review"])

REVIEWERS = GOVERNED

# The four rulings, as the workbook words them (Pending_Rulings sheet, v5.2).
# Each option is a decision the Administrator can make for EVERY row of the
# ruling at once; the rows carrying the ruling_id are the only rows touched.
RULINGS = {
    "R1-INTEGRATION": {
        "question": "Keep MuleSoft/API integration builds under FSCP-04 (GTM wording), or track them as an integration-platform gap?",
        "options": {
            "KEEP": "Keep them productised as they stand (FSCP.C04 / SPOG.C06); the rows become FINAL.",
            "GAP": "Treat them as an integration-platform gap: each row becomes a GAP decision on the chosen active cluster (GC-INT unless another is named); the DELIVERS links are retired, never deleted.",
        },
    },
    "R2-EXPERIENCE-CLOUD": {
        "question": "Keep generic Experience Cloud site build under DAO-01, or reclassify as setup work and track portal builds as a gap?",
        "options": {
            "KEEP": "Keep them productised under Digital Account Opening & Onboarding (DAO.C01); the rows become FINAL.",
            "ENABLING": "Reclassify as set-up work: each row becomes ENABLING, enabling DAO; the DELIVERS links are retired, never deleted.",
            "GAP": "Track portal builds as a gap: each row becomes a GAP decision on the chosen active cluster (gap_cluster_id required).",
        },
    },
    "R3-GTM-SOLD-SERVICE": {
        "question": "Keep these service-type activities productised because the GTM doc sells them, or treat them as delivery services?",
        "options": {
            "KEEP": "Keep them productised; the capability side follows: the SERVICE_ACTIVITY classifications these items carry are rejected (never deleted), so both rails say one thing (PLAN.md §32.2).",
            "RECLASSIFY": "Treat them as delivery services: each row becomes DELIVERY_SERVICE with the type its service rules give it (service_type names the fallback); an item with no capability classification gains a PROPOSED SERVICE_ACTIVITY.",
        },
    },
    "R4-GTM-OVERLAP-PRIMARY": {
        "question": "Both offerings stay linked. Which is PRIMARY: the domain offering (current) or the Data Modernization / Contact Center alternative?",
        "options": {
            "KEEP": "The domain offering stays primary; the rows become FINAL. Membership is unchanged either way.",
            "SWAP": "The Data Modernization / Contact Center alternative becomes primary and the domain offering becomes the secondary DELIVERS link. Both links stay; attribution default and sort order change, membership does not. Where the platform guard does not allow the alternative as a primary offering for the item's Platform, that row is kept as it stands and the answer says so.",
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


# ---------------- rulings ----------------

def _ruling_rows(db, ruling_id: str) -> list[dict]:
    return db.execute(
        """
        SELECT d.si_id, d.template_name, d.platform_name, d.group_name, d.link_status, d.gtm_offering_id, d.offering_name,
               d.capability_id, d.capability_name, d.service_type, d.confidence, d.mapping_status, d.rationale, d.sme_check,
               d.delivers_offering_ids, d.detected_service_type,
               (SELECT jsonb_agg(jsonb_build_object('secondary_id', x.secondary_id, 'gtm_offering_id', x.gtm_offering_id,
                                                    'offering_name', o.offering_name, 'capability_id', x.capability_id,
                                                    'capability_name', k.capability_name, 'link_type', x.link_type,
                                                    'mapping_status', x.mapping_status::text) ORDER BY x.gtm_offering_id)
                  FROM mapping.scope_item_offering_link_secondary x
                  JOIN offref.gtm_offering o ON o.gtm_offering_id = x.gtm_offering_id
                  LEFT JOIN offref.gtm_offering_capability k ON k.capability_id = x.capability_id
                 WHERE x.si_id = d.si_id AND x.mapping_status <> 'REJECTED') AS secondary,
               (SELECT c.classification FROM mapping.scope_item_classification c
                 WHERE c.si_id = d.si_id AND c.domain = 'CAPABILITY' AND c.mapping_status <> 'REJECTED') AS capability_classification
          FROM mapping.v_scope_item_offering_decision d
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
        SELECT r.service_type FROM mapping.offering_service_rule r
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


def _finalise(db, si_id: str, actor: str, note: str, change: dict | None, ruling_id: str) -> dict:
    """Write one ruled row. `change` is None for KEEP (the decision stands, the
    row becomes FINAL); otherwise the decision becomes the person's (method
    SME, origin USER, APPROVED under their name) with the ruling in its words.
    A FINAL row names no ruling (offering_link_ruling_shape): which ruling
    decided it is on sme_check and in the audit ledger."""
    if change is None:
        row = db.execute(
            """
            UPDATE mapping.scope_item_offering_link
               SET decision_status = 'FINAL', ruling_id = NULL, sme_check = 'ruling ' || %(rid)s || ' KEEP: ' || %(note)s
             WHERE si_id = %(si)s AND ruling_id = %(rid)s AND decision_status = 'PENDING_RULING'
            RETURNING si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, service_type
            """,
            {"note": note, "si": si_id, "rid": ruling_id},
        ).fetchone()
    else:
        row = db.execute(
            """
            UPDATE mapping.scope_item_offering_link
               SET link_status = %(ls)s, gtm_offering_id = %(off)s, capability_id = %(cap)s, gap_cluster_id = %(gap)s,
                   service_type = %(svc)s, method = 'SME', rule_id = NULL, override_reason = %(override)s,
                   rationale = rationale || ' | ruling ' || %(rid)s || ': ' || %(note)s,
                   decision_status = 'FINAL', ruling_id = NULL, sme_check = 'ruling ' || %(rid)s || ' ' || %(dec)s || ': ' || %(note)s,
                   capability_confirmed = true,
                   mapping_status = 'APPROVED', origin = 'USER', reviewed_by = %(actor)s, reviewed_at = now(),
                   mapping_version = %(ver)s
             WHERE si_id = %(si)s AND ruling_id = %(rid)s AND decision_status = 'PENDING_RULING'
            RETURNING si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, service_type
            """,
            {"ls": change["link_status"], "off": change.get("gtm_offering_id"), "cap": change.get("capability_id"),
             "gap": change.get("gap_cluster_id"), "svc": change.get("service_type"),
             "override": change.get("override_reason"), "rid": ruling_id, "dec": change.get("decision", ""), "note": note, "actor": actor,
             "ver": f"SME@{autolink.reference_version(db)}", "si": si_id},
        ).fetchone()
    return row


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
    gap = body.gap_cluster_id
    if decision == "GAP":
        gap = gap or ("GC-INT" if ruling_id == "R1-INTEGRATION" else None)
        if not gap:
            raise HTTPException(status_code=422, detail={"code": "GAP_CLUSTER_REQUIRED", "rule": "A GAP ruling names the active gap cluster the items fall under."})
        active = db.execute("SELECT 1 FROM mapping.offering_gap_cluster WHERE gap_cluster_id = %s AND is_active", (gap,)).fetchone()
        if active is None:
            raise HTTPException(status_code=422, detail={"code": "GAP_CLUSTER_RETIRED", "rule": f"Gap cluster {gap} is not an active cluster; a new gap decision names an active one."})
    if decision == "RECLASSIFY":
        missing = [r["si_id"] for r in rows if _service_type_for(db, r, body.service_type) is None]
        if missing:
            raise HTTPException(status_code=422, detail={
                "code": "SERVICE_TYPE_REQUIRED",
                "rule": f"No service rule names a type for {', '.join(missing)} once the GTM-sold exception is set aside; pass service_type as the fallback."})
        if body.service_type and db.execute("SELECT 1 FROM offref.gtm_service_type WHERE service_type = %s", (body.service_type,)).fetchone() is None:
            raise HTTPException(status_code=422, detail={"code": "UNKNOWN_SERVICE_TYPE", "rule": f"{body.service_type} is not one of the eight service types."})

    changed, kept, classification_changes, kept_by_guard = [], [], [], []
    for r in rows:
        before = {k: r[k] for k in ("link_status", "gtm_offering_id", "capability_id", "service_type", "mapping_status")}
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
            alt = next((x for x in (r["secondary"] or []) if x["link_type"] == "DELIVERS" and x["gtm_offering_id"] in ALTERNATIVES_R4), None)
            if alt is None:
                raise HTTPException(status_code=409, detail={
                    "code": "NO_ALTERNATIVE_LINK", "rule": f"{r['si_id']} has no Data Modernization or Contact Center DELIVERS link to make primary."})
            # the platform guard (the rules' own fence, 0016) decides what may be a PRIMARY
            # offering for the item's Platform; a secondary link needs only the stack. Where
            # the guard does not allow the alternative as primary, the row is kept and says so.
            allowed = db.execute("SELECT 1 FROM mapping.offering_platform_guard WHERE platform_name = %s AND gtm_offering_id = %s",
                                 (r["platform_name"], alt["gtm_offering_id"])).fetchone()
            if allowed is None:
                kept_by_guard.append({"si_id": r["si_id"], "platform": r["platform_name"], "alternative": alt["gtm_offering_id"],
                                      "why": f"{alt['gtm_offering_id']} is not allowed as a primary offering for platform {r['platform_name']}; both links stay, the domain offering stays primary"})
            else:
                change = {"link_status": "PRODUCTISED", "gtm_offering_id": alt["gtm_offering_id"], "capability_id": alt["capability_id"],
                          "override_reason": f"ruling {ruling_id}: {note}", "swap_with": alt}
        if change is not None:
            change["decision"] = decision
        row = _finalise(db, r["si_id"], actor, note, change, ruling_id)
        if change is None:
            kept.append(r["si_id"])
        else:
            if decision == "SWAP":
                # the old primary becomes the secondary DELIVERS link, in the alternative's row: both links stay
                db.execute(
                    """UPDATE mapping.scope_item_offering_link_secondary
                          SET gtm_offering_id = %s, capability_id = %s, reviewed_by = %s, reviewed_at = now(),
                              rationale = coalesce(rationale || ' | ', '') || 'was primary until ruling ' || %s
                        WHERE secondary_id = %s""",
                    (before["gtm_offering_id"], before["capability_id"], actor, ruling_id, change["swap_with"]["secondary_id"]))
            else:
                autolink.sync_secondary(db, r["si_id"], change["link_status"], actor)
                if change["link_status"] == "ENABLING" and before["gtm_offering_id"]:
                    # set-up work for the offering the row was productised under (R2: Digital Account Opening)
                    db.execute(
                        """INSERT INTO mapping.scope_item_offering_link_secondary
                             (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, mapping_status, origin, proposed_by, reviewed_by, reviewed_at, rationale)
                           VALUES (%s, %s, NULL, 'ENABLES', 'H', %s, 'APPROVED', 'USER', %s, %s, now(), %s)
                           ON CONFLICT (si_id, gtm_offering_id, link_type, coalesce(capability_id, '')) DO UPDATE
                             SET mapping_status = 'APPROVED', reviewed_by = EXCLUDED.reviewed_by, reviewed_at = now()""",
                        (r["si_id"], before["gtm_offering_id"], f"SME@{autolink.reference_version(db)}", actor, actor, f"ruling {ruling_id}"))
            resolver.resolve_editable_revisions_for_item(db, r["si_id"])
            changed.append(r["si_id"])
        record_audit(db, actor, "OFFERING_LINK_RULED", "mapping.scope_item_offering_link", r["si_id"],
                     {"ruling_id": ruling_id, "decision": decision, "note": note, "before": before,
                      "after": {k: row[k] for k in ("link_status", "gtm_offering_id", "capability_id", "gap_cluster_id", "service_type")}})

    # R3's classification outcome (PLAN.md §32.2): the two rails say one thing
    if ruling_id == "R3-GTM-SOLD-SERVICE":
        ids = [r["si_id"] for r in rows]
        if decision == "KEEP":
            for c in db.execute(
                """UPDATE mapping.scope_item_classification
                      SET mapping_status = 'REJECTED', reviewed_by = %s, reviewed_at = now(),
                          rationale = coalesce(rationale || ' | ', '') || 'ruling R3-GTM-SOLD-SERVICE KEEP: productised, the GTM sells it'
                    WHERE si_id = ANY(%s) AND domain = 'CAPABILITY' AND classification = 'SERVICE_ACTIVITY' AND mapping_status <> 'REJECTED'
                    RETURNING si_id""", (actor, ids)).fetchall():
                classification_changes.append({"si_id": c["si_id"], "classification": "SERVICE_ACTIVITY", "now": "REJECTED"})
        else:
            for c in db.execute(
                """INSERT INTO mapping.scope_item_classification (si_id, domain, classification, rationale, mapping_status, origin, proposed_by)
                   SELECT l.si_id, 'CAPABILITY', 'SERVICE_ACTIVITY',
                          'Delivery service by ruling R3-GTM-SOLD-SERVICE (service type ' || l.service_type || '): engagement work with no capability binding',
                          'PROPOSED', 'USER', %s
                     FROM mapping.scope_item_offering_link l
                    WHERE l.si_id = ANY(%s)
                      AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification c WHERE c.si_id = l.si_id AND c.domain = 'CAPABILITY')
                   RETURNING si_id""", (actor, ids)).fetchall():
                classification_changes.append({"si_id": c["si_id"], "classification": "SERVICE_ACTIVITY", "now": "PROPOSED"})
        for c in classification_changes:
            record_audit(db, actor, "PROPOSE_CAPABILITY_CLASSIFICATION" if c["now"] == "PROPOSED" else "DECIDE_CAPABILITY_CLASSIFICATION",
                         "mapping.scope_item_classification", f"{c['si_id']}/CAPABILITY", {"ruling_id": ruling_id, **c})

    record_audit(db, actor, "OFFERING_RULING_APPLIED", "mapping.scope_item_offering_link", ruling_id,
                 {"decision": decision, "note": note, "rows": len(rows), "changed": changed, "kept": kept, "kept_by_guard": kept_by_guard,
                  "gap_cluster_id": gap if decision == "GAP" else None, "classification_changes": classification_changes})
    return {"ruling_id": ruling_id, "decision": decision, "rows": len(rows), "changed": changed, "kept": kept,
            "kept_by_guard": kept_by_guard, "classification_changes": classification_changes}


# ---------------- the auto-approved queue: revert ----------------

@router.post("/offering-review/items/{si_id}/revert")
def revert(si_id: str, body: Note, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """An automatic decision a person does NOT stand behind goes back to
    PROPOSED — off every rail — with the person's note on the row. The
    linker's suggestion stays on it for the reviewer who replaces it."""
    row = db.execute(
        """
        UPDATE mapping.scope_item_offering_link
           SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL,
               rationale = coalesce(rationale, '') || ' | reverted by ' || %(actor)s || ': ' || %(note)s
         WHERE si_id = %(si)s AND mapping_status = 'APPROVED' AND reviewed_by = 'autolink'
        RETURNING si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, service_type, method
        """,
        {"actor": user.user_id, "note": body.note.strip(), "si": si_id},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={"code": "NOTHING_TO_REVERT", "rule": f"{si_id} has no automatic decision awaiting confirmation."})
    db.execute(
        "UPDATE mapping.scope_item_offering_link_secondary SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL WHERE si_id = %s AND reviewed_by = 'autolink'",
        (si_id,))
    resolver.resolve_editable_revisions_for_item(db, si_id)
    record_audit(db, user.user_id, "OFFERING_LINK_REVERT", "mapping.scope_item_offering_link", si_id,
                 {k: v for k, v in row.items() if k != "si_id"} | {"note": body.note.strip()})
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
        f"""SELECT {LEDGER_COLUMNS} FROM mapping.offering_link_reference_change c JOIN gsim.scope_item s ON s.si_id = c.si_id
             WHERE (%(st)s = 'ALL' OR c.status = %(st)s) ORDER BY c.status = 'PENDING' DESC, c.created_at DESC, c.change_id DESC""",  # noqa: S608
        {"st": status}).fetchall()
    return {"changes": rows, "pending": sum(1 for r in rows if r["status"] == "PENDING")}


def _ledger_row(db, change_id: int) -> dict:
    row = db.execute(f"SELECT {LEDGER_COLUMNS} FROM mapping.offering_link_reference_change c JOIN gsim.scope_item s ON s.si_id = c.si_id WHERE c.change_id = %s",  # noqa: S608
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
    before = db.execute("SELECT * FROM mapping.scope_item_offering_link WHERE si_id = %s", (c["si_id"],)).fetchone()
    note = (body.note or "").strip() or None
    row = db.execute(
        """
        UPDATE mapping.scope_item_offering_link
           SET link_status = %(ls)s, gtm_offering_id = %(off)s, capability_id = %(cap)s, gap_cluster_id = %(gap)s,
               service_type = %(svc)s, confidence = %(conf)s, method = 'SME', rule_id = NULL, override_reason = NULL,
               mapping_version = %(ver)s, rationale = %(reason)s, capability_confirmed = true,
               decision_status = %(dec)s, ruling_id = %(rid)s,
               mapping_status = 'APPROVED', origin = 'USER', reviewed_by = %(actor)s, reviewed_at = now()
         WHERE si_id = %(si)s
        RETURNING *
        """,
        {"ls": p["link_status"], "off": p.get("gtm_offering_id"), "cap": p.get("capability_id"), "gap": p.get("gap_cluster_id"),
         "svc": p.get("service_type"), "conf": p.get("confidence") or "M", "ver": f"SME@{c['source_version']}",
         "reason": (p.get("rationale") or f"reference {c['source_version']} applied") + (f" | {note}" if note else ""),
         "dec": p.get("decision_status") or "FINAL", "rid": p.get("ruling_id"), "actor": user.user_id, "si": c["si_id"]},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={"code": "NO_OFFERING_DECISION", "rule": f"{c['si_id']} has no decision row to replace."})
    autolink.sync_secondary(db, c["si_id"], p["link_status"], user.user_id)
    db.execute(
        "UPDATE mapping.scope_item_offering_link_secondary SET mapping_status = 'APPROVED', reviewed_by = %s, reviewed_at = now() WHERE si_id = %s AND mapping_status IN ('PROPOSED','IN_REVIEW') AND origin = 'REFERENCE'",
        (user.user_id, c["si_id"]))
    n = resolver.resolve_editable_revisions_for_item(db, c["si_id"])
    db.execute("UPDATE mapping.offering_link_reference_change SET status = 'APPLIED', decided_by = %s, decided_at = now(), note = %s WHERE change_id = %s",
               (user.user_id, note, change_id))
    record_audit(db, user.user_id, "OFFERING_LINK_REFERENCE_APPLIED", "mapping.scope_item_offering_link", c["si_id"],
                 {"change_id": change_id, "source_version": c["source_version"], "field_changes": c["field_changes"],
                  "before": {k: (str(v) if v is not None else None) for k, v in (before or {}).items()
                             if k in ("link_status", "gtm_offering_id", "capability_id", "gap_cluster_id", "service_type", "mapping_status", "origin")},
                  "after": {k: row[k] for k in ("link_status", "gtm_offering_id", "capability_id", "gap_cluster_id", "service_type")},
                  "lines_re_resolved": n, "note": note})
    return {"change_id": change_id, "si_id": c["si_id"], "status": "APPLIED", "lines_re_resolved": n}


@router.post("/offering-review/reference-changes/{change_id}/decline")
def decline_reference_change(change_id: int, body: Note, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    c = _ledger_row(db, change_id)
    db.execute("UPDATE mapping.offering_link_reference_change SET status = 'DECLINED', decided_by = %s, decided_at = now(), note = %s WHERE change_id = %s",
               (user.user_id, body.note.strip(), change_id))
    record_audit(db, user.user_id, "OFFERING_LINK_REFERENCE_DECLINED", "mapping.scope_item_offering_link", c["si_id"],
                 {"change_id": change_id, "source_version": c["source_version"], "field_changes": c["field_changes"], "note": body.note.strip()})
    return {"change_id": change_id, "si_id": c["si_id"], "status": "DECLINED"}


# ---------------- companion proposals and secondary links ----------------

@router.get("/offering-review/companions")
def list_companions(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Secondary links the companion rules proposed for new items (AC-M11):
    PROPOSED, origin AUTOLINK, waiting for a person. Approving one makes the
    item a member of that offering; the database checks the stack."""
    rows = db.execute(
        """
        SELECT x.secondary_id, x.si_id, s.template_name, s.platform_name, s.group_name, x.gtm_offering_id, o.offering_name,
               x.capability_id, k.capability_name, x.link_type, x.confidence, x.rationale, x.proposed_at,
               l.link_status AS primary_status, l.gtm_offering_id AS primary_offering_id, l.capability_id AS primary_capability_id
          FROM mapping.scope_item_offering_link_secondary x
          JOIN gsim.scope_item s ON s.si_id = x.si_id
          JOIN offref.gtm_offering o ON o.gtm_offering_id = x.gtm_offering_id
          LEFT JOIN offref.gtm_offering_capability k ON k.capability_id = x.capability_id
          LEFT JOIN mapping.scope_item_offering_link l ON l.si_id = x.si_id
         WHERE x.mapping_status = 'PROPOSED' AND x.origin = 'AUTOLINK'
         ORDER BY x.proposed_at DESC, x.si_id, x.gtm_offering_id
        """
    ).fetchall()
    return {"proposals": rows, "pending": len(rows)}


@router.post("/offering-review/secondary/{secondary_id}/decision")
def decide_secondary(secondary_id: int, body: SecondaryDecision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    status = "APPROVED" if body.decision == "APPROVE" else "REJECTED"
    row = db.execute(
        """
        UPDATE mapping.scope_item_offering_link_secondary
           SET mapping_status = %s, reviewed_by = %s, reviewed_at = now()
         WHERE secondary_id = %s AND mapping_status IN ('PROPOSED','IN_REVIEW')
        RETURNING secondary_id, si_id, gtm_offering_id, capability_id, link_type, origin::text AS origin
        """,
        (status, user.user_id, secondary_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail={"code": "SECONDARY_NOT_PENDING", "rule": f"Secondary link {secondary_id} is not awaiting a decision."})
    resolver.resolve_editable_revisions_for_item(db, row["si_id"])
    record_audit(db, user.user_id, f"OFFERING_SECONDARY_{body.decision}", "mapping.scope_item_offering_link_secondary", str(secondary_id),
                 {k: v for k, v in row.items() if k != "secondary_id"} | ({"comment": body.comment} if body.comment else {}))
    return {**row, "mapping_status": status}


# ---------------- not estimable ----------------

@router.get("/offering-review/not-estimable")
def not_estimable(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Productised capabilities no APPROVED Scope Item reaches — derived from
    the links, never stored (23 in v5.2 once the reference is approved) — and
    the ones whose first approved link is under thirty days old."""
    rows = db.execute("SELECT * FROM mapping.v_capability_not_estimable ORDER BY gtm_offering_id, capability_id").fetchall()
    newly = db.execute("SELECT * FROM dq.v_capability_newly_estimable ORDER BY first_approved_at DESC").fetchall()
    total = db.execute("SELECT count(*) AS n FROM offref.gtm_offering_capability").fetchone()["n"]
    return {"not_estimable": rows, "count": len(rows), "capabilities": total, "newly_estimable": newly}


# ---------------- the rules ----------------

@router.get("/offering-review/service-rules")
def service_rules(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rows = db.execute(
        """
        SELECT r.rule_id, r.priority, r.platform_regex, r.group_regex, r.template_regex, r.exclude_regex, r.service_type,
               t.definition AS service_type_definition, r.rationale, r.is_active, r.source_version,
               (SELECT count(*) FROM mapping.scope_item_offering_link l JOIN gsim.scope_item s ON s.si_id = l.si_id
                 WHERE l.link_status = 'DELIVERY_SERVICE' AND l.service_type = r.service_type) AS decisions_of_type
          FROM mapping.offering_service_rule r LEFT JOIN offref.gtm_service_type t ON t.service_type = r.service_type
         ORDER BY r.priority
        """
    ).fetchall()
    types = db.execute("SELECT service_type, definition FROM offref.gtm_service_type ORDER BY service_type").fetchall()
    gate = db.execute("SELECT * FROM mapping.rules_reproduce_reference()").fetchone()
    return {"rules": rows, "service_types": types, "reference_gate": gate}


@router.post("/offering-review/rules/{rule_id}/active")
def set_rule_active(rule_id: str, body: RuleActive, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Retire or restore one rule — a routing rule (R…) or a service rule
    (S…). The database refuses the change when the active rules would no
    longer reproduce the reference (AC-M09), in those words."""
    table = "mapping.offering_routing_rule" if rule_id.startswith("R") else "mapping.offering_service_rule" if rule_id.startswith("S") else None
    if table is None:
        raise HTTPException(status_code=404, detail={"code": "UNKNOWN_RULE", "rule": f"{rule_id} is neither a routing rule (R…) nor a service rule (S…)."})
    row = db.execute(f"UPDATE {table} SET is_active = %s WHERE rule_id = %s RETURNING rule_id, is_active", (body.is_active, rule_id)).fetchone()  # noqa: S608
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "UNKNOWN_RULE", "rule": f"No rule {rule_id}."})
    record_audit(db, user.user_id, "OFFERING_RULE_ACTIVE", table, rule_id, {"is_active": body.is_active, "reason": body.reason.strip()})
    return {**row, "reference_gate": db.execute("SELECT * FROM mapping.rules_reproduce_reference()").fetchone()}


# ---------------- one list for delivery services (D-M5) ----------------

MISSING_CLASSIFICATION_SQL = """
    SELECT l.si_id, s.template_name, s.platform_name, s.group_name, l.service_type, l.mapping_status::text AS mapping_status
      FROM mapping.scope_item_offering_link l JOIN gsim.scope_item s ON s.si_id = l.si_id
     WHERE l.link_status = 'DELIVERY_SERVICE'
       AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification c WHERE c.si_id = l.si_id AND c.domain = 'CAPABILITY')
     ORDER BY l.si_id
"""


@router.get("/offering-review/alignment")
def alignment(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Where the two rails do not yet say one thing: delivery services with no
    capability classification, and SERVICE_ACTIVITY classifications on items
    the offering mapping calls productised (the R3 rows until ruled)."""
    missing = db.execute(MISSING_CLASSIFICATION_SQL).fetchall()
    productised_services = db.execute(
        """
        SELECT c.si_id, s.template_name, l.link_status, l.gtm_offering_id, l.ruling_id, l.decision_status, c.mapping_status::text AS classification_status
          FROM mapping.scope_item_classification c
          JOIN mapping.scope_item_offering_link l ON l.si_id = c.si_id
          JOIN gsim.scope_item s ON s.si_id = c.si_id
         WHERE c.domain = 'CAPABILITY' AND c.classification = 'SERVICE_ACTIVITY' AND c.mapping_status <> 'REJECTED'
           AND l.link_status <> 'DELIVERY_SERVICE'
         ORDER BY c.si_id
        """
    ).fetchall()
    return {"services_without_classification": missing, "classified_services_not_delivery": productised_services}


@router.post("/offering-review/alignment/propose")
def propose_service_classifications(db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """Propose a SERVICE_ACTIVITY capability classification for every delivery
    service that has none — the same statement the loader runs on request
    (`--propose-service-classifications`), here under the Administrator's
    name. The proposals wait on Capability Mapping Review like any other."""
    version = autolink.reference_version(db)
    rows = db.execute(
        """
        INSERT INTO mapping.scope_item_classification (si_id, domain, classification, rationale, mapping_status, origin, proposed_by)
        SELECT l.si_id, 'CAPABILITY', 'SERVICE_ACTIVITY',
               'Delivery service in the offering mapping (' || %s || ', service type ' || l.service_type || '): engagement work with no capability binding — proposed so the two rails say one thing',
               'PROPOSED', 'USER', %s
          FROM mapping.scope_item_offering_link l
         WHERE l.link_status = 'DELIVERY_SERVICE'
           AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification c WHERE c.si_id = l.si_id AND c.domain = 'CAPABILITY')
        RETURNING si_id
        """,
        (version, user.user_id),
    ).fetchall()
    ids = sorted(r["si_id"] for r in rows)
    for si in ids:
        record_audit(db, user.user_id, "PROPOSE_CAPABILITY_CLASSIFICATION", "mapping.scope_item_classification", f"{si}/CAPABILITY",
                     {"classification": "SERVICE_ACTIVITY", "source": f"offering mapping {version}"})
    return {"proposed": len(ids), "si_ids": ids}
