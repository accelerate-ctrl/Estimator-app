-- 0013 — publishing a Scope Item stops editing revisions that are never edited
-- (PLAN.md §25.2).
--
-- govern.publish_candidate ends by linking the custom line the candidate came
-- from to the Scope Item it became. That UPDATE carried no filter on the
-- revision's status, so it edited SUPERSEDED, SUBMITTED and APPROVED revisions
-- — which CLAUDE.md forbids outright — and, because si_id is one of the fields
-- in the calculation input snapshot (backend/app/snapshot.py), it retroactively
-- changed those revisions' input hash. Export then refused CALCULATION_STALE
-- and recalculation refused REVISION_IMMUTABLE, so the revision could never be
-- exported again. Cross-user: a Steward publishing a candidate silently broke
-- an estimator's saved, already-exported work.
--
-- Taking si_id out of the input hash was considered and rejected: every
-- existing calculation_run holds a hash computed with it, so that would brick
-- every frozen revision in the database at once instead of a few, and there is
-- no honest backfill. PLAN.md §25.2 has the reasoning.
--
-- Nothing is lost by the filter. govern.scope_item_candidate.origin_line_id is
-- the durable record of where the item came from and is untouched; this
-- back-link was always a convenience on one line, and already did not reach
-- that line's copies in later revisions, since it targets one line_id.
--
-- THE BODY BELOW IS MIGRATION 0008's, NOT handoff/database/schema.sql's, and
-- that distinction cost a test before it was noticed. schema.sql holds the
-- ORIGINAL definition of this function; 0004 and then 0008 replaced it, adding
-- the estimating-factor vocabulary, the SERVICE_ACTIVITY designation and the
-- proposer's own L4 bindings. A migration that rebuilds a function from
-- schema.sql therefore silently reverts every later one. For a function, the
-- live definition is the last migration that defines it.
--
-- No column, constraint, index or grant changes. handoff/database/schema.sql is
-- NOT edited. The function is replaced whole, so this migration is re-runnable.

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
  INSERT INTO govern.publication_event (candidate_id, si_id, inherited_l4_rows, classified_no_capability, published_by) VALUES (p_candidate_id, v_si, v_rows, v_rows = 0, p_actor);
  INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES (p_actor, 'PUBLISH_SCOPE_ITEM', 'gsim.scope_item', v_si, jsonb_build_object('candidate', p_candidate_id, 'inherited_l4_rows', v_rows, 'designation', c.designation));
  RETURN v_si;
END $$;
