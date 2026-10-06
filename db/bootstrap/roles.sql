-- Environment bootstrap: database roles and grants (document 01 §13.3 step 7).
-- Deliberately NOT part of the schema of record — schema.sql carries no GRANTs
-- and must not be edited. Applied after migrations in every environment (local,
-- CI, cloud) so the read-only and append-only rules are enforced from Phase 0.
--
-- Four roles:
--   estimator_app        the application: DML on all schemas EXCEPT capref/offref
--                        (read-only, TRD-SEC-004); audit and insight events
--                        append-only (TRD-SEC-007, TRD-INT-004)
--   estimator_sync       the synchronisation job: the only writer of capref/offref;
--                        may mark bridge rows STALE and record runs and audit rows
--   estimator_readonly   auditors, reporting, and the READ level of database
--                        access for a person (PLAN.md §19.5): SELECT everywhere
--   estimator_superuser  the READ_WRITE level of database access for a person:
--                        SELECT everywhere, DML on the operational schemas, and
--                        the same three things nobody may do — rewrite a ledger
--                        (audit, insight events, deletion records) or write the
--                        catalogue projections, which are the sync job's alone
-- Who holds the two person-facing roles is decided outside the database: a
-- Cloud SQL IAM user per @zennify.com address (Terraform, database_users) and a
-- GRANT applied by the gate job; the application records requests and never
-- creates a login. The migration/seed role is the connection owner (Cloud SQL
-- IAM user in cloud, postgres locally) and is not created here.

DO $$ BEGIN CREATE ROLE estimator_app NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE estimator_sync NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE estimator_readonly NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE estimator_superuser NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;

GRANT USAGE ON SCHEMA gsim, capref, offref, mapping, estimate, govern, auth, audit, dq, insight
  TO estimator_app, estimator_sync, estimator_readonly, estimator_superuser;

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
  -- the record of an edit (0018, PLAN.md §31.4) is the same shape: written once
  IF to_regclass('govern.scope_item_edit') IS NOT NULL THEN
    REVOKE UPDATE, DELETE ON govern.scope_item_edit FROM estimator_app;
  END IF;
END $del$;

-- The direct offering link's reference tables (migration 0016, PLAN.md §31.2):
-- the rules may be retired or re-prioritised by an Administrator, never added
-- or deleted from a screen (a new rule is a source-set change with its own
-- acceptance test); the gap clusters and the platform guard are the contract's
-- and change only with it. Guarded: bootstrap may run before 0016.
DO $link$ BEGIN
  IF to_regclass('mapping.offering_routing_rule') IS NOT NULL THEN
    REVOKE INSERT, DELETE ON mapping.offering_routing_rule FROM estimator_app;
    REVOKE INSERT, UPDATE, DELETE ON mapping.offering_gap_cluster, mapping.offering_platform_guard FROM estimator_app;
  END IF;
  -- The v5.2 re-base (migration 0019, PLAN.md §32.3): the service rules are
  -- retired or re-prioritised like the routing rules, never added or deleted
  -- from a screen; the platform stack and the companion rules are the
  -- contract's; a platform alias is registered once and never deleted or
  -- rewritten; the sync ledger is decided (UPDATE) but never unwritten.
  IF to_regclass('mapping.offering_service_rule') IS NOT NULL THEN
    REVOKE INSERT, DELETE ON mapping.offering_service_rule FROM estimator_app;
    REVOKE INSERT, UPDATE, DELETE ON mapping.offering_platform_stack, mapping.offering_companion_rule FROM estimator_app;
    REVOKE UPDATE, DELETE ON mapping.gsim_platform_alias FROM estimator_app;
    REVOKE DELETE ON mapping.offering_link_reference_change FROM estimator_app;
  END IF;
END $link$;

