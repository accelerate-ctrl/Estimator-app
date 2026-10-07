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

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from ..db import current_release_id, get_db
from ..events import record_audit
from .scope_items import _like_escape
from .estimates import _revision_for
from ..identity import GOVERNED, User, require_roles
from ..offering_link import autolink

router = APIRouter(tags=["candidates"])

STEWARDS = GOVERNED    # the admin layer is the Administrator's (identity.GOVERNED)
# The shared library is the admin layer's, not an estimator's: adding a Scope
# Item to it — proposing one, or promoting a custom line into one — is a
# Steward's or an Administrator's act. An Estimator builds estimates and adds
# custom lines to their own estimate; nothing they do reaches the library.
LIBRARIANS = STEWARDS


def _blank_to_none(v):
    """A blank or whitespace-only optional field is NULL, never ''. The loader's
    `nz` and the spreadsheet import already do this; the form, the connector and
    promotion did not, and '' passed every IS NOT NULL test on the way to the
    master (QA 2026-10-07, PLAN.md §41 G1)."""
    if v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


class PromoteBody(BaseModel):
    # optional refinements of the line's values; blanks stay blank (NULL, never '')
    group_name: str | None = None
    description: str | None = None
    assumptions: str | None = None
    estimating_factor: str | None = None
    scoping_guidance: str | None = None
    scoping_questions: str | None = None
    level_1_hours: Decimal | None = Field(None, ge=0)
    level_2_hours: Decimal | None = Field(None, ge=0)
    level_3_hours: Decimal | None = Field(None, ge=0)

    @field_validator("group_name", "description", "assumptions", "estimating_factor", "scoping_guidance", "scoping_questions", mode="before")
    @classmethod
    def _blanks(cls, v):
        return _blank_to_none(v)


class ReviewBody(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT|RETURN)$")
    comment: str | None = None


class GroupProposalRow(BaseModel):
    l4_key: str
    rationale: str | None = None


class GroupProposalsBody(BaseModel):
    proposals: list[GroupProposalRow] = Field(min_length=1)


def _natural_key_taken(db, platform: str, group: str, template: str) -> bool:
    """Is this Platform/Group/Template already claimed?

    By a published Scope Item OR by a candidate still in the queue. The queue
    half was missing, so two proposals for the same natural key were both
    flagged "not a duplicate" — and publishing the first made every other one
    permanently unpublishable, since govern.publish_candidate raises
    'Natural key already exists'. The Steward found that out one candidate at a
    time (PLAN.md §25)."""
    if db.execute(
        "SELECT 1 FROM gsim.scope_item WHERE platform_name = %s AND group_name = %s AND template_name = %s",
        (platform, group, template),
    ).fetchone() is not None:
        return True
    return db.execute(
        """SELECT 1 FROM govern.scope_item_candidate
            WHERE platform_name = %s AND group_name = %s AND template_name = %s
              AND status NOT IN ('REJECTED','PUBLISHED')""",
        (platform, group, template),
    ).fetchone() is not None


