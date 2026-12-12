-- 0030  the timeline adjusted by hand (PLAN.md §72; approved by the product owner 2026-12-12)
--
--   S72  estimate.timeline_adjustment                       the estimator's adjustment of the
--                                                           calculated timeline: one row a revision
--                                                           and phase
--
-- A phase's row holds its whole difference from the timeline the rules calculate: delta_weeks on
-- any phase, delta_sprints (in sprints of the rule set's sprint length) on Build only. A phase at
-- the calculated length has no row. The rules are never changed by an adjustment: the engine
-- calculates the timeline as always, lays the differences over it, and builds the staffing plan on
-- the adjusted phases. Idempotent; schema.sql and the earlier migrations are untouched.

CREATE TABLE IF NOT EXISTS estimate.timeline_adjustment (
  revision_id   uuid        NOT NULL REFERENCES estimate.estimate_revision(revision_id) ON DELETE CASCADE,
  phase_key     text        NOT NULL CHECK (phase_key IN ('pre', 'disc', 's0', 'build', 'uat', 'train', 'golive', 'post')),
  -- a structural bound, not a rule: a mistyped figure cannot ask for a plan of a hundred thousand weeks
  delta_weeks   integer     NOT NULL DEFAULT 0 CHECK (delta_weeks BETWEEN -520 AND 520),
  delta_sprints integer     NOT NULL DEFAULT 0 CHECK (delta_sprints BETWEEN -520 AND 520),
  reason        text        NULL CHECK (reason IS NULL OR btrim(reason) <> ''),     -- optional; never a blank
  adjusted_by   text        NOT NULL,
  adjusted_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (revision_id, phase_key),
  CONSTRAINT timeline_sprints_on_build_only CHECK (phase_key = 'build' OR delta_sprints = 0),
  CONSTRAINT timeline_adjustment_is_a_difference CHECK (delta_weeks <> 0 OR delta_sprints <> 0)
);
COMMENT ON TABLE estimate.timeline_adjustment IS 'v2 (0030): the estimator''s adjustment of the timeline the rules calculate (PLAN.md §72), one row a revision and phase: the phase''s whole difference in weeks, and on Build in sprints. Given to the engine as an optional input; no rule is changed by it. Removed with its revision (ON DELETE CASCADE); a frozen revision''s adjustments cannot change (trg_frozen_revision).';

-- A frozen revision's timeline adjustments cannot change: the definition of frozen of
-- estimate.trg_frozen_revision_adjustment() (0026), with this table's own words.
CREATE OR REPLACE FUNCTION estimate.trg_frozen_revision_timeline_adjustment() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE v_status text;
BEGIN
  IF current_setting('estimate.allow_frozen_write', true) = 'on' THEN
    RETURN coalesce(NEW, OLD);
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.revision_id <> OLD.revision_id THEN
    RAISE EXCEPTION 'a timeline adjustment never moves between revisions' USING ERRCODE = 'check_violation', CONSTRAINT = 'revision_is_frozen';
  END IF;
  SELECT status INTO v_status FROM estimate.estimate_revision WHERE revision_id = coalesce(NEW.revision_id, OLD.revision_id);
  IF v_status IS NOT NULL AND v_status NOT IN ('DRAFT', 'CALCULATED') THEN
    RAISE EXCEPTION 'a % revision is never edited (timeline adjustment)', v_status
      USING ERRCODE = 'check_violation', CONSTRAINT = 'revision_is_frozen';
  END IF;
  RETURN coalesce(NEW, OLD);
END $$;
DROP TRIGGER IF EXISTS trg_frozen_revision ON estimate.timeline_adjustment;
CREATE TRIGGER trg_frozen_revision BEFORE INSERT OR UPDATE OR DELETE ON estimate.timeline_adjustment
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_frozen_revision_timeline_adjustment();

-- Grants, as estimate.staffing_adjustment has them (the guarded pattern of 0025 and 0026).
DO $grants$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON estimate.timeline_adjustment TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON estimate.timeline_adjustment TO estimator_superuser;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON estimate.timeline_adjustment TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON estimate.timeline_adjustment TO estimator_sync;
  END IF;
END $grants$;
