-- Environment bootstrap: database roles and grants (document 01 §13.3 step 7).
-- Deliberately NOT part of the schema of record — schema.sql carries no GRANTs
-- and must not be edited. Applied after migrations in every environment (local,
-- CI, cloud) so the read-only and append-only rules are enforced from Phase 0.
--
-- Three roles:
--   estimator_app       the application: DML on all schemas EXCEPT capref/offref
--                       (read-only, TRD-SEC-004); audit and insight events
--                       append-only (TRD-SEC-007, TRD-INT-004)
--   estimator_sync      the synchronisation job: the only writer of capref/offref;
--                       may mark bridge rows STALE and record runs and audit rows
--   estimator_readonly  auditors and reporting: SELECT everywhere
-- The migration/seed role is the connection owner (Cloud SQL IAM user in cloud,
-- postgres locally) and is not created here.

DO $$ BEGIN CREATE ROLE estimator_app NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE estimator_sync NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE estimator_readonly NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;

GRANT USAGE ON SCHEMA gsim, capref, offref, mapping, estimate, govern, auth, audit, dq, insight
  TO estimator_app, estimator_sync, estimator_readonly;

-- read-only role
GRANT SELECT ON ALL TABLES IN SCHEMA gsim, capref, offref, mapping, estimate, govern, auth, audit, dq, insight
  TO estimator_readonly;

-- application role
GRANT SELECT ON ALL TABLES IN SCHEMA capref, offref, dq, audit, insight TO estimator_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA gsim, mapping, estimate, govern, auth TO estimator_app;
GRANT INSERT ON audit.audit_event TO estimator_app;                    -- append-only: no UPDATE/DELETE
GRANT INSERT ON insight.estimate_event TO estimator_app;               -- append-only: no UPDATE/DELETE
GRANT INSERT, UPDATE ON insight.suggestion, insight.suggestion_feedback,
                        insight.estimate_outcome, insight.pattern_change TO estimator_app;
-- Deleting a Scope Item takes its DERIVED insight rows with it: usage
-- statistics and co-occurrence are recomputed nightly from the estimate lines,
-- and an OPEN pattern change is an observation nobody has decided on. Without
-- this the delete failed on the foreign key the morning after the nightly job
-- first ran. insight.estimate_event stays append-only: no DELETE there, and
-- verify_grants.sql proves it. A decided pattern change is protected by the
-- API (it refuses the delete), not by the grant.
GRANT DELETE ON insight.scope_item_usage_stats, insight.scope_item_cooccurrence, insight.pattern_change
  TO estimator_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA gsim, mapping, estimate, govern, auth, audit, insight TO estimator_app;

-- A permanent deletion is recorded once and never rewritten: the blanket govern
-- grant above would otherwise hand the application UPDATE and DELETE on the
-- record of what it deleted. Guarded because bootstrap may run against a
-- database that has not yet applied migration 0006.
DO $del$ BEGIN
  IF to_regclass('govern.scope_item_deletion') IS NOT NULL THEN
    REVOKE UPDATE, DELETE ON govern.scope_item_deletion FROM estimator_app;
  END IF;
END $del$;

-- synchronisation job role: the only writer of the reference projections
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA capref, offref TO estimator_sync;
GRANT SELECT ON ALL TABLES IN SCHEMA gsim, mapping, estimate, dq TO estimator_sync;
GRANT INSERT, UPDATE ON mapping.platform_l3_link, mapping.group_l4_link, mapping.scope_item_feature_link TO estimator_sync;  -- carry-forward on a new release + STALE marking
GRANT SELECT ON ALL TABLES IN SCHEMA govern TO estimator_sync;
GRANT UPDATE, DELETE ON govern.candidate_group_l4_proposal TO estimator_sync;  -- re-point/drop pre-decision proposals on a new release
GRANT INSERT ON audit.audit_event TO estimator_sync;
GRANT SELECT ON ALL TABLES IN SCHEMA insight TO estimator_sync;                       -- jobs read the training view
GRANT INSERT ON insight.scope_item_usage_stats, insight.scope_item_cooccurrence,
                insight.pattern_change, insight.dataset_snapshot TO estimator_sync;   -- nightly/monthly jobs
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA capref, offref, audit, insight TO estimator_sync;