@router.post("/lines/{line_id}/promote", status_code=201)
def promote_line(line_id: UUID, body: PromoteBody,
                 db=Depends(get_db), user: User = Depends(require_roles(*LIBRARIANS))):
    line = db.execute("SELECT * FROM estimate.estimate_line WHERE line_id = %s", (line_id,)).fetchone()
    if line is None:
        raise HTTPException(status_code=404, detail={"code": "LINE_NOT_FOUND", "rule": "No such line."})
    # THE LINE MUST BE THE CALLER'S. This used to check the role and nothing
    # else, so any Administrator holding a line's id could promote someone
    # else's custom line — copying its name, description and hours into the
    # library queue for every Administrator to read. An estimate is visible only
    # to the person who built it (PLAN.md §28), and promoting a line is reading
    # it, so the same rule answers: _revision_for refuses anyone but the owner.
    _revision_for(db, user, line["revision_id"])
    if line["line_kind"] != "CUSTOM" or line["si_id"] is not None:
        raise HTTPException(status_code=409, detail={
            "code": "NOT_A_CUSTOM_LINE", "rule": "Only a custom line can be promoted to a GSIM candidate."})

    # ONE LINE, ONE OPEN CANDIDATE. si_id stays NULL until publication, so the
    # guard above refuses nothing on a second promote: three clicks made three
    # SUBMITTED candidates for the same line, and publishing the first left the
    # rest permanently unpublishable ("Natural key already exists"), so the
    # Steward's queue quietly filled with rows that could only be rejected by
    # hand (PLAN.md §25). Returning the candidate that already exists makes the
    # button idempotent, which is what a person pressing it twice means.
    existing = db.execute(
        """SELECT * FROM govern.scope_item_candidate
            WHERE origin_line_id = %s AND status NOT IN ('REJECTED','PUBLISHED')
            ORDER BY created_at LIMIT 1""",
        (line_id,)).fetchone()
    if existing is not None:
        return existing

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
    existing_group = db.execute(
        "SELECT group_name FROM gsim.scope_item_group WHERE platform_name = %s AND lower(btrim(group_name)) = lower(btrim(%s))",
        (platform, group),
    ).fetchone()
    if existing_group is not None:
        group = existing_group["group_name"]
    description = body.description or _blank_to_none(line["snap_description"])
    if not description:
        raise HTTPException(status_code=422, detail={
            "code": "DESCRIPTION_REQUIRED", "rule": "A candidate needs a Description; it is a required GSIM field."})

    is_new_group = existing_group is None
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
         body.assumptions if body.assumptions is not None else _blank_to_none(line["snap_assumptions"]),
         body.estimating_factor if body.estimating_factor is not None else _blank_to_none(line["snap_estimating_factor"]),
         role,
         body.level_1_hours if body.level_1_hours is not None else line["snap_level_1_hours"],
         body.level_2_hours if body.level_2_hours is not None else line["snap_level_2_hours"],
         body.level_3_hours if body.level_3_hours is not None else line["snap_level_3_hours"],
         body.scoping_guidance if body.scoping_guidance is not None else _blank_to_none(line["snap_scoping_guidance"]),
         body.scoping_questions if body.scoping_questions is not None else _blank_to_none(line["snap_scoping_questions"]),
         is_new_group,
         _natural_key_taken(db, platform, group, line["snap_template_name"]),
         similar["si_id"] if similar else None,
         user.user_id),
    ).fetchone()
    record_audit(db, user.user_id, "PROMOTE_LINE_TO_CANDIDATE", "govern.scope_item_candidate",
                 candidate["candidate_id"], {"line_id": str(line_id), "template": line["snap_template_name"]})
    return candidate


class CandidateBody(BaseModel):
    """The 13 GSIM fields as the proposer supplies them. Blanks stay blank:
    an optional field left empty is stored NULL, never filled for the user."""
    platform_name: str
    group_name: str
    template_name: str
    description: str
    role_name: str
    level_1_hours: Decimal = Field(ge=0)
    level_2_hours: Decimal = Field(ge=0)
    level_3_hours: Decimal = Field(ge=0)
    assumptions: str | None = None
    estimating_factor: str | None = None
    scoping_guidance: str | None = None
    scoping_questions: str | None = None
    # PLAN.md §9.2: exactly one path. A platform build binds to capabilities; a
    # service activity is sold as delivery work and deliberately binds to none.
    designation: str = Field(default="PLATFORM_BUILD", pattern="^(PLATFORM_BUILD|SERVICE_ACTIVITY)$")

    @field_validator("platform_name", "group_name", "template_name", "description", "role_name", mode="before")
    @classmethod
    def _required_text(cls, v):
        v = _blank_to_none(v)
        if v is None:
            raise ValueError("a required GSIM field cannot be blank")
        return v

    @field_validator("assumptions", "estimating_factor", "scoping_guidance", "scoping_questions", mode="before")
    @classmethod
    def _optional_text(cls, v):
        return _blank_to_none(v)
    # the sub-capabilities the proposer picked from the legal set; resolved here
    # to the L4 features that witness them, which are the item's evidence rows
    sub_cap_ids: list[str] = Field(default_factory=list, max_length=6)


