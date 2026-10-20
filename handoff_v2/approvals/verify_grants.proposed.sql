-- Grant smoke test: proves the read-only and append-only rules hold for the
-- application role, and that the permitted write paths actually work for both
-- the application and synchronisation roles. Runs with ON_ERROR_STOP; an
-- unexpected success raises, and a failed positive probe aborts the pipeline.
-- Everything is rolled back — nothing persists.
\set ON_ERROR_STOP on

-- ---------- application role ----------
BEGIN;
SET LOCAL ROLE estimator_app;

-- negative probes: what the app role must NOT be able to do
DO $$ BEGIN
  BEGIN
    UPDATE capref.l2_subcapability SET sub_cap_name = sub_cap_name;
    RAISE EXCEPTION 'FAIL: application role wrote to capref';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G1) app role cannot write capref'; END;
  BEGIN
    UPDATE offref.productised_offering SET offering_name = offering_name;
    RAISE EXCEPTION 'FAIL: application role wrote to offref';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G2) app role cannot write offref'; END;
  BEGIN
    UPDATE audit.audit_event SET action = action;
    RAISE EXCEPTION 'FAIL: application role updated audit events';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G3) audit is append-only for the app role'; END;
  BEGIN
    DELETE FROM insight.estimate_event;
    RAISE EXCEPTION 'FAIL: application role deleted insight events';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G4) insight events are append-only for the app role'; END;
  BEGIN
    UPDATE govern.scope_item_deletion SET reason = reason;
    RAISE EXCEPTION 'FAIL: application role rewrote a deletion record';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G8) deletion records are append-only for the app role'; END;
  BEGIN
    UPDATE govern.scope_item_edit SET reason = reason;
    RAISE EXCEPTION 'FAIL: application role rewrote an edit record';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G19) edit records are append-only for the app role'; END;
  BEGIN
    DELETE FROM govern.scope_item_edit;
    RAISE EXCEPTION 'FAIL: application role unwrote an edit record';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G20) edit records cannot be unwritten by the app role'; END;
  BEGIN
    DELETE FROM govern.scope_item_deletion;
    RAISE EXCEPTION 'FAIL: application role unwrote a deletion record';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G9) a deletion record cannot be deleted by the app role'; END;
  -- the offering layer (0015 + 0016, schema offering)
  BEGIN
    DELETE FROM offering.routing_rule;
    RAISE EXCEPTION 'FAIL: application role deleted an offering routing rule';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G16) offering routing rules cannot be deleted by the app role'; END;
  BEGIN
    INSERT INTO offering.offering (offering_id, offering_name, short_code, offering_level, source) VALUES ('OFF-X', 'x', 'X', 'OFFERING', 'grant-check');
    RAISE EXCEPTION 'FAIL: application role invented an offering';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G17) the offerings and their capabilities are the contract''s, not the app role''s'; END;
  BEGIN
    DELETE FROM offering.service_rule;
    RAISE EXCEPTION 'FAIL: application role deleted an offering service rule';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G21) offering service rules cannot be deleted by the app role'; END;
  BEGIN
    DELETE FROM offering.offering_platform_stack;
    RAISE EXCEPTION 'FAIL: application role rewrote the offering platform stack';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G22) the platform stack is the contract''s, not the app role''s'; END;
  BEGIN
    DELETE FROM offering.platform_alias;
    RAISE EXCEPTION 'FAIL: application role deleted a platform alias';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G23) a registered platform alias cannot be deleted by the app role'; END;
  BEGIN
    DELETE FROM offering.reference_change;
    RAISE EXCEPTION 'FAIL: application role unwrote a reference-change ledger row';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G24) the reference-change ledger cannot be unwritten by the app role'; END;
  BEGIN
    DELETE FROM offering.scope_item_link_history;
    RAISE EXCEPTION 'FAIL: application role unwrote the link history';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G26) removed links stay in history for the app role'; END;
  -- the analytics read model (0025, PLAN.md §49) is views only: nothing writes it
  BEGIN
    INSERT INTO analytics.v_estimate_basis (estimate_id) VALUES ('00000000-0000-0000-0000-00000000dead');
    RAISE EXCEPTION 'FAIL: application role wrote to the analytics read model';
  EXCEPTION WHEN insufficient_privilege OR object_not_in_prerequisite_state OR feature_not_supported
    THEN RAISE NOTICE 'PASS(G-V1) the analytics read model is read-only for the app role'; END;