-- synchronisation job role: the only writer of the reference projections
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA capref, offref TO estimator_sync;
GRANT SELECT ON ALL TABLES IN SCHEMA gsim, mapping, estimate, dq TO estimator_sync;
GRANT INSERT, UPDATE ON mapping.platform_l3_link, mapping.group_l4_link, mapping.scope_item_feature_link TO estimator_sync;  -- carry-forward on a new release + STALE marking
-- Three more release-scoped reviewed tables the carry-forward touches. Without
-- these the synchronisation silently abandoned them: an APPROVED commercial
-- offering exception stopped applying the moment a release landed, Group
-- confirmations vanished from the Overview, and a candidate's own narrowing was
-- stranded at a dead release so publication wrote linkage nothing could review
-- (PLAN.md §25).
GRANT INSERT, UPDATE ON mapping.scope_item_offering_exception TO estimator_sync;  -- carry-forward + STALE marking
GRANT INSERT ON mapping.group_review TO estimator_sync;                           -- carry Group confirmations forward
GRANT SELECT ON ALL TABLES IN SCHEMA govern TO estimator_sync;
GRANT UPDATE, DELETE ON govern.candidate_group_l4_proposal TO estimator_sync;  -- re-point/drop pre-decision proposals on a new release
GRANT UPDATE, DELETE ON govern.candidate_l4_binding TO estimator_sync;         -- the same, for the proposer's own narrowing
GRANT INSERT ON audit.audit_event TO estimator_sync;
GRANT SELECT ON ALL TABLES IN SCHEMA insight TO estimator_sync;                       -- jobs read the training view
GRANT INSERT ON insight.scope_item_usage_stats, insight.scope_item_cooccurrence,
                insight.pattern_change, insight.dataset_snapshot TO estimator_sync;   -- nightly/monthly jobs
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA capref, offref, audit, insight TO estimator_sync;
-- The job register (0011): every job opens its row and closes it. Migration
-- 0011 grants this too, but only when the role already exists — on a fresh
-- cluster (CI, a new environment) the roles are created here, AFTER the
-- migrations, so the grant has to live here as well. The app role has it
-- through the blanket govern grant above; the sync role's govern access is
-- SELECT-only, so it is named. Guarded: bootstrap may run before 0011.
DO $jobs$ BEGIN
  IF to_regclass('govern.job_run') IS NOT NULL THEN
    GRANT INSERT, UPDATE ON govern.job_run TO estimator_sync;
    GRANT USAGE, SELECT ON SEQUENCE govern.job_run_run_id_seq TO estimator_sync;
  END IF;
END $jobs$;

-- The custom-scope scout (0017, PLAN.md §31.3) runs as the jobs role: it
-- writes its clusters and proposes the candidate. Guarded: bootstrap may run
-- before 0017.
DO $scout$ BEGIN
  IF to_regclass('govern.scout_cluster') IS NOT NULL THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON govern.scout_cluster, govern.scout_cluster_line TO estimator_sync;
    GRANT INSERT, UPDATE ON govern.scope_item_candidate TO estimator_sync;
  END IF;
END $scout$;

-- ---------- super database users (PLAN.md §19.5) ----------
-- Read everything; write the operational schemas; never a ledger, never the
-- catalogue. What the role deliberately lacks is the point: a person with
-- READ_WRITE can correct a Scope Item, a bridge, an estimate or a role grant
-- from Cloud SQL Studio or psql, and cannot make the record of any of it say
-- something else afterwards. pgaudit logs every write they make under their
-- own IAM identity.
GRANT SELECT ON ALL TABLES IN SCHEMA gsim, capref, offref, mapping, estimate, govern, auth, audit, dq, insight
  TO estimator_superuser;
GRANT INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA gsim, mapping, estimate, govern, auth TO estimator_superuser;
GRANT INSERT ON audit.audit_event, insight.estimate_event TO estimator_superuser;
GRANT INSERT, UPDATE ON insight.suggestion, insight.suggestion_feedback,
                        insight.estimate_outcome, insight.pattern_change TO estimator_superuser;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA gsim, mapping, estimate, govern, auth, audit, insight TO estimator_superuser;
DO $su$ BEGIN
  IF to_regclass('govern.scope_item_deletion') IS NOT NULL THEN
    REVOKE UPDATE, DELETE ON govern.scope_item_deletion FROM estimator_superuser;
  END IF;
  IF to_regclass('govern.scope_item_edit') IS NOT NULL THEN
    REVOKE UPDATE, DELETE ON govern.scope_item_edit FROM estimator_superuser;
  END IF;
END $su$;
-- and, for the application's own append-only records from 0011, the same
-- restraint the app role has: an import, its rows and an access request are
-- kept, so the blanket govern/auth grant above is narrowed back
DO $imp$ BEGIN
  IF to_regclass('govern.scope_item_import') IS NOT NULL THEN
    REVOKE DELETE ON govern.scope_item_import, govern.scope_item_import_row FROM estimator_app;
  END IF;
  IF to_regclass('auth.db_access_request') IS NOT NULL THEN
    REVOKE DELETE ON auth.db_access_request FROM estimator_app;
  END IF;
  -- the job register is a record of what ran: the application and a person
  -- with READ_WRITE read it; only a job opens and closes a row (0011)
  IF to_regclass('govern.job_run') IS NOT NULL THEN
    REVOKE DELETE ON govern.job_run FROM estimator_app;
    REVOKE INSERT, UPDATE, DELETE ON govern.job_run FROM estimator_superuser;
  END IF;
END $imp$;

-- The migration ledger is read by the console's health check to compare what
-- is applied with what the image carries (PLAN.md §19.3). Created by
-- db/migrate.py as the connection owner, so it is granted here, guarded.
DO $ledger$ BEGIN
  IF to_regclass('public.schema_migrations') IS NOT NULL THEN
    GRANT SELECT ON public.schema_migrations TO estimator_app, estimator_readonly, estimator_superuser, estimator_sync;
  END IF;
END $ledger$;