@router.post("/candidates", status_code=201)
def create_candidate(body: CandidateBody, db=Depends(get_db), user: User = Depends(require_roles(*LIBRARIANS))):
    """Propose a Scope Item for the shared library directly — the interface's
    "Add to library". It creates a candidate, never a GSIM row: publication
    remains the GSIM Steward's decision through govern.publish_candidate()."""
    if db.execute("SELECT 1 FROM gsim.platform WHERE platform_name = %s", (body.platform_name,)).fetchone() is None:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_PLATFORM",
            "rule": f"'{body.platform_name}' is not one of the 10 GSIM Platforms; adding a Platform is a governance decision."})
    if db.execute("SELECT 1 FROM gsim.role WHERE role_name = %s", (body.role_name,)).fetchone() is None:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_ROLE", "rule": f"'{body.role_name}' is not one of the 6 GSIM Roles."})
    if not body.description.strip():
        raise HTTPException(status_code=422, detail={
            "code": "DESCRIPTION_REQUIRED", "rule": "A candidate needs a Description; it is a required GSIM field."})

    # the Group is the master's where it already exists, whatever the casing or
    # spacing typed: a second "identity resolution" next to "Identity Resolution"
    # would be a new Group with no bridge (QA 2026-10-07, PLAN.md §41 G3)
    existing_group = db.execute(
        "SELECT group_name FROM gsim.scope_item_group WHERE platform_name = %s AND lower(btrim(group_name)) = lower(btrim(%s))",
        (body.platform_name, body.group_name),
    ).fetchone()
    if existing_group is not None:
        body.group_name = existing_group["group_name"]
    is_new_group = existing_group is None
    similar = db.execute(
        "SELECT si_id FROM gsim.scope_item WHERE lower(template_name) = lower(%s) ORDER BY si_id LIMIT 1",
        (body.template_name,),
    ).fetchone()

    candidate = db.execute(
        """
        INSERT INTO govern.scope_item_candidate
          (origin_line_id, status, platform_name, group_name, template_name, description, assumptions,
           estimating_factor, role_name, level_1_hours, level_2_hours, level_3_hours,
           scoping_guidance, scoping_questions, is_new_group, duplicate_natural_key,
           possible_existing_si_id, created_by, designation)
        VALUES (NULL, 'SUBMITTED', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING *
        """,
        (body.platform_name, body.group_name, body.template_name, body.description,
         body.assumptions, body.estimating_factor, body.role_name,
         body.level_1_hours, body.level_2_hours, body.level_3_hours,
         body.scoping_guidance, body.scoping_questions,
         is_new_group,
         _natural_key_taken(db, body.platform_name, body.group_name, body.template_name),
         similar["si_id"] if similar else None,
         user.user_id, body.designation),
    ).fetchone()
    bound = _record_bindings(db, candidate["candidate_id"], body)
    record_audit(db, user.user_id, "PROPOSE_CANDIDATE", "govern.scope_item_candidate",
                 candidate["candidate_id"], {"template": body.template_name, "platform": body.platform_name,
                                             "designation": body.designation, "bound_features": bound})
    return {**candidate, "bound_features": bound}


def _record_bindings(db, candidate_id, body: CandidateBody) -> int:
    """Resolve the chosen sub-capabilities to the L4 features that witness them,
    inside the legal set for this Platform and Group, and record them against the
    candidate. Publication turns them into the item's own narrowing rows.

    A sub-capability outside the legal set is refused rather than silently
    dropped: the picker offers only legal choices, so a rejected one means the
    request did not come from the picker."""
    if body.designation == "SERVICE_ACTIVITY":
        if body.sub_cap_ids:
            raise HTTPException(status_code=422, detail={
                "code": "SERVICE_ACTIVITY_BINDS_NOTHING",
                "rule": "A service activity carries no capability binding; remove the sub-capabilities or designate it a platform build."})
        return 0
    if not body.sub_cap_ids:
        return 0
    rel = current_release_id(db)
    scoped = db.execute(
        "SELECT count(*) AS n FROM mapping.group_l4_link WHERE platform_name = %s AND group_name = %s AND release_id = %s",
        (body.platform_name, body.group_name, rel),
    ).fetchone()["n"]
    legal = ("""SELECT g.l4_key FROM mapping.group_l4_link g
                 WHERE g.platform_name = %(p)s AND g.group_name = %(g)s AND g.release_id = %(rel)s"""
             if scoped else
             """SELECT f.l4_key FROM capref.l4_feature f
                  JOIN mapping.platform_l3_link b ON b.l3_id = f.l3_id AND b.release_id = f.release_id
                   AND b.platform_name = %(p)s AND b.mapping_status = 'APPROVED'
                 WHERE f.release_id = %(rel)s""")
    rows = db.execute(
        f"""
        WITH legal AS ({legal})
        SELECT l4.l4_key, l4.sub_cap_id
          FROM legal JOIN capref.l4_feature l4 ON l4.release_id = %(rel)s AND l4.l4_key = legal.l4_key
         WHERE l4.sub_cap_id = ANY(%(subs)s)
        """,
        {"p": body.platform_name, "g": body.group_name, "rel": rel, "subs": body.sub_cap_ids},
    ).fetchall()
    reached = {r["sub_cap_id"] for r in rows}
    outside = [s for s in body.sub_cap_ids if s not in reached]
    if outside:
        raise HTTPException(status_code=422, detail={
            "code": "BINDING_OUTSIDE_LEGAL_SET",
            "rule": f"{', '.join(sorted(outside))} is not legal for {body.platform_name} / {body.group_name}; "
                    "an item is never linked wider than its Group, and a new Group is limited to its Platform's bridged L3s."})
    for row in rows:
        db.execute(
            "INSERT INTO govern.candidate_l4_binding (candidate_id, release_id, l4_key) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (candidate_id, rel, row["l4_key"]),
        )
    return len(rows)


