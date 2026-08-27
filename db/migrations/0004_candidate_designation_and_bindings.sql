-- Stage B: the Add-to-library form the prototype specifies (PLAN.md §9.5).
--
-- The prototype's form asks for two things the candidate cannot currently hold:
--
--   the DESIGNATION - "Platform build · maps to capabilities" or "Service
--   activity · no binding" - which decides whether the published item takes a
--   capability binding at all (PLAN.md §9.2, register entry S4);
--
--   the CAPABILITY BINDING - the 1..6 sub-capabilities the proposer picked from
--   the set legal for the item's Platform and Group, which become the item's own
--   narrowing rows on publication rather than leaving it to inherit its whole
--   Group (the accuracy Stage A established).
--
-- Both are recorded against the candidate, not against gsim.scope_item: the
-- Global Scope Item Master keeps its 13 supplied fields and nothing else.
--
-- No DDL in handoff/database/schema.sql is edited. Registered in PLAN.md §9.3
-- as S9 and S10, built under the Stage B approval.

ALTER TABLE govern.scope_item_candidate
  ADD COLUMN IF NOT EXISTS designation text NOT NULL DEFAULT 'PLATFORM_BUILD';

ALTER TABLE govern.scope_item_candidate
  DROP CONSTRAINT IF EXISTS scope_item_candidate_designation_check;
ALTER TABLE govern.scope_item_candidate
  ADD CONSTRAINT scope_item_candidate_designation_check
  CHECK (designation IN ('PLATFORM_BUILD', 'SERVICE_ACTIVITY'));

-- the proposer's chosen L4 features: the evidence rows the published item is
-- narrowed onto. One row per L4; the sub-capability and the L3 justification are
-- the feature's own, never re-stated here.
CREATE TABLE IF NOT EXISTS govern.candidate_l4_binding (
  candidate_id uuid NOT NULL REFERENCES govern.scope_item_candidate(candidate_id) ON DELETE CASCADE,
  release_id   integer NOT NULL,
  l4_key       text NOT NULL,
  PRIMARY KEY (candidate_id, l4_key),
  FOREIGN KEY (release_id, l4_key) REFERENCES capref.l4_feature(release_id, l4_key)
);

-- A service activity is sold as delivery work: it carries no capability binding
-- and reaches no offering. The classification is the record of that decision, so
-- the effective-features view must honour it - otherwise an item published into
-- a bridged Group would inherit the Group's rows in spite of its designation.
CREATE OR REPLACE VIEW mapping.v_scope_item_feature AS
SELECT s.si_id, g.release_id, g.l4_key,
       CASE WHEN EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.mapping_status = 'APPROVED')
            THEN 'ITEM_SUBSET' ELSE 'GROUP_INHERITED' END AS basis
  FROM gsim.scope_item s
  JOIN mapping.group_l4_link g ON g.platform_name = s.platform_name AND g.group_name = s.group_name AND g.mapping_status = 'APPROVED'
 WHERE s.lifecycle_status = 'PUBLISHED'
   AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification k
                    WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY'
                      AND k.classification = 'SERVICE_ACTIVITY' AND k.mapping_status = 'APPROVED')
   AND (NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.mapping_status = 'APPROVED')
        OR EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.l4_key = g.l4_key AND f.mapping_status = 'APPROVED'));

-- The same designation has to hold on the offering side. The platform-declared
-- fallback added in 0003 reaches an item through its Platform alone, so without
-- this a service activity — which the matrix never reaches, by construction —
-- would collect every offering its Platform is delivered on. A service activity
-- reaches no offering at all (PLAN.md §9.2).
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
                          AND k.classification = 'SERVICE_ACTIVITY' AND k.mapping_status = 'APPROVED')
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

