-- 0028: the role of a library line, chosen on the estimate (PLAN.md §53.9 answer 12; the owner, 2026-11-18:
-- "The estimator cannot change the role in the library line but during the estimation upfront it can. Do not
-- replace the library items at all cost.")
--
-- One nullable column on estimate.estimate_line. NULL means the line's role is the library's, as its snapshot
-- holds it (snap_role, one of the 13 snapshot fields, never rewritten). A value is the role the estimator chose
-- for this line of this estimate: a row of gsim.role, only on a library line, and only when it differs from the
-- snapshot's role. gsim.scope_item is not touched. The role in effect, in every calculation, is
-- coalesce(chosen_role, snap_role).
--
-- The frozen-revision guard of 0022 (trg_frozen_revision on estimate.estimate_line) refuses any update of a
-- line of a frozen revision, so it covers the column with no change. A revision's copy carries the column (the
-- application's INSERT ... SELECT).
--
-- The journal's vocabulary gains LINE_ROLE_CHOSEN, widened the way 0018 widened it.
--
-- Additive and idempotent. handoff/database/schema.sql is not edited.

ALTER TABLE estimate.estimate_line ADD COLUMN IF NOT EXISTS chosen_role text;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'line_chosen_role_fkey' AND conrelid = 'estimate.estimate_line'::regclass) THEN
    ALTER TABLE estimate.estimate_line ADD CONSTRAINT line_chosen_role_fkey
      FOREIGN KEY (chosen_role) REFERENCES gsim.role(role_name);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'line_chosen_role_on_a_library_line' AND conrelid = 'estimate.estimate_line'::regclass) THEN
    ALTER TABLE estimate.estimate_line ADD CONSTRAINT line_chosen_role_on_a_library_line
      CHECK (chosen_role IS NULL OR (line_kind = 'GSIM' AND chosen_role <> snap_role));
  END IF;
END $$;

COMMENT ON COLUMN estimate.estimate_line.chosen_role IS
  '0028 (PLAN.md §53.9 answer 12): the role the estimator chose for this library line on this estimate; NULL is the library''s role (snap_role, never rewritten). Only on a library line, never equal to snap_role. The role in effect is coalesce(chosen_role, snap_role).';

DO $$
DECLARE v_name text; v_def text;
BEGIN
  SELECT conname, pg_get_constraintdef(oid) INTO v_name, v_def FROM pg_constraint
   WHERE conrelid = 'insight.estimate_event'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%event_type%';
  IF v_name IS NOT NULL AND v_def NOT LIKE '%LINE_ROLE_CHOSEN%' THEN
    EXECUTE format('ALTER TABLE insight.estimate_event DROP CONSTRAINT %I', v_name);
    ALTER TABLE insight.estimate_event ADD CONSTRAINT estimate_event_event_type_check
      CHECK (event_type IN ('ESTIMATE_CREATED','REVISION_CREATED','LINE_ADDED','LINE_TIER_CHANGED','LINE_QTY_CHANGED',
                            'LINE_OVERRIDDEN','LINE_REMOVED','SETTINGS_CHANGED','CALCULATED','SUBMITTED','APPROVED','ARCHIVED','OUTCOME_RECORDED',
                            'LINE_REFRESHED_FROM_LIBRARY','LINE_ROLE_CHOSEN'));
  END IF;
END $$;
COMMENT ON COLUMN insight.estimate_event.event_type IS
  'The journal''s vocabulary. LINE_REFRESHED_FROM_LIBRARY (0018): the line''s snapshot was rewritten from the master by an Administrator''s audited edit; before_value/after_value carry the changed snapshot fields and the edit_id. LINE_ROLE_CHOSEN (0028): the role in effect of a library line was chosen on the estimate; before_value/after_value carry the role in effect and the library''s role.';