@router.get("/candidates")
def list_candidates(status: str | None = None, q: str | None = None, created_by: str | None = None,
                    import_id: UUID | None = None, scouted: bool | None = None,
                    limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                    db=Depends(get_db), user: User = Depends(require_roles(*STEWARDS))):
    """The queue, paged server-side (PLAN.md §19.3, one list contract):
    `total` is the count the filters match, `candidates` the page, and
    `counts` says how many sit in each status so the tabs can be labelled
    without a request each."""
    escaped = _like_escape((q or "").strip().lower())
    like = f"%{escaped}%" if escaped else None
    where = """
        WHERE (%(s)s::text IS NULL OR c.status = %(s)s)
          AND (%(by)s::text IS NULL OR c.created_by = %(by)s)
          AND (%(imp)s::uuid IS NULL OR c.import_id = %(imp)s)
          AND (%(scouted)s::boolean IS NULL OR (c.scout_cluster_id IS NOT NULL) = %(scouted)s)
          AND (%(like)s::text IS NULL
               OR lower(c.template_name) LIKE %(like)s
               OR lower(c.platform_name) LIKE %(like)s
               OR lower(c.group_name) LIKE %(like)s
               OR lower(c.description) LIKE %(like)s)
    """
    params = {"s": status, "by": created_by, "imp": import_id, "scouted": scouted, "like": like, "limit": limit, "offset": offset}
    total = db.execute(f"SELECT count(*) AS n FROM govern.scope_item_candidate c {where}", params).fetchone()["n"]  # noqa: S608
    rows = db.execute(
        f"""SELECT c.*, sc.estimates_count AS scout_estimates, sc.owners_count AS scout_owners, sc.status AS scout_status
              FROM govern.scope_item_candidate c
              LEFT JOIN govern.scout_cluster sc ON sc.cluster_id = c.scout_cluster_id
              {where} ORDER BY c.created_at, c.candidate_id LIMIT %(limit)s OFFSET %(offset)s""",  # noqa: S608 — fixed fragment, bound values
        params,
    ).fetchall()
    counts = {r["status"]: r["n"] for r in db.execute(
        "SELECT status, count(*) AS n FROM govern.scope_item_candidate GROUP BY status").fetchall()}
    counts["SCOUTED_AWAITING"] = db.execute(
        "SELECT count(*) AS n FROM govern.scope_item_candidate WHERE scout_cluster_id IS NOT NULL AND status IN ('SUBMITTED','IN_REVIEW')").fetchone()["n"]
    return {"total": total, "limit": limit, "offset": offset, "candidates": rows, "counts": counts}


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*LIBRARIANS))):
    candidate = db.execute(
        "SELECT * FROM govern.scope_item_candidate WHERE candidate_id = %s", (candidate_id,)
    ).fetchone()
    if candidate is None:
        raise HTTPException(status_code=404, detail={"code": "CANDIDATE_NOT_FOUND", "rule": "No such candidate."})
    reviews = db.execute(
        "SELECT reviewer, decision, comment, reviewed_at FROM govern.candidate_review WHERE candidate_id = %s ORDER BY reviewed_at",
        (candidate_id,),
    ).fetchall()
    # a scouted candidate carries its cluster's evidence (0017): counts,
    # similarities, hours spread, the offering preview — and no estimate
    # name, client or user id (PLAN.md §31.3.5)
    from .scout import cluster_payload
    scout = cluster_payload(db, candidate["scout_cluster_id"]) if candidate["scout_cluster_id"] else None
    return {**candidate, "reviews": reviews, "scout": scout}


