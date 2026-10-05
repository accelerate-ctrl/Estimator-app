-- 0017 — the custom-scope scout (PLAN.md §31.3, S35–S39).
--
-- WHY. People invent the same custom scope item in estimate after estimate,
-- and nothing reads across estimates to notice. A line that five different
-- engagements have each typed by hand, under the same Platform and Group,
-- with the same name and the same kind of description, is a library item the
-- library does not yet have. The scout finds those, and puts one candidate in
-- front of an Administrator with the evidence beside it.
--
-- WHAT. govern.scout_cluster is the scout's record: one row per cluster of
-- custom lines that share a normalised (Platform, Group, Template) key, with
-- counts, status, the evidence it decided on, and the candidate it proposed.
-- govern.scout_cluster_line names the member lines, each with its similarity
-- to the cluster's medoid and whether it diverges. scope_item_candidate gains
-- scout_cluster_id; govern.job_run learns the job name; publish_candidate()
-- back-links every member line in an editable revision; the overview counts
-- the scouted candidates and the clusters forming.
--
-- WHAT CROSSES INTO THE SHARED QUEUE (PLAN.md §31.3.5, D-A4): the thirteen
-- fields of the medoid line, counts, hours spread and pseudonymous owner
-- hashes — the training view's pseudonym (0014), never a user id, and never an
-- estimate name, client or account.
--
-- DECISIONS ARE REPRODUCIBLE FROM THE ROWS: thresholds are printed in the
-- evidence, every merge of a near-duplicate key is recorded, and nothing is
-- composed — a blank stays blank.

-- ---------------------------------------------------------------------------
-- S39  extensions: near-duplicate keys and accent-insensitive normalisation
-- ---------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;

-- The one normalisation, in the database, so SQL and Python agree on what
-- "the same key" means: lower-case, accents stripped, punctuation to spaces,
-- whitespace collapsed and trimmed. STABLE because unaccent is.
CREATE OR REPLACE FUNCTION govern.scout_norm(p text) RETURNS text LANGUAGE sql STABLE AS $$
  SELECT btrim(regexp_replace(lower(unaccent(coalesce(p, ''))), '[^a-z0-9]+', ' ', 'g'))
$$;
COMMENT ON FUNCTION govern.scout_norm(text) IS
  'The scout''s key normalisation (PLAN.md §31.3.1): lower-case, unaccented, punctuation to spaces, whitespace collapsed. SQL and Python use this one definition.';

-- The compact key the near-duplicate test runs on: the normalised text with
-- its spaces removed, so "Member 360 Household Roll-up" and "Member360
-- household rollup" are one key (their spaced forms share only 0.70 of their
-- trigrams; their compact forms are identical). Trigram similarity on this
-- form at or above the tolerance (0.92 by default) merges two Templates
-- within the same Platform and Group.
CREATE OR REPLACE FUNCTION govern.scout_key(p text) RETURNS text LANGUAGE sql STABLE AS $$
  SELECT replace(govern.scout_norm(p), ' ', '')
$$;
COMMENT ON FUNCTION govern.scout_key(text) IS
  'scout_norm without spaces: the form the trigram near-duplicate test compares (PLAN.md §31.3.1, D-A2).';

-- ---------------------------------------------------------------------------
-- S35  the scout's record
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS govern.scout_cluster (
  cluster_id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  fingerprint                text NOT NULL UNIQUE,              -- sha256(platform | group_norm | template_norm) of the key the cluster was first seen under
  platform_name              text NOT NULL REFERENCES gsim.platform(platform_name),
  group_name_norm            text NOT NULL,
  template_name_norm         text NOT NULL,
  status                     text NOT NULL DEFAULT 'WATCHING'
                             CHECK (status IN ('WATCHING','PROPOSED','PUBLISHED','MATCHES_EXISTING','BLOCKED_DUPLICATE','DISMISSED')),
  estimates_count            integer NOT NULL DEFAULT 0,
  owners_count               integer NOT NULL DEFAULT 0,
  lines_count                integer NOT NULL DEFAULT 0,
  estimates_since_dismissal  integer NOT NULL DEFAULT 0,
  medoid_line_id             uuid REFERENCES estimate.estimate_line(line_id) ON DELETE SET NULL,
  matched_si_id              text REFERENCES gsim.scope_item(si_id),
  candidate_id               uuid REFERENCES govern.scope_item_candidate(candidate_id),
  evidence                   jsonb NOT NULL DEFAULT '{}'::jsonb,
  first_seen_at              timestamptz NOT NULL DEFAULT now(),
  last_seen_at               timestamptz NOT NULL DEFAULT now(),
  decided_by                 text,
  decided_at                 timestamptz,
  decision_note              text
);
CREATE INDEX IF NOT EXISTS scout_cluster_key_idx ON govern.scout_cluster (platform_name, group_name_norm);
CREATE INDEX IF NOT EXISTS scout_cluster_status_idx ON govern.scout_cluster (status, last_seen_at DESC);
COMMENT ON TABLE govern.scout_cluster IS
  'One cluster of custom estimate lines sharing a normalised (Platform, Group, Template) key: what the custom-scope scout counted, what it decided and why. WATCHING until enough distinct estimates agree; PROPOSED once a candidate is in the queue; PUBLISHED with it; MATCHES_EXISTING when the work is already a library item; BLOCKED_DUPLICATE when its key is already in the queue; DISMISSED when its candidate was rejected (re-opened only by an Administrator).';
