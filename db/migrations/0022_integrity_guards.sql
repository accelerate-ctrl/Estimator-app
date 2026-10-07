-- 0022  Integrity guards from the pipeline QA (PLAN.md §41, v1.32.0)
--
-- The product owner, 2026-10-07: a QA of the whole pipeline — the database must be
-- accurate, consistent, coherent and persistent; flag inaccuracies and refine them;
-- integrity high. The review found rules that the application enforced and the
-- database did not, and two places where a catalogue release quietly changed what
-- an item meant. Each guard below is additive: a trigger that refuses a write the
-- rules already forbid, a view replaced so a rule holds inside the database, and
-- data-quality views that make the remaining worklists visible.
--
-- Nothing here changes a row. DDL in handoff/database/schema.sql is untouched; the
-- schema of record's views that are replaced (mapping.v_scope_item_feature,
-- mapping.v_scope_item_offering) keep their columns, as 0009 replaced them before.

-- ---------------------------------------------------------------------------
-- E1  A superseded revision is never edited — now refused by the database.
--     Lines, both attribution tables and the line's offering resolution may be
--     written only while the revision is DRAFT or CALCULATED. The whole-estimate
--     delete sets estimate.allow_frozen_write for its transaction; nothing else does.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION estimate.assert_revision_editable(p_line_id uuid, p_what text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE v_status text;
BEGIN
  IF current_setting('estimate.allow_frozen_write', true) = 'on' THEN
    RETURN;
  END IF;
  SELECT r.status INTO v_status
    FROM estimate.estimate_line l JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
   WHERE l.line_id = p_line_id;
  IF v_status IS NOT NULL AND v_status NOT IN ('DRAFT', 'CALCULATED') THEN
    RAISE EXCEPTION 'a % revision is never edited (%)', v_status, p_what
      USING ERRCODE = 'check_violation', CONSTRAINT = 'revision_is_frozen';
  END IF;
END $$;

CREATE OR REPLACE FUNCTION estimate.trg_frozen_revision_line() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE v_status text;
BEGIN
  IF current_setting('estimate.allow_frozen_write', true) = 'on' THEN
    RETURN coalesce(NEW, OLD);
  END IF;
  SELECT status INTO v_status FROM estimate.estimate_revision WHERE revision_id = coalesce(NEW.revision_id, OLD.revision_id);
  IF v_status NOT IN ('DRAFT', 'CALCULATED') THEN
    RAISE EXCEPTION 'a % revision is never edited (estimate line)', v_status
      USING ERRCODE = 'check_violation', CONSTRAINT = 'revision_is_frozen';
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.revision_id <> OLD.revision_id THEN
    RAISE EXCEPTION 'a line never moves between revisions' USING ERRCODE = 'check_violation', CONSTRAINT = 'revision_is_frozen';
  END IF;
  RETURN coalesce(NEW, OLD);
END $$;

CREATE OR REPLACE FUNCTION estimate.trg_frozen_revision_child() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM estimate.assert_revision_editable(coalesce(NEW.line_id, OLD.line_id), TG_TABLE_NAME);
  RETURN coalesce(NEW, OLD);
END $$;

CREATE OR REPLACE FUNCTION estimate.trg_frozen_revision_row() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF current_setting('estimate.allow_frozen_write', true) = 'on' THEN
    RETURN NEW;
  END IF;
  -- a SUPERSEDED revision is history: nothing on it changes, status included
  IF OLD.status = 'SUPERSEDED' AND to_jsonb(NEW) <> to_jsonb(OLD) THEN
    RAISE EXCEPTION 'a SUPERSEDED revision is never edited' USING ERRCODE = 'check_violation', CONSTRAINT = 'revision_is_frozen';
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_frozen_revision ON estimate.estimate_line;
CREATE TRIGGER trg_frozen_revision BEFORE INSERT OR UPDATE OR DELETE ON estimate.estimate_line
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_frozen_revision_line();
DROP TRIGGER IF EXISTS trg_frozen_revision ON estimate.estimate_line_capability_attribution;
CREATE TRIGGER trg_frozen_revision BEFORE INSERT OR UPDATE OR DELETE ON estimate.estimate_line_capability_attribution
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_frozen_revision_child();
DROP TRIGGER IF EXISTS trg_frozen_revision ON estimate.estimate_line_offering_attribution;
CREATE TRIGGER trg_frozen_revision BEFORE INSERT OR UPDATE OR DELETE ON estimate.estimate_line_offering_attribution
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_frozen_revision_child();
DROP TRIGGER IF EXISTS trg_frozen_revision ON offering.estimate_line_resolution;
CREATE TRIGGER trg_frozen_revision BEFORE INSERT OR UPDATE OR DELETE ON offering.estimate_line_resolution
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_frozen_revision_child();
DROP TRIGGER IF EXISTS trg_frozen_revision_row ON estimate.estimate_revision;
CREATE TRIGGER trg_frozen_revision_row BEFORE UPDATE ON estimate.estimate_revision
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_frozen_revision_row();

-- ---------------------------------------------------------------------------
-- G4  SI_ID and Platform are immutable on a Scope Item — now refused by the database.
--     The application never writes either; this makes that a property of the data.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION gsim.trg_scope_item_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.si_id <> OLD.si_id THEN
    RAISE EXCEPTION 'SI_ID is the immutable reference key (%)', OLD.si_id USING ERRCODE = 'check_violation', CONSTRAINT = 'si_id_immutable';
  END IF;
  IF NEW.platform_name <> OLD.platform_name THEN
    RAISE EXCEPTION 'a Scope Item never changes Platform (%)', OLD.si_id USING ERRCODE = 'check_violation', CONSTRAINT = 'platform_immutable';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_scope_item_immutable ON gsim.scope_item;
CREATE TRIGGER trg_scope_item_immutable BEFORE UPDATE ON gsim.scope_item
  FOR EACH ROW EXECUTE FUNCTION gsim.trg_scope_item_immutable();

-- ---------------------------------------------------------------------------
-- C2  Narrowing a catalogue release left behind never silently widens an item.
--     Until now an item whose approved narrowing could not be carried to the new
--     release (its L4 vanished) had no APPROVED narrowing row there, and
--     v_scope_item_feature fell back to the whole Group — wider than reviewed, with
--     nobody asked. Now an item with a STALE narrowing row (a release could not carry
--     an approved or pending narrowing) and no APPROVED narrowing at the current
--     release carries NO Group feature until a person re-narrows or rejects the stale
--     rows; such items are listed in dq.v_items_narrowing_pending and the card says
--     STALE. A PROPOSED narrowing is a suggestion and changes nothing until approved,
--     as before; an item whose narrowing was all REJECTED inherits its Group (the
--     reviewer said so).
--     Same columns as 0009's view.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW mapping.v_scope_item_feature AS
SELECT s.si_id, g.release_id, g.l4_key,
       CASE WHEN EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                          WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.mapping_status = 'APPROVED')
            THEN 'ITEM_SUBSET' ELSE 'GROUP_INHERITED' END AS basis
  FROM gsim.scope_item s
  JOIN mapping.group_l4_link g
    ON g.platform_name = s.platform_name AND g.group_name = s.group_name AND g.mapping_status = 'APPROVED'
 WHERE s.lifecycle_status = 'PUBLISHED'
   AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification k
                    WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY'
                      AND k.classification IN ('SERVICE_ACTIVITY', 'NO_CAPABILITY_LINK')
                      AND k.mapping_status = 'APPROVED')
   AND (
        -- narrowed at this release: the approved subset only
        EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                 WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.l4_key = g.l4_key AND f.mapping_status = 'APPROVED')
        OR (
          -- not narrowed at this release: the whole Group, unless narrowing is pending somewhere
          NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                       WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.mapping_status = 'APPROVED')
          AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                           WHERE f.si_id = s.si_id AND f.mapping_status = 'STALE')
        )
   );

