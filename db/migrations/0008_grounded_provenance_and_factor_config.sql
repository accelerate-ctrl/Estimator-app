-- 0008: the database explains itself from its own structures, and the
-- estimating factor becomes what it always was — a mode, not a label.
--
-- Two product-owner decisions on 2026-08-28 drive this migration:
--
--   DECISION 1 (option A): publishing a Scope Item whose estimating factor is
--   a new unit grows the governed vocabulary in the same transaction, the way
--   publication already grows Groups. Before this, publish_candidate inserted
--   the factor into gsim.scope_item's FK column without seeding
--   gsim.estimating_factor — any factor outside the 149 source texts failed
--   publication with a raw foreign-key violation (reproduced in QA).
--
--   DECISION 2: every factor text is classified two ways — 'Fixed Estimate'
--   is FIXED; every other text is PER_UNIT with the text itself as the unit
--   label. gsim.estimating_factor_config was designed for exactly this and
--   had been left empty with no way to fill it.
--
-- And the standing instruction this migration exists to honour: THE PROTOTYPE
-- IS A FRONT-END REFERENCE, NOT A DATA SOURCE. The seeded bridges carried
-- rationale like 'Prototype DATA.xwalk' — citing the prototype as the reason a
-- mapping exists. Every such text is rewritten from what the catalogue and the
-- GSIM themselves establish, verified row by row:
--
--   * A Platform -> L3 bridge is grounded by NAME when the catalogue's own
--     l3_platform row names this Platform, and by STRUCTURE when Groups of the
--     Platform link L4 features that sit under the L3. Measured on the real
--     data: 30 of 61 bridges are name-grounded, 17 more are structure-grounded.
--   * The 14 bridges with neither grounding cannot be verified from the data.
--     Where such a row had been approved, it returns to IN_REVIEW so a person
--     decides with the verification in front of them. Nothing downstream moves:
--     a bridge with no Group under it feeds no filter and no trace, and the
--     structural trigger only checks the platform bridge when a group row is
--     approved.
--   * Group -> L4 evidence and item narrowing keep their witness item ids
--     (GSIM facts) and gain the catalogue's own description of the L4 feature,
--     its sub-capability and its L3.
--   * The 27 delivery/service classifications cite the product owner's
--     decision and the item's own role and group, not 'svc=1'.
--
-- Everything here is a function so the seed pipeline can invoke the same logic
-- after loading a fresh database (Makefile `seed` target); running this
-- migration on an already-seeded database applies it immediately at the end.
-- All functions are idempotent: a second run changes nothing.

-- ---------------------------------------------------------------------------
-- 1. The estimating-factor classification (decision 2)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION gsim.sync_estimating_factor_config(p_reviewed_by text DEFAULT 'product-owner decision 2026-08-28')
RETURNS integer LANGUAGE sql AS $$
  WITH ins AS (
    INSERT INTO gsim.estimating_factor_config (factor_text, behaviour, unit_label, reviewed_by)
    SELECT f.factor_text,
           CASE WHEN f.factor_text = 'Fixed Estimate' THEN 'FIXED' ELSE 'PER_UNIT' END,
           CASE WHEN f.factor_text = 'Fixed Estimate' THEN NULL ELSE f.factor_text END,
           p_reviewed_by
      FROM gsim.estimating_factor f
    ON CONFLICT (factor_text) DO NOTHING
    RETURNING 1)
  SELECT count(*)::integer FROM ins;
$$;