END $$;

-- positive probes: the write paths the application depends on (rolled back)
INSERT INTO audit.audit_event (actor, action, entity, entity_id)
VALUES ('grant-check', 'GRANT_SMOKE', 'bootstrap', 'verify_grants');
INSERT INTO insight.estimate_event (actor_user_id, estimate_id, event_type)
VALUES ('grant-check', '00000000-0000-0000-0000-00000000dead', 'ESTIMATE_CREATED');
INSERT INTO estimate.estimate (estimate_name, owner_user_id)
VALUES ('grant-check (rolled back)', 'grant-check');
UPDATE mapping.platform_l3_link SET rationale = rationale;
UPDATE gsim.scope_item SET updated_at = updated_at WHERE si_id = 'SI-DC-037';
-- the offering layer's write paths the review screens depend on (0016): retire a
-- service rule, register a platform alias, decide a reference change, approve a
-- decision (its primary link follows by trigger)
UPDATE offering.service_rule SET priority = priority;
INSERT INTO offering.platform_alias (gsim_platform, platform_id, registered_by, source_version)
SELECT p.platform_name, g.platform_id, 'grant-check', 'grant-check (rolled back)'
  FROM gsim.platform p CROSS JOIN offering.platform_registry g
 WHERE NOT EXISTS (SELECT 1 FROM offering.platform_alias a WHERE a.gsim_platform = p.platform_name)
 LIMIT 1;
UPDATE offering.reference_change SET note = note;
UPDATE offering.scope_item_mapping SET mapping_status = mapping_status WHERE si_id = 'SI-DC-027';
SELECT 'PASS(G25) app role write paths for the offering layer work (service rule update, alias insert, ledger update, decision update)' AS probe;
INSERT INTO govern.scope_item_deletion
  (si_id, platform_name, group_name, template_name, description, role_name,
   level_1_hours, level_2_hours, level_3_hours, lifecycle_status, removed_linkage, reason, deleted_by)
VALUES ('SI-XX-000', 'grant-check', 'grant-check', 'grant-check (rolled back)', 'grant-check', 'grant-check',
        0, 0, 0, 'PUBLISHED', '{}'::jsonb, 'grant smoke test', 'grant-check');
SELECT 'PASS(G5) app role write paths work (audit insert, event insert, estimate insert, mapping/gsim update, deletion record insert)' AS probe;

-- positive reads
SELECT count(*) AS app_can_read_scope_items FROM gsim.scope_item;
SELECT count(*) AS app_can_read_l4 FROM capref.l4_feature;
ROLLBACK;

-- ---------- synchronisation role ----------
BEGIN;
SET LOCAL ROLE estimator_sync;

-- negative probe: sync must not write estimate data
DO $$ BEGIN
  BEGIN
    UPDATE estimate.calculation_rule_version SET description = description;
    RAISE EXCEPTION 'FAIL: sync role wrote to estimate';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G6) sync role cannot write estimate'; END;
  -- the v2 run outputs (0025) are the application's to write, never a job's
  BEGIN
    INSERT INTO estimate.staffing_row (run_id, row_key, seq, role_key, staffing_role, priced_as, platform_scope, row_type,
                                       headcount, hours, bill_rate, revenue, cost_rate, cost, driver_line_ids)
    VALUES ('00000000-0000-0000-0000-00000000dead', 'pc', 1, 'principal', 'Principal Consultant', 'Principal Consultant',
            'All', 'Fixed weekly', 1, 1, 0, 0, 0, 0, '{}');
    RAISE EXCEPTION 'FAIL: sync role wrote a staffing row';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G-V2) sync role cannot write the v2 run outputs'; END;
END $$;

