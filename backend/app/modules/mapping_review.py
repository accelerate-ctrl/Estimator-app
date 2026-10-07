"""Capability Mapping Review (flow F11): Platform bridges, Group bridges,
item feature links and capability classifications.

The database enforces the structure — an L4 row whose L3 is not bridged to
the Group's Platform is rejected, and nothing approves before its
prerequisite (triggers trg_check_group_l4 / trg_check_item_feature); those
violations surface here as named errors in the rule's own words. Every
decision is audited. Only APPROVED rows feed the filters, so approvals take
effect immediately through the derived views.
"""
import functools
import json
import os

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..offering_link import resolver
from ..db import current_release_id, get_db
from ..events import record_audit
from .scope_items import _like_escape
from ..identity import GOVERNED, User, require_roles

router = APIRouter(tags=["mapping-review"])

REVIEWERS = GOVERNED   # the admin layer is the Administrator's (identity.GOVERNED)
PROPOSERS = GOVERNED
DECIDABLE = ("PROPOSED", "IN_REVIEW", "STALE")


def _like(q: str | None) -> str | None:
    escaped = _like_escape((q or "").strip().lower())
    return f"%{escaped}%" if escaped else None


def _totals(db, from_clause: str, where: str, params: dict, status_col: str = "b.mapping_status"):
    """The count the filters match, and the count of every status without the
    status filter — so a page can say "showing 50 of 889 approved" and the
    status bar can be labelled from one request (PLAN.md §19.3)."""
    total = db.execute(f"SELECT count(*) AS n FROM {from_clause} {where}", params).fetchone()["n"]  # noqa: S608
    unfiltered = dict(params, status=None)
    counts = {r["s"]: r["n"] for r in db.execute(
        f"SELECT {status_col}::text AS s, count(*) AS n FROM {from_clause} {where} GROUP BY 1",  # noqa: S608
        unfiltered).fetchall()}
    return total, counts


class PlatformLinkProposal(BaseModel):
    platform_name: str
    l3_id: str
    rationale: str | None = None


class GroupLinkProposal(BaseModel):
    platform_name: str
    group_name: str
    l4_key: str
    evidence: str | None = None


class ItemLinkProposal(BaseModel):
    si_id: str
    l4_key: str
    rationale: str | None = None


class ClassificationProposal(BaseModel):
    si_id: str
    rationale: str | None = None


class Decision(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT)$")


def _status_for(decision: str) -> str:
    return "APPROVED" if decision == "APPROVE" else "REJECTED"


def _decide_stale(db, table, where, params, decision, actor):
    """A STALE row's catalogue target vanished from the current release: it can
    be rejected (clearing the queue), never approved — the reviewer proposes a
    replacement row on the current release instead (TRD-LNK-008)."""
    stale = db.execute(
        f"SELECT 1 FROM {table} WHERE {where} AND mapping_status = 'STALE'", params  # noqa: S608 — fixed identifiers
    ).fetchone()
    if not stale:
        return None
    if decision == "APPROVE":
        raise HTTPException(status_code=409, detail={
            "code": "STALE_TARGET_GONE",
            "rule": "This row is STALE: its catalogue target no longer exists in the current release. Propose a replacement row; rejecting this one clears it from the queue."})
    # A natural key can have a STALE row at more than one old release, and this
    # UPDATE has no release_id in its WHERE — so it always decided ALL of them
    # and then returned whichever row the driver handed back first. That is the
    # right OUTCOME (the reviewer is saying this linkage is stale; leaving older
    # copies behind would keep the queue from ever clearing) and the wrong way
    # to report it. Every row it decided is now fetched and the NEWEST is
    # returned, so the answer is deterministic rather than whichever row the
    # driver handed back first; when there was more than one, the response
    # carries `also_rejected_at_releases` so the caller can see it
    # (PLAN.md §25).
    rows = db.execute(
        f"UPDATE {table} SET mapping_status = 'REJECTED', reviewed_by = %(actor)s, reviewed_at = now() WHERE {where} AND mapping_status = 'STALE' RETURNING *",  # noqa: S608
        {**params, "actor": actor},
    ).fetchall()
    if not rows:
        return None
    newest = max(rows, key=lambda r: r["release_id"])
    if len(rows) > 1:
        newest = {**newest, "also_rejected_at_releases": sorted(r["release_id"] for r in rows if r is not newest)}
    return newest


