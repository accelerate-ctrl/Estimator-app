-- Version 1 correction S8, part 2 of 2 (PLAN.md §9.3).
--
-- offref.offering_l3_link holds the offering's own declaration of the L3
-- platforms it is delivered on, parsed from Tab 10's L3_Platforms_Used — the
-- same text the offering row already carries verbatim. Nothing is invented:
-- every row is a token from the source that resolves to a catalogue L3.
CREATE TABLE IF NOT EXISTS offref.offering_l3_link (
  release_id   integer NOT NULL,
  offering_id  text    NOT NULL,
  l3_id        text    NOT NULL,   -- [SOURCE] Tab10.L3_Platforms_Used, one token
  source_file  text    NOT NULL,   -- [TECH] evidence
  PRIMARY KEY (release_id, offering_id, l3_id),
  FOREIGN KEY (release_id, offering_id) REFERENCES offref.productised_offering(release_id, offering_id),
  FOREIGN KEY (release_id, l3_id) REFERENCES capref.l3_platform(release_id, l3_id)
);
COMMENT ON TABLE offref.offering_l3_link IS
  'Offering to catalogue L3 platform, from Tab 10 L3_Platforms_Used. The second of the catalogue''s two offering paths: an item whose Platform is bridged to one of these L3s is delivered by this offering. Derived membership only; never edited by hand.';

-- Backfill for a database seeded before this migration: split the text the
-- offering row already stores. Tokens that are not catalogue L3s are skipped,
-- and canonical + aliased editions collapse onto the canonical offering.
INSERT INTO offref.offering_l3_link (release_id, offering_id, l3_id, source_file)
SELECT DISTINCT o.release_id, o.offering_id, trim(t.tok), o.canonical_file
  FROM offref.productised_offering o
  CROSS JOIN LATERAL regexp_split_to_table(coalesce(o.l3_platforms_used, ''), '[,;]') AS t(tok)
 WHERE trim(t.tok) <> ''
   AND EXISTS (SELECT 1 FROM capref.l3_platform l WHERE l.release_id = o.release_id AND l.l3_id = trim(t.tok))
ON CONFLICT DO NOTHING;

-- Effective offering membership now unions the catalogue's two paths, and every
-- row says which one it came from:
--   CATALOGUE_L2  the item's sub-capabilities are in the offering's Tab 12 rows
--   CATALOGUE_L3  the item's Platform is bridged to an L3 the offering declares
--   COMMERCIAL_EXCEPTION  a reviewed INCLUDE
-- EXCLUDE exceptions remove a row whichever path produced it.
CREATE OR REPLACE VIEW mapping.v_scope_item_offering AS
SELECT d.si_id, d.release_id, d.offering_id, 'CATALOGUE_L2'::mapping.offering_basis AS mapping_basis,
       d.overlap_sub_cap_ids, d.overlap_count, d.item_l2_count, d.alignment_status, d.is_primary
  FROM mapping.v_scope_item_offering_derived d
 WHERE NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_exception e
                    WHERE e.si_id = d.si_id AND e.release_id = d.release_id AND e.offering_id = d.offering_id
                      AND e.exception_type = 'EXCLUDE' AND e.mapping_status = 'APPROVED')
UNION ALL
SELECT p.si_id, p.release_id, p.offering_id, 'CATALOGUE_L3'::mapping.offering_basis,
       ARRAY[]::text[], 0::bigint, 0::bigint, 'PLATFORM_DECLARED'::mapping.alignment_status, false
  FROM (
    SELECT DISTINCT s.si_id, b.release_id, ol.offering_id
      FROM gsim.scope_item s
      JOIN mapping.platform_l3_link b
        ON b.platform_name = s.platform_name AND b.mapping_status = 'APPROVED'
      JOIN offref.offering_l3_link ol
        ON ol.release_id = b.release_id AND ol.l3_id = b.l3_id
     WHERE s.lifecycle_status = 'PUBLISHED'
  ) p
 -- the sub-capability matrix is the primary evidence: the platform declaration
 -- only speaks for an item the matrix does not reach at all, so it closes the
 -- gap without diluting the offerings an item earned through its capabilities
 WHERE NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering_derived d
                    WHERE d.si_id = p.si_id AND d.release_id = p.release_id)
   AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_exception e
                    WHERE e.si_id = p.si_id AND e.release_id = p.release_id AND e.offering_id = p.offering_id
                      AND e.exception_type = 'EXCLUDE' AND e.mapping_status = 'APPROVED')
UNION ALL
SELECT e.si_id, e.release_id, e.offering_id, 'COMMERCIAL_EXCEPTION'::mapping.offering_basis,
       ARRAY[]::text[], 0::bigint, 0::bigint, 'COMMERCIAL_EXCEPTION'::mapping.alignment_status, false
  FROM mapping.scope_item_offering_exception e
 WHERE e.exception_type = 'INCLUDE' AND e.mapping_status = 'APPROVED'
   AND NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering_derived d
                    WHERE d.si_id = e.si_id AND d.release_id = e.release_id AND d.offering_id = e.offering_id);