-- positive probes: reference writes and the STALE-marking path (rolled back)
UPDATE capref.capability_release SET notes = notes;
UPDATE mapping.platform_l3_link SET mapping_status = mapping_status;
INSERT INTO audit.audit_event (actor, action, entity, entity_id)
VALUES ('grant-check', 'GRANT_SMOKE', 'bootstrap', 'verify_grants_sync');
SELECT 'PASS(G7) sync role write paths work (capref update, stale marking, audit insert)' AS probe;
-- The three release-scoped reviewed tables the carry-forward also touches
-- (PLAN.md §25). Without these grants a catalogue release abandoned them
-- silently: an APPROVED commercial offering exception stopped applying, Group
-- confirmations vanished from the Overview, and a candidate's own narrowing was
-- stranded at a dead release. Every other sync write path in this file has a
-- probe; these did not, so nothing proved the grants were there.
UPDATE mapping.scope_item_offering_exception SET mapping_status = mapping_status;
UPDATE govern.candidate_l4_binding SET release_id = release_id;
SELECT 'PASS(G16) sync role can carry the reviewed tables forward (offering exceptions, candidate bindings)' AS probe;
-- the job register (0011): a job opens its row and closes it. This is the
-- probe CI's fresh cluster needed: migration 0011's grant applies only when
-- the role already exists, so roles.sql must carry it too.
INSERT INTO govern.job_run (job_name, actor, channel) VALUES ('insight-nightly', 'grant-check', 'job');
UPDATE govern.job_run SET status = 'SUCCEEDED', finished_at = now() WHERE actor = 'grant-check';
SELECT 'PASS(G15) sync role opens and closes a job register row' AS probe;
-- the custom-scope scout (0017): the jobs role writes its clusters and
-- proposes the candidate; roles.sql must carry these for a fresh cluster too
INSERT INTO govern.scout_cluster (fingerprint, platform_name, group_name_norm, template_name_norm)
VALUES ('grant-check', 'Data Cloud', 'grant check', 'grant check');
INSERT INTO govern.scope_item_candidate (status, platform_name, group_name, template_name, description, role_name,
                                         level_1_hours, level_2_hours, level_3_hours, created_by)
VALUES ('SUBMITTED', 'Data Cloud', 'Grant check', 'Grant check', 'probe', 'Consultant', 1, 2, 3, 'job:custom-scope-scout');
SELECT 'PASS(G18) sync role writes the scout''s record and proposes a candidate' AS probe;
ROLLBACK;


-- ---------- super database user role (PLAN.md §19.5) ----------
BEGIN;
SET LOCAL ROLE estimator_superuser;

-- negative probes: the three things a person with READ_WRITE may never do
DO $$ BEGIN
  BEGIN
    UPDATE audit.audit_event SET action = action;
    RAISE EXCEPTION 'FAIL: superuser role rewrote the audit ledger';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G10) superuser role cannot rewrite audit events'; END;
  BEGIN
    DELETE FROM insight.estimate_event;
    RAISE EXCEPTION 'FAIL: superuser role deleted insight events';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G11) superuser role cannot delete insight events'; END;
  BEGIN
    UPDATE capref.l2_subcapability SET sub_cap_name = sub_cap_name;
    RAISE EXCEPTION 'FAIL: superuser role wrote to capref';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G12) superuser role cannot write the catalogue projection'; END;
  BEGIN
    DELETE FROM govern.scope_item_deletion;
    RAISE EXCEPTION 'FAIL: superuser role unwrote a deletion record';
  EXCEPTION WHEN insufficient_privilege THEN RAISE NOTICE 'PASS(G13) superuser role cannot delete a deletion record'; END;
END $$;

-- positive probes: the operational writes the role exists for (rolled back)
UPDATE mapping.platform_l3_link SET rationale = rationale;
UPDATE gsim.scope_item SET updated_at = updated_at WHERE si_id = 'SI-DC-037';
INSERT INTO auth.app_user (user_id, email) VALUES ('grant-check-su@zennify.com', 'grant-check-su@zennify.com');
SELECT count(*) AS superuser_can_read_estimates FROM estimate.estimate;
SELECT 'PASS(G14) superuser role write paths work (mapping update, gsim update, auth insert)' AS probe;
ROLLBACK;
