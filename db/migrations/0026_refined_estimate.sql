-- 0026  The refined estimate: the lanes and the fact record of a run, the saved contingency
--       tick, the staffing adjustments, and a reason for adjusted hours made optional
--       (PLAN.md §52.11, §53.4 P4; schema change register S68–S71; handoff_v2/docs/10 §4.10).
--
-- WHY. The product owner's decisions of 2026-11-16 and 2026-11-17 (PLAN.md §52), approved with
-- this migration, "the table included":
--   S68  estimate.calculation_result.lanes, .fact_record    the build lanes of the run and the
--        facts the description of the estimate is built from (§52.8). Written once with the
--        run; the 0025 trigger trg_run_output_immutable refuses UPDATE only, so they are set at
--        INSERT like every other output. They are outside calculation_result_full_or_hours_only,
--        which is not changed: NULL on every run stored before this migration.
--   S69  estimate.estimate_revision.include_contingency     the saved "Include contingency" tick
--        (§52.7), false until ticked. It changes what is shown, never what is calculated.
--   S70  estimate.staffing_adjustment                       the estimator's adjustments to the
--        staffing plan the rules produced (§52.16): one row per adjusted cell (row × week). No
--        reason or note is asked for. Removed with its revision; frozen with its revision.
--   S71  the CHECK line_override_needs_reason is DROPPED    a reason for adjusted library hours
--        is optional (§52.5). This is the one existing object this migration loosens.
--
-- WHAT IS NOT TOUCHED. handoff/database/schema.sql (0001) is not edited. Migration 0022 is not
-- modified: the adjustments table has its own trigger function, keyed on revision_id, with the
-- same definition of a frozen revision as estimate.trg_frozen_revision_line() (any status but
-- DRAFT or CALCULATED) and the same transaction-scoped exemption for the whole-estimate delete
-- (estimate.allow_frozen_write). No view or function changes. The deal-setting columns of
-- estimate_revision keep their defaults.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, CREATE TABLE IF NOT EXISTS, CREATE OR REPLACE,
-- DROP TRIGGER IF EXISTS, DROP CONSTRAINT IF EXISTS. Applying it twice raises nothing.

-- ---------------------------------------------------------------------------
-- S68  the run's result carries its lanes and its fact record
-- ---------------------------------------------------------------------------
ALTER TABLE estimate.calculation_result
  ADD COLUMN IF NOT EXISTS lanes       jsonb,
  ADD COLUMN IF NOT EXISTS fact_record jsonb;
COMMENT ON COLUMN estimate.calculation_result.lanes IS 'v2 (0026): the build lanes of the run (document 11 §7.1, §11): scoped, full-time, additional, post-build, allocated, variance, weekly build load. NULL on runs stored before 0026.';
COMMENT ON COLUMN estimate.calculation_result.fact_record IS 'v2 (0026): for each derived value and each staffing row, the rule that applied, the branch taken, the parameters read and the lines involved (document 11 §11); with staffing adjustments, also the rule''s own figures for the adjusted rows. NULL on runs stored before 0026.';

-- ---------------------------------------------------------------------------
-- S69  the saved "Include contingency" tick
-- ---------------------------------------------------------------------------
ALTER TABLE estimate.estimate_revision
  ADD COLUMN IF NOT EXISTS include_contingency boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN estimate.estimate_revision.include_contingency IS 'v2 (0026): the saved "Include contingency" tick (PLAN.md §52.7). False until ticked. It is not part of the input hash: it changes what is shown, not what is calculated.';

-- ---------------------------------------------------------------------------
-- S70  the staffing adjustments: one row per adjusted cell
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS estimate.staffing_adjustment (
  revision_id uuid          NOT NULL REFERENCES estimate.estimate_revision(revision_id) ON DELETE CASCADE,
  row_key     text          NOT NULL,                          -- the staffing row, by the engine's stable key (document 11 §8)
  week_no     integer       NOT NULL CHECK (week_no >= 1),
  hours       numeric(10,2) NOT NULL CHECK (hours >= 0),       -- no upper limit: above the weekly maximum is reported by a check
  adjusted_by text          NOT NULL,
  adjusted_at timestamptz   NOT NULL DEFAULT now(),
  PRIMARY KEY (revision_id, row_key, week_no)
);
COMMENT ON TABLE estimate.staffing_adjustment IS 'v2 (0026): the estimator''s adjustments to the staffing plan the rules produced (PLAN.md §52.16), one row per adjusted cell. Applied after the engine, in the calculation module; the engine is never changed by an adjustment. Removed with its revision (ON DELETE CASCADE); a frozen revision''s adjustments cannot change (trg_frozen_revision).';

-- A frozen revision's adjustments cannot change. The same definition of frozen as the
-- estimate-line guard of 0022 (estimate.trg_frozen_revision_line): any status but DRAFT or
-- CALCULATED; the whole-estimate delete sets estimate.allow_frozen_write for its transaction.
-- A row whose revision is already gone (the cascade of that delete) is let through.
CREATE OR REPLACE FUNCTION estimate.trg_frozen_revision_adjustment() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE v_status text;
BEGIN
  IF current_setting('estimate.allow_frozen_write', true) = 'on' THEN
    RETURN coalesce(NEW, OLD);
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.revision_id <> OLD.revision_id THEN
    RAISE EXCEPTION 'a staffing adjustment never moves between revisions' USING ERRCODE = 'check_violation', CONSTRAINT = 'revision_is_frozen';
  END IF;
  SELECT status INTO v_status FROM estimate.estimate_revision WHERE revision_id = coalesce(NEW.revision_id, OLD.revision_id);
  IF v_status IS NOT NULL AND v_status NOT IN ('DRAFT', 'CALCULATED') THEN
    RAISE EXCEPTION 'a % revision is never edited (staffing adjustment)', v_status
      USING ERRCODE = 'check_violation', CONSTRAINT = 'revision_is_frozen';
  END IF;
  RETURN coalesce(NEW, OLD);
END $$;
DROP TRIGGER IF EXISTS trg_frozen_revision ON estimate.staffing_adjustment;
CREATE TRIGGER trg_frozen_revision BEFORE INSERT OR UPDATE OR DELETE ON estimate.staffing_adjustment
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_frozen_revision_adjustment();

-- Grants, as the neighbouring estimate tables have them. On a fresh cluster the roles are
-- created after the migrations and db/bootstrap/roles.sql grants every table of the schema; on a
-- database whose roles exist the same grants are made here, guarded (the pattern of 0025).
DO $grants$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON estimate.staffing_adjustment TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON estimate.staffing_adjustment TO estimator_superuser;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON estimate.staffing_adjustment TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON estimate.staffing_adjustment TO estimator_sync;
  END IF;
END $grants$;

-- ---------------------------------------------------------------------------
-- S71  a reason for adjusted hours is optional
-- ---------------------------------------------------------------------------
ALTER TABLE estimate.estimate_line DROP CONSTRAINT IF EXISTS line_override_needs_reason;
