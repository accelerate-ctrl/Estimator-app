"""Scope Item maintenance — the Administrator's hands on an item that already
exists in the Global Scope Item Master.

Two things live here that nothing else in the application can do.

**Removing an item.** Retirement is the reversible one: gsim.scope_item carries
PUBLISHED and RETIRED, and every view, filter and rail reads only PUBLISHED, so
a retired item leaves the catalogue, the rails and the add-to-estimate picker
at once while its row stays where estimate lines, import matches and publication
events still point at it. Permanent deletion is the other one, for an item that
should never have been in the master: it takes the row, and it is refused while
anything still points at it — the API names what, rather than cascading through
an estimate's frozen attribution. What went, and why, is recorded in
govern.scope_item_deletion, which the application can write once and never
rewrite.

**Mapping an item by hand.** The seeded linkage binds an item through its Group;
manual mapping is how an Administrator says "this particular item is these
sub-capabilities and not the rest of its Group's". It writes the same
mapping.scope_item_feature_link narrowing rows the review queue does, in one
transaction, with the reason on every row — never a new column on the item, and
never wider than the Group's own bridge, which the database enforces on its own
(trg_check_item_feature). Widening is possible, deliberately separate, and
states its consequence: it changes the Group, so it reaches the Group's other
items too.

Offerings are not set here either, but for a different reason than before
(migration 0016, PLAN.md §31.2): an item's offering is a reviewed DECISION in
offering.scope_item_mapping — status, offering, data product, capability, the rule and the
reason — made on Offering Mapping Review, not derived from the capability
mapping. The decision is returned with every mapping read so the two halves of
the item are seen together.
"""
from decimal import Decimal
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import AfterValidator, BaseModel, Field

from ..offering_link import resolver
from ..db import current_release_id, get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles
from ..offering_link import integrity
from ..offering_link.labels import decision_label
from .scope_items import _like_escape

router = APIRouter(tags=["scope-item-admin"])

ADMINS = GOVERNED   # the admin layer is the Administrator's (identity.GOVERNED)

# What a permanent deletion is refused for.
#
# It used to be six things, and five of them were wrong. The rule read "an item
# may be deleted unless it was created here": publishing a candidate writes a
# govern.publication_event and sets scope_item_candidate.published_si_id
# (govern.publish_candidate), and BOTH of those were blockers — so every item an
# Administrator added through the application was undeletable from the instant
# it existed, while the 387 workbook items, having no candidate, deleted freely.
# Exactly backwards, and the product owner said so: an item is an item, whatever
# put it there (2026-09-08).
#
# The principle was right and applied to the wrong rows. A deletion must not
# rewrite what happened. But a publication event and its candidate are the
# item's own birth certificate — refusing on them says "you may not delete this
# because it exists", which is circular. The database agrees: every reference
# from a record-of-what-happened is nullable (import_row.matched_si_id,
# scope_item_candidate.published_si_id, pattern_change.si_id) or carries no
# foreign key at all (insight.estimate_event names the item as plain text). Only
# publication_event.si_id is NOT NULL, so that row goes — into removed_linkage
# first, which is the deletion record's column for exactly this.
#
# One thing genuinely still blocks, and the schema of record is what says so:
# estimate_line carries CONSTRAINT line_gsim_needs_si (line_kind = 'CUSTOM' OR
# si_id IS NOT NULL). A LIBRARY line must name its Scope Item, so an item
# somebody has put in an estimate is retired rather than deleted — retirement
# keeps the row and the estimate goes on resolving.
#
# A CUSTOM line is not that. Publishing a candidate back-fills si_id onto the
# custom line it came from and leaves line_kind CUSTOM, and the constraint
# allows a custom line no si_id at all — so that reference releases cleanly and
# the line returns to being what it is, carrying the snapshot it always had.
# Without this an Administrator still could not delete the item they had just
# added, because the line that proposed it was holding it.
#
# A custom line in a revision that is NO LONGER EDITABLE is a third case. The
# foreign key from estimate_line.si_id means the reference has to be released
# before the item can go, and releasing it edits that revision — which is the
# one thing a SUPERSEDED, SUBMITTED or APPROVED revision never allows, and which
# would change its calculation input hash, so its export could never again cite
# the run it was calculated with (PLAN.md §25.3, the same mechanism as §25.2). So
# the deletion is refused instead, and the item is retired through its lifecycle
# rather than deleted: retirement keeps the row and nobody's frozen work moves.
BLOCKERS = (
    ("estimate_lines_from_library", "it has been put into estimates from the library, and a library line must name its Scope Item"),
    ("estimate_lines_custom_frozen", "a custom line in a revision that is no longer editable proposed it, and releasing that reference would rewrite a frozen revision — retire the item instead"),
    # write-once records that name the item: they are history, not references to release (QA 2026-10-07)
    ("edit_records", "it was edited after publication and the edit record must keep naming it — retire the item instead"),
    ("scout_matches", "the custom-scope scout matched a cluster to it and that match must keep naming it — retire the item instead"),
)
# These go with the item, in the same transaction: they say nothing without it.
REMOVED_WITH_ITEM = ("narrowing_rows", "classifications", "offering_exceptions", "sales_play_links",
                     "offering_links", "offering_secondary_links",
                     "usage_stats", "cooccurrence_rows", "pattern_changes_open",
                     "pattern_changes_decided", "publication_events")
# These are records of what happened. They stay; they stop naming the item.
# insight.estimate_event is not among them: it has no foreign key and is
# append-only, so the journal goes on saying what it always said.
DETACHED_FROM_ITEM = ("estimate_lines_custom", "import_rows", "candidates")

CAPABILITY_CLASSIFICATIONS = ("NO_CAPABILITY_LINK", "SERVICE_ACTIVITY")


def _stated(value: str) -> str:
    """A reason has to say something. Whitespace passes a minimum length and
    says nothing, so it is rejected here rather than stored as an empty
    rationale on every row it was supposed to explain."""
    text = value.strip()
    if not text:
        raise ValueError("say why — a change without a reason is not reviewable by the next person")
    return text


Reason = Annotated[str, AfterValidator(_stated)]


class LifecycleBody(BaseModel):
    status: str = Field(pattern="^(PUBLISHED|RETIRED)$")
    reason: Reason


class DeleteBody(BaseModel):
    reason: Reason
    confirm_si_id: Reason


class MappingBody(BaseModel):
    """The sub-capabilities this item is bound to. An empty list clears the
    item's own rows and returns it to its Group's defaults — which is a
    different statement from "no capability", and is why it is not a delete."""
    sub_cap_ids: list[str] = Field(default_factory=list, max_length=40)
    reason: Reason


class WidenBody(BaseModel):
    sub_cap_ids: list[str] = Field(min_length=1, max_length=20)
    reason: Reason


class ClassificationBody(BaseModel):
    classification: str | None = None
    reason: Reason


class FieldsBody(BaseModel):
    """The editable fields of a published item (PLAN.md §31.4.2). A field left
    out is not touched; a field sent as null or blank is emptied (blanks stay
    blank — nothing is filled) where the source allows a blank. Platform and
    Group are named here only so a request that sends them is refused with the
    rule, not silently ignored."""
    template_name: str | None = None
    description: str | None = None
    assumptions: str | None = None
    estimating_factor: str | None = None
    role_name: str | None = None
    # the column is numeric(8,2): what is stored is what is recorded
    level_1_hours: Decimal | None = Field(None, ge=0, max_digits=8, decimal_places=2)
    level_2_hours: Decimal | None = Field(None, ge=0, max_digits=8, decimal_places=2)
    level_3_hours: Decimal | None = Field(None, ge=0, max_digits=8, decimal_places=2)
    scoping_guidance: str | None = None
    scoping_questions: str | None = None
    platform_name: str | None = None
    group_name: str | None = None
    reason: Reason
    refresh_editable_lines: bool = True


