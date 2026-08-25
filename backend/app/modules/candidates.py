"""Custom Scope Item governance — the publication path of flow F10.

A custom line is promoted to a candidate carrying the user's 13 values (blanks
stay blank; nothing is filled). The GSIM Steward approves, returns or rejects;
publication is govern.publish_candidate() — one database transaction that
assigns the next identifier from the platform counter, inserts the GSIM row,
inherits the Group's approved bridge rows with no per-item mapping, classifies
NO_CAPABILITY_LINK when the Group has none, links the originating line and
writes the audit event. Phase 3 adds the full review queue and new-Group
bridge proposals.
"""
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import get_db
from ..events import record_audit
from ..identity import User, require_roles
from .estimates import WRITERS

router = APIRouter(tags=["candidates"])

STEWARDS = ("GSIM_STEWARD", "ADMIN")


class PromoteBody(BaseModel):
    # optional refinements of the line's values; blanks stay blank
    group_name: str | None = None
    description: str | None = None
    assumptions: str | None = None
    estimating_factor: str | None = None
    scoping_guidance: str | None = None
    scoping_questions: str | None = None
    level_1_hours: Decimal | None = Field(None, ge=0)
    level_2_hours: Decimal | None = Field(None, ge=0)
    level_3_hours: Decimal | None = Field(None, ge=0)


class ReviewBody(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT|RETURN)$")
    comment: str | None = None


@router.post("/lines/{line_id}/promote", status_code=201)
def promote_line(line_id: UUID, body: PromoteBody,
                 db=Depends(get_db), user: User = Depends(require_roles(*WRITERS))):
    line = db.execute("SELECT * FROM estimate.estimate_line WHERE line_id = %s", (line_id,)).fetchone()
    if line is None:
        raise HTTPException(status_code=404, detail={"code": "LINE_NOT_FOUND", "rule": "No such line."})
    if line["line_kind"] != "CUSTOM" or line["si_id"] is not None:
        raise HTTPException(status_code=409, detail={
            "code": "NOT_A_CUSTOM_LINE", "rule": "Only a custom line can be promoted to a GSIM candidate."})

    platform = line["snap_platform"]
    if db.execute("SELECT 1 FROM gsim.platform WHERE platform_name = %s", (platform,)).fetchone() is None:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_PLATFORM",
            "rule": f"'{platform}' is not one of the 10 GSIM Platforms; adding a Platform is a governance decision."})
    role = line["snap_role"]
    if db.execute("SELECT 1 FROM gsim.role WHERE role_name = %s", (role,)).fetchone() is None:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_ROLE", "rule": f"'{role}' is not one of the 6 GSIM Roles."})

    group = body.group_name or line["snap_group"]
    description = body.description or line["snap_description"]
    if not description:
        raise HTTPException(status_code=422, detail={
            "code": "DESCRIPTION_REQUIRED", "rule": "A candidate needs a Description; it is a required GSIM field."})

    is_new_group = db.execute(
        "SELECT 1 FROM gsim.scope_item_group WHERE platform_name = %s AND group_name = %s",
        (platform, group),
    ).fetchone() is None
    duplicate = db.execute(
        "SELECT si_id FROM gsim.scope_item WHERE platform_name = %s AND group_name = %s AND template_name = %s",
        (platform, group, line["snap_template_name"]),
    ).fetchone()
    similar = db.execute(
        "SELECT si_id FROM gsim.scope_item WHERE lower(template_name) = lower(%s) ORDER BY si_id LIMIT 1",
        (line["snap_template_name"],),
    ).fetchone()

    candidate = db.execute(
        """
        INSERT INTO govern.scope_item_candidate
          (origin_line_id, status, platform_name, group_name, template_name, description, assumptions,
           estimating_factor, role_name, level_1_hours, level_2_hours, level_3_hours,
           scoping_guidance, scoping_questions, is_new_group, duplicate_natural_key,
           possible_existing_si_id, created_by)
        VALUES (%s, 'SUBMITTED', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING *
        """,
        (line_id, platform, group, line["snap_template_name"], description,
         body.assumptions if body.assumptions is not None else line["snap_assumptions"],
         body.estimating_factor if body.estimating_factor is not None else line["snap_estimating_factor"],
         role,
         body.level_1_hours if body.level_1_hours is not None else line["snap_level_1_hours"],
         body.level_2_hours if body.level_2_hours is not None else line["snap_level_2_hours"],
         body.level_3_hours if body.level_3_hours is not None else line["snap_level_3_hours"],
         body.scoping_guidance, body.scoping_questions,
         is_new_group, duplicate is not None, similar["si_id"] if similar else None,
         user.user_id),
    ).fetchone()
    record_audit(db, user.user_id, "PROMOTE_LINE_TO_CANDIDATE", "govern.scope_item_candidate",
                 candidate["candidate_id"], {"line_id": str(line_id), "template": line["snap_template_name"]})
    return candidate


