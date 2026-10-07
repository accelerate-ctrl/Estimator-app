"""Aligning the capability catalogue to the productised offerings (PLAN.md §38).

The reviewed offering decision is the mapping of record (§37). The catalogue's own
derivation (mapping.v_scope_item_offering) reaches an offering through the item's
sub-capabilities and the offering's catalogue matrix, or through an approved
commercial exception (mapping.scope_item_offering_exception, INCLUDE) — the schema
of record's own, and only, way for commercial membership to deviate from the
derivation. Aligning the catalogue means writing that exception, approved under
the reviewer's name with the offering of record as its rationale, for every
approved DELIVERS link whose catalogue twin the matrix does not reach; and
retiring the ones this aligner wrote earlier whose link is no longer of record.

An EXCLUDE a person approved for the very offering, or an INCLUDE a person wrote
and has not approved, is never overwritten: it is reported as a conflict for the
review screen. A row this module retires is RETIRED, not REJECTED — nobody
rejected it; the link it mirrored stopped being of record.

Nothing else is written: the Platform and Group bridges, the item's
sub-capabilities and the catalogue matrix stay the catalogue's. The accuracy of
the alignment (whether the sub-capabilities the item addresses are ones the
twin's matrix lists) is measured by offering.v_scope_item_alignment and is the
catalogue steward's worklist, never a thing this module changes.
"""
from __future__ import annotations

RATIONALE_PREFIX = "Aligned to the offering mapping of record (PLAN.md §38)"

# every approved DELIVERS link, its twin, and whether the matrix reaches the twin today
_TARGETS = """
WITH rel AS (SELECT release_id FROM capref.capability_release WHERE is_current),
links AS (
  SELECT l.si_id, l.offering_id, l.sub_offering_id, l.capability_id, l.is_primary, x.catalogue_offering_id
    FROM offering.v_membership l
    JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = l.offering_id
   WHERE l.link_type = 'DELIVERS'
),
matrix AS MATERIALIZED (
  -- computed once: the derivation is a view over views, and an EXISTS per link would re-run it per row
  SELECT DISTINCT d.si_id, d.offering_id
    FROM mapping.v_scope_item_offering d JOIN rel ON rel.release_id = d.release_id
   WHERE d.mapping_basis = 'CATALOGUE_L2'
)
SELECT k.si_id, k.catalogue_offering_id,
       string_agg(DISTINCT k.offering_id, ' + ' ORDER BY k.offering_id) AS offering_id,
       string_agg(DISTINCT coalesce(k.sub_offering_id, k.capability_id), ', ' ORDER BY coalesce(k.sub_offering_id, k.capability_id)) AS what,
       bool_or(k.is_primary) AS is_primary,
       (SELECT release_id FROM rel) AS release_id,
       (m.si_id IS NOT NULL) AS matrix_reaches,
       e.mapping_status::text AS exception_status, e.rationale AS exception_rationale, e.exception_type::text AS exception_type
  FROM links k
  LEFT JOIN matrix m ON m.si_id = k.si_id AND m.offering_id = k.catalogue_offering_id
  LEFT JOIN mapping.scope_item_offering_exception e
         ON e.si_id = k.si_id AND e.offering_id = k.catalogue_offering_id AND e.release_id = (SELECT release_id FROM rel)
 GROUP BY k.si_id, k.catalogue_offering_id, m.si_id, e.mapping_status, e.rationale, e.exception_type
 ORDER BY k.si_id, k.catalogue_offering_id
"""


