-- 0012 — a job failure can be answered (PLAN.md §23, approved 2026-09-22).
--
-- The Admin Console's Overview flags a job while its latest run is FAILED or
-- STALE_RUNNING, and nothing could clear it: the only writes to govern.job_run
-- were the INSERT that opens a run and the UPDATE that closes it. A scheduled
-- job's next success supersedes the bad row, but scope-item-import has no
-- schedule, so one failed import pinned the Overview and the rail's badge for
-- good — which is what the product owner reported.
--
-- Ageing a failure out of the list after N days would need no schema change.
-- It is the wrong answer: this table's own comment says the register exists so
-- a dead job is "flagged rather than a silence nobody notices", and a failure
-- that goes quiet because time passed is that silence on a timer.
--
-- So an Administrator ANSWERS a failure, with a reason, and that is recorded.
-- The run is not deleted, not hidden and not forgotten: it leaves the Overview,
-- stays in the Jobs screen marked with who and when and why, and the act is
-- written to the audit ledger. This is the rule the application already applies
-- to an hours override — an override without a reason is rejected — applied to
-- a silenced failure for the same reason.
--
-- No DDL in handoff/database/schema.sql is edited. No existing column,
-- constraint or index is altered or dropped. Every column added is nullable,
-- so every existing row is valid unchanged and no backfill is needed. No grant
-- changes: 0011 already grants SELECT, INSERT, UPDATE on govern.job_run to
-- estimator_app, which is table-level and covers these columns.

ALTER TABLE govern.job_run
  ADD COLUMN IF NOT EXISTS acknowledged_at   timestamptz,
  ADD COLUMN IF NOT EXISTS acknowledged_by   text,
  ADD COLUMN IF NOT EXISTS acknowledged_note text;

-- All three together or none. An acknowledgement with no person attached is
-- not an acknowledgement, and neither is one with no reason given.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'job_run_acknowledged_together') THEN
    ALTER TABLE govern.job_run ADD CONSTRAINT job_run_acknowledged_together CHECK (
      (acknowledged_at IS NULL AND acknowledged_by IS NULL AND acknowledged_note IS NULL)
      OR (acknowledged_at IS NOT NULL AND acknowledged_by IS NOT NULL
          AND acknowledged_note IS NOT NULL AND length(btrim(acknowledged_note)) > 0));
  END IF;
END $$;

-- Only a failure can be answered. A run that succeeded has nothing to answer;
-- a run still honestly RUNNING is closed FAILED by the same statement that
-- answers it, rather than by a background reaper inventing a finished_at the
-- system never observed.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'job_run_acknowledge_only_a_failure') THEN
    ALTER TABLE govern.job_run ADD CONSTRAINT job_run_acknowledge_only_a_failure CHECK (
      acknowledged_at IS NULL OR status = 'FAILED');
  END IF;
END $$;

COMMENT ON COLUMN govern.job_run.acknowledged_at IS
  'When an Administrator answered this failure. The run leaves the console''s attention list; it stays here, and in the audit ledger, for good.';
COMMENT ON COLUMN govern.job_run.acknowledged_note IS
  'Why it was answered. Required and non-blank: a silenced failure without a reason is the silence this register exists to prevent.';