@router.get("/candidates")
def list_candidates(status: str | None = None,
                    db=Depends(get_db), user: User = Depends(require_roles(*STEWARDS))):
    rows = db.execute(
        "SELECT * FROM govern.scope_item_candidate WHERE (%(s)s::text IS NULL OR status = %(s)s) ORDER BY created_at",
        {"s": status},
    ).fetchall()
    return {"candidates": rows}


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*WRITERS))):
    candidate = db.execute(
        "SELECT * FROM govern.scope_item_candidate WHERE candidate_id = %s", (candidate_id,)
    ).fetchone()
    if candidate is None:
        raise HTTPException(status_code=404, detail={"code": "CANDIDATE_NOT_FOUND", "rule": "No such candidate."})
    reviews = db.execute(
        "SELECT reviewer, decision, comment, reviewed_at FROM govern.candidate_review WHERE candidate_id = %s ORDER BY reviewed_at",
        (candidate_id,),
    ).fetchall()
    return {**candidate, "reviews": reviews}


@router.post("/candidates/{candidate_id}/review")
def review_candidate(candidate_id: UUID, body: ReviewBody,
                     db=Depends(get_db), user: User = Depends(require_roles(*STEWARDS))):
    candidate = db.execute(
        "SELECT * FROM govern.scope_item_candidate WHERE candidate_id = %s FOR UPDATE", (candidate_id,)
    ).fetchone()
    if candidate is None:
        raise HTTPException(status_code=404, detail={"code": "CANDIDATE_NOT_FOUND", "rule": "No such candidate."})
    if candidate["status"] not in ("SUBMITTED", "IN_REVIEW"):
        raise HTTPException(status_code=409, detail={
            "code": "CANDIDATE_NOT_REVIEWABLE", "rule": f"A {candidate['status']} candidate is not awaiting review."})
    db.execute(
        "INSERT INTO govern.candidate_review (candidate_id, reviewer, decision, comment) VALUES (%s, %s, %s, %s)",
        (candidate_id, user.user_id, body.decision, body.comment),
    )
    new_status = {"APPROVE": "APPROVED", "REJECT": "REJECTED", "RETURN": "DRAFT"}[body.decision]
    db.execute("UPDATE govern.scope_item_candidate SET status = %s WHERE candidate_id = %s",
               (new_status, candidate_id))
    record_audit(db, user.user_id, f"CANDIDATE_{body.decision}", "govern.scope_item_candidate",
                 candidate_id, {"comment": body.comment})
    return {"candidate_id": candidate_id, "status": new_status}


@router.post("/candidates/{candidate_id}/publish")
def publish_candidate(candidate_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*STEWARDS))):
    candidate = db.execute(
        "SELECT status, published_si_id FROM govern.scope_item_candidate WHERE candidate_id = %s", (candidate_id,)
    ).fetchone()
    if candidate is None:
        raise HTTPException(status_code=404, detail={"code": "CANDIDATE_NOT_FOUND", "rule": "No such candidate."})
    if candidate["status"] == "PUBLISHED":  # idempotent retry
        return {"candidate_id": candidate_id, "si_id": candidate["published_si_id"], "status": "PUBLISHED"}
    snapshot = db.execute(
        "SELECT max(source_snapshot_id) AS id FROM gsim.source_snapshot WHERE load_status = 'APPLIED'"
    ).fetchone()
    # publish_candidate runs the whole publication in one transaction and
    # writes the publication and audit events itself
    row = db.execute(
        "SELECT govern.publish_candidate(%s, %s, %s) AS si_id",
        (candidate_id, user.user_id, snapshot["id"]),
    ).fetchone()
    outcome = db.execute(
        "SELECT inherited_l4_rows, classified_no_capability FROM govern.publication_event WHERE candidate_id = %s ORDER BY published_at DESC LIMIT 1",
        (candidate_id,),
    ).fetchone()
    return {"candidate_id": candidate_id, "si_id": row["si_id"], "status": "PUBLISHED", **outcome}