def plan(db) -> dict:
    """What the alignment would write, without writing it."""
    rel = db.execute("SELECT release_id FROM capref.capability_release WHERE is_current").fetchone()["release_id"]
    targets = db.execute(_TARGETS).fetchall()
    write, re_approve, keep, conflicts = [], [], [], []
    for t in targets:
        if t["matrix_reaches"]:
            keep.append(t)                       # the matrix already reaches the twin: nothing to align
        elif t["exception_status"] is None:
            write.append(t)
        elif t["exception_type"] == "EXCLUDE":
            # a person's exclusion of this very offering: a conflict to put in front of them, never
            # overwritten by the aligner (QA 2026-10-07, PLAN.md §41 C4)
            conflicts.append({**t, "why": f"an {t['exception_status']} EXCLUDE exists for this offering"})
        elif t["exception_status"] == "APPROVED":
            keep.append(t)                       # already aligned (or a person's own approved inclusion)
        elif (t["exception_rationale"] or "").startswith(RATIONALE_PREFIX):
            re_approve.append(t)                 # this module's own row, retired earlier or left pending → approved again
        else:
            # a person's pending or rejected inclusion: theirs to decide on the review screen
            conflicts.append({**t, "why": f"a {t['exception_status']} INCLUDE written by a person exists for this offering"})
    of_record = {(t["si_id"], t["catalogue_offering_id"]) for t in targets}
    stale = [r for r in db.execute(
        """SELECT e.si_id, e.offering_id FROM mapping.scope_item_offering_exception e
            WHERE e.release_id = %s AND e.exception_type = 'INCLUDE' AND e.mapping_status = 'APPROVED'
              AND e.rationale LIKE %s ORDER BY e.si_id, e.offering_id""", (rel, RATIONALE_PREFIX + "%")).fetchall()
             if (r["si_id"], r["offering_id"]) not in of_record]
    return {"release_id": rel, "write": write, "re_approve": re_approve, "keep": keep, "retire": stale, "conflicts": conflicts}


def _rationale(t: dict) -> str:
    return (f"{RATIONALE_PREFIX}: {t['offering_id']} · {t['what'] or '(no capability named)'}; "
            f"the catalogue's sub-capability matrix does not reach {t['catalogue_offering_id']} for this item")


def align(db, actor: str, dry_run: bool = False) -> dict:
    """Write the alignment as the reviewer's own approved commercial inclusions.
    Idempotent: a second run writes nothing. Returns what was written, re-approved,
    retired and left as it was, by Scope Item."""
    p = plan(db)
    out = {"release_id": p["release_id"], "dry_run": dry_run,
           "written": [f"{t['si_id']}→{t['catalogue_offering_id']}" for t in p["write"]],
           "re_approved": [f"{t['si_id']}→{t['catalogue_offering_id']}" for t in p["re_approve"]],
           "retired": [f"{r['si_id']}→{r['offering_id']}" for r in p["retire"]],
           "conflicts": [{"si_id": c["si_id"], "catalogue_offering_id": c["catalogue_offering_id"], "why": c["why"]} for c in p["conflicts"]],
           "already_reached": sum(1 for t in p["keep"] if t["matrix_reaches"]),
           "already_aligned": sum(1 for t in p["keep"] if not t["matrix_reaches"]),
           "links_of_record": len(p["write"]) + len(p["re_approve"]) + len(p["keep"])}
    if dry_run:
        return out
    for t in p["write"]:
        db.execute(
            """INSERT INTO mapping.scope_item_offering_exception
                 (si_id, release_id, offering_id, exception_type, set_primary, rationale, mapping_status, proposed_by, reviewed_by, reviewed_at)
               VALUES (%s, %s, %s, 'INCLUDE', %s, %s, 'APPROVED', %s, %s, now())""",
            (t["si_id"], t["release_id"], t["catalogue_offering_id"], t["is_primary"], _rationale(t), actor, actor))
    for t in p["re_approve"]:
        db.execute(
            """UPDATE mapping.scope_item_offering_exception
                  SET exception_type = 'INCLUDE', set_primary = %s, rationale = %s, mapping_status = 'APPROVED', reviewed_by = %s, reviewed_at = now()
                WHERE si_id = %s AND release_id = %s AND offering_id = %s""",
            (t["is_primary"], _rationale(t), actor, t["si_id"], t["release_id"], t["catalogue_offering_id"]))
    for r in p["retire"]:
        db.execute(
            """UPDATE mapping.scope_item_offering_exception
                  SET mapping_status = 'RETIRED', reviewed_by = %s, reviewed_at = now()
                WHERE si_id = %s AND release_id = %s AND offering_id = %s""",
            (actor, r["si_id"], p["release_id"], r["offering_id"]))
    return out
