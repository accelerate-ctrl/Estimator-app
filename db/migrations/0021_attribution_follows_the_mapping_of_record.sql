-- 0021  The frozen offering attribution follows the offering mapping of record (PLAN.md §40, v1.31.1)
--
-- The product owner, 2026-10-07: the primary offering must be the new productised
-- offering mapping; there must not be two differing offerings such that the
-- exported workbook contradicts itself; the offering table is updated, the old one
-- goes.
--
-- Every estimate line freezes an offering attribution when it is added
-- (estimate.estimate_line_offering_attribution, TRD-DAT-010). Until v1.29.0 that
-- attribution was frozen from the capability catalogue's own derivation
-- (mapping.v_scope_item_offering: mapping_basis CATALOGUE_L2 / CATALOGUE_L3 /
-- COMMERCIAL_EXCEPTION, an alphabetical first pick among ties); since v1.29.0 it is
-- frozen from the offering mapping of record (offering.v_rail, mapping_basis
-- DIRECT_LINK). A new revision copies its lines' attribution forward verbatim, so
-- an estimate started before v1.29.0 carries the catalogue's offering into every
-- later revision — beside the line's resolution, which is the mapping of record.
-- The workbook printed both, and they disagreed.
--
-- This is a DATA repair, not DDL. For every library line (line_kind GSIM) in a
-- revision that is still editable (DRAFT or CALCULATED), an attribution that did
-- not come from the mapping of record (or that is empty, because the line was added
-- before the decision was approved) is replaced by the current approved membership
-- of record for its Scope Item. A frozen revision is never edited (CLAUDE.md), so
-- its rows stay as the history they are; no screen or workbook prints the
-- attribution's primary any more, so they contradict nothing. Lines whose attribution already came from the mapping
-- of record are left exactly as frozen. On a fresh database this changes nothing.

WITH live AS (
  SELECT l.line_id, l.si_id
    FROM estimate.estimate_line l
    JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
   WHERE l.si_id IS NOT NULL AND l.line_kind = 'GSIM' AND r.status IN ('DRAFT', 'CALCULATED')
), stale AS (
  -- frozen from the catalogue's derivation, not from the mapping of record
  SELECT DISTINCT a.line_id
    FROM estimate.estimate_line_offering_attribution a
    JOIN live ON live.line_id = a.line_id
   WHERE a.mapping_basis <> 'DIRECT_LINK'
)
DELETE FROM estimate.estimate_line_offering_attribution a
 USING stale WHERE a.line_id = stale.line_id;

INSERT INTO estimate.estimate_line_offering_attribution (line_id, release_id, offering_id, offering_name, is_primary, mapping_basis)
SELECT l.line_id, rel.release_id, o.offering_id, o.offering_name, o.is_primary, o.mapping_basis
  FROM estimate.estimate_line l
  JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
  JOIN offering.v_rail o ON o.si_id = l.si_id
  CROSS JOIN (SELECT release_id FROM capref.capability_release WHERE is_current) rel
 WHERE l.si_id IS NOT NULL AND l.line_kind = 'GSIM' AND r.status IN ('DRAFT', 'CALCULATED')
   AND NOT EXISTS (SELECT 1 FROM estimate.estimate_line_offering_attribution a WHERE a.line_id = l.line_id)
ON CONFLICT (line_id, offering_id) DO NOTHING;