-- Publication, extended: same one transaction, same identifier rule, same
-- inheritance for an item that named no bindings of its own. What is new is the
-- designation and the chosen bindings.
CREATE OR REPLACE FUNCTION govern.publish_candidate(p_candidate_id uuid, p_actor text, p_snapshot_id bigint) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE c govern.scope_item_candidate; v_si text; v_rows integer; v_rel integer; v_hash text; v_bound integer;
BEGIN
  SELECT * INTO c FROM govern.scope_item_candidate WHERE candidate_id = p_candidate_id FOR UPDATE;
  IF c.status <> 'APPROVED' THEN RAISE EXCEPTION 'Candidate % is % — only APPROVED candidates publish', p_candidate_id, c.status; END IF;
  IF EXISTS (SELECT 1 FROM gsim.scope_item WHERE platform_name = c.platform_name AND group_name = c.group_name AND template_name = c.template_name) THEN
    RAISE EXCEPTION 'Natural key already exists: % / % / %', c.platform_name, c.group_name, c.template_name; END IF;
  SELECT release_id INTO v_rel FROM capref.capability_release WHERE is_current;
  INSERT INTO gsim.scope_item_group VALUES (c.platform_name, c.group_name) ON CONFLICT DO NOTHING;
  IF c.is_new_group THEN
    INSERT INTO mapping.group_l4_link (platform_name, group_name, release_id, l4_key, mapping_status, origin, evidence, proposed_by)
    SELECT c.platform_name, c.group_name, p.release_id, p.l4_key, 'PROPOSED', 'PUBLICATION', p.rationale, p_actor
      FROM govern.candidate_group_l4_proposal p WHERE p.candidate_id = p_candidate_id;
    -- a new Group whose bridge was never proposed separately: the proposer's own
    -- bindings are the proposal, so the Group arrives bridged (PROPOSED) rather
    -- than as a hole a reviewer has to discover
    INSERT INTO mapping.group_l4_link (platform_name, group_name, release_id, l4_key, mapping_status, origin, evidence, proposed_by)
    SELECT c.platform_name, c.group_name, b.release_id, b.l4_key, 'PROPOSED', 'PUBLICATION',
           'proposed with the Scope Item that opened this Group', p_actor
      FROM govern.candidate_l4_binding b WHERE b.candidate_id = p_candidate_id
       AND c.designation = 'PLATFORM_BUILD'
    ON CONFLICT DO NOTHING;
  END IF;
  v_si := gsim.next_si_id(c.platform_name);
  v_hash := encode(sha256(convert_to(concat_ws('|', v_si, c.platform_name, c.group_name, c.template_name, c.description, c.assumptions, c.estimating_factor, c.role_name,
                   c.level_1_hours, c.level_2_hours, c.level_3_hours, c.scoping_guidance, c.scoping_questions), 'UTF8')), 'hex');
  INSERT INTO gsim.scope_item (si_id, platform_name, group_name, template_name, description, assumptions, estimating_factor, role_name,
                               level_1_hours, level_2_hours, level_3_hours, scoping_guidance, scoping_questions, source_snapshot_id, source_row_hash)
  VALUES (v_si, c.platform_name, c.group_name, c.template_name, c.description, c.assumptions, c.estimating_factor, c.role_name,
          c.level_1_hours, c.level_2_hours, c.level_3_hours, c.scoping_guidance, c.scoping_questions, p_snapshot_id, v_hash);

  IF c.designation = 'SERVICE_ACTIVITY' THEN
    -- the proposer declared it delivery work; publication is a Steward's act, so
    -- the declaration is recorded as decided, not queued. It narrows, never widens.
    INSERT INTO mapping.scope_item_classification (si_id, domain, classification, rationale, mapping_status, origin, proposed_by, reviewed_by, reviewed_at)
    VALUES (v_si, 'CAPABILITY', 'SERVICE_ACTIVITY', 'Designated a service activity when proposed: sold as delivery work, no capability binding', 'APPROVED', 'PUBLICATION', p_actor, p_actor, now());
    v_rows := 0;
  ELSE
    -- the proposer's own narrowing, where they named one; PROPOSED, because a
    -- reviewer approves every linkage row that reaches a rail
    INSERT INTO mapping.scope_item_feature_link (si_id, release_id, l4_key, mapping_status, origin, rationale, proposed_by)
    SELECT v_si, b.release_id, b.l4_key, 'PROPOSED', 'PUBLICATION', 'chosen when the Scope Item was proposed', p_actor
      FROM govern.candidate_l4_binding b WHERE b.candidate_id = p_candidate_id;
    GET DIAGNOSTICS v_bound = ROW_COUNT;
    -- seamless inheritance: the APPROVED Group bridge rows the new item carries
    SELECT count(*) INTO v_rows FROM mapping.group_l4_link WHERE platform_name = c.platform_name AND group_name = c.group_name AND release_id = v_rel AND mapping_status = 'APPROVED';
    IF v_rows = 0 AND v_bound = 0 THEN
      INSERT INTO mapping.scope_item_classification (si_id, domain, classification, rationale, mapping_status, origin, proposed_by)
      VALUES (v_si, 'CAPABILITY', 'NO_CAPABILITY_LINK', 'Group has no approved L4 bridge at publication', 'PROPOSED', 'PUBLICATION', p_actor);
    END IF;
  END IF;

  UPDATE govern.scope_item_candidate SET status = 'PUBLISHED', published_si_id = v_si WHERE candidate_id = p_candidate_id;
  UPDATE estimate.estimate_line SET si_id = v_si WHERE line_id = c.origin_line_id;   -- link the originating line; its snapshot is untouched
  INSERT INTO govern.publication_event (candidate_id, si_id, inherited_l4_rows, classified_no_capability, published_by) VALUES (p_candidate_id, v_si, v_rows, v_rows = 0, p_actor);
  INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES (p_actor, 'PUBLISH_SCOPE_ITEM', 'gsim.scope_item', v_si, jsonb_build_object('candidate', p_candidate_id, 'inherited_l4_rows', v_rows, 'designation', c.designation));
  RETURN v_si;
END $$;

-- Grants live in db/bootstrap/roles.sql, not in the schema of record; a new
-- table created after that ran needs its own, so an existing database does not
-- have to be re-bootstrapped to publish a Scope Item.
-- guarded, because migrations run before the bootstrap that creates the roles
-- on a fresh database, and after it on an existing one
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON govern.candidate_l4_binding TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON govern.candidate_l4_binding TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON govern.candidate_l4_binding TO estimator_sync;
  END IF;
END $grants$;