-- ---------------------------------------------------------------------------
-- 2. Catalogue-grounded provenance
-- ---------------------------------------------------------------------------
-- The verification itself, kept queryable: every Platform -> L3 bridge with
-- what the catalogue can say about it. The review screens read this instead of
-- asking anyone to trust a seeding step.
CREATE OR REPLACE VIEW mapping.v_platform_bridge_verification AS
SELECT b.platform_name, b.release_id, b.l3_id, b.mapping_status, b.origin,
       l3.platform_name AS l3_platform_name,
       (lower(l3.platform_name) LIKE '%' || lower(b.platform_name) || '%'
        OR lower(b.platform_name) LIKE '%' || lower(l3.platform_name) || '%') AS name_grounded,
       coalesce(w.l4_rows, 0)  AS witnessing_l4_rows,
       coalesce(w.groups, 0)   AS witnessing_groups,
       CASE
         WHEN lower(l3.platform_name) LIKE '%' || lower(b.platform_name) || '%'
           OR lower(b.platform_name) LIKE '%' || lower(l3.platform_name) || '%' THEN 'NAME'
         WHEN coalesce(w.l4_rows, 0) > 0 THEN 'STRUCTURE'
         ELSE 'UNVERIFIED'
       END AS grounding
  FROM mapping.platform_l3_link b
  JOIN capref.l3_platform l3 ON l3.release_id = b.release_id AND l3.l3_id = b.l3_id
  LEFT JOIN (
    SELECT g.platform_name, g.release_id, l4.l3_id,
           count(*) AS l4_rows, count(DISTINCT g.group_name) AS groups
      FROM mapping.group_l4_link g
      JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
     GROUP BY 1, 2, 3
  ) w ON w.platform_name = b.platform_name AND w.release_id = b.release_id AND w.l3_id = b.l3_id;