@router.get("/candidates/{candidate_id}/group-suggestions")
def group_suggestions(candidate_id: UUID, db=Depends(get_db), user: User = Depends(require_roles(*LIBRARIANS))):
    """Bridge suggestions for a new Group: the approved L4 rows of sibling
    Groups under the same Platform, with the share of sibling items carrying
    them (the group capability profile, document 01 §9.1)."""
    candidate = db.execute(
        "SELECT platform_name, group_name, is_new_group FROM govern.scope_item_candidate WHERE candidate_id = %s",
        (candidate_id,),
    ).fetchone()
    if candidate is None:
        raise HTTPException(status_code=404, detail={"code": "CANDIDATE_NOT_FOUND", "rule": "No such candidate."})
    rows = db.execute(
        """
        SELECT g.l4_key, l4.feature_name, l4.l3_id, l4.sub_cap_id, l2.sub_cap_name,
               count(DISTINCT g.group_name) AS sibling_groups_using,
               count(DISTINCT s.si_id) AS sibling_items_carrying
          FROM mapping.group_l4_link g
          JOIN capref.capability_release r ON r.release_id = g.release_id AND r.is_current
          JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
          JOIN capref.l2_subcapability l2 ON l2.release_id = g.release_id AND l2.sub_cap_id = l4.sub_cap_id
          LEFT JOIN gsim.scope_item s ON s.platform_name = g.platform_name AND s.group_name = g.group_name
         WHERE g.platform_name = %(platform)s AND g.mapping_status = 'APPROVED'
         GROUP BY g.l4_key, l4.feature_name, l4.l3_id, l4.sub_cap_id, l2.sub_cap_name
         ORDER BY sibling_items_carrying DESC, l4.feature_name
        """,
        {"platform": candidate["platform_name"]},
    ).fetchall()
    return {"candidate_id": candidate_id, "platform_name": candidate["platform_name"],
            "is_new_group": candidate["is_new_group"], "suggestions": rows}