COMMENT ON COLUMN govern.scout_cluster.evidence IS
  'Reproducible evidence: thresholds, member similarities, mean pairwise similarity, medoid, hours median and IQR per tier, role and factor agreement, merges of near-duplicate keys, the autolink preview, the reason for the status. Owner pseudonyms only — never an estimate name, client or user id.';

CREATE TABLE IF NOT EXISTS govern.scout_cluster_line (
  cluster_id   uuid NOT NULL REFERENCES govern.scout_cluster(cluster_id) ON DELETE CASCADE,
  line_id      uuid NOT NULL REFERENCES estimate.estimate_line(line_id) ON DELETE CASCADE,
  estimate_id  uuid NOT NULL REFERENCES estimate.estimate(estimate_id) ON DELETE CASCADE,
  owner_hash   text,                                             -- insight.v_training_line's pseudonym; NULL where no pepper is configured (0014)
  similarity   numeric(5,4),                                     -- cosine similarity of this member's text to the medoid's
  diverges     boolean NOT NULL DEFAULT false,
  PRIMARY KEY (cluster_id, line_id)
);
CREATE INDEX IF NOT EXISTS scout_cluster_line_line_idx ON govern.scout_cluster_line (line_id);
COMMENT ON TABLE govern.scout_cluster_line IS
  'The member lines of a scout cluster, each with its similarity to the medoid and whether it was held out as divergent. owner_hash is the keyed pseudonym, not the user.';

-- ---------------------------------------------------------------------------
-- S36  the candidate names its cluster
-- ---------------------------------------------------------------------------
ALTER TABLE govern.scope_item_candidate ADD COLUMN IF NOT EXISTS scout_cluster_id uuid REFERENCES govern.scout_cluster(cluster_id);
COMMENT ON COLUMN govern.scope_item_candidate.scout_cluster_id IS
  'Set when the custom-scope scout proposed this candidate from a cluster of estimate lines (0017); NULL for the form, a promoted line and an import.';
CREATE INDEX IF NOT EXISTS scope_item_candidate_scout_idx ON govern.scope_item_candidate (scout_cluster_id) WHERE scout_cluster_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- S37  the job register knows the job
-- ---------------------------------------------------------------------------
DO $$
DECLARE v_name text;
BEGIN
  SELECT conname INTO v_name FROM pg_constraint
   WHERE conrelid = 'govern.job_run'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%job_name%';
  IF v_name IS NOT NULL THEN
    EXECUTE format('ALTER TABLE govern.job_run DROP CONSTRAINT %I', v_name);
  END IF;
  ALTER TABLE govern.job_run ADD CONSTRAINT job_run_job_name_check
    CHECK (job_name IN ('catalogue-sync','insight-nightly','dataset-snapshot','scope-item-import','custom-scope-scout'));
END $$;

