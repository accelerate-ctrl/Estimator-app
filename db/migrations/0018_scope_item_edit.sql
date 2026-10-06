-- 0018 — editing a published Scope Item, and how far it reaches (PLAN.md §31.4, S40–S41).
--
-- WHY. The master is governed, so a correction to a published item — a
-- description that misleads, hours the business has re-based, a Template name
-- with a typo — needs a place to be made by an Administrator, with a reason,
-- recorded once: who changed what, from what to what, and how far it reached.
--
-- WHAT. govern.scope_item_edit is that record. Each row is one edit: the
-- before and after values of the changed fields, the reason, and the counts
-- of estimate lines refreshed, revisions touched and frozen lines left as
-- they were. It is written once and never rewritten (the scope_item_deletion
-- pattern: roles.sql revokes UPDATE and DELETE from the application role).
--
-- insight.estimate_event gains LINE_REFRESHED_FROM_LIBRARY: when an edit
-- refreshes the snapshot of a line in a DRAFT or CALCULATED revision, the
-- collective store records that the line moved because the library did and
-- an Administrator said so — not because the builder changed it, and not by
-- drift. This is the first alteration of a schema.sql CHECK by migration
-- (D-C3); it adds a value and removes none.
--
-- WHAT IS NOT TOUCHED. The rule "estimate lines are never re-read from the
-- GSIM" stands: no screen and no calculation reads a line from the master.
-- The refresh is an explicit, audited WRITE into revisions still being built;
-- a SUBMITTED, APPROVED, SUPERSEDED or REJECTED revision is never written.
-- gsim.scope_item gains no column. The edit recomputes source_row_hash the
-- way publish_candidate() computes it and leaves source_snapshot_id alone:
-- the row's lineage to the load that created it is kept.