CREATE OR REPLACE VIEW dq.v_items_narrowing_pending AS
SELECT s.si_id, s.platform_name, s.group_name, s.template_name,
       array_agg(DISTINCT f.mapping_status::text ORDER BY f.mapping_status::text) AS pending_statuses,
       array_agg(DISTINCT f.release_id ORDER BY f.release_id) AS at_releases,
       count(*) AS pending_rows
  FROM gsim.scope_item s
  JOIN mapping.scope_item_feature_link f ON f.si_id = s.si_id AND f.mapping_status = 'STALE'
 WHERE s.lifecycle_status = 'PUBLISHED'
   AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link a
                    JOIN capref.capability_release r ON r.release_id = a.release_id AND r.is_current
                   WHERE a.si_id = s.si_id AND a.mapping_status = 'APPROVED')
 GROUP BY s.si_id, s.platform_name, s.group_name, s.template_name;
COMMENT ON VIEW dq.v_items_narrowing_pending IS 'Published items with a STALE narrowing row (a catalogue release could not carry it) and no APPROVED narrowing at the current release. Until a person decides them the item carries no Group feature (0022 v_scope_item_feature), so a catalogue release never silently widens it. Decide on Capability Mapping Review.';

-- ---------------------------------------------------------------------------
-- C3  A commercial INCLUDE reaches an offering for a PUBLISHED item only. Same
--     columns as 0009's view; the EXCLUDE and classification handling is unchanged.
-- ---------------------------------------------------------------------------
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
       AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification k
                        WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY'
                          AND k.classification IN ('SERVICE_ACTIVITY', 'NO_CAPABILITY_LINK')
                          AND k.mapping_status = 'APPROVED')
  ) p
 WHERE NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering_derived d
                    WHERE d.si_id = p.si_id AND d.release_id = p.release_id)
   AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_exception e
                    WHERE e.si_id = p.si_id AND e.release_id = p.release_id AND e.offering_id = p.offering_id
                      AND e.exception_type = 'EXCLUDE' AND e.mapping_status = 'APPROVED')
