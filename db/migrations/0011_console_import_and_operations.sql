-- 0011 — the console release: imports, the job register, database access
-- requests and the overview (PLAN.md §19.2, S19 to S25).
--
-- What the admin layer could not answer before this: where a Scope Item came
-- from when it was added many at a time, whether last night's job ran, who has
-- asked for database access and whether anyone acted on it, and the counts an
-- Administrator opens the console to see. Each is a record the database keeps
-- from now on. Adding Scope Items from a spreadsheet goes through the same
-- path as the single-item form — a candidate that waits for a person, then
-- govern.publish_candidate() — so nothing here touches gsim.scope_item, which
-- keeps its thirteen supplied fields and nothing else.
--
-- No DDL in handoff/database/schema.sql is edited. No seed row changes;
-- validation.sql's metrics do not move.

-- ---- S19: the import record --------------------------------------------------
CREATE TABLE IF NOT EXISTS govern.scope_item_import (
  import_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source           text NOT NULL CHECK (source IN ('SPREADSHEET','CONNECTOR')),
  file_name        text,
  file_sha256      text,
  sheet_name       text,
  header_row       integer,
  column_map       jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {gsim field: source column}
  unmapped_columns jsonb NOT NULL DEFAULT '[]'::jsonb,   -- source columns nothing claimed
  row_count        integer NOT NULL DEFAULT 0 CHECK (row_count >= 0),
  valid_count      integer NOT NULL DEFAULT 0 CHECK (valid_count >= 0),
  status           text NOT NULL DEFAULT 'STAGED' CHECK (status IN ('STAGED','MAPPED','COMMITTED','DISCARDED')),
  summary          jsonb,
  created_by       text NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  committed_at     timestamptz
);
COMMENT ON TABLE govern.scope_item_import IS
  'One upload (or one connector call) proposing Scope Items in bulk: the file, the column map the automapper produced and a person corrected, and what came of it. Rows become govern.scope_item_candidate rows that wait for review; nothing is published from here.';

-- ---- S20: what happened to each row ----------------------------------------
CREATE TABLE IF NOT EXISTS govern.scope_item_import_row (
  import_id    uuid NOT NULL REFERENCES govern.scope_item_import(import_id) ON DELETE CASCADE,
  row_no       integer NOT NULL,
  raw          jsonb NOT NULL,                              -- the source cells, by source column
  mapped       jsonb NOT NULL DEFAULT '{}'::jsonb,          -- the thirteen fields as read (blanks NULL)
  issues       jsonb NOT NULL DEFAULT '[]'::jsonb,          -- [{code, field, message}]
  status       text NOT NULL DEFAULT 'INVALID' CHECK (status IN ('VALID','INVALID','DUPLICATE','SKIPPED','CANDIDATE')),
  candidate_id uuid REFERENCES govern.scope_item_candidate(candidate_id),
  PRIMARY KEY (import_id, row_no)
);

-- ---- S21: provenance on the candidate -------------------------------------
ALTER TABLE govern.scope_item_candidate ADD COLUMN IF NOT EXISTS import_id uuid REFERENCES govern.scope_item_import(import_id);
ALTER TABLE govern.scope_item_candidate ADD COLUMN IF NOT EXISTS import_row_no integer;
COMMENT ON COLUMN govern.scope_item_candidate.import_id IS 'Set when the candidate came from a bulk import (0011); NULL for the single-item form and for a promoted custom line.';

-- ---- S22: the job register --------------------------------------------------
CREATE TABLE IF NOT EXISTS govern.job_run (
  run_id      bigserial PRIMARY KEY,
  job_name    text NOT NULL CHECK (job_name IN ('catalogue-sync','insight-nightly','dataset-snapshot','scope-item-import')),
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status      text NOT NULL DEFAULT 'RUNNING' CHECK (status IN ('RUNNING','SUCCEEDED','FAILED')),
  actor       text NOT NULL,
  channel     text NOT NULL DEFAULT 'job' CHECK (channel IN ('browser','connector','job')),
  summary     jsonb,
  error       text
);
CREATE INDEX IF NOT EXISTS job_run_name_started_idx ON govern.job_run (job_name, started_at DESC);
COMMENT ON TABLE govern.job_run IS
  'Every run of a scheduled or triggered job: the nightly statistics and the dataset snapshot left no record before this. RUNNING with no finish is a job that died; the console flags it.';

-- ---- S23: database access requests ------------------------------------------
CREATE TABLE IF NOT EXISTS auth.db_access_request (
  request_id   bigserial PRIMARY KEY,
  email        text NOT NULL CHECK (email ~* '@zennify\.com$'),
  access_level text NOT NULL CHECK (access_level IN ('READ','READ_WRITE')),
  action       text NOT NULL CHECK (action IN ('GRANT','REVOKE')),
  reason       text NOT NULL CHECK (length(btrim(reason)) > 0),
  status       text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','APPLIED','DECLINED')),
  requested_by text NOT NULL,
  requested_at timestamptz NOT NULL DEFAULT now(),
  applied_by   text,
  applied_at   timestamptz,
  note         text
);
COMMENT ON TABLE auth.db_access_request IS
  'A request that a Zennify account be given (or lose) a database login as a member of estimator_readonly (READ) or estimator_superuser (READ_WRITE). The console records and tracks it; the IAM database user and the GRANT are applied through Terraform and the gate job (PLAN.md §19.5), never by the application.';

-- ---- S24: the overview -------------------------------------------------------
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
  (SELECT max(computed_at) FROM insight.scope_item_usage_stats)                                      AS last_insight_computed_at;
COMMENT ON VIEW mapping.v_console_overview IS 'One row of counts for the Admin Console overview; the application displays it and computes nothing.';

-- ---- S25: grants ---------------------------------------------------------------
-- Migrations run before db/bootstrap/roles.sql on a fresh database, so the
-- grants are conditional on the roles existing (the same guard as 0004 to
-- 0009). The application may write an import, its rows and an access request
-- and never delete one: they are records of what was asked and what was done.
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT, UPDATE ON govern.scope_item_import, govern.scope_item_import_row, auth.db_access_request TO estimator_app;
    REVOKE DELETE ON govern.scope_item_import, govern.scope_item_import_row, auth.db_access_request FROM estimator_app;
    GRANT SELECT, INSERT, UPDATE ON govern.job_run TO estimator_app;
    GRANT USAGE, SELECT ON SEQUENCE govern.job_run_run_id_seq, auth.db_access_request_request_id_seq TO estimator_app;
    GRANT SELECT ON mapping.v_console_overview TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT, INSERT, UPDATE ON govern.job_run TO estimator_sync;
    GRANT USAGE, SELECT ON SEQUENCE govern.job_run_run_id_seq TO estimator_sync;
    GRANT SELECT ON govern.scope_item_import, govern.scope_item_import_row, mapping.v_console_overview TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON govern.scope_item_import, govern.scope_item_import_row, govern.job_run,
                    auth.db_access_request, mapping.v_console_overview TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON govern.scope_item_import, govern.scope_item_import_row, auth.db_access_request TO estimator_superuser;
    GRANT SELECT ON govern.job_run, mapping.v_console_overview TO estimator_superuser;
  END IF;
END $grants$;