EDITABLE_FIELDS = ("template_name", "description", "assumptions", "estimating_factor", "role_name",
                   "level_1_hours", "level_2_hours", "level_3_hours", "scoping_guidance", "scoping_questions")
REQUIRED_FIELDS = ("template_name", "description", "role_name", "level_1_hours", "level_2_hours", "level_3_hours")
# the snapshot column each editable field refreshes on an estimate line
SNAP_OF = {"template_name": "snap_template_name", "description": "snap_description", "assumptions": "snap_assumptions",
           "estimating_factor": "snap_estimating_factor", "role_name": "snap_role",
           "level_1_hours": "snap_level_1_hours", "level_2_hours": "snap_level_2_hours", "level_3_hours": "snap_level_3_hours",
           "scoping_guidance": "snap_scoping_guidance", "scoping_questions": "snap_scoping_questions"}


# ---------------- shared reads ----------------

def _item(db, si_id: str, lock: bool = False):
    """`lock` takes FOR UPDATE on the row. Inserting an estimate line takes
    FOR KEY SHARE on the item it points at, so holding FOR UPDATE across the
    "is anything using this?" check and the delete makes the two orderings the
    only ones possible: the line is added and the delete is refused, or the
    delete happens and the line insert fails. Without it the check can pass
    against a line that commits a moment later."""
    row = db.execute(
        f"""
        SELECT si_id, platform_name, group_name, template_name, description, assumptions,
               estimating_factor, role_name, level_1_hours, level_2_hours, level_3_hours,
               scoping_guidance, scoping_questions, lifecycle_status, source_row_hash,
               created_at, updated_at
          FROM gsim.scope_item WHERE si_id = %s {'FOR UPDATE' if lock else ''}
        """,  # noqa: S608 — a fixed literal chosen by a boolean
        (si_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={
            "code": "SCOPE_ITEM_NOT_FOUND", "rule": f"No Scope Item {si_id} in the Global Scope Item Master."})
    return row


def _dependants(db, si_id: str) -> dict:
    """Everything in the database that points at this item, counted in one pass."""
    return db.execute(
        """
        SELECT
          (SELECT count(*) FROM estimate.estimate_line WHERE si_id = %(si)s)                    AS estimate_lines,
          (SELECT count(*) FROM estimate.estimate_line
            WHERE si_id = %(si)s AND line_kind = 'GSIM')                                        AS estimate_lines_from_library,
          (SELECT count(*) FROM estimate.estimate_line
            WHERE si_id = %(si)s AND line_kind = 'CUSTOM')                                      AS estimate_lines_custom,
          (SELECT count(*) FROM estimate.estimate_line l
             JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
            WHERE l.si_id = %(si)s AND l.line_kind = 'CUSTOM'
              AND r.status NOT IN ('DRAFT','CALCULATED'))                                       AS estimate_lines_custom_frozen,
          (SELECT count(DISTINCT r.estimate_id) FROM estimate.estimate_line l
             JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
            WHERE l.si_id = %(si)s)                                                             AS estimates,
          (SELECT count(*) FROM insight.estimate_event WHERE si_id = %(si)s)                    AS estimate_events,
          (SELECT count(*) FROM estimate.import_row WHERE matched_si_id = %(si)s)               AS import_rows,
          (SELECT count(*) FROM govern.publication_event WHERE si_id = %(si)s)                  AS publication_events,
          (SELECT count(*) FROM govern.scope_item_candidate WHERE published_si_id = %(si)s)     AS candidates,
          (SELECT count(*) FROM insight.scope_item_usage_stats WHERE si_id = %(si)s)            AS usage_stats,
          (SELECT count(*) FROM insight.scope_item_cooccurrence
            WHERE si_id_a = %(si)s OR si_id_b = %(si)s)                                          AS cooccurrence_rows,
          (SELECT count(*) FROM insight.pattern_change
            WHERE si_id = %(si)s AND status = 'OPEN')                                            AS pattern_changes_open,
          (SELECT count(*) FROM insight.pattern_change
            WHERE si_id = %(si)s AND status <> 'OPEN')                                           AS pattern_changes_decided,
          (SELECT count(*) FROM mapping.scope_item_feature_link WHERE si_id = %(si)s)           AS narrowing_rows,
          (SELECT count(*) FROM mapping.scope_item_classification WHERE si_id = %(si)s)         AS classifications,
          (SELECT count(*) FROM mapping.scope_item_offering_exception WHERE si_id = %(si)s)     AS offering_exceptions,
          (SELECT count(*) FROM mapping.scope_item_sales_play_link WHERE si_id = %(si)s)        AS sales_play_links,
          (SELECT count(*) FROM offering.scope_item_mapping WHERE si_id = %(si)s)                AS offering_links,
          (SELECT count(*) FROM offering.scope_item_link WHERE si_id = %(si)s AND NOT is_primary)  AS offering_secondary_links,
          (SELECT count(*) FROM govern.scope_item_edit WHERE si_id = %(si)s)                      AS edit_records,
          (SELECT count(*) FROM govern.scout_cluster WHERE matched_si_id = %(si)s)                AS scout_matches
        """,
        {"si": si_id},
    ).fetchone()


def _blocking(dependants: dict) -> list[dict]:
    return [{"kind": kind, "count": dependants[kind], "because": because}
            for kind, because in BLOCKERS if dependants[kind]]


def _resolves_without_classification(db, si_id: str, rel: int) -> list[str]:
    """What the item would resolve to with no classification in the way.

    mapping.v_scope_item_capability cannot answer this while a SERVICE_ACTIVITY
    row is excluding the item from it — reading the view would report "nothing"
    for exactly the item whose classification is the thing being changed. This
    is the view's own rule with that one clause left out: the Group's approved
    rows, narrowed to the item's own where it has any.
    """
    rows = db.execute(
        """
        SELECT DISTINCT l4.sub_cap_id
          FROM gsim.scope_item s
          JOIN mapping.group_l4_link g
            ON g.platform_name = s.platform_name AND g.group_name = s.group_name
           AND g.release_id = %(rel)s AND g.mapping_status = 'APPROVED'
          JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
         WHERE s.si_id = %(si)s AND s.lifecycle_status = 'PUBLISHED'
           AND (NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                             WHERE f.si_id = s.si_id AND f.release_id = %(rel)s AND f.mapping_status = 'APPROVED')
                OR EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                            WHERE f.si_id = s.si_id AND f.release_id = %(rel)s AND f.l4_key = g.l4_key
                              AND f.mapping_status = 'APPROVED'))
         ORDER BY l4.sub_cap_id
        """,
        {"si": si_id, "rel": rel},
    ).fetchall()
    return [r["sub_cap_id"] for r in rows]


def _effective_mapping(db, si_id: str, rel: int) -> dict:
    """What the item resolves to today: its sub-capabilities with the L3 that
    justifies each and the L4 features that evidence them, the offerings those
    sub-capabilities reach, and whether the binding is the item's own or its
    Group's. The same views the catalogue card and the trace panel read."""
    capabilities = db.execute(
        """
        SELECT c.sub_cap_id, c.sub_cap_name, c.l1_key, c.l1_name, c.l3_id, c.l3_platform_name,
               c.evidence_features, c.item_narrowed
          FROM mapping.v_scope_item_capability c
         WHERE c.si_id = %(si)s AND c.release_id = %(rel)s
         ORDER BY c.sub_cap_id
        """,
        {"si": si_id, "rel": rel},
    ).fetchall()
    # the direct, reviewed decision (migration 0016): offerings are no longer
    # computed from the capability mapping — the decision row is what the item
    # carries, and it is reviewed on Offering Mapping Review
    offerings = db.execute(
        """
        SELECT o.offering_id, o.offering_id AS gtm_offering_id, o.offering_name, o.is_primary, o.capability_id, o.capability_name,
               o.data_product_offering_id, o.data_product_offering_name, o.confidence, o.method, o.mapping_basis
          FROM offering.v_rail o
         WHERE o.si_id = %(si)s
         ORDER BY o.is_primary DESC, o.offering_id
        """,
        {"si": si_id},
    ).fetchall()
    offering_decision = db.execute(
        """
        SELECT d.link_status, d.offering_id, d.offering_id AS gtm_offering_id, d.offering_name,
               d.data_product_offering_id, d.data_product_offering_name, d.capability_id, d.capability_name,
               d.gap_cluster_id, d.gap_candidate_offering, d.confidence, d.method, d.rule_id, d.rationale,
               d.capability_confirmed, d.mapping_status, d.origin, d.reviewed_by, d.auto_unconfirmed,
               d.enables_offering_ids, d.delivers_offering_ids, d.routed_offering_id, d.routed_rule_id,
               d.service_type, d.decision_status, d.ruling_id
          FROM offering.v_scope_item_offering_decision d WHERE d.si_id = %s
        """,
        (si_id,),
    ).fetchone()
    narrowing = db.execute(
        """
        SELECT f.l4_key, f.mapping_status::text AS mapping_status, f.origin::text AS origin, f.rationale,
               f.proposed_by, f.proposed_at, f.reviewed_by, f.reviewed_at,
               l4.feature_name, l4.sub_cap_id, l4.l3_id
          FROM mapping.scope_item_feature_link f
          JOIN capref.l4_feature l4 ON l4.release_id = f.release_id AND l4.l4_key = f.l4_key
         WHERE f.si_id = %(si)s AND f.release_id = %(rel)s
         ORDER BY l4.sub_cap_id, l4.feature_name
        """,
        {"si": si_id, "rel": rel},
    ).fetchall()
    classification = db.execute(
        """
        SELECT domain::text AS domain, classification, rationale, mapping_status::text AS mapping_status,
               origin::text AS origin, proposed_by, reviewed_by, reviewed_at
          FROM mapping.scope_item_classification
         WHERE si_id = %s AND domain = 'CAPABILITY'
        """,
        (si_id,),
    ).fetchone()
    sub_cap_ids = [c["sub_cap_id"] for c in capabilities]
    # An approved classification of either kind wins over the Group's bridge in
    # the derived views (migrations 0007 and 0009). Where the bridge would have given the
    # item something, the two disagree — the classification was recorded while
    # the Group had no approved bridge, or the bridge was approved afterwards —
    # and the disagreement is reported wherever the item is read, with what the
    # item would carry if the classification were cleared.
    classified = ((classification or {}).get("mapping_status") == "APPROVED"
                  and (classification or {}).get("classification") in CAPABILITY_CLASSIFICATIONS)
    would_resolve_to = _resolves_without_classification(db, si_id, rel) if classified else []
    # narrowing rows that cover every row of the Group narrow nothing: say so
    # rather than calling the item "mapped by hand"
    group_rows = db.execute(
        """
        SELECT count(*) AS n
          FROM mapping.group_l4_link g
          JOIN gsim.scope_item s ON s.platform_name = g.platform_name AND s.group_name = g.group_name
         WHERE s.si_id = %s AND g.release_id = %s AND g.mapping_status = 'APPROVED'
        """,
        (si_id, rel),
    ).fetchone()["n"]
    approved_narrowing = sum(1 for n in narrowing if n["mapping_status"] == "APPROVED")
    # what a person has asked for and a reviewer has not yet decided: it is not
    # what the item resolves to, and the screen has to be able to say so rather
    # than show a binding that is only a proposal
    awaiting = ("PROPOSED", "IN_REVIEW")
    pending_sub_cap_ids = sorted({n["sub_cap_id"] for n in narrowing if n["mapping_status"] in awaiting})
    pending_classification = classification if (classification or {}).get("mapping_status") in awaiting else None
    return {
        "capabilities": capabilities,
        "offerings": offerings,
        "offering_decision": ({**offering_decision, "label": decision_label(offering_decision)} if offering_decision else None),
        "narrowing": narrowing,
        "pending_sub_cap_ids": pending_sub_cap_ids,
        "pending_classification": pending_classification,
        "classification": classification if classified else None,
        "basis": "ITEM_SUBSET" if any(c["item_narrowed"] for c in capabilities) else "GROUP_INHERITED",
        "narrowing_covers_whole_group": approved_narrowing > 0 and approved_narrowing == group_rows,
        "sub_cap_ids": sub_cap_ids,
        "would_resolve_to": would_resolve_to,
        "contradiction": bool(would_resolve_to),
    }


# ---------------- the library, as an Administrator sees it ----------------

@router.get("/admin/scope-items")
def search_scope_items(q: str | None = None, platform: str | None = None, group: str | None = None,
                       lifecycle: str | None = None, limit: int = 50, offset: int = 0,
                       db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Find an item to work on. Unlike the catalogue, this reads every lifecycle
    state — a retired item has to be findable to be restored.

    Removability is not reported per row. It was, briefly, as a Removal column
    answering "can this be deleted?" for all 388 — but that column existed to
    work around a rule that refused most items for the wrong reason. With the
    rule corrected the answer is the same for nearly every row, and the item's
    own delete control says the rest at the point it matters."""
    rel = current_release_id(db)
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    # %, _ and \ are LIKE metacharacters; a search is for the literal text typed,
    # by the catalogue's own rule rather than a second copy of it
    escaped = _like_escape((q or "").strip().lower())
    like = f"%{escaped}%" if escaped else None
    where = """
         WHERE (%(like)s::text IS NULL
                OR lower(s.si_id) LIKE %(like)s
                OR lower(s.template_name) LIKE %(like)s
                OR lower(s.description) LIKE %(like)s)
           AND (%(platform)s::text IS NULL OR s.platform_name = %(platform)s)
           AND (%(group)s::text IS NULL OR s.group_name = %(group)s)
           AND (%(lifecycle)s::text IS NULL OR s.lifecycle_status = %(lifecycle)s)
    """
    params = {"like": like, "platform": platform, "group": group, "lifecycle": lifecycle,
              "rel": rel, "limit": limit, "offset": offset}
    total = db.execute(f"SELECT count(*) AS n FROM gsim.scope_item s {where}", params).fetchone()["n"]  # noqa: S608
    rows = db.execute(
        f"""
        SELECT s.si_id, s.platform_name, s.group_name, s.template_name, s.role_name,
               s.level_1_hours, s.level_2_hours, s.level_3_hours, s.lifecycle_status, s.updated_at,
               EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                        WHERE f.si_id = s.si_id AND f.release_id = %(rel)s
                          AND f.mapping_status = 'APPROVED') AS manually_mapped,
               -- narrowing rows that cover every approved row of the Group narrow nothing
               (SELECT count(*) FROM mapping.scope_item_feature_link f
                 WHERE f.si_id = s.si_id AND f.release_id = %(rel)s AND f.mapping_status = 'APPROVED') > 0
               AND (SELECT count(*) FROM mapping.scope_item_feature_link f
                     WHERE f.si_id = s.si_id AND f.release_id = %(rel)s AND f.mapping_status = 'APPROVED')
                 = (SELECT count(*) FROM mapping.group_l4_link g
                     WHERE g.platform_name = s.platform_name AND g.group_name = s.group_name
                       AND g.release_id = %(rel)s AND g.mapping_status = 'APPROVED') AS narrowing_covers_whole_group,
               (SELECT k.classification FROM mapping.scope_item_classification k
                 WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY' AND k.mapping_status = 'APPROVED') AS classification
          FROM gsim.scope_item s
          {where}
         ORDER BY s.si_id
         LIMIT %(limit)s OFFSET %(offset)s
        """,  # noqa: S608 — `where` is a fixed fragment; every value is bound
        params,
    ).fetchall()
    return {"release_id": rel, "total": total, "limit": limit, "offset": offset, "scope_items": rows}


@router.get("/admin/scope-items/deletions")
def list_deletions(limit: int = 50, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """What has been permanently deleted, and why. Declared before the {si_id}
    route so "deletions" is never read as an identifier."""
    rows = db.execute(
        """
        SELECT deletion_id, si_id, platform_name, group_name, template_name, role_name,
               level_1_hours, level_2_hours, level_3_hours, lifecycle_status,
               removed_linkage, reason, deleted_by, deleted_at
          FROM govern.scope_item_deletion
         ORDER BY deleted_at DESC, deletion_id DESC
         LIMIT %s
        """,
        (max(1, min(limit, 200)),),
    ).fetchall()
    return {"deletions": rows}


@router.get("/admin/scope-items/{si_id}")
def get_scope_item_for_admin(si_id: str, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """One item with everything a removal decision needs: its thirteen fields,
    what it resolves to, and everything in the database that points at it."""
    rel = current_release_id(db)
    item = _item(db, si_id)
    dependants = _dependants(db, si_id)
    blocking = _blocking(dependants)
    # where it came from (0017): a scouted item names the cluster of estimates
    # that invented it — counts only, never the estimates (PLAN.md §31.3.5)
    provenance = db.execute(
        """
        SELECT c.candidate_id, c.created_by, c.created_at, c.scout_cluster_id, c.import_id, c.origin_line_id IS NOT NULL AS from_line,
               sc.estimates_count AS scout_estimates, sc.owners_count AS scout_owners, sc.first_seen_at AS scout_first_seen_at
          FROM govern.scope_item_candidate c
          LEFT JOIN govern.scout_cluster sc ON sc.cluster_id = c.scout_cluster_id
         WHERE c.published_si_id = %s ORDER BY c.created_at DESC LIMIT 1
        """, (si_id,)).fetchone()
    edits = db.execute(
        """SELECT edit_id, changed_fields, reason, lines_refreshed, revisions_refreshed, lines_frozen_kept, edited_by, edited_at, before, after
             FROM govern.scope_item_edit WHERE si_id = %s ORDER BY edited_at DESC LIMIT 20""", (si_id,)).fetchall()
    return {
        "release_id": rel,
        "scope_item": item,
        "mapping": _effective_mapping(db, si_id, rel),
        "provenance": provenance,
        "edits": edits,
        "dependants": dependants,
        "blocking_deletion": blocking,
        "can_delete": not blocking,
        "removes_with_it": {k: dependants[k] for k in REMOVED_WITH_ITEM},
    }


# ---------------- editing the fields (PLAN.md §31.4.2) ----------------

@router.put("/admin/scope-items/{si_id}/fields")
def edit_fields(si_id: str, body: FieldsBody, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Correct a published item, with a reason, and say how far it reached.

    One transaction: the row changes (source_row_hash recomputed the way
    publish_candidate computes it; updated_at moves; source_snapshot_id stays —
    the row's lineage to the load that created it); the before/after record is
    written once (govern.scope_item_edit); then, if asked (D-C1, default on),
    the snapshot of every line pointing at the item whose revision is DRAFT or
    CALCULATED is refreshed — the thirteen snap_* fields and the hash, leaving
    tier, quantity, adjusted hours, reason, deal assumptions and story name as
    the builder set them — with a LINE_REFRESHED_FROM_LIBRARY event per line.
    A SUBMITTED, APPROVED, SUPERSEDED or REJECTED revision is never written,
    and the response counts the lines it kept.

    Platform and Group are not editable here: the identifier's prefix is the
    Platform's, and moving an item between Groups moves its linkage, which is a
    mapping decision proposed separately."""
    sent = body.model_fields_set
    for fixed in ("platform_name", "group_name"):
        if fixed in sent:
            raise HTTPException(status_code=422, detail={
                "code": "FIELD_NOT_EDITABLE",
                "rule": "Platform and Group are not edited here: the identifier carries the Platform, and a Group move is a "
                        "mapping decision, proposed on its own. Edit the other fields, or propose the move separately."})
    item = _item(db, si_id, lock=True)
    after = dict(item)
    for f in EDITABLE_FIELDS:
        if f not in sent:
            continue
        v = getattr(body, f)
        if isinstance(v, str):
            v = v.strip() or None       # a blank is a blank, never a filled field
        if v is None and f in REQUIRED_FIELDS:
            raise HTTPException(status_code=422, detail={
                "code": "FIELD_REQUIRED", "rule": f"{f} is a required GSIM field; it cannot be emptied."})
        after[f] = v
    changed = [f for f in EDITABLE_FIELDS if after[f] != item[f]]
    if not changed:
        raise HTTPException(status_code=422, detail={"code": "NO_CHANGE", "rule": "Nothing in the request differs from the item as it stands."})
    if not (after["level_1_hours"] <= after["level_2_hours"] <= after["level_3_hours"]):
        raise HTTPException(status_code=422, detail={
            "code": "HOURS_NOT_MONOTONIC",
            "rule": "Complexity hours must rise: Low must not exceed Medium, which must not exceed High."})
    if "role_name" in changed and db.execute("SELECT 1 FROM gsim.role WHERE role_name = %s", (after["role_name"],)).fetchone() is None:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_ROLE", "rule": f"'{after['role_name']}' is not one of the GSIM Roles."})
    if "template_name" in changed and db.execute(
        "SELECT si_id FROM gsim.scope_item WHERE platform_name = %s AND group_name = %s AND template_name = %s AND si_id <> %s",
        (item["platform_name"], item["group_name"], after["template_name"], si_id)).fetchone() is not None:
        raise HTTPException(status_code=409, detail={
            "code": "NATURAL_KEY_TAKEN",
            "rule": f"Another Scope Item in {item['platform_name']} / {item['group_name']} is already named '{after['template_name']}'. "
                    "(Platform, Group, Template) is unique."})
    if "estimating_factor" in changed and after["estimating_factor"] is not None:
        # a new factor joins the governed vocabulary as publication adds one (0008's rule)
        db.execute("INSERT INTO gsim.estimating_factor VALUES (%s) ON CONFLICT DO NOTHING", (after["estimating_factor"],))
        db.execute(
            """INSERT INTO gsim.estimating_factor_config (factor_text, behaviour, unit_label, reviewed_by)
               VALUES (%(f)s, CASE WHEN %(f)s = 'Fixed Estimate' THEN 'FIXED' ELSE 'PER_UNIT' END,
                       CASE WHEN %(f)s = 'Fixed Estimate' THEN NULL ELSE %(f)s END, %(actor)s)
               ON CONFLICT (factor_text) DO NOTHING""", {"f": after["estimating_factor"], "actor": user.user_id})

    sets = ", ".join(f"{f} = %({f})s" for f in changed)   # fixed column names from EDITABLE_FIELDS
    try:
        with db.transaction():   # a savepoint, so a refused rename leaves the request's transaction usable
            db.execute(f"UPDATE gsim.scope_item SET {sets}, updated_at = now() WHERE si_id = %(si)s",  # noqa: S608 — column names from a fixed tuple; values bound
                       {**{f: after[f] for f in changed}, "si": si_id})
    except psycopg.errors.UniqueViolation as exc:
        # the natural-key check above raced a concurrent rename or publication
        raise HTTPException(status_code=409, detail={
            "code": "NATURAL_KEY_TAKEN",
            "rule": f"Another Scope Item in {item['platform_name']} / {item['group_name']} took the name '{after['template_name']}' just now. "
                    "(Platform, Group, Template) is unique."}) from exc
    # the hash is recomputed from the row itself, the expression publish_candidate() uses
    row = db.execute(
        """
        UPDATE gsim.scope_item
           SET source_row_hash = encode(sha256(convert_to(concat_ws('|', si_id, platform_name, group_name, template_name, description,
                                   assumptions, estimating_factor, role_name, level_1_hours, level_2_hours, level_3_hours,
                                   scoping_guidance, scoping_questions), 'UTF8')), 'hex')
         WHERE si_id = %s
        RETURNING source_row_hash, updated_at
        """, (si_id,)).fetchone()

    # the lines: refreshed where the revision is still being built, counted where it is frozen
    frozen = db.execute(
        """SELECT count(*) AS n FROM estimate.estimate_line l JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
            WHERE l.si_id = %s AND l.line_kind = 'GSIM' AND r.status NOT IN ('DRAFT','CALCULATED')""", (si_id,)).fetchone()["n"]
    refreshed, revisions = [], set()
    if body.refresh_editable_lines:
        # the WHOLE snapshot, not only the fields this edit changed: a line
        # whose item was edited earlier without a refresh would otherwise carry a
        # hash certifying text it does not hold. Each line's event records what
        # actually moved on that line.
        refreshed = db.execute(
            f"""
            WITH target AS (
              SELECT l.line_id, l.revision_id, r.estimate_id,
                     {", ".join(f"l.{SNAP_OF[f]} AS old_{f}" for f in EDITABLE_FIELDS)}
                FROM estimate.estimate_line l JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
               WHERE l.si_id = %(si)s AND l.line_kind = 'GSIM' AND r.status IN ('DRAFT','CALCULATED')
               FOR UPDATE OF l
            )
            UPDATE estimate.estimate_line l
               SET {", ".join(f"{SNAP_OF[f]} = %({f})s" for f in EDITABLE_FIELDS)},
                   snap_platform = %(platform_name)s, snap_group = %(group_name)s, snap_source_row_hash = %(hash)s
              FROM target t
             WHERE l.line_id = t.line_id
            RETURNING t.line_id, t.revision_id, t.estimate_id, {", ".join(f"t.old_{f}" for f in EDITABLE_FIELDS)}
            """,  # noqa: S608 — fixed column names
            {**{f: after[f] for f in EDITABLE_FIELDS}, "platform_name": item["platform_name"], "group_name": item["group_name"],
             "si": si_id, "hash": row["source_row_hash"]},
        ).fetchall()
        revisions = {r["revision_id"] for r in refreshed}
    edit_row = db.execute(
        """
        INSERT INTO govern.scope_item_edit (si_id, before, after, changed_fields, reason, lines_refreshed, revisions_refreshed, lines_frozen_kept, edited_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING edit_id, edited_at
        """,
        (si_id, Jsonb({f: _plain(item[f]) for f in changed}), Jsonb({f: _plain(after[f]) for f in changed}), changed,
         body.reason, len(refreshed), len(revisions), frozen, user.user_id),
    ).fetchone()
    for r in refreshed:
        moved = [f for f in EDITABLE_FIELDS if _plain(r[f"old_{f}"]) != _plain(after[f])] or list(changed)
        db.execute(
            """INSERT INTO insight.estimate_event (actor_user_id, estimate_id, revision_id, line_id, event_type, si_id, before_value, after_value)
               VALUES (%s, %s, %s, %s, 'LINE_REFRESHED_FROM_LIBRARY', %s, %s, %s)""",
            (user.user_id, r["estimate_id"], r["revision_id"], r["line_id"], si_id,
             Jsonb({SNAP_OF[f]: _plain(r[f"old_{f}"]) for f in moved}),
             Jsonb({**{SNAP_OF[f]: _plain(after[f]) for f in moved}, "edit_id": edit_row["edit_id"], "reason": body.reason})),
        )
    record_audit(db, user.user_id, "EDIT_SCOPE_ITEM_FIELDS", "gsim.scope_item", si_id,
                 {"edit_id": edit_row["edit_id"], "changed_fields": changed, "reason": body.reason,
                  "lines_refreshed": len(refreshed), "revisions_refreshed": len(revisions), "lines_frozen_kept": frozen,
                  "refresh_requested": body.refresh_editable_lines})
    kept = f"{frozen} line{'s' if frozen != 1 else ''} in frozen revisions keep{'s' if frozen == 1 else ''} {'its' if frozen == 1 else 'their'} snapshot"
    done = (f"{len(refreshed)} line{'s' if len(refreshed) != 1 else ''} in {len(revisions)} editable revision{'s' if len(revisions) != 1 else ''} refreshed"
            if body.refresh_editable_lines else "no estimate line was refreshed, as asked")
    return {"si_id": si_id, "edit_id": edit_row["edit_id"], "changed_fields": changed,
            "before": {f: _plain(item[f]) for f in changed}, "after": {f: _plain(after[f]) for f in changed},
            "source_row_hash": row["source_row_hash"], "updated_at": row["updated_at"],
            "lines_refreshed": len(refreshed), "revisions_refreshed": len(revisions), "lines_frozen_kept": frozen,
            "message": f"{done}; {kept}."}


def _plain(v):
    return str(v) if isinstance(v, Decimal) else v


# ---------------- removal ----------------

@router.post("/admin/scope-items/{si_id}/lifecycle")
def set_lifecycle(si_id: str, body: LifecycleBody,
                  db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Retire an item, or restore a retired one. Reversible, and the row stays:
    an estimate line that already points at it still resolves, and its own
    frozen snapshot was never going to be re-read anyway."""
    item = _item(db, si_id)
    if item["lifecycle_status"] == body.status:
        raise HTTPException(status_code=409, detail={
            "code": "LIFECYCLE_UNCHANGED", "rule": f"{si_id} is already {body.status}."})
    row = db.execute(
        "UPDATE gsim.scope_item SET lifecycle_status = %s, updated_at = now() WHERE si_id = %s "
        "RETURNING si_id, platform_name, group_name, template_name, lifecycle_status, updated_at",
        (body.status, si_id),
    ).fetchone()
    record_audit(db, user.user_id,
                 "RETIRE_SCOPE_ITEM" if body.status == "RETIRED" else "RESTORE_SCOPE_ITEM",
                 "gsim.scope_item", si_id,
                 {"from": item["lifecycle_status"], "to": body.status, "reason": body.reason})
    return row


@router.delete("/admin/scope-items/{si_id}")
def delete_scope_item(si_id: str, body: DeleteBody,
                      db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Delete an item permanently, with its mapping rows, in one transaction.

    Whatever put the item there — the workbook or an Administrator through the
    candidate flow — it deletes the same way. What it was published from is
    carried into the deletion record and then released; the import rows and
    candidate that named it keep their own rows and stop pointing at it; the
    estimate journal is untouched and goes on saying what it always said.

    Refused only while an estimate line is built from it, because a library line
    is required by the schema to name its Scope Item. Retire that one instead:
    it leaves the catalogue and the rails, and the estimate still resolves."""
    rel = current_release_id(db)
    item = _item(db, si_id, lock=True)
    if body.confirm_si_id.upper() != si_id.upper():
        raise HTTPException(status_code=422, detail={
            "code": "CONFIRMATION_DOES_NOT_MATCH",
            "rule": f"Type {si_id} to confirm — a permanent deletion is not undone by a second click."})

    dependants = _dependants(db, si_id)
    blocking = _blocking(dependants)
    if blocking:
        raise HTTPException(status_code=409, detail={
            "code": "SCOPE_ITEM_IN_USE",
            "rule": f"{si_id} cannot be deleted because " + "; ".join(
                f"{b['count']} {b['kind'].replace('_', ' ')} — {b['because']}" for b in blocking)
                + ". Retire it instead: it leaves the catalogue and the rails, and what points at it still resolves.",
            "blocking": blocking})

    mapping_before = _effective_mapping(db, si_id, rel)
    removed = {
        "release_id": rel,
        "sub_cap_ids": mapping_before["sub_cap_ids"],
        "offering_ids": [o["offering_id"] for o in mapping_before["offerings"]],
        # the direct offering decision goes with the item (its row references
        # the item and nothing else references the row); what it said is kept
        "offering_decision": ({k: (str(v) if v is not None else None) for k, v in mapping_before["offering_decision"].items()
                               if k in ("link_status", "gtm_offering_id", "data_product_offering_id", "capability_id", "gap_cluster_id", "confidence", "method",
                                        "rule_id", "mapping_status", "origin", "reviewed_by", "rationale")}
                              if mapping_before["offering_decision"] else None),
        "offering_reference_changes": db.execute(
            "SELECT change_id, source_version, status, field_changes FROM offering.reference_change WHERE si_id = %s ORDER BY change_id", (si_id,)).fetchall(),
        "offering_links_removed": db.execute(
            "SELECT offering_id, sub_offering_id, capability_id, link_type, is_primary, mapping_status FROM offering.scope_item_link WHERE si_id = %s ORDER BY link_id", (si_id,)).fetchall(),
        "narrowing_l4_keys": [n["l4_key"] for n in mapping_before["narrowing"]],
        "classification": (mapping_before["classification"] or {}).get("classification"),
        "counts": {k: dependants[k] for k in REMOVED_WITH_ITEM},
        "detached": {k: dependants[k] for k in DETACHED_FROM_ITEM},
        # publication_event.si_id is NOT NULL, so the row cannot outlive the
        # item: what it recorded is preserved here instead of being lost
        "published_from": db.execute(
            """
            SELECT candidate_id::text, published_by, published_at::text AS published_at,
                   inherited_l4_rows, classified_no_capability
              FROM govern.publication_event WHERE si_id = %s ORDER BY published_at
            """,
            (si_id,),
        ).fetchall(),
    }
    # the record first, so the row's own values are still readable when it is written
    db.execute(
        """
        INSERT INTO govern.scope_item_deletion
          (si_id, platform_name, group_name, template_name, description, assumptions, estimating_factor,
           role_name, level_1_hours, level_2_hours, level_3_hours, scoping_guidance, scoping_questions,
           lifecycle_status, source_row_hash, removed_linkage, reason, deleted_by)
        VALUES (%(si)s, %(p)s, %(g)s, %(t)s, %(d)s, %(a)s, %(f)s, %(r)s, %(h1)s, %(h2)s, %(h3)s,
                %(sg)s, %(sq)s, %(lc)s, %(hash)s, %(removed)s, %(reason)s, %(actor)s)
        """,
        {"si": si_id, "p": item["platform_name"], "g": item["group_name"], "t": item["template_name"],
         "d": item["description"], "a": item["assumptions"], "f": item["estimating_factor"],
         "r": item["role_name"], "h1": item["level_1_hours"], "h2": item["level_2_hours"],
         "h3": item["level_3_hours"], "sg": item["scoping_guidance"], "sq": item["scoping_questions"],
         "lc": item["lifecycle_status"], "hash": item["source_row_hash"],
         "removed": Jsonb(removed), "reason": body.reason, "actor": user.user_id},
    )
    # the offering layer (schema offering): the decision goes with the item and
    # takes its links with it — into offering.scope_item_link_history, under
    # this person's name and reason, never silently (0016); the ledger rows
    # that reference the item cascade with it (recorded in removed_linkage
    # above), since the app role never deletes a ledger row itself
    integrity.actor(db, user.user_id, f"scope item deleted: {body.reason}")
    for table in ("mapping.scope_item_feature_link", "mapping.scope_item_classification",
                  "mapping.scope_item_offering_exception", "mapping.scope_item_sales_play_link",
                  "offering.scope_item_mapping", "offering.scope_item_link",
                  "insight.scope_item_usage_stats"):
        db.execute(f"DELETE FROM {table} WHERE si_id = %s", (si_id,))  # noqa: S608 — fixed identifiers
    db.execute("DELETE FROM insight.scope_item_cooccurrence WHERE si_id_a = %s OR si_id_b = %s", (si_id, si_id))
    db.execute("DELETE FROM insight.pattern_change WHERE si_id = %s", (si_id,))
    # recorded above, and NOT NULL, so it cannot stay behind
    db.execute("DELETE FROM govern.publication_event WHERE si_id = %s", (si_id,))
    # these keep their rows and stop naming the item
    # the BLOCKERS above refuse the deletion when a frozen revision holds one of
    # these, so this can only ever reach an editable revision; the filter says
    # so rather than relying on a check three hundred lines away
    db.execute(
        """
        UPDATE estimate.estimate_line l SET si_id = NULL
         WHERE l.si_id = %s AND l.line_kind = 'CUSTOM'
           AND EXISTS (SELECT 1 FROM estimate.estimate_revision r
                        WHERE r.revision_id = l.revision_id
                          AND r.status IN ('DRAFT','CALCULATED'))
        """, (si_id,))
    db.execute("UPDATE estimate.import_row SET matched_si_id = NULL WHERE matched_si_id = %s", (si_id,))
    db.execute("UPDATE govern.scope_item_candidate SET published_si_id = NULL WHERE published_si_id = %s", (si_id,))
    db.execute("DELETE FROM gsim.scope_item WHERE si_id = %s", (si_id,))
    record_audit(db, user.user_id, "DELETE_SCOPE_ITEM", "gsim.scope_item", si_id,
                 {"reason": body.reason, "removed": removed,
                  "template_name": item["template_name"], "platform_name": item["platform_name"]})
    return {"si_id": si_id, "deleted": True, "removed": removed,
            "group_left_empty": db.execute(
                "SELECT NOT EXISTS (SELECT 1 FROM gsim.scope_item WHERE platform_name = %s AND group_name = %s) AS empty",
                (item["platform_name"], item["group_name"]),
            ).fetchone()["empty"]}


# ---------------- manual mapping ----------------

def _group_rows_for(db, item, rel: int, sub_cap_ids: list[str]):
    """The Group's own bridge rows that carry the requested sub-capabilities.
    The Group's bridge is the legal set: the database refuses an item row
    outside it, and refuses an APPROVED item row over an unapproved Group row."""
    return db.execute(
        """
        SELECT g.l4_key, g.mapping_status::text AS mapping_status, l4.sub_cap_id, l4.feature_name
          FROM mapping.group_l4_link g
          JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
         WHERE g.platform_name = %(p)s AND g.group_name = %(g)s AND g.release_id = %(rel)s
           AND l4.sub_cap_id = ANY(%(subs)s)
         ORDER BY l4.sub_cap_id, l4.feature_name
        """,
        {"p": item["platform_name"], "g": item["group_name"], "rel": rel, "subs": sub_cap_ids},
    ).fetchall()


@router.get("/admin/scope-items/{si_id}/mapping")
def read_mapping(si_id: str, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """The item's mapping and the set it may be mapped within."""
    rel = current_release_id(db)
    item = _item(db, si_id)
    legal = db.execute(
        """
        SELECT l4.sub_cap_id, l2.sub_cap_name, l2.l1_key, l1.l1_name,
               bool_or(g.mapping_status = 'APPROVED') AS group_approved,
               count(*) AS l4_rows
          FROM mapping.group_l4_link g
          JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
          JOIN capref.l2_subcapability l2 ON l2.release_id = g.release_id AND l2.sub_cap_id = l4.sub_cap_id
          JOIN capref.l1_capability l1 ON l1.release_id = g.release_id AND l1.l1_key = l2.l1_key
         WHERE g.platform_name = %(p)s AND g.group_name = %(g)s AND g.release_id = %(rel)s
         GROUP BY l4.sub_cap_id, l2.sub_cap_name, l2.l1_key, l1.l1_name
         ORDER BY l2.sub_cap_name
        """,
        {"p": item["platform_name"], "g": item["group_name"], "rel": rel},
    ).fetchall()
    siblings = db.execute(
        "SELECT count(*) AS n FROM gsim.scope_item WHERE platform_name = %s AND group_name = %s "
        "AND si_id <> %s AND lifecycle_status = 'PUBLISHED'",
        (item["platform_name"], item["group_name"], si_id),
    ).fetchone()["n"]
    return {
        "release_id": rel,
        "scope_item": item,
        "mapping": _effective_mapping(db, si_id, rel),
        "legal_set": legal,
        "group_siblings": siblings,
        "classifications": list(CAPABILITY_CLASSIFICATIONS),
    }


@router.put("/admin/scope-items/{si_id}/mapping")
def set_mapping(si_id: str, body: MappingBody,
                db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Propose that this item bind to these sub-capabilities, and to nothing else.

    An empty list clears the item's own rows so it inherits its Group again.
    Anything outside the Group's bridge is refused by name — widening the Group
    is a separate decision because it reaches the Group's other items too.

    The rows land PROPOSED, never APPROVED (product owner, PLAN.md §22.1).
    Linkage is reviewed, not declared: this screen states what the binding
    should be and Capability Mapping Review confirms it, which is the same
    queue every other linkage row goes through and the status the table itself
    defaults to. Until it is confirmed the item keeps resolving to its Group's
    approved bridge — the reviewed baseline — so nothing an Administrator types
    here reaches the capability or offering filters unconfirmed."""
    rel = current_release_id(db)
    item = _item(db, si_id)
    before = _effective_mapping(db, si_id, rel)
    requested = sorted(dict.fromkeys(s.strip() for s in body.sub_cap_ids if s.strip()))

    to_insert: list[str] = []
    if requested:
        rows = _group_rows_for(db, item, rel, requested)
        reached = {r["sub_cap_id"] for r in rows}
        outside = [s for s in requested if s not in reached]
        if outside:
            raise HTTPException(status_code=422, detail={
                "code": "BINDING_OUTSIDE_LEGAL_SET",
                "rule": f"{', '.join(outside)} is not in the bridge for {item['platform_name']} / "
                        f"{item['group_name']}, and an item is never linked wider than its Group. "
                        "Widen the Group's bridge first — that reaches its other items too.",
                "outside": outside})
        approved_subs = {r["sub_cap_id"] for r in rows if r["mapping_status"] == "APPROVED"}
        unapproved = [s for s in requested if s not in approved_subs]
        if unapproved:
            raise HTTPException(status_code=409, detail={
                "code": "GROUP_BRIDGE_NOT_APPROVED",
                "rule": f"The Group's bridge rows for {', '.join(unapproved)} are not approved yet, and an item's "
                        "own row cannot be approved before the Group's. Approve them under Capability Mapping Review.",
                "unapproved": unapproved})
        to_insert = [r["l4_key"] for r in rows if r["mapping_status"] == "APPROVED"]

    # replace, never merge: the rows are the whole statement of what this item
    # is. Clearing them is the one direction that needs no review — the item
    # falls back to its Group's approved bridge, which a reviewer already saw.
    db.execute("DELETE FROM mapping.scope_item_feature_link WHERE si_id = %s AND release_id = %s", (si_id, rel))
    for l4_key in to_insert:
        db.execute(
            """
            INSERT INTO mapping.scope_item_feature_link
              (si_id, release_id, l4_key, mapping_status, origin, rationale, proposed_by)
            VALUES (%s, %s, %s, 'PROPOSED', 'USER', %s, %s)
            """,
            (si_id, rel, l4_key, body.reason, user.user_id),
        )
    after = _effective_mapping(db, si_id, rel)
    # three lists, because they are three different things now: what the item
    # resolved to, what was asked for, and what it resolves to while the ask
    # waits for review (the same as before, unless the ask was to clear)
    record_audit(db, user.user_id, "PROPOSE_SCOPE_ITEM_MAPPING", "mapping.scope_item_feature_link", si_id,
                 {"release_id": rel, "reason": body.reason,
                  "before_sub_cap_ids": before["sub_cap_ids"],
                  "proposed_sub_cap_ids": requested,
                  "after_sub_cap_ids": after["sub_cap_ids"],
                  "l4_rows_proposed": len(to_insert)})
    resolver.catalogue_changed(db)   # PLAN.md §43
    return {"release_id": rel, "si_id": si_id, "l4_rows_proposed": len(to_insert),
            "mapping_status": "PROPOSED" if to_insert else None,
            "reset_to_group_defaults": not requested, "mapping": after,
            "next": ("The item keeps its Group's approved bridge until a reviewer confirms these rows "
                     "under Capability Mapping Review." if to_insert else
                     "The item inherits its Group's approved bridge again.")}


@router.post("/admin/scope-items/{si_id}/mapping/group-bridge", status_code=201)
def widen_group_bridge(si_id: str, body: WidenBody,
                       db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Bring a sub-capability into this item's Group so the item can be bound to it.

    This changes the Group, not the item: every other item in the Group that has
    no narrowing of its own inherits the new rows, which is why the response says
    how many that is. The catalogue features that may be added are those on an L3
    already bridged to the Platform and approved — the database refuses the rest
    (trg_check_group_l4), and approving a Platform bridge is Capability Mapping
    Review's decision, not this screen's."""
    rel = current_release_id(db)
    item = _item(db, si_id)
    requested = sorted(dict.fromkeys(s.strip() for s in body.sub_cap_ids if s.strip()))
    if not requested:
        raise HTTPException(status_code=422, detail={
            "code": "NOTHING_TO_ADD", "rule": "Name at least one sub-capability to bring into the Group."})

    reachable = db.execute(
        """
        SELECT f.sub_cap_id, count(*) AS features
          FROM capref.l4_feature f
          JOIN mapping.platform_l3_link b
            ON b.release_id = f.release_id AND b.l3_id = f.l3_id
           AND b.platform_name = %(p)s AND b.mapping_status = 'APPROVED'
         WHERE f.release_id = %(rel)s AND f.sub_cap_id = ANY(%(subs)s)
         GROUP BY f.sub_cap_id
        """,
        {"p": item["platform_name"], "rel": rel, "subs": requested},
    ).fetchall()
    reached = {r["sub_cap_id"] for r in reachable}
    unreachable = [s for s in requested if s not in reached]
    if unreachable:
        raise HTTPException(status_code=409, detail={
            "code": "NOT_ON_A_BRIDGED_PLATFORM_L3",
            "rule": f"{', '.join(unreachable)} sits on no catalogue L3 that is approved-bridged to "
                    f"{item['platform_name']}. Approve that Platform bridge under Capability Mapping Review first — "
                    "a Group cannot claim a capability its Platform does not carry.",
            "unreachable": unreachable})

    added = db.execute(
        """
        INSERT INTO mapping.group_l4_link
          (platform_name, group_name, release_id, l4_key, mapping_status, origin, evidence,
           proposed_by, reviewed_by, reviewed_at)
        SELECT %(p)s, %(g)s, %(rel)s, f.l4_key, 'APPROVED', 'USER', %(reason)s, %(actor)s, %(actor)s, now()
          FROM capref.l4_feature f
          JOIN mapping.platform_l3_link b
            ON b.release_id = f.release_id AND b.l3_id = f.l3_id
           AND b.platform_name = %(p)s AND b.mapping_status = 'APPROVED'
         WHERE f.release_id = %(rel)s AND f.sub_cap_id = ANY(%(subs)s)
        ON CONFLICT (platform_name, group_name, release_id, l4_key) DO NOTHING
        RETURNING l4_key
        """,
        {"p": item["platform_name"], "g": item["group_name"], "rel": rel, "subs": requested,
         "reason": body.reason, "actor": user.user_id},
    ).fetchall()
    siblings = db.execute(
        """
        SELECT count(*) AS n FROM gsim.scope_item s
         WHERE s.platform_name = %(p)s AND s.group_name = %(g)s AND s.si_id <> %(si)s
           AND s.lifecycle_status = 'PUBLISHED'
           AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                            WHERE f.si_id = s.si_id AND f.release_id = %(rel)s AND f.mapping_status = 'APPROVED')
        """,
        {"p": item["platform_name"], "g": item["group_name"], "si": si_id, "rel": rel},
    ).fetchone()["n"]
    record_audit(db, user.user_id, "WIDEN_GROUP_BRIDGE", "mapping.group_l4_link",
                 f"{item['platform_name']}/{item['group_name']}",
                 {"release_id": rel, "sub_cap_ids": requested, "l4_rows_added": len(added),
                  "reason": body.reason, "for_si_id": si_id, "siblings_inheriting": siblings})
    resolver.catalogue_changed(db)   # PLAN.md §43
    return {"release_id": rel, "platform_name": item["platform_name"], "group_name": item["group_name"],
            "sub_cap_ids": requested, "l4_rows_added": len(added), "siblings_inheriting": siblings}


@router.put("/admin/scope-items/{si_id}/classification")
def set_classification(si_id: str, body: ClassificationBody,
                       db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Propose what this item is when it is not a capability binding.

    SERVICE_ACTIVITY is sold as delivery work: the derived views drop it, so it
    reaches no capability and no offering however its Group is bridged.
    NO_CAPABILITY_LINK is the record that an item genuinely maps to nothing —
    which is a statement about an item that resolves to nothing, so it is refused
    on an item that still resolves to something. Passing null clears it.

    Like the binding itself, the row lands PROPOSED (product owner, PLAN.md
    §22.1) and Capability Mapping Review confirms it; the derived views read
    only APPROVED classifications, so nothing takes effect before a person says
    so. Re-proposing returns a row to the queue rather than inheriting the
    approval the previous classification was given — the reviewer decided that
    classification, not this one."""
    rel = current_release_id(db)
    _item(db, si_id)
    target = (body.classification or "").strip().upper() or None
    if target is not None and target not in CAPABILITY_CLASSIFICATIONS:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_CLASSIFICATION",
            "rule": f"'{body.classification}' is not a capability classification; "
                    f"use one of {', '.join(CAPABILITY_CLASSIFICATIONS)} or clear it."})

    if target is None:
        db.execute("DELETE FROM mapping.scope_item_classification WHERE si_id = %s AND domain = 'CAPABILITY'", (si_id,))
        record_audit(db, user.user_id, "CLEAR_CAPABILITY_CLASSIFICATION", "mapping.scope_item_classification",
                     f"{si_id}/CAPABILITY", {"reason": body.reason})
        return {"si_id": si_id, "classification": None, "mapping": _effective_mapping(db, si_id, rel)}

    if target == "NO_CAPABILITY_LINK":
        would_resolve = _resolves_without_classification(db, si_id, rel)
        if would_resolve:
            raise HTTPException(status_code=409, detail={
                "code": "CLASSIFICATION_CONTRADICTS_MAPPING",
                "rule": f"{si_id} resolves to {', '.join(would_resolve)}, so it does not have no capability link. "
                        "Clear its binding — or its Group's bridge — before recording that.",
                "sub_cap_ids": would_resolve})

    row = db.execute(
        """
        INSERT INTO mapping.scope_item_classification
          (si_id, domain, classification, rationale, mapping_status, origin, proposed_by, proposed_at)
        VALUES (%s, 'CAPABILITY', %s, %s, 'PROPOSED', 'USER', %s, now())
        ON CONFLICT (si_id, domain) DO UPDATE
           SET classification = EXCLUDED.classification, rationale = EXCLUDED.rationale,
               mapping_status = 'PROPOSED', origin = 'USER',
               proposed_by = EXCLUDED.proposed_by, proposed_at = now(),
               reviewed_by = NULL, reviewed_at = NULL
        RETURNING si_id, domain::text AS domain, classification, rationale, mapping_status::text AS mapping_status
        """,
        (si_id, target, body.reason, user.user_id),
    ).fetchone()
    record_audit(db, user.user_id, "PROPOSE_CAPABILITY_CLASSIFICATION", "mapping.scope_item_classification",
                 f"{si_id}/CAPABILITY", {"classification": target, "reason": body.reason})
    return {**row, "mapping": _effective_mapping(db, si_id, rel),
            "next": "Capability Mapping Review confirms this classification; until then the item resolves as it did."}