@router.get("/mapping/pending")
def pending_review(db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    rows = db.execute("SELECT * FROM dq.v_pending_review ORDER BY kind, subject").fetchall()
    return {"pending": rows}


# ---------------- platform bridges ----------------

@router.get("/mapping/platform-links")
def list_platform_links(platform: str | None = None, status: str | None = None, q: str | None = None,
                        limit: int = Query(500, ge=1, le=1000), offset: int = Query(0, ge=0),
                        db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    rel = current_release_id(db)
    where = """
         WHERE (b.release_id = %(rel)s OR b.mapping_status = 'STALE')
           AND (%(platform)s::text IS NULL OR b.platform_name = %(platform)s)
           AND (%(status)s::text IS NULL OR b.mapping_status::text = %(status)s)
           AND (%(like)s::text IS NULL OR lower(b.platform_name) LIKE %(like)s OR lower(b.l3_id) LIKE %(like)s
                OR lower(l3.platform_name) LIKE %(like)s)
    """
    params = {"rel": rel, "platform": platform, "status": status, "like": _like(q), "limit": limit, "offset": offset}
    total, counts = _totals(db, "mapping.platform_l3_link b JOIN capref.l3_platform l3 ON l3.release_id = b.release_id AND l3.l3_id = b.l3_id", where, params)
    rows = db.execute(
        f"""
        SELECT b.*, l3.vendor, l3.platform_name AS l3_platform_name
          FROM mapping.platform_l3_link b
          JOIN capref.l3_platform l3 ON l3.release_id = b.release_id AND l3.l3_id = b.l3_id
         {where}
         -- the full key, so paging is stable. The WHERE mixes releases
         -- (release_id = current OR mapping_status = 'STALE'), so two rows can
         -- share platform_name and l3_id and differ only by release; a
         -- non-unique sort then lets a row repeat on one page and vanish from
         -- the next (PLAN.md §25).
         ORDER BY b.platform_name, b.l3_id, b.release_id
         LIMIT %(limit)s OFFSET %(offset)s
        """,  # noqa: S608 — `where` is a fixed fragment; every value is bound
        params,
    ).fetchall()
    return {"release_id": rel, "total": total, "limit": limit, "offset": offset, "counts": counts, "links": rows}


@router.post("/mapping/platform-links", status_code=201)
def propose_platform_link(body: PlatformLinkProposal,
                          db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    rel = current_release_id(db)
    row = db.execute(
        """
        INSERT INTO mapping.platform_l3_link (platform_name, release_id, l3_id, mapping_status, origin, rationale, proposed_by)
        VALUES (%s, %s, %s, 'PROPOSED', 'USER', %s, %s)
        ON CONFLICT (platform_name, release_id, l3_id) DO NOTHING
        RETURNING *
        """,
        (body.platform_name, rel, body.l3_id, body.rationale, user.user_id),
    ).fetchone()
    if row is None:  # idempotent: the natural key already exists
        row = db.execute(
            "SELECT * FROM mapping.platform_l3_link WHERE platform_name = %s AND release_id = %s AND l3_id = %s",
            (body.platform_name, rel, body.l3_id),
        ).fetchone()
        return row
    record_audit(db, user.user_id, "PROPOSE_PLATFORM_LINK", "mapping.platform_l3_link",
                 f"{body.platform_name}/{body.l3_id}", {"release_id": rel})
    return row


@router.post("/mapping/platform-links/{platform_name}/{l3_id}/decision")
def decide_platform_link(platform_name: str, l3_id: str, body: Decision,
                         db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rel = current_release_id(db)
    row = db.execute(
        """
        UPDATE mapping.platform_l3_link
           SET mapping_status = %(status)s, reviewed_by = %(actor)s, reviewed_at = now()
         WHERE platform_name = %(platform)s AND release_id = %(rel)s AND l3_id = %(l3)s
           AND mapping_status::text = ANY(%(decidable)s)
        RETURNING *
        """,
        {"status": _status_for(body.decision), "actor": user.user_id,
         "platform": platform_name, "rel": rel, "l3": l3_id, "decidable": list(DECIDABLE)},
    ).fetchone()
    if row is None:
        row = _decide_stale(db, "mapping.platform_l3_link",
                            "platform_name = %(platform)s AND l3_id = %(l3)s",
                            {"platform": platform_name, "l3": l3_id}, body.decision, user.user_id)
    if row is None:
        _not_decidable(db, "mapping.platform_l3_link",
                       "platform_name = %s AND l3_id = %s", (platform_name, l3_id))
    record_audit(db, user.user_id, f"PLATFORM_LINK_{body.decision}", "mapping.platform_l3_link",
                 f"{platform_name}/{l3_id}", {"release_id": row["release_id"]})
    resolver.catalogue_changed(db)   # editable lines re-freeze their sub-capabilities from the rail (PLAN.md §43)
    return row


# ---------------- group bridges ----------------

@router.get("/mapping/group-links")
def list_group_links(platform: str | None = None, group: str | None = None, status: str | None = None,
                     q: str | None = None,
                     limit: int = Query(500, ge=1, le=1000), offset: int = Query(0, ge=0),
                     db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    rel = current_release_id(db)
    where = """
         WHERE (b.release_id = %(rel)s OR b.mapping_status = 'STALE')
           AND (%(platform)s::text IS NULL OR b.platform_name = %(platform)s)
           AND (%(group)s::text IS NULL OR b.group_name = %(group)s)
           AND (%(status)s::text IS NULL OR b.mapping_status::text = %(status)s)
           AND (%(like)s::text IS NULL OR lower(b.group_name) LIKE %(like)s OR lower(l4.feature_name) LIKE %(like)s
                OR lower(l4.sub_cap_id) LIKE %(like)s)
    """
    params = {"rel": rel, "platform": platform, "group": group, "status": status, "like": _like(q),
              "limit": limit, "offset": offset}
    total, counts = _totals(db, "mapping.group_l4_link b JOIN capref.l4_feature l4 ON l4.release_id = b.release_id AND l4.l4_key = b.l4_key", where, params)
    rows = db.execute(
        f"""
        SELECT b.*, l4.feature_name, l4.l3_id, l4.sub_cap_id,
               l2.sub_cap_name, l2.l1_key, l1.l1_name,
               pb.mapping_status AS platform_bridge_status,
               (pb.mapping_status = 'APPROVED') AS approvable
          FROM mapping.group_l4_link b
          JOIN capref.l4_feature l4 ON l4.release_id = b.release_id AND l4.l4_key = b.l4_key
          JOIN capref.l2_subcapability l2 ON l2.release_id = b.release_id AND l2.sub_cap_id = l4.sub_cap_id
          JOIN capref.l1_capability l1 ON l1.release_id = b.release_id AND l1.l1_key = l2.l1_key
          LEFT JOIN mapping.platform_l3_link pb
            ON pb.platform_name = b.platform_name AND pb.release_id = b.release_id AND pb.l3_id = l4.l3_id
         {where}
         -- ...and here, where dq.v_l4_duplicate_triples proves
         -- (sub_cap_id, l3_id, feature_name) is not unique in capref.l4_feature
         ORDER BY b.platform_name, b.group_name, l4.sub_cap_id, l4.feature_name, b.l4_key, b.release_id
         LIMIT %(limit)s OFFSET %(offset)s
        """,  # noqa: S608 — `where` is a fixed fragment; every value is bound
        params,
    ).fetchall()
    return {"release_id": rel, "total": total, "limit": limit, "offset": offset, "counts": counts, "links": rows}


@router.post("/mapping/group-links", status_code=201)
def propose_group_link(body: GroupLinkProposal,
                       db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    rel = current_release_id(db)
    row = db.execute(
        """
        INSERT INTO mapping.group_l4_link (platform_name, group_name, release_id, l4_key, mapping_status, origin, evidence, proposed_by)
        VALUES (%s, %s, %s, %s, 'PROPOSED', 'USER', %s, %s)
        ON CONFLICT (platform_name, group_name, release_id, l4_key) DO NOTHING RETURNING *
        """,
        (body.platform_name, body.group_name, rel, body.l4_key, body.evidence, user.user_id),
    ).fetchone()
    if row is None:  # idempotent: the row already exists
        return db.execute(
            "SELECT * FROM mapping.group_l4_link WHERE platform_name = %s AND group_name = %s AND release_id = %s AND l4_key = %s",
            (body.platform_name, body.group_name, rel, body.l4_key),
        ).fetchone()
    record_audit(db, user.user_id, "PROPOSE_GROUP_LINK", "mapping.group_l4_link",
                 f"{body.platform_name}/{body.group_name}/{body.l4_key}", {"release_id": rel})
    return row


@router.post("/mapping/group-links/{platform_name}/{group_name}/{l4_key}/decision")
def decide_group_link_row(platform_name: str, group_name: str, l4_key: str, body: Decision,
                          db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rel = current_release_id(db)
    # the trigger re-checks structure on UPDATE: approving before the Platform
    # bridge is APPROVED raises and surfaces as PLATFORM_BRIDGE_NOT_APPROVED
    row = db.execute(
        """
        UPDATE mapping.group_l4_link
           SET mapping_status = %(status)s, reviewed_by = %(actor)s, reviewed_at = now()
         WHERE platform_name = %(platform)s AND group_name = %(group)s AND release_id = %(rel)s AND l4_key = %(l4)s
           AND mapping_status::text = ANY(%(decidable)s)
        RETURNING *
        """,
        {"status": _status_for(body.decision), "actor": user.user_id, "platform": platform_name,
         "group": group_name, "rel": rel, "l4": l4_key, "decidable": list(DECIDABLE)},
    ).fetchone()
    if row is None:
        row = _decide_stale(db, "mapping.group_l4_link",
                            "platform_name = %(platform)s AND group_name = %(group)s AND l4_key = %(l4)s",
                            {"platform": platform_name, "group": group_name, "l4": l4_key},
                            body.decision, user.user_id)
    if row is None:
        _not_decidable(db, "mapping.group_l4_link",
                       "platform_name = %s AND group_name = %s AND l4_key = %s",
                       (platform_name, group_name, l4_key))
    record_audit(db, user.user_id, f"GROUP_LINK_{body.decision}", "mapping.group_l4_link",
                 f"{platform_name}/{group_name}/{l4_key}", {"release_id": row["release_id"]})
    resolver.catalogue_changed(db)   # editable lines re-freeze their sub-capabilities from the rail (PLAN.md §43)
    return row


# ---------------- item feature links ----------------

@router.get("/mapping/item-links")
def list_item_links(si_id: str | None = None, status: str | None = None, q: str | None = None,
                    limit: int = Query(500, ge=1, le=1000), offset: int = Query(0, ge=0),
                    db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    rel = current_release_id(db)
    where = """
         WHERE (f.release_id = %(rel)s OR f.mapping_status = 'STALE')
           AND (%(si)s::text IS NULL OR f.si_id = %(si)s)
           AND (%(status)s::text IS NULL OR f.mapping_status::text = %(status)s)
           AND (%(like)s::text IS NULL OR lower(f.si_id) LIKE %(like)s OR lower(s.template_name) LIKE %(like)s
                OR lower(l4.feature_name) LIKE %(like)s OR lower(l4.sub_cap_id) LIKE %(like)s)
    """
    params = {"rel": rel, "si": si_id, "status": status, "like": _like(q), "limit": limit, "offset": offset}
    total, counts = _totals(db, "mapping.scope_item_feature_link f JOIN gsim.scope_item s ON s.si_id = f.si_id JOIN capref.l4_feature l4 ON l4.release_id = f.release_id AND l4.l4_key = f.l4_key", where, params, status_col="f.mapping_status")
    rows = db.execute(
        f"""
        SELECT f.*, l4.feature_name, l4.l3_id, l4.sub_cap_id,
               g.mapping_status AS group_bridge_status,
               (g.mapping_status = 'APPROVED') AS approvable
          FROM mapping.scope_item_feature_link f
          JOIN gsim.scope_item s ON s.si_id = f.si_id
          JOIN capref.l4_feature l4 ON l4.release_id = f.release_id AND l4.l4_key = f.l4_key
          LEFT JOIN mapping.group_l4_link g
            ON g.platform_name = s.platform_name AND g.group_name = s.group_name
           AND g.release_id = f.release_id AND g.l4_key = f.l4_key
         {where}
         ORDER BY f.si_id, l4.sub_cap_id, l4.feature_name, f.l4_key, f.release_id
         LIMIT %(limit)s OFFSET %(offset)s
        """,  # noqa: S608 — `where` is a fixed fragment; every value is bound
        params,
    ).fetchall()
    return {"release_id": rel, "total": total, "limit": limit, "offset": offset, "counts": counts, "links": rows}


@router.post("/mapping/item-links", status_code=201)
def propose_item_link(body: ItemLinkProposal,
                      db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    rel = current_release_id(db)
    # the trigger rejects a row outside the item's Group bridge (never widened)
    row = db.execute(
        """
        INSERT INTO mapping.scope_item_feature_link (si_id, release_id, l4_key, mapping_status, origin, rationale, proposed_by)
        VALUES (%s, %s, %s, 'PROPOSED', 'USER', %s, %s)
        ON CONFLICT (si_id, release_id, l4_key) DO NOTHING RETURNING *
        """,
        (body.si_id, rel, body.l4_key, body.rationale, user.user_id),
    ).fetchone()
    if row is None:
        return db.execute(
            "SELECT * FROM mapping.scope_item_feature_link WHERE si_id = %s AND release_id = %s AND l4_key = %s",
            (body.si_id, rel, body.l4_key),
        ).fetchone()
    record_audit(db, user.user_id, "PROPOSE_ITEM_LINK", "mapping.scope_item_feature_link",
                 f"{body.si_id}/{body.l4_key}", {"release_id": rel})
    return row


@router.post("/mapping/item-links/{si_id}/{l4_key}/decision")
def decide_item_link(si_id: str, l4_key: str, body: Decision,
                     db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    rel = current_release_id(db)
    row = db.execute(
        """
        UPDATE mapping.scope_item_feature_link
           SET mapping_status = %(status)s, reviewed_by = %(actor)s, reviewed_at = now()
         WHERE si_id = %(si)s AND release_id = %(rel)s AND l4_key = %(l4)s
           AND mapping_status::text = ANY(%(decidable)s)
        RETURNING *
        """,
        {"status": _status_for(body.decision), "actor": user.user_id,
         "si": si_id, "rel": rel, "l4": l4_key, "decidable": list(DECIDABLE)},
    ).fetchone()
    if row is None:
        row = _decide_stale(db, "mapping.scope_item_feature_link",
                            "si_id = %(si)s AND l4_key = %(l4)s",
                            {"si": si_id, "l4": l4_key}, body.decision, user.user_id)
    if row is None:
        _not_decidable(db, "mapping.scope_item_feature_link",
                       "si_id = %s AND l4_key = %s", (si_id, l4_key))
    record_audit(db, user.user_id, f"ITEM_LINK_{body.decision}", "mapping.scope_item_feature_link",
                 f"{si_id}/{l4_key}", {"release_id": row["release_id"]})
    resolver.catalogue_changed(db)   # editable lines re-freeze their sub-capabilities from the rail (PLAN.md §43)
    return row


# ---------------- capability classifications ----------------

@router.post("/mapping/capability-classifications", status_code=201)
def propose_capability_classification(body: ClassificationProposal,
                                      db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    row = db.execute(
        """
        INSERT INTO mapping.scope_item_classification (si_id, domain, classification, rationale, mapping_status, origin, proposed_by)
        VALUES (%s, 'CAPABILITY', 'NO_CAPABILITY_LINK', %s, 'PROPOSED', 'USER', %s)
        ON CONFLICT (si_id, domain) DO NOTHING RETURNING *
        """,
        (body.si_id, body.rationale, user.user_id),
    ).fetchone()
    if row is None:
        return db.execute(
            "SELECT * FROM mapping.scope_item_classification WHERE si_id = %s AND domain = 'CAPABILITY'",
            (body.si_id,),
        ).fetchone()
    record_audit(db, user.user_id, "PROPOSE_CAPABILITY_CLASSIFICATION", "mapping.scope_item_classification",
                 f"{body.si_id}/CAPABILITY", None)
    return row


@router.post("/mapping/capability-classifications/{si_id}/decision")
def decide_capability_classification(si_id: str, body: Decision,
                                     db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    row = db.execute(
        """
        UPDATE mapping.scope_item_classification
           SET mapping_status = %(status)s, reviewed_by = %(actor)s, reviewed_at = now()
         WHERE si_id = %(si)s AND domain = 'CAPABILITY' AND mapping_status::text = ANY(%(decidable)s)
        RETURNING *
        """,
        {"status": _status_for(body.decision), "actor": user.user_id, "si": si_id, "decidable": list(DECIDABLE)},
    ).fetchone()
    if row is None:
        _not_decidable(db, "mapping.scope_item_classification",
                       "si_id = %s AND domain = 'CAPABILITY'", (si_id,))
    record_audit(db, user.user_id, f"CAPABILITY_CLASSIFICATION_{body.decision}",
                 "mapping.scope_item_classification", f"{si_id}/CAPABILITY", None)
    resolver.catalogue_changed(db)   # editable lines re-freeze their sub-capabilities from the rail (PLAN.md §43)
    return row


def _not_decidable(db, table, where, params):
    exists = db.execute(f"SELECT 1 FROM {table} WHERE {where}", params).fetchone()  # noqa: S608 — fixed identifiers
    if exists:
        raise HTTPException(status_code=409, detail={
            "code": "NOT_AWAITING_REVIEW", "rule": "This row is not awaiting review."})
    raise HTTPException(status_code=404, detail={"code": "ROW_NOT_FOUND", "rule": "No such mapping row."})


# ---------------- Stage D: reviewing the linkage a Group at a time ----------------

class GroupVerdict(BaseModel):
    verdict: str = Field(pattern="^(CONFIRMED|CORRECTED)$")
    note: str | None = None


@router.get("/mapping/groups")
def list_groups_for_review(reviewed: bool | None = None, platform: str | None = None,
                           db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    """The Group worklist: every (Platform, Group) with what its linkage looks
    like and whether anyone has actually looked at it for this release.

    The bulk approval stamps `reviewed_by` on the rows, so that field cannot
    answer "has this Group been looked at" — mapping.group_review can, because
    only a person opening the Group writes to it.
    """
    rel = current_release_id(db)
    rows = db.execute(
        """
        SELECT g.platform_name, g.group_name,
               count(DISTINCT s.si_id) AS items,
               count(DISTINCT l.l4_key) AS l4_rows,
               count(DISTINCT l.l4_key) FILTER (WHERE l.mapping_status = 'APPROVED') AS approved_l4_rows,
               count(DISTINCT f.sub_cap_id) FILTER (WHERE l.mapping_status = 'APPROVED') AS sub_capabilities,
               count(DISTINCT n.si_id) FILTER (WHERE n.mapping_status = 'APPROVED') AS narrowed_items,
               b.mapping_status::text AS platform_bridge_status,
               -- who approved the rows, and when: the bulk pass stamps every row with the
               -- same name and moment, so min() and max() report that pass faithfully
               min(l.reviewed_by) FILTER (WHERE l.mapping_status = 'APPROVED') AS approved_by,
               max(l.reviewed_at) FILTER (WHERE l.mapping_status = 'APPROVED') AS approved_at,
               v.verdict, v.note, v.reviewed_by, v.reviewed_at
          FROM gsim.scope_item_group g
          LEFT JOIN gsim.scope_item s
            ON s.platform_name = g.platform_name AND s.group_name = g.group_name AND s.lifecycle_status = 'PUBLISHED'
          LEFT JOIN mapping.group_l4_link l
            ON l.platform_name = g.platform_name AND l.group_name = g.group_name AND l.release_id = %(rel)s
          LEFT JOIN capref.l4_feature f ON f.release_id = %(rel)s AND f.l4_key = l.l4_key
          LEFT JOIN mapping.scope_item_feature_link n ON n.si_id = s.si_id AND n.release_id = %(rel)s
          LEFT JOIN LATERAL (
            SELECT min(p.mapping_status::text)::mapping.mapping_status AS mapping_status
              FROM mapping.platform_l3_link p
             WHERE p.platform_name = g.platform_name AND p.release_id = %(rel)s
          ) b ON true
          LEFT JOIN mapping.group_review v
            ON v.platform_name = g.platform_name AND v.group_name = g.group_name AND v.release_id = %(rel)s
         WHERE (%(platform)s::text IS NULL OR g.platform_name = %(platform)s)
         GROUP BY g.platform_name, g.group_name, b.mapping_status, v.verdict, v.note, v.reviewed_by, v.reviewed_at
         ORDER BY (v.reviewed_at IS NOT NULL), g.platform_name, g.group_name
        """,
        {"rel": rel, "platform": platform},
    ).fetchall()
    if reviewed is not None:
        rows = [r for r in rows if (r["reviewed_at"] is not None) == reviewed]
    return {
        "release_id": rel,
        "total": len(rows),
        "awaiting_review": sum(1 for r in rows if r["reviewed_at"] is None),
        "approved_not_confirmed": sum(1 for r in rows if r["reviewed_at"] is None and r["approved_l4_rows"]),
        "groups": rows,
    }


# The seed resolved each prototype witness (item, L2, L3, feature name) to one
# catalogue L4 row. Where the name matched nothing it took EVERY L4 of that
# (L2, L3) pair — 43 of 575 links — and those rows are weaker evidence than the
# 532 exact matches. The discovery output records exactly which, so the review
# screen can say so beside the row instead of showing both kinds alike.
_UNRESOLVED_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
    "handoff", "discovery", "prototype_witness_unresolved.json")


@functools.lru_cache(maxsize=1)
def _pair_resolved_witnesses() -> dict[tuple[str, str], list[str]]:
    """(sub_cap_id, l3_id) -> the items whose witness fell back to the pair."""
    try:
        with open(_UNRESOLVED_PATH, encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError):
        return {}
    out: dict[tuple[str, str], list[str]] = {}
    for si_id, sub_cap_id, l3_id, _name, _n in rows:
        out.setdefault((sub_cap_id, l3_id), []).append(si_id)
    return out


@router.get("/mapping/groups/{platform_name}/{group_name}")
def group_for_review(platform_name: str, group_name: str,
                     db=Depends(get_db), user: User = Depends(require_roles(*PROPOSERS))):
    """One Group, with the catalogue evidence beside every row a reviewer has to
    judge: the Platform's L3 bridges (the justification), the Group's L4 rows
    (the evidence), and each item's own narrowing onto a subset of them."""
    rel = current_release_id(db)
    if db.execute(
        "SELECT 1 FROM gsim.scope_item_group WHERE platform_name = %s AND group_name = %s",
        (platform_name, group_name),
    ).fetchone() is None:
        raise HTTPException(status_code=404, detail={
            "code": "GROUP_NOT_FOUND", "rule": f"No Scope Item Group '{group_name}' under '{platform_name}'."})

    platform_links = db.execute(
        """
        SELECT p.l3_id, l3.platform_name AS l3_platform_name, l3.vendor, l3.description,
               p.mapping_status::text AS mapping_status, p.origin::text AS origin, p.rationale
          FROM mapping.platform_l3_link p
          JOIN capref.l3_platform l3 ON l3.release_id = p.release_id AND l3.l3_id = p.l3_id
         WHERE p.platform_name = %(p)s AND p.release_id = %(rel)s
         ORDER BY p.l3_id
        """,
        {"p": platform_name, "rel": rel},
    ).fetchall()

    l4_rows = db.execute(
        """
        SELECT l.l4_key, l.mapping_status::text AS mapping_status, l.origin::text AS origin, l.evidence,
               f.feature_name, f.sub_cap_id, s2.sub_cap_name, s2.l1_key, l1.l1_name, f.l3_id,
               f.customization_level, f.reference_url,
               (SELECT p.mapping_status::text FROM mapping.platform_l3_link p
                 WHERE p.platform_name = %(p)s AND p.release_id = %(rel)s AND p.l3_id = f.l3_id) AS platform_bridge_status,
               count(DISTINCT n.si_id) FILTER (WHERE n.mapping_status = 'APPROVED') AS items_narrowed_onto_it
          FROM mapping.group_l4_link l
          JOIN capref.l4_feature f ON f.release_id = l.release_id AND f.l4_key = l.l4_key
          JOIN capref.l2_subcapability s2 ON s2.release_id = l.release_id AND s2.sub_cap_id = f.sub_cap_id
          JOIN capref.l1_capability l1 ON l1.release_id = l.release_id AND l1.l1_key = s2.l1_key
          LEFT JOIN mapping.scope_item_feature_link n ON n.release_id = l.release_id AND n.l4_key = l.l4_key
         WHERE l.platform_name = %(p)s AND l.group_name = %(g)s AND l.release_id = %(rel)s
         GROUP BY l.l4_key, l.mapping_status, l.origin, l.evidence, f.feature_name, f.sub_cap_id,
                  s2.sub_cap_name, s2.l1_key, l1.l1_name, f.l3_id, f.customization_level, f.reference_url
         ORDER BY f.sub_cap_id, f.feature_name
        """,
        {"p": platform_name, "g": group_name, "rel": rel},
    ).fetchall()

    # mark the L4 rows whose witness in this Group was resolved by pair, naming the
    # items that put them there; those rows list first, because they are the ones
    # a reviewer most needs to look at
    pair = _pair_resolved_witnesses()
    group_items = {r["si_id"] for r in db.execute(
        "SELECT si_id FROM gsim.scope_item WHERE platform_name = %s AND group_name = %s",
        (platform_name, group_name)).fetchall()}
    for row in l4_rows:
        witnesses = [si for si in pair.get((row["sub_cap_id"], row["l3_id"]), []) if si in group_items]
        row["resolved_by_pair"] = bool(witnesses)
        row["pair_witnesses"] = sorted(set(witnesses))
    l4_rows.sort(key=lambda r: (not r["resolved_by_pair"], r["sub_cap_id"], r["feature_name"]))

    items = db.execute(
        """
        SELECT s.si_id, s.template_name, s.role_name,
               coalesce(json_agg(DISTINCT jsonb_build_object(
                 'l4_key', n.l4_key, 'feature_name', f.feature_name,
                 'sub_cap_id', f.sub_cap_id, 'mapping_status', n.mapping_status::text
               )) FILTER (WHERE n.l4_key IS NOT NULL), '[]') AS narrowing,
               (SELECT array_agg(DISTINCT c.sub_cap_id ORDER BY c.sub_cap_id)
                  FROM mapping.v_scope_item_capability c
                 WHERE c.si_id = s.si_id AND c.release_id = %(rel)s) AS effective_sub_cap_ids
          FROM gsim.scope_item s
          LEFT JOIN mapping.scope_item_feature_link n ON n.si_id = s.si_id AND n.release_id = %(rel)s
          LEFT JOIN capref.l4_feature f ON f.release_id = %(rel)s AND f.l4_key = n.l4_key
         WHERE s.platform_name = %(p)s AND s.group_name = %(g)s AND s.lifecycle_status = 'PUBLISHED'
         GROUP BY s.si_id, s.template_name, s.role_name
         ORDER BY s.si_id
        """,
        {"p": platform_name, "g": group_name, "rel": rel},
    ).fetchall()

    review = db.execute(
        "SELECT verdict, note, reviewed_by, reviewed_at FROM mapping.group_review "
        "WHERE platform_name = %s AND group_name = %s AND release_id = %s",
        (platform_name, group_name, rel),
    ).fetchone()

    return {"release_id": rel, "platform_name": platform_name, "group_name": group_name,
            "platform_links": platform_links, "l4_rows": l4_rows, "items": items, "review": review}


@router.post("/mapping/groups/{platform_name}/{group_name}/review")
def record_group_review(platform_name: str, group_name: str, body: GroupVerdict,
                        db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    """"I have looked at this Group." CONFIRMED means the seeded evidence was
    right; CORRECTED means it was not and the reviewer changed it first — which
    is why a note is required for that verdict."""
    rel = current_release_id(db)
    if db.execute(
        "SELECT 1 FROM gsim.scope_item_group WHERE platform_name = %s AND group_name = %s",
        (platform_name, group_name),
    ).fetchone() is None:
        raise HTTPException(status_code=404, detail={
            "code": "GROUP_NOT_FOUND", "rule": f"No Scope Item Group '{group_name}' under '{platform_name}'."})
    if body.verdict == "CORRECTED" and not (body.note or "").strip():
        raise HTTPException(status_code=422, detail={
            "code": "CORRECTION_REQUIRES_A_NOTE",
            "rule": "Say what you corrected — a correction without a reason is not reviewable by the next person."})
    row = db.execute(
        """
        INSERT INTO mapping.group_review (platform_name, group_name, release_id, verdict, note, reviewed_by)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (platform_name, group_name, release_id)
        DO UPDATE SET verdict = EXCLUDED.verdict, note = EXCLUDED.note,
                      reviewed_by = EXCLUDED.reviewed_by, reviewed_at = now()
        RETURNING *
        """,
        (platform_name, group_name, rel, body.verdict, (body.note or "").strip() or None, user.user_id),
    ).fetchone()
    record_audit(db, user.user_id, "REVIEW_GROUP_LINKAGE", "mapping.group_review",
                 f"{platform_name}/{group_name}", {"release_id": rel, "verdict": body.verdict})
    return row


# ---------------- bulk decisions (PLAN.md §19.3) ----------------
# Every row still passes its trigger and writes its own audit row; a refused
# row rolls the whole request back, so a bulk decision is all or nothing.

class BulkDecision(BaseModel):
    keys: list[dict] = Field(min_length=1, max_length=500)
    decision: str = Field(pattern="^(APPROVE|REJECT)$")


@router.post("/mapping/platform-links/bulk-decision")
def bulk_decide_platform_links(body: BulkDecision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    out = [decide_platform_link(k["platform_name"], k["l3_id"], Decision(decision=body.decision), db, user) for k in body.keys]
    return {"decided": len(out), "decision": body.decision}


@router.post("/mapping/group-links/bulk-decision")
def bulk_decide_group_links(body: BulkDecision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    out = [decide_group_link_row(k["platform_name"], k["group_name"], k["l4_key"], Decision(decision=body.decision), db, user)
           for k in body.keys]
    return {"decided": len(out), "decision": body.decision}


@router.post("/mapping/item-links/bulk-decision")
def bulk_decide_item_links(body: BulkDecision, db=Depends(get_db), user: User = Depends(require_roles(*REVIEWERS))):
    out = [decide_item_link(k["si_id"], k["l4_key"], Decision(decision=body.decision), db, user) for k in body.keys]
    return {"decided": len(out), "decision": body.decision}