CREATE OR REPLACE FUNCTION mapping.ground_provenance() RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE v_platform integer; v_demoted integer; v_group integer; v_item integer; v_class integer;
BEGIN
  -- Platform -> L3: rationale computed from the verification view. Only rows
  -- still carrying the seeded text are rewritten, so a reviewer's own words and
  -- a synchronisation's carry-forward note are never overwritten.
  WITH grounded AS (
    SELECT v.platform_name, v.release_id, v.l3_id,
           CASE v.grounding
             WHEN 'NAME' THEN
               'Catalogue: L3 ''' || v.l3_platform_name || ''' (' || v.l3_id || ') names this Platform.'
             WHEN 'STRUCTURE' THEN
               'Catalogue structure: ' || v.witnessing_l4_rows || ' Group-bridge row(s) across ' ||
               v.witnessing_groups || ' Group(s) of this Platform use L4 features under L3 ''' ||
               v.l3_platform_name || ''' (' || v.l3_id || ').'
             ELSE
               'Needs review: the catalogue records no name correspondence between this Platform and L3 ''' ||
               v.l3_platform_name || ''' (' || v.l3_id || '), and no Group of this Platform uses an L4 under it. ' ||
               'The seeded pairing could not be verified against the catalogue.'
           END AS new_rationale,
           v.grounding
      FROM mapping.v_platform_bridge_verification v),
  upd AS (
    UPDATE mapping.platform_l3_link b
       SET rationale = g.new_rationale
      FROM grounded g
     WHERE b.platform_name = g.platform_name AND b.release_id = g.release_id AND b.l3_id = g.l3_id
       AND (b.rationale = 'Prototype DATA.xwalk' OR b.rationale LIKE 'Catalogue:%'
            OR b.rationale LIKE 'Catalogue structure:%' OR b.rationale LIKE 'Needs review:%')
    RETURNING 1)
  SELECT count(*) INTO v_platform FROM upd;

  -- A bridge nothing in the data supports does not stay silently approved: it
  -- returns to the review queue. Guarded twice — the grounding must be
  -- UNVERIFIED *and* no group row of any status may sit under the L3, so an
  -- approved or proposed Group can never be orphaned by the demotion.
  WITH demote AS (
    UPDATE mapping.platform_l3_link b
       SET mapping_status = 'IN_REVIEW'
      FROM mapping.v_platform_bridge_verification v
     WHERE b.platform_name = v.platform_name AND b.release_id = v.release_id AND b.l3_id = v.l3_id
       AND b.mapping_status = 'APPROVED'
       AND v.grounding = 'UNVERIFIED'
       AND v.witnessing_l4_rows = 0
    RETURNING 1)
  SELECT count(*) INTO v_demoted FROM demote;

  -- Group -> L4: the witness item ids are GSIM facts and stay; the catalogue
  -- contributes what the L4 actually is.
  WITH upd AS (
    UPDATE mapping.group_l4_link g
       SET evidence = 'Catalogue: L4 ''' || l4.feature_name || ''' — sub-capability ' || l4.sub_cap_id ||
                      ' ''' || l2.sub_cap_name || ''' under L3 ''' || l3.platform_name || ''' (' || l4.l3_id ||
                      '). Named by item(s) ' || regexp_replace(g.evidence, '^witnessed by ', '') || '.'
      FROM capref.l4_feature l4
      JOIN capref.l2_subcapability l2 ON l2.release_id = l4.release_id AND l2.sub_cap_id = l4.sub_cap_id
      JOIN capref.l3_platform l3 ON l3.release_id = l4.release_id AND l3.l3_id = l4.l3_id
     WHERE l4.release_id = g.release_id AND l4.l4_key = g.l4_key
       AND g.evidence ~ '^witnessed by SI-'
    RETURNING 1)
  SELECT count(*) INTO v_group FROM upd;

  -- Item narrowing: same catalogue description, anchored to the item's own
  -- Group bridge (the trigger already guarantees it sits inside it).
  WITH upd AS (
    UPDATE mapping.scope_item_feature_link f
       SET rationale = 'Catalogue: narrowed to L4 ''' || l4.feature_name || ''' (sub-capability ' ||
                       l4.sub_cap_id || ', L3 ' || l4.l3_id || ') within the item''s own Group bridge.'
      FROM capref.l4_feature l4
     WHERE l4.release_id = f.release_id AND l4.l4_key = f.l4_key
       AND f.rationale = 'Prototype item-level witness (evidence for narrowing)'
    RETURNING 1)
  SELECT count(*) INTO v_item FROM upd;

  -- Delivery/service classifications: the decision and the item's own facts.
  WITH upd AS (
    UPDATE mapping.scope_item_classification k
       SET rationale = 'Delivery/service activity — no capability binding required (product owner decision, ' ||
                       '2026-08-27). Role ''' || s.role_name || ''', Group ''' || s.platform_name || ' / ' ||
                       s.group_name || '''.'
      FROM gsim.scope_item s
     WHERE s.si_id = k.si_id AND k.domain = 'CAPABILITY'
       AND k.rationale LIKE 'Prototype svc=1%'
    RETURNING 1)
  SELECT count(*) INTO v_class FROM upd;

  RETURN jsonb_build_object('platform_rationales', v_platform, 'platform_demoted', v_demoted,
                            'group_evidence', v_group, 'item_narrowing', v_item,
                            'classifications', v_class);
END $$;

-- ---------------------------------------------------------------------------
-- 3. Publication grows the factor vocabulary (decision 1, option A)
-- ---------------------------------------------------------------------------
-- The body is govern.publish_candidate exactly as migration 0004 left it —
-- designation handling, the proposer's own bindings, the new-Group bridge —
-- changed in one place: before the SI id is minted, the candidate's factor is
-- seeded into the governed vocabulary and classified by the decision-2 rule, so
-- the foreign key can never refuse a publication again. The first draft of this
-- migration copied the schema-of-record body instead and silently dropped
-- 0004's behaviour; the acceptance suite caught it (AC-014), and this header
-- exists so the next replacement starts from the newest body, not the oldest.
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
  UPDATE estimate.estimate_line SET si_id = v_si WHERE line_id = c.origin_line_id;   -- link the originating line; its snapshot is untouched
  INSERT INTO govern.publication_event (candidate_id, si_id, inherited_l4_rows, classified_no_capability, published_by) VALUES (p_candidate_id, v_si, v_rows, v_rows = 0, p_actor);
  INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES (p_actor, 'PUBLISH_SCOPE_ITEM', 'gsim.scope_item', v_si, jsonb_build_object('candidate', p_candidate_id, 'inherited_l4_rows', v_rows, 'designation', c.designation));
  RETURN v_si;
END $$;

-- ---------------------------------------------------------------------------
-- 4. Apply to this database (a no-op on an empty one: the seed pipeline calls
--    the same functions after loading)
-- ---------------------------------------------------------------------------
SELECT gsim.sync_estimating_factor_config();
SELECT mapping.ground_provenance();