UNION ALL
SELECT e.si_id, e.release_id, e.offering_id, 'COMMERCIAL_EXCEPTION'::mapping.offering_basis,
       ARRAY[]::text[], 0::bigint, 0::bigint, 'COMMERCIAL_EXCEPTION'::mapping.alignment_status, false
  FROM mapping.scope_item_offering_exception e
  JOIN gsim.scope_item s ON s.si_id = e.si_id AND s.lifecycle_status = 'PUBLISHED'
 WHERE e.exception_type = 'INCLUDE' AND e.mapping_status = 'APPROVED'
   AND NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering_derived d
                    WHERE d.si_id = e.si_id AND d.release_id = e.release_id AND d.offering_id = e.offering_id);

-- ---------------------------------------------------------------------------
-- O1  "Not estimable" counts APPROVED DELIVERS links only (0015's view counted any
--     status, so a target with a PROPOSED or REJECTED link looked estimable).
--     Same columns.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW offering.v_not_estimable AS
SELECT c.capability_id AS target_id, 'CAPABILITY'::text AS target_type, c.offering_id, c.capability_name AS target_name
  FROM offering.offering_capability c
 WHERE c.offering_id <> 'OFF-DMOD'
   AND NOT EXISTS (SELECT 1 FROM offering.scope_item_link l
                    WHERE l.capability_id = c.capability_id AND l.link_type = 'DELIVERS' AND l.mapping_status = 'APPROVED')
UNION ALL
SELECT o.offering_id, 'DATA_PRODUCT_OFFERING'::text, o.parent_offering_id, o.offering_name
  FROM offering.offering o
 WHERE o.offering_level = 'DATA_PRODUCT_OFFERING'
   AND NOT EXISTS (SELECT 1 FROM offering.scope_item_link l
                    WHERE l.sub_offering_id = o.offering_id AND l.link_type = 'DELIVERS' AND l.mapping_status = 'APPROVED');

-- ---------------------------------------------------------------------------
-- O2  Status parity between a decision and its primary link joins the gate the
--     loader and every save check. The trigger keeps them equal; this makes a
--     divergence visible rather than trusted. Same columns as 0016's view.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW offering.v_integrity_violations AS
SELECT si_id, 'primary link disagrees with the decision row (mismatch view)'::text AS violation, 'v_mapping_link_mismatch'::text AS source
  FROM offering.v_mapping_link_mismatch
UNION ALL
SELECT si_id, violation, 'v_relationship_violations'
  FROM offering.v_relationship_violations
 WHERE violation <> 'published scope item has no offering decision'
UNION ALL
SELECT m.si_id, 'primary link review state differs from the decision''s'::text, 'status parity (0022)'::text
  FROM offering.scope_item_mapping m
  JOIN offering.scope_item_link l ON l.si_id = m.si_id AND l.is_primary
 WHERE m.status = 'PRODUCTISED' AND l.mapping_status <> m.mapping_status;

-- ---------------------------------------------------------------------------
-- G1 / G3 / C6  Worklists the pipeline QA asked for: blank strings where NULL is
--     the rule; natural keys that differ only by case or spacing; linkage rows
--     left PROPOSED / IN_REVIEW / APPROVED at a release that is no longer current.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW dq.v_blank_strings AS
SELECT 'gsim.scope_item'::text AS table_name, s.si_id AS key, c.column_name
  FROM gsim.scope_item s
  CROSS JOIN LATERAL (VALUES ('assumptions', s.assumptions), ('estimating_factor', s.estimating_factor),
                             ('scoping_guidance', s.scoping_guidance), ('scoping_questions', s.scoping_questions),
                             ('description', s.description), ('template_name', s.template_name), ('group_name', s.group_name)) AS c(column_name, value)
 WHERE c.value IS NOT NULL AND btrim(c.value) = ''