-- ---------------------------------------------------------------------------
-- S38  publication back-links the cluster's member lines (0013's filter)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION govern.publish_candidate(p_candidate_id uuid, p_actor text, p_snapshot_id bigint) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE c govern.scope_item_candidate; v_si text; v_rows integer; v_rel integer; v_hash text; v_bound integer; v_linked integer := 0;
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
    -- linked too — in an editable revision only, as above
    UPDATE estimate.estimate_line l SET si_id = v_si
      FROM estimate.estimate_revision r, govern.scout_cluster sc
     WHERE r.revision_id = l.revision_id AND sc.cluster_id = c.scout_cluster_id
       AND r.status IN ('DRAFT','CALCULATED') AND l.line_kind = 'CUSTOM' AND l.si_id IS NULL
       AND r.estimate_id IN (SELECT m.estimate_id FROM govern.scout_cluster_line m WHERE m.cluster_id = sc.cluster_id AND NOT m.diverges)
       AND l.snap_platform = sc.platform_name
       AND govern.scout_norm(l.snap_group) = sc.group_name_norm
       AND govern.scout_key(l.snap_template_name) = govern.scout_key(sc.template_name_norm);
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    v_linked := v_linked + v_rows;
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
-- the overview counts the scouted candidates and the clusters forming
-- (columns appended; CREATE OR REPLACE keeps the existing ones in place)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW mapping.v_console_overview AS
SELECT
  (SELECT count(*) FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED')                        AS items_published,
  (SELECT count(*) FROM gsim.scope_item WHERE lifecycle_status = 'RETIRED')                          AS items_retired,
  (SELECT count(*) FROM gsim.scope_item_group)                                                       AS groups_total,
  (SELECT count(*) FROM govern.scope_item_candidate WHERE status IN ('SUBMITTED','IN_REVIEW'))       AS candidates_awaiting_review,
  (SELECT count(*) FROM govern.scope_item_candidate WHERE status = 'APPROVED')                       AS candidates_approved,
  (SELECT count(*) FROM govern.scope_item_candidate WHERE status = 'PUBLISHED')                      AS candidates_published,
  (SELECT count(*) FROM mapping.platform_l3_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE'))      AS platform_links_pending,
  (SELECT count(*) FROM mapping.group_l4_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE'))         AS group_links_pending,
  (SELECT count(*) FROM mapping.scope_item_feature_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE')) AS item_links_pending,
  (SELECT count(*) FROM mapping.scope_item_classification WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE')) AS classifications_pending,
  (SELECT count(*) FROM mapping.scope_item_offering_exception WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE')) AS offering_exceptions_pending,
  (SELECT count(*) FROM mapping.group_review r JOIN capref.capability_release c ON c.release_id = r.release_id AND c.is_current) AS groups_confirmed,
  (SELECT count(*) FROM auth.app_user WHERE is_active)                                               AS users_active,
  (SELECT count(*) FROM auth.app_user WHERE NOT is_active)                                           AS users_inactive,
  (SELECT count(*) FROM estimate.estimate WHERE status <> 'ARCHIVED')                                AS estimates_active,
  (SELECT count(*) FROM estimate.estimate WHERE status = 'ARCHIVED')                                 AS estimates_archived,
  (SELECT count(*) FROM insight.pattern_change WHERE status = 'OPEN')                                AS pattern_changes_open,
  (SELECT count(*) FROM govern.scope_item_import WHERE status IN ('STAGED','MAPPED'))                AS imports_staged,
  (SELECT count(*) FROM auth.db_access_request WHERE status = 'OPEN')                                AS db_access_requests_open,
  (SELECT count(*) FROM dq.v_items_without_capability)                                               AS items_without_capability,
  (SELECT count(*) FROM dq.v_items_without_offering)                                                 AS items_without_offering,
  (SELECT count(*) FROM dq.v_blank_estimating_factor)                                                AS blank_estimating_factors,
  (SELECT release_id FROM capref.capability_release WHERE is_current)                                AS current_release_id,
  (SELECT release_label FROM capref.capability_release WHERE is_current)                             AS current_release_label,
  (SELECT max(finished_at) FROM capref.capability_sync_run WHERE status = 'APPLIED')                 AS last_sync_applied_at,
  (SELECT max(computed_at) FROM insight.scope_item_usage_stats)                                      AS last_insight_computed_at,
  -- the direct offering link (0016)
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW'))  AS offering_links_pending,
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE mapping_status = 'APPROVED' AND reviewed_by = 'autolink') AS offering_links_unconfirmed,
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE mapping_status = 'APPROVED' AND NOT capability_confirmed) AS offering_capabilities_to_confirm,
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE mapping_status = 'APPROVED')                 AS offering_links_approved,
  (SELECT count(*) FROM dq.v_items_without_offering_link)                                                   AS items_without_offering_link,
  -- the custom-scope scout (0017)
  (SELECT count(*) FROM govern.scope_item_candidate WHERE scout_cluster_id IS NOT NULL AND status IN ('SUBMITTED','IN_REVIEW')) AS scouted_candidates_awaiting_review,
  (SELECT count(*) FROM govern.scout_cluster WHERE status = 'WATCHING')                                    AS scout_clusters_watching,
  (SELECT count(*) FROM govern.scout_cluster WHERE status = 'MATCHES_EXISTING')                            AS scout_clusters_matching_existing;
COMMENT ON VIEW mapping.v_console_overview IS 'One row of counts for the Admin Console overview; the application displays it and computes nothing.';

-- ---------------------------------------------------------------------------
-- grants (conditional on the roles existing; migrations run before roles.sql on a fresh database)
-- ---------------------------------------------------------------------------
-- The scout runs as the jobs role (a step of insight-nightly, or on demand
-- from the console on the same connection discipline), so that role writes
-- the clusters and proposes the candidate; the application role reads them,
-- re-opens a cluster and dismisses it with the candidate it rejects.
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON govern.scout_cluster, govern.scout_cluster_line TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON govern.scout_cluster, govern.scout_cluster_line TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON govern.scout_cluster, govern.scout_cluster_line TO estimator_sync;
    GRANT INSERT, UPDATE ON govern.scope_item_candidate TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON govern.scout_cluster, govern.scout_cluster_line TO estimator_superuser;
  END IF;
END $grants$;