-- ---------------------------------------------------------------------------
-- S40  the record of an edit
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS govern.scope_item_edit (
  edit_id              bigserial PRIMARY KEY,
  si_id                text NOT NULL REFERENCES gsim.scope_item(si_id),
  before               jsonb NOT NULL,
  after                jsonb NOT NULL,
  changed_fields       text[] NOT NULL CHECK (cardinality(changed_fields) > 0),
  reason               text NOT NULL CHECK (length(btrim(reason)) > 0),
  lines_refreshed      integer NOT NULL DEFAULT 0,
  revisions_refreshed  integer NOT NULL DEFAULT 0,
  lines_frozen_kept    integer NOT NULL DEFAULT 0,
  edited_by            text NOT NULL,
  edited_at            timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS scope_item_edit_si_idx ON govern.scope_item_edit (si_id, edited_at DESC);
COMMENT ON TABLE govern.scope_item_edit IS
  'One row per edit of a published Scope Item by an Administrator: the changed fields before and after, the reason, and how far the refresh reached (lines in editable revisions refreshed; lines in frozen revisions kept). Written once; never updated or deleted by the application.';
COMMENT ON COLUMN govern.scope_item_edit.lines_frozen_kept IS
  'Lines pointing at the item whose revision was SUBMITTED, APPROVED, SUPERSEDED or REJECTED at the time of the edit: not touched, by rule.';

-- ---------------------------------------------------------------------------
-- S41  the insight journal knows a refreshed line from a drifted one
-- ---------------------------------------------------------------------------
DO $$
DECLARE v_name text; v_def text;
BEGIN
  SELECT conname, pg_get_constraintdef(oid) INTO v_name, v_def FROM pg_constraint
   WHERE conrelid = 'insight.estimate_event'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%event_type%';
  IF v_name IS NOT NULL AND v_def NOT LIKE '%LINE_REFRESHED_FROM_LIBRARY%' THEN
    EXECUTE format('ALTER TABLE insight.estimate_event DROP CONSTRAINT %I', v_name);
    ALTER TABLE insight.estimate_event ADD CONSTRAINT estimate_event_event_type_check
      CHECK (event_type IN ('ESTIMATE_CREATED','REVISION_CREATED','LINE_ADDED','LINE_TIER_CHANGED','LINE_QTY_CHANGED',
                            'LINE_OVERRIDDEN','LINE_REMOVED','SETTINGS_CHANGED','CALCULATED','SUBMITTED','APPROVED','ARCHIVED','OUTCOME_RECORDED',
                            'LINE_REFRESHED_FROM_LIBRARY'));
  END IF;
END $$;
COMMENT ON COLUMN insight.estimate_event.event_type IS
  'The journal''s vocabulary. LINE_REFRESHED_FROM_LIBRARY (0018): the line''s snapshot was rewritten from the master by an Administrator''s audited edit; before_value/after_value carry the changed snapshot fields and the edit_id.';

-- ---------------------------------------------------------------------------
-- grants (conditional on the roles existing; migrations run before roles.sql on a fresh database)
-- ---------------------------------------------------------------------------
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT ON govern.scope_item_edit TO estimator_app;
    GRANT USAGE, SELECT ON SEQUENCE govern.scope_item_edit_edit_id_seq TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON govern.scope_item_edit TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON govern.scope_item_edit TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT, INSERT ON govern.scope_item_edit TO estimator_superuser;
    GRANT USAGE, SELECT ON SEQUENCE govern.scope_item_edit_edit_id_seq TO estimator_superuser;
  END IF;
END $grants$;

-- ---------------------------------------------------------------------------
-- publication of a scouted candidate reaches a copy in a newer revision
-- ---------------------------------------------------------------------------
-- 0017's function links the member lines the scan recorded. A member estimate
-- may have moved on to a new revision between the scan and the publication:
-- the copy there carries the same key and is still custom, so it is linked
-- too — in an editable revision only, never a line the scan held out as
-- divergent. The inherited-bridge count the publication event records is
-- kept apart from the lines-linked count. 0017 itself is not edited: the
-- ledger (db/migrate.py) refuses a migration whose bytes changed after it
-- was applied, so a replacement lives in the next migration.
CREATE OR REPLACE FUNCTION govern.publish_candidate(p_candidate_id uuid, p_actor text, p_snapshot_id bigint) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE c govern.scope_item_candidate; v_si text; v_rows integer; v_rel integer; v_hash text; v_bound integer; v_linked integer := 0; v_copies integer := 0;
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
  -- a new estimating factor joins the governed vocabulary with the publication
  -- (product owner decision 1, 2026-08-28), classified by the decision-2 rule
  IF c.estimating_factor IS NOT NULL THEN
    INSERT INTO gsim.estimating_factor VALUES (c.estimating_factor) ON CONFLICT DO NOTHING;
    INSERT INTO gsim.estimating_factor_config (factor_text, behaviour, unit_label, reviewed_by)
    VALUES (c.estimating_factor,
            CASE WHEN c.estimating_factor = 'Fixed Estimate' THEN 'FIXED' ELSE 'PER_UNIT' END,
            CASE WHEN c.estimating_factor = 'Fixed Estimate' THEN NULL ELSE c.estimating_factor END,
            p_actor)
    ON CONFLICT (factor_text) DO NOTHING;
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
  -- link the originating line; its snapshot is untouched, and a revision that
  -- is no longer editable is not touched at all (PLAN.md §25.2)
  UPDATE estimate.estimate_line l SET si_id = v_si
   WHERE l.line_id = c.origin_line_id
     AND EXISTS (SELECT 1 FROM estimate.estimate_revision r
                  WHERE r.revision_id = l.revision_id
                    AND r.status IN ('DRAFT','CALCULATED'));
  -- a scouted candidate (0017): every member line of its cluster that still
  -- sits in an editable revision is linked the same way, so the estimates that
  -- invented the item are the first to use it; frozen revisions are not touched
  -- and the lines that were linked are counted into the cluster's evidence
  IF c.scout_cluster_id IS NOT NULL THEN
    UPDATE estimate.estimate_line l SET si_id = v_si
     WHERE l.line_id IN (SELECT m.line_id FROM govern.scout_cluster_line m WHERE m.cluster_id = c.scout_cluster_id AND NOT m.diverges)
       AND l.line_kind = 'CUSTOM' AND l.si_id IS NULL
       AND EXISTS (SELECT 1 FROM estimate.estimate_revision r
                    WHERE r.revision_id = l.revision_id
                      AND r.status IN ('DRAFT','CALCULATED'));
    GET DIAGNOSTICS v_linked = ROW_COUNT;
    -- a member estimate may have moved on to a new revision since the scan: the
    -- copy of the line there carries the same key and is still custom, so it is
    -- linked too — in an editable revision only, as above, and never a line the
    -- scan held out as divergent
    UPDATE estimate.estimate_line l SET si_id = v_si
      FROM estimate.estimate_revision r, govern.scout_cluster sc
     WHERE r.revision_id = l.revision_id AND sc.cluster_id = c.scout_cluster_id
       AND r.status IN ('DRAFT','CALCULATED') AND l.line_kind = 'CUSTOM' AND l.si_id IS NULL
       AND r.estimate_id IN (SELECT m.estimate_id FROM govern.scout_cluster_line m WHERE m.cluster_id = sc.cluster_id AND NOT m.diverges)
       AND NOT EXISTS (SELECT 1 FROM govern.scout_cluster_line m WHERE m.cluster_id = sc.cluster_id AND m.line_id = l.line_id AND m.diverges)
       AND l.snap_platform = sc.platform_name
       AND govern.scout_norm(l.snap_group) = sc.group_name_norm
       AND govern.scout_key(l.snap_template_name) = govern.scout_key(sc.template_name_norm);
    GET DIAGNOSTICS v_copies = ROW_COUNT;
    v_linked := v_linked + v_copies;
    UPDATE govern.scout_cluster
       SET status = 'PUBLISHED', decided_by = p_actor, decided_at = now(),
           evidence = evidence || jsonb_build_object('published_si_id', v_si, 'member_lines_linked', v_linked)
     WHERE cluster_id = c.scout_cluster_id;
  END IF;
  INSERT INTO govern.publication_event (candidate_id, si_id, inherited_l4_rows, classified_no_capability, published_by) VALUES (p_candidate_id, v_si, v_rows, v_rows = 0, p_actor);
  INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES (p_actor, 'PUBLISH_SCOPE_ITEM', 'gsim.scope_item', v_si, jsonb_build_object('candidate', p_candidate_id, 'inherited_l4_rows', v_rows, 'designation', c.designation));
  RETURN v_si;
END $$;


-- ---------------------------------------------------------------------------
-- performance: dq.v_offering_link_contradicts_catalogue computed the catalogue
-- derivation once per decision row (a correlated anti-join and a correlated
-- array_agg over mapping.v_scope_item_offering), which the planner nested at
-- 11 s for a 50-row page once the estimates filled in. The derivation is now
-- taken once, as a materialised CTE, and joined; same rows, same columns.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW dq.v_offering_link_contradicts_catalogue AS
WITH derived AS MATERIALIZED (
  SELECT d.si_id, array_agg(DISTINCT d.offering_id ORDER BY d.offering_id) AS offering_ids
    FROM mapping.v_scope_item_offering d
    JOIN capref.capability_release r ON r.release_id = d.release_id AND r.is_current
   GROUP BY d.si_id
)
SELECT l.si_id, s.platform_name, s.group_name, s.template_name, l.gtm_offering_id, o.catalogue_offering_id,
       d.offering_ids AS catalogue_reaches
  FROM mapping.scope_item_offering_link l
  JOIN gsim.scope_item s ON s.si_id = l.si_id AND s.lifecycle_status = 'PUBLISHED'
  JOIN offref.gtm_offering o ON o.gtm_offering_id = l.gtm_offering_id
  LEFT JOIN derived d ON d.si_id = l.si_id
 WHERE l.mapping_status = 'APPROVED' AND l.link_status = 'PRODUCTISED'
   AND o.catalogue_offering_id IS NOT NULL
   AND NOT (o.catalogue_offering_id = ANY(coalesce(d.offering_ids, ARRAY[]::text[])));
COMMENT ON VIEW dq.v_offering_link_contradicts_catalogue IS
  'Approved productised decisions whose offering the catalogue''s sub-capability derivation does not reach for the item. The decision stands; this is the evidence an SME may want to look at.';