UNION ALL
SELECT 'govern.scope_item_candidate', k.candidate_id::text, c.column_name
  FROM govern.scope_item_candidate k
  CROSS JOIN LATERAL (VALUES ('assumptions', k.assumptions), ('estimating_factor', k.estimating_factor),
                             ('scoping_guidance', k.scoping_guidance), ('scoping_questions', k.scoping_questions),
                             ('description', k.description), ('template_name', k.template_name), ('group_name', k.group_name)) AS c(column_name, value)
 WHERE k.status IN ('SUBMITTED', 'APPROVED') AND c.value IS NOT NULL AND btrim(c.value) = '';
COMMENT ON VIEW dq.v_blank_strings IS 'A blank source field is NULL, never '''' (CLAUDE.md). Rows here are '''' or whitespace that reached the master or the candidate queue; the API now refuses them at the door (PLAN.md §41 G1).';

CREATE OR REPLACE VIEW dq.v_natural_key_variants AS
SELECT a.si_id, b.si_id AS variant_of, a.platform_name, a.group_name, a.template_name, b.group_name AS variant_group, b.template_name AS variant_template
  FROM gsim.scope_item a
  JOIN gsim.scope_item b
    ON b.platform_name = a.platform_name AND b.si_id > a.si_id
   AND lower(btrim(b.group_name)) = lower(btrim(a.group_name))
   AND lower(btrim(b.template_name)) = lower(btrim(a.template_name))
 WHERE a.lifecycle_status = 'PUBLISHED' AND b.lifecycle_status = 'PUBLISHED';
COMMENT ON VIEW dq.v_natural_key_variants IS 'Two published items whose (Platform, Group, Template) differ only by case or spacing: the exact-match constraint lets them in, a person decides which stands (PLAN.md §41 G3).';

CREATE OR REPLACE VIEW dq.v_linkage_at_stale_release AS
SELECT 'mapping.platform_l3_link'::text AS table_name, b.platform_name || ' → ' || b.l3_id AS key, b.release_id, b.mapping_status::text
  FROM mapping.platform_l3_link b
 WHERE b.mapping_status IN ('PROPOSED', 'IN_REVIEW', 'APPROVED')
   AND NOT EXISTS (SELECT 1 FROM capref.capability_release r WHERE r.release_id = b.release_id AND r.is_current)
UNION ALL
SELECT 'mapping.group_l4_link', g.platform_name || ' / ' || g.group_name || ' → ' || g.l4_key, g.release_id, g.mapping_status::text
  FROM mapping.group_l4_link g
 WHERE g.mapping_status IN ('PROPOSED', 'IN_REVIEW', 'APPROVED')
   AND NOT EXISTS (SELECT 1 FROM capref.capability_release r WHERE r.release_id = g.release_id AND r.is_current)
UNION ALL
SELECT 'mapping.scope_item_feature_link', f.si_id || ' → ' || f.l4_key, f.release_id, f.mapping_status::text
  FROM mapping.scope_item_feature_link f
 WHERE f.mapping_status IN ('PROPOSED', 'IN_REVIEW', 'APPROVED')
   AND NOT EXISTS (SELECT 1 FROM capref.capability_release r WHERE r.release_id = f.release_id AND r.is_current);
COMMENT ON VIEW dq.v_linkage_at_stale_release IS 'Bridge rows still PROPOSED, IN_REVIEW or APPROVED at a catalogue release that is no longer current. The sync carries or stales every such row; a row here means a release applied without it (PLAN.md §41 C6).';

DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT ON dq.v_items_narrowing_pending, dq.v_blank_strings, dq.v_natural_key_variants, dq.v_linkage_at_stale_release TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON dq.v_items_narrowing_pending, dq.v_blank_strings, dq.v_natural_key_variants, dq.v_linkage_at_stale_release TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON dq.v_items_narrowing_pending, dq.v_blank_strings, dq.v_natural_key_variants, dq.v_linkage_at_stale_release TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT ON dq.v_items_narrowing_pending, dq.v_blank_strings, dq.v_natural_key_variants, dq.v_linkage_at_stale_release TO estimator_superuser;
  END IF;
END $grants$;