@router.post("/candidates/{candidate_id}/group-proposals", status_code=201)
def propose_group_bridge(candidate_id: UUID, body: GroupProposalsBody,
                         db=Depends(get_db), user: User = Depends(require_roles(*LIBRARIANS))):
    """For a new-Group candidate: the proposed Group-to-L4 rows that
    publish_candidate() inserts as PROPOSED bridge rows (PRD-FR-032)."""
    candidate = db.execute(
        "SELECT is_new_group, status FROM govern.scope_item_candidate WHERE candidate_id = %s", (candidate_id,)
    ).fetchone()
    if candidate is None:
        raise HTTPException(status_code=404, detail={"code": "CANDIDATE_NOT_FOUND", "rule": "No such candidate."})
    if not candidate["is_new_group"]:
        raise HTTPException(status_code=409, detail={
            "code": "GROUP_NOT_NEW", "rule": "Bridge proposals are only for a candidate whose Group is new; an existing Group's bridge is reviewed in Capability Mapping Review."})
    if candidate["status"] == "PUBLISHED":
        raise HTTPException(status_code=409, detail={
            "code": "CANDIDATE_PUBLISHED", "rule": "This candidate is already published."})
    rel = current_release_id(db)
    inserted = 0
    for proposal in body.proposals:
        # a re-proposal re-points an existing row at the current release
        row = db.execute(
            """
            INSERT INTO govern.candidate_group_l4_proposal (candidate_id, release_id, l4_key, rationale)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (candidate_id, l4_key)
            DO UPDATE SET release_id = EXCLUDED.release_id, rationale = EXCLUDED.rationale
            RETURNING 1
            """,
            (candidate_id, rel, proposal.l4_key, proposal.rationale),
        ).fetchone()
        inserted += 1 if row else 0
    record_audit(db, user.user_id, "PROPOSE_CANDIDATE_GROUP_BRIDGE", "govern.candidate_group_l4_proposal",
                 candidate_id, {"rows": inserted})
    proposals = db.execute(
        "SELECT release_id, l4_key, rationale FROM govern.candidate_group_l4_proposal WHERE candidate_id = %s ORDER BY l4_key",
        (candidate_id,),
    ).fetchall()
    return {"candidate_id": candidate_id, "proposals": proposals}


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
    if new_status == "REJECTED" and candidate["scout_cluster_id"]:
        # rejecting a scouted candidate dismisses its cluster (D-A3): the
        # nightly run only counts new evidence against it from here on, and an
        # Administrator re-opens it by hand
        db.execute(
            """
            UPDATE govern.scout_cluster
               SET status = 'DISMISSED', decided_by = %s, decided_at = now(), decision_note = %s,
                   estimates_since_dismissal = 0,
                   evidence = evidence || jsonb_build_object('estimates_at_dismissal', estimates_count)
             WHERE cluster_id = %s
            """,
            (user.user_id, body.comment, candidate["scout_cluster_id"]))
    record_audit(db, user.user_id, f"CANDIDATE_{body.decision}", "govern.scope_item_candidate",
                 candidate_id, {"comment": body.comment, "scout_cluster_id": str(candidate["scout_cluster_id"]) if candidate["scout_cluster_id"] else None})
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
    # THE OFFERING DECISION, IN THE SAME TRANSACTION (PLAN.md §31.2.8 d). The
    # routing rule picks the offering; the linker picks status and capability
    # from the approved precedent. At or above the auto threshold the row is
    # approved under 'autolink' for a person to confirm; between the two
    # thresholds the offering is approved and the capability waits; below,
    # a PROPOSED suggestion that reaches no rail. Never a silent write: the
    # outcome is audited and returned, and the Candidates screen prints it.
    link = autolink.apply(db, row["si_id"], user.user_id)
    record_audit(db, user.user_id, "AUTOLINK_SCOPE_ITEM", "offering.scope_item_mapping", row["si_id"],
                 {"candidate": str(candidate_id), **{k: (str(v) if v is not None else None) for k, v in link.items() if k != "si_id"}})
    return {"candidate_id": candidate_id, "si_id": row["si_id"], "status": "PUBLISHED", **outcome, "offering_link": link}


# ---------------- bulk actions (PLAN.md §19.3) ----------------

class BulkReviewBody(BaseModel):
    candidate_ids: list[UUID] = Field(min_length=1, max_length=200)
    decision: str = Field(pattern="^(APPROVE|REJECT|RETURN)$")
    comment: str | None = None


class BulkPublishBody(BaseModel):
    candidate_ids: list[UUID] = Field(min_length=1, max_length=200)


@router.post("/candidates/bulk-review")
def bulk_review(body: BulkReviewBody, db=Depends(get_db), user: User = Depends(require_roles(*STEWARDS))):
    """One decision over many candidates: each goes through review_candidate,
    so each is audited on its own; one refusal rolls the whole request back."""
    out = []
    for cid in body.candidate_ids:
        out.append(review_candidate(cid, ReviewBody(decision=body.decision, comment=body.comment), db, user))
    return {"decided": len(out), "decision": body.decision, "candidates": out}


@router.post("/candidates/bulk-publish")
def bulk_publish(body: BulkPublishBody, db=Depends(get_db), user: User = Depends(require_roles(*STEWARDS))):
    """Publish many approved candidates in one transaction, each through
    govern.publish_candidate(). Any that is not APPROVED is named and nothing is
    published — a person approves first, then publishes."""
    rows = db.execute(
        "SELECT candidate_id, status, template_name FROM govern.scope_item_candidate WHERE candidate_id = ANY(%s)",
        (body.candidate_ids,)).fetchall()
    known = {r["candidate_id"]: r for r in rows}
    missing = [str(c) for c in body.candidate_ids if c not in known]
    if missing:
        raise HTTPException(status_code=404, detail={"code": "CANDIDATE_NOT_FOUND", "rule": f"No such candidate: {', '.join(missing)}."})
    unready = [f"{r['template_name']} ({r['status']})" for r in rows if r["status"] not in ("APPROVED", "PUBLISHED")]
    if unready:
        raise HTTPException(status_code=409, detail={
            "code": "CANDIDATE_NOT_APPROVED", "rule": "Only APPROVED candidates publish; approve these first: " + "; ".join(unready)})
    out = [publish_candidate(cid, db, user) for cid in body.candidate_ids]
    return {"published": len(out), "results": out}
