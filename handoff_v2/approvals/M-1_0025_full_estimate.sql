-- 0025  The full estimate: versioned rule sets, the rate card as loaded, and the calculation
--       outputs version 2 writes (PLAN.md §49, schema change register S59–S67, v2.0.0).
--
-- WHY. Version 1 left a seam for version 2: estimate.calculation_rule_version, rate_card_version,
-- rate_card_rate, the NULL v2 columns of calculation_result, role_allocation and phase_allocation.
-- Version 2 fills it from the Estimating Rule Model workbook (handoff_v2/docs/10, 11). Three things
-- the seam did not foresee are added, and nothing that exists is dropped, renamed or loosened:
--   1. a rule set carries its parameters and a publish lifecycle (DRAFT -> PUBLISHED -> RETIRED);
--   2. a staffing plan can hold two rows with the same staffed role and platform label (an
--      offshore Developer lane and an offshore Consultant lane on one platform are both staffed as
--      "Offshore Developer", golden case G-T08), which the 0001 key of role_allocation
--      (run_id, staffing_role, platform_scope, week_no) cannot hold. Each row gets a stable
--      row_key, lives in estimate.staffing_row, and the weekly grid hangs off it. The table is
--      empty in every environment (version 1 never writes it); the migration aborts otherwise;
--   3. decision D15 traces every staffed hour, dollar of revenue and dollar of cost to the
--      estimate lines that drive it: estimate.line_allocation.
--
-- WHAT IS NOT TOUCHED. handoff/database/schema.sql (0001) is not edited. The two rate-card tables
-- gain no column ("leave the rate card database as is"): a card is DRAFT while effective_from IS
-- NULL and PUBLISHED once set; triggers make a published card immutable. gsim.* gains nothing.
-- The insight schema gains nothing (validation.sql D pins 9 tables, no routines) and
-- insight.estimate_event's CHECK is unchanged: version 2 writes only existing event types
-- (CALCULATED, LINE_REMOVED, SETTINGS_CHANGED). The 0022 frozen-revision rules stand and the
-- new per-line table is guarded by the same function. Version 1 runs keep rule_version
-- 'v1-hours-only' and their NULL columns, and the stored input hash of every v1 run is unchanged.
--
-- Idempotent: every statement is guarded (IF NOT EXISTS, the pg_constraint pattern of 0012,
-- CREATE OR REPLACE, DROP TRIGGER IF EXISTS). Applying it twice raises nothing (SCH-003).

-- ---------------------------------------------------------------------------
-- S59  a rule set carries its parameters and a publish lifecycle
-- ---------------------------------------------------------------------------
ALTER TABLE estimate.calculation_rule_version
  ADD COLUMN IF NOT EXISTS params          jsonb,
  ADD COLUMN IF NOT EXISTS state           text NOT NULL DEFAULT 'PUBLISHED',
  ADD COLUMN IF NOT EXISTS based_on        text REFERENCES estimate.calculation_rule_version(rule_version),
  ADD COLUMN IF NOT EXISTS source_file     text,
  ADD COLUMN IF NOT EXISTS source_sha256   text,
  ADD COLUMN IF NOT EXISTS created_by      text,
  ADD COLUMN IF NOT EXISTS published_by    text,
  ADD COLUMN IF NOT EXISTS published_at    timestamptz,
  ADD COLUMN IF NOT EXISTS change_note     text,
  ADD COLUMN IF NOT EXISTS publish_summary jsonb;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'calculation_rule_version_state_check') THEN
    ALTER TABLE estimate.calculation_rule_version
      ADD CONSTRAINT calculation_rule_version_state_check CHECK (state IN ('DRAFT', 'PUBLISHED', 'RETIRED'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'rule_version_active_is_published') THEN
    ALTER TABLE estimate.calculation_rule_version
      ADD CONSTRAINT rule_version_active_is_published CHECK (NOT is_active OR state = 'PUBLISHED');
  END IF;
  -- every version-2 rule set carries its parameters; the two version-1 rows are documentation
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'rule_version_params_present') THEN
    ALTER TABLE estimate.calculation_rule_version
      ADD CONSTRAINT rule_version_params_present CHECK (params IS NOT NULL OR rule_version IN ('v0-prototype', 'v1-hours-only'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'rule_version_published_stamped') THEN
    ALTER TABLE estimate.calculation_rule_version
      ADD CONSTRAINT rule_version_published_stamped CHECK (
        state = 'DRAFT' OR rule_version IN ('v0-prototype', 'v1-hours-only')
        OR (published_at IS NOT NULL AND published_by IS NOT NULL));
  END IF;
END $$;

-- one active rule set, one open draft
CREATE UNIQUE INDEX IF NOT EXISTS calculation_rule_version_one_active ON estimate.calculation_rule_version ((true)) WHERE is_active;
CREATE UNIQUE INDEX IF NOT EXISTS calculation_rule_version_one_draft  ON estimate.calculation_rule_version ((true)) WHERE state = 'DRAFT';

COMMENT ON COLUMN estimate.calculation_rule_version.params IS
  'v2 (0025): the rule set — every workbook parameter (P1–P40, the builder ladder, the location map, Calc E87 and I90) plus the staffing model (staffed role names, priced-as map, Solution Architect scope labels) and the platform aliases. Shape: handoff_v2/docs/10 §4.1. NULL only for v0-prototype and v1-hours-only.';
COMMENT ON COLUMN estimate.calculation_rule_version.publish_summary IS
  'v2: {recalculated, skipped_frozen, revisions:[…], deltas:{…}}, written in the publishing transaction before the row leaves DRAFT.';

-- a published (or retired) rule set is history: only is_active may move, and PUBLISHED may become RETIRED
CREATE OR REPLACE FUNCTION estimate.trg_rule_version_published() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.state <> 'DRAFT' THEN
      RAISE EXCEPTION 'a published rule set is never deleted (%)', OLD.rule_version
        USING ERRCODE = 'check_violation', CONSTRAINT = 'rule_version_is_published';
    END IF;
    RETURN OLD;
  END IF;
  IF OLD.state <> 'DRAFT' AND (
       NEW.rule_version IS DISTINCT FROM OLD.rule_version OR NEW.params IS DISTINCT FROM OLD.params
    OR NEW.description IS DISTINCT FROM OLD.description OR NEW.based_on IS DISTINCT FROM OLD.based_on
    OR NEW.source_file IS DISTINCT FROM OLD.source_file OR NEW.source_sha256 IS DISTINCT FROM OLD.source_sha256
    OR NEW.published_by IS DISTINCT FROM OLD.published_by OR NEW.published_at IS DISTINCT FROM OLD.published_at
    OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.created_by IS DISTINCT FROM OLD.created_by
    OR NEW.change_note IS DISTINCT FROM OLD.change_note OR NEW.publish_summary IS DISTINCT FROM OLD.publish_summary
    OR (NEW.state IS DISTINCT FROM OLD.state AND NOT (OLD.state = 'PUBLISHED' AND NEW.state = 'RETIRED'))) THEN
    RAISE EXCEPTION 'a published rule set is never edited (%)', OLD.rule_version
      USING ERRCODE = 'check_violation', CONSTRAINT = 'rule_version_is_published';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_rule_version_published ON estimate.calculation_rule_version;
CREATE TRIGGER trg_rule_version_published BEFORE UPDATE OR DELETE ON estimate.calculation_rule_version
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_rule_version_published();

-- ---------------------------------------------------------------------------
-- S60  the rate card as loaded: no new column; published = effective_from IS NOT NULL
-- ---------------------------------------------------------------------------
CREATE UNIQUE INDEX IF NOT EXISTS rate_card_version_one_active ON estimate.rate_card_version ((true)) WHERE is_active;
CREATE UNIQUE INDEX IF NOT EXISTS rate_card_version_one_draft  ON estimate.rate_card_version ((true)) WHERE effective_from IS NULL;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'rate_card_active_is_published') THEN
    ALTER TABLE estimate.rate_card_version
      ADD CONSTRAINT rate_card_active_is_published CHECK (NOT is_active OR effective_from IS NOT NULL);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'rate_card_effective_order') THEN
    ALTER TABLE estimate.rate_card_version
      ADD CONSTRAINT rate_card_effective_order CHECK (effective_to IS NULL OR (effective_from IS NOT NULL AND effective_to >= effective_from));
  END IF;
END $$;

CREATE OR REPLACE FUNCTION estimate.trg_rate_card_version_published() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.effective_from IS NOT NULL THEN
      RAISE EXCEPTION 'a published rate card is never deleted (%)', OLD.rate_card_version
        USING ERRCODE = 'check_violation', CONSTRAINT = 'rate_card_is_published';
    END IF;
    RETURN OLD;
  END IF;
  -- once published only is_active and effective_to move
  IF OLD.effective_from IS NOT NULL AND (
       NEW.rate_card_version IS DISTINCT FROM OLD.rate_card_version OR NEW.description IS DISTINCT FROM OLD.description
    OR NEW.effective_from IS DISTINCT FROM OLD.effective_from) THEN
    RAISE EXCEPTION 'a published rate card is never edited (%)', OLD.rate_card_version
      USING ERRCODE = 'check_violation', CONSTRAINT = 'rate_card_is_published';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_rate_card_version_published ON estimate.rate_card_version;
CREATE TRIGGER trg_rate_card_version_published BEFORE UPDATE OR DELETE ON estimate.rate_card_version
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_rate_card_version_published();

CREATE OR REPLACE FUNCTION estimate.trg_rate_card_rate_published() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE v_from date;
BEGIN
  SELECT effective_from INTO v_from FROM estimate.rate_card_version
   WHERE rate_card_version = coalesce(NEW.rate_card_version, OLD.rate_card_version);
  IF v_from IS NOT NULL THEN
    RAISE EXCEPTION 'the rates of a published rate card are never changed (%)', coalesce(NEW.rate_card_version, OLD.rate_card_version)
      USING ERRCODE = 'check_violation', CONSTRAINT = 'rate_card_is_published';
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.rate_card_version <> OLD.rate_card_version THEN
    RAISE EXCEPTION 'a rate never moves between rate cards'
      USING ERRCODE = 'check_violation', CONSTRAINT = 'rate_card_is_published';
  END IF;
  RETURN coalesce(NEW, OLD);
END $$;
DROP TRIGGER IF EXISTS trg_rate_card_rate_published ON estimate.rate_card_rate;
CREATE TRIGGER trg_rate_card_rate_published BEFORE INSERT OR UPDATE OR DELETE ON estimate.rate_card_rate
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_rate_card_rate_published();

-- ---------------------------------------------------------------------------
-- S61  why a run happened
-- ---------------------------------------------------------------------------
ALTER TABLE estimate.calculation_run
  ADD COLUMN IF NOT EXISTS triggered_by text NOT NULL DEFAULT 'USER';
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'calculation_run_triggered_by_check') THEN
    ALTER TABLE estimate.calculation_run
      ADD CONSTRAINT calculation_run_triggered_by_check CHECK (triggered_by IN ('USER', 'RULE_PUBLISH', 'RATE_CARD_PUBLISH'));
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS calculation_run_revision_idx ON estimate.calculation_run (revision_id, run_at DESC);

-- ---------------------------------------------------------------------------
-- S62  the full-estimate totals (the v2 columns of 0001 plus the ones the workbook needs)
-- ---------------------------------------------------------------------------
ALTER TABLE estimate.calculation_result
  ADD COLUMN IF NOT EXISTS build_hours               numeric(12,2),
  ADD COLUMN IF NOT EXISTS derived_size              text,
  ADD COLUMN IF NOT EXISTS role_tier                 smallint,
  ADD COLUMN IF NOT EXISTS builders                  smallint,
  ADD COLUMN IF NOT EXISTS build_weeks               integer,
  ADD COLUMN IF NOT EXISTS contingency_pct           numeric(5,4),
  ADD COLUMN IF NOT EXISTS contingency               numeric(14,2),
  ADD COLUMN IF NOT EXISTS revenue_with_contingency  numeric(14,2),
  ADD COLUMN IF NOT EXISTS margin_before_contingency numeric(6,4),
  -- the deal settings the run was calculated on (the revision's may change afterwards; the run is stale then)
  ADD COLUMN IF NOT EXISTS calc_complexity           text,
  ADD COLUMN IF NOT EXISTS calc_risk_level           text,
  ADD COLUMN IF NOT EXISTS calc_new_logo             boolean,
  ADD COLUMN IF NOT EXISTS calc_delivery_location    text;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'calculation_result_derived_size_check') THEN
    ALTER TABLE estimate.calculation_result
      ADD CONSTRAINT calculation_result_derived_size_check CHECK (derived_size IS NULL OR derived_size IN ('Small', 'Medium', 'Large'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'calculation_result_role_tier_check') THEN
    ALTER TABLE estimate.calculation_result
      ADD CONSTRAINT calculation_result_role_tier_check CHECK (role_tier IS NULL OR role_tier BETWEEN 1 AND 3);
  END IF;
  -- a result is either a version-1 hours result (every full-estimate column NULL) or a complete full estimate
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'calculation_result_full_or_hours_only') THEN
    ALTER TABLE estimate.calculation_result
      ADD CONSTRAINT calculation_result_full_or_hours_only CHECK (
        (total_weeks IS NULL AND sprints IS NULL AND phases IS NULL AND allocated_hours IS NULL AND revenue IS NULL AND cost IS NULL
         AND margin IS NULL AND build_hours IS NULL AND derived_size IS NULL AND role_tier IS NULL AND builders IS NULL
         AND build_weeks IS NULL AND contingency_pct IS NULL AND contingency IS NULL AND revenue_with_contingency IS NULL
         AND margin_before_contingency IS NULL AND calc_complexity IS NULL AND calc_risk_level IS NULL AND calc_new_logo IS NULL
         AND calc_delivery_location IS NULL)
        OR
        (total_weeks IS NOT NULL AND sprints IS NOT NULL AND phases IS NOT NULL AND allocated_hours IS NOT NULL AND revenue IS NOT NULL
         AND cost IS NOT NULL AND build_hours IS NOT NULL AND derived_size IS NOT NULL AND role_tier IS NOT NULL AND builders IS NOT NULL
         AND build_weeks IS NOT NULL AND contingency_pct IS NOT NULL AND contingency IS NOT NULL AND revenue_with_contingency IS NOT NULL
         AND calc_complexity IN ('Low', 'Medium', 'High') AND calc_risk_level IN ('Low', 'Medium', 'High') AND calc_new_logo IS NOT NULL
         AND calc_delivery_location IN ('Onshore', 'Nearshore', 'Offshore')
         AND total_weeks >= 0 AND sprints >= 0 AND builders >= 0 AND build_weeks >= 0 AND build_hours >= 0
         AND allocated_hours >= 0 AND revenue >= 0 AND cost >= 0 AND contingency >= 0 AND revenue_with_contingency >= 0
         AND contingency_pct >= 0));
  END IF;
END $$;
COMMENT ON COLUMN estimate.calculation_result.revenue IS 'v2: Σ staffing_row.revenue (staffed hours × bill rate), BEFORE contingency (D22).';
COMMENT ON COLUMN estimate.calculation_result.revenue_with_contingency IS 'v2: round(revenue × (1 + contingency_pct), 2): the price (D22b).';
COMMENT ON COLUMN estimate.calculation_result.cost IS 'v2: Σ staffing_row.cost (staffed hours × cost rate); carries no contingency.';
COMMENT ON COLUMN estimate.calculation_result.margin IS 'v2: gross margin = (revenue_with_contingency − cost) ÷ revenue_with_contingency, 4 dp; NULL when the price is 0.';
COMMENT ON COLUMN estimate.calculation_result.margin_before_contingency IS 'v2: (revenue − cost) ÷ revenue, 4 dp; NULL when revenue is 0.';
COMMENT ON COLUMN estimate.calculation_result.allocated_hours IS 'v2: staffed hours = Σ role_allocation.hours of the run.';
COMMENT ON COLUMN estimate.calculation_result.phases IS 'v2: [{key,label,seq,weeks,start_week,end_week}] in phase order; the same data is in estimate.phase_allocation.';

-- ---------------------------------------------------------------------------
-- S63 / S64  the staffing plan: one row per staffed row, the weekly grid under it
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS estimate.staffing_row (
  run_id          uuid NOT NULL REFERENCES estimate.calculation_run(run_id) ON DELETE CASCADE,
  row_key         text NOT NULL,          -- the engine's stable key (document 11 §8): 'pc', 'pm', 'sa|<platform>', 'lane:<platform>|developer|ft', …
  seq             smallint NOT NULL,      -- display order (document 11 §8)
  role_key        text NOT NULL CHECK (role_key IN ('principal', 'technicalDirector', 'projectManager', 'businessAnalyst', 'solutionArchitect',
                                                   'build', 'offshoreQa', 'dataArchitectMulesoft', 'dataArchitectAssessment', 'changeManagement')),
  staffing_role   text NOT NULL,          -- the staffed role as printed
  priced_as       text NOT NULL,          -- the rate-card role the rates came from (equals staffing_role unless params.staffing.pricedAs maps it)
  platform_scope  text NOT NULL,          -- 'All', a canonical platform, '<platform> (additional)', or 'Migration Assessment'
  row_type        text NOT NULL,          -- 'Build, full-time' | 'Build, part-time' | 'Share of build hours' | 'Scoped hours' | 'Fixed weekly' | 'Scoped hours from Discovery week 1 (…)'
  headcount       smallint NOT NULL CHECK (headcount >= 1),
  hours           numeric(10,2) NOT NULL CHECK (hours > 0),            -- rows with 0 hours are not stored, as in the workbook
  bill_rate       numeric(10,2) NOT NULL CHECK (bill_rate >= 0),
  revenue         numeric(14,2) NOT NULL CHECK (revenue >= 0),
  cost_rate       numeric(10,2) NOT NULL CHECK (cost_rate >= 0),
  cost            numeric(14,2) NOT NULL CHECK (cost >= 0),
  driver_line_ids uuid[] NOT NULL,        -- D15: the lines this row is traced to, in line order
  PRIMARY KEY (run_id, row_key),
  UNIQUE (run_id, seq)
);
COMMENT ON TABLE estimate.staffing_row IS 'v2 (0025): one row of the staffing plan of a calculation run; estimate.role_allocation holds its hours per week. Written once with the run, never updated (trg_run_output_immutable).';

-- role_allocation is empty in every environment (version 1 never writes it); its key becomes the row
DO $$
DECLARE n bigint;
BEGIN
  SELECT count(*) INTO n FROM estimate.role_allocation;
  IF n > 0 THEN
    RAISE EXCEPTION 'estimate.role_allocation is expected to be empty before 0025 (found % rows); version 1 never writes it', n;
  END IF;
END $$;
ALTER TABLE estimate.role_allocation ADD COLUMN IF NOT EXISTS row_key text;
DO $$ BEGIN
  -- the 0001 key (run_id, staffing_role, platform_scope, week_no) cannot hold the G-T08 shape; keyed by the row instead
  IF NOT EXISTS (SELECT 1 FROM pg_constraint c
                  JOIN LATERAL unnest(c.conkey) WITH ORDINALITY k(attnum, ord) ON true
                  JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
                 WHERE c.conrelid = 'estimate.role_allocation'::regclass AND c.contype = 'p'
                 GROUP BY c.oid HAVING array_agg(a.attname ORDER BY k.ord) = ARRAY['run_id', 'row_key', 'week_no']::name[]) THEN
    ALTER TABLE estimate.role_allocation ALTER COLUMN row_key SET NOT NULL;
    ALTER TABLE estimate.role_allocation DROP CONSTRAINT IF EXISTS role_allocation_pkey;
    ALTER TABLE estimate.role_allocation ADD CONSTRAINT role_allocation_pkey PRIMARY KEY (run_id, row_key, week_no);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'role_allocation_row_fk') THEN
    ALTER TABLE estimate.role_allocation
      ADD CONSTRAINT role_allocation_row_fk FOREIGN KEY (run_id, row_key)
      REFERENCES estimate.staffing_row(run_id, row_key) ON DELETE CASCADE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'role_allocation_hours_check') THEN
    ALTER TABLE estimate.role_allocation ADD CONSTRAINT role_allocation_hours_check CHECK (hours > 0);
  END IF;
END $$;
COMMENT ON TABLE estimate.role_allocation IS 'v2: hours per week of each staffing row (weeks with 0 hours are not stored). staffing_role and platform_scope repeat the row''s labels so the grid reads alone.';

-- ---------------------------------------------------------------------------
-- S65  where every staffed hour, revenue dollar and cost dollar came from (D15)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS estimate.line_allocation (
  run_id              uuid NOT NULL REFERENCES estimate.calculation_run(run_id) ON DELETE CASCADE,
  -- the line as it was calculated. NO foreign key to estimate_line: a CALCULATED revision stays
  -- editable (v1 EDITABLE_REVISION_STATUSES), and removing a line after calculating must not delete
  -- rows from a stored run, or that run would stop adding up (D15). Like the 13-field line
  -- snapshot, a run is self-describing; the insert trigger proves the line belongs to the run's
  -- revision at the moment the run is written.
  line_id             uuid NOT NULL,
  line_no             integer NOT NULL,
  line_kind           text NOT NULL CHECK (line_kind IN ('GSIM', 'CUSTOM')),
  si_id               text,
  snap_platform       text NOT NULL,      -- as on the line
  normalized_platform text NOT NULL,      -- after normalisation (document 11 §3)
  snap_group          text NOT NULL,
  snap_template_name  text NOT NULL,
  snap_role           text NOT NULL,
  selected_complexity smallint NOT NULL CHECK (selected_complexity BETWEEN 1 AND 3),
  quantity            numeric(10,2) NOT NULL CHECK (quantity > 0),
  library_hours       numeric(12,2) NOT NULL CHECK (library_hours >= 0),  -- tier hours × quantity
  is_adjusted         boolean NOT NULL,
  resolved_hours      numeric(10,2) NOT NULL CHECK (resolved_hours >= 0), -- estimate_line.resolved_hours as written by this run
  resolution_method   text,                -- offering.estimate_line_resolution.method at calculation (NULL if none)
  offering_id         text,
  category            text NOT NULL,       -- the Results bucket (estimates._hours_by_offering): offering_id | ENABLING | DELIVERY_SERVICES | NOT_PRODUCTISED | NOT_RESOLVED
  category_label      text NOT NULL,
  capability_id       text,
  gap_cluster_id      text,
  service_type        text,
  route               text NOT NULL CHECK (route ~ '^(lane:.+\|(developer|consultant)|pool:cm|pool:da|pool:sa\|.+|excluded|none)$'),
  staffed_hours       numeric(14,6) NOT NULL CHECK (staffed_hours >= 0),
  revenue             numeric(16,6) NOT NULL CHECK (revenue >= 0),
  cost                numeric(16,6) NOT NULL CHECK (cost >= 0),
  PRIMARY KEY (run_id, line_id),
  UNIQUE (run_id, line_no),
  CONSTRAINT line_allocation_gsim_needs_si CHECK (line_kind = 'CUSTOM' OR si_id IS NOT NULL),
  CONSTRAINT line_allocation_category_shape CHECK (
    category IN ('ENABLING', 'DELIVERY_SERVICES', 'NOT_PRODUCTISED', 'NOT_RESOLVED') OR category = offering_id)
);
CREATE INDEX IF NOT EXISTS line_allocation_si_idx ON estimate.line_allocation (si_id) WHERE si_id IS NOT NULL;
COMMENT ON TABLE estimate.line_allocation IS 'v2 (0025): D15 traceability — one self-describing row per estimate line of a run. For every run: Σ staffed_hours = calculation_result.allocated_hours, Σ revenue = revenue, Σ cost = cost, Σ resolved_hours = scope_hours (exact; the calculate transaction asserts it).';

-- a run is only ever written for a revision that is still being built, and only for its own lines
CREATE OR REPLACE FUNCTION estimate.trg_line_allocation_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM estimate.estimate_line l
                   JOIN estimate.calculation_run r ON r.revision_id = l.revision_id
                  WHERE l.line_id = NEW.line_id AND r.run_id = NEW.run_id AND l.line_no = NEW.line_no) THEN
    RAISE EXCEPTION 'line % is not line % of the revision of run %', NEW.line_id, NEW.line_no, NEW.run_id
      USING ERRCODE = 'foreign_key_violation', CONSTRAINT = 'line_allocation_line_of_run';
  END IF;
  PERFORM estimate.assert_revision_editable(NEW.line_id, 'line_allocation');   -- 0022: raises revision_is_frozen
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_line_allocation_guard ON estimate.line_allocation;
CREATE TRIGGER trg_line_allocation_guard BEFORE INSERT ON estimate.line_allocation
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_line_allocation_guard();

-- the outputs of a run never change once written: a new calculation writes a new run. Deleting an
-- estimate (delete_estimate) deletes the run, and the outputs follow by ON DELETE CASCADE; UPDATE is
-- refused everywhere, on the v1 result and phase rows too (they are a run's outputs as well).
CREATE OR REPLACE FUNCTION estimate.trg_run_output_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'the output of a calculation run is never edited (%)', TG_TABLE_NAME
    USING ERRCODE = 'check_violation', CONSTRAINT = 'run_output_is_immutable';
END $$;
DROP TRIGGER IF EXISTS trg_run_output_immutable ON estimate.line_allocation;
CREATE TRIGGER trg_run_output_immutable BEFORE UPDATE ON estimate.line_allocation
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_run_output_immutable();
DROP TRIGGER IF EXISTS trg_run_output_immutable ON estimate.staffing_row;
CREATE TRIGGER trg_run_output_immutable BEFORE UPDATE ON estimate.staffing_row
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_run_output_immutable();
DROP TRIGGER IF EXISTS trg_run_output_immutable ON estimate.role_allocation;
CREATE TRIGGER trg_run_output_immutable BEFORE UPDATE ON estimate.role_allocation
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_run_output_immutable();
DROP TRIGGER IF EXISTS trg_run_output_immutable ON estimate.phase_allocation;
CREATE TRIGGER trg_run_output_immutable BEFORE UPDATE ON estimate.phase_allocation
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_run_output_immutable();
DROP TRIGGER IF EXISTS trg_run_output_immutable ON estimate.calculation_result;
CREATE TRIGGER trg_run_output_immutable BEFORE UPDATE ON estimate.calculation_result
  FOR EACH ROW EXECUTE FUNCTION estimate.trg_run_output_immutable();

-- ---------------------------------------------------------------------------
-- S66  phases carry their key and week range
-- ---------------------------------------------------------------------------
ALTER TABLE estimate.phase_allocation
  ADD COLUMN IF NOT EXISTS phase_key  text,
  ADD COLUMN IF NOT EXISTS start_week integer,
  ADD COLUMN IF NOT EXISTS end_week   integer;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'phase_allocation_key_check') THEN
    ALTER TABLE estimate.phase_allocation
      ADD CONSTRAINT phase_allocation_key_check CHECK (phase_key IS NULL OR phase_key IN ('pre', 'disc', 's0', 'build', 'uat', 'train', 'golive', 'post'));
  END IF;
  -- a phase with 0 weeks starts and ends nowhere (NULL); otherwise end = start + weeks − 1
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'phase_allocation_weeks_check') THEN
    ALTER TABLE estimate.phase_allocation
      ADD CONSTRAINT phase_allocation_weeks_check CHECK (
        weeks >= 0 AND ((weeks = 0 AND start_week IS NULL AND end_week IS NULL)
                        OR (weeks > 0 AND start_week >= 1 AND end_week = start_week + weeks - 1)));
  END IF;
END $$;

-- ---------------------------------------------------------------------------
-- S67  the analytics read model: views only, over the stored runs
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS analytics;
COMMENT ON SCHEMA analytics IS 'v2 (0025): read-only views over stored full-estimate runs. No tables, no functions. The API aggregates; another owner''s estimate is never returned by name (TRD-INT-041).';

-- the run that represents each estimate: its highest-numbered revision that has a full-estimate
-- run, and that revision's latest such run. Everything below reads the run's own stored outputs, so
-- a figure here is always a figure the estimator saw on Results for that run.
CREATE OR REPLACE VIEW analytics.v_estimate_basis AS
WITH full_runs AS (
  SELECT r.run_id, r.revision_id, v.estimate_id, v.revision_no,
         row_number() OVER (PARTITION BY v.estimate_id ORDER BY v.revision_no DESC, r.run_at DESC, r.run_id DESC) AS pick
    FROM estimate.calculation_run r
    JOIN estimate.calculation_result c ON c.run_id = r.run_id AND c.total_weeks IS NOT NULL
    JOIN estimate.estimate_revision v ON v.revision_id = r.revision_id
   WHERE r.status = 'SUCCEEDED'
)
SELECT e.estimate_id, e.owner_user_id, e.status AS estimate_status, e.created_at,
       date_trunc('month', e.created_at)::date AS created_month,
       f.revision_id, f.revision_no, v.status AS revision_status,
       r.run_id, r.run_at, r.rule_version, r.rate_card_version, r.triggered_by, r.input_hash,
       c.calc_complexity AS complexity, c.calc_risk_level AS risk_level, c.calc_new_logo AS new_logo,
       c.calc_delivery_location AS delivery_location,
       c.scope_hours, c.build_hours, c.derived_size, c.role_tier, c.builders, c.sprints, c.build_weeks, c.total_weeks,
       c.allocated_hours AS staffed_hours, c.revenue, c.contingency_pct, c.contingency, c.revenue_with_contingency,
       c.cost, c.margin, c.margin_before_contingency, c.phases, r.warnings AS checks
  FROM full_runs f
  JOIN estimate.estimate e ON e.estimate_id = f.estimate_id
  JOIN estimate.estimate_revision v ON v.revision_id = f.revision_id
  JOIN estimate.calculation_run r ON r.run_id = f.run_id
  JOIN estimate.calculation_result c ON c.run_id = f.run_id
 WHERE f.pick = 1 AND e.status <> 'ARCHIVED';
COMMENT ON VIEW analytics.v_estimate_basis IS 'v2: one row per non-archived estimate that has a full-estimate run. No estimate or client name: analytics never list another owner''s estimate by name (TRD-INT-041, BR-V2-37).';

-- one row per line of each basis run, exactly as calculated (category = the Results bucket)
CREATE OR REPLACE VIEW analytics.v_line_fact AS
SELECT b.estimate_id, b.owner_user_id, b.created_month, b.revision_id, b.run_id,
       b.complexity, b.risk_level, b.new_logo, b.delivery_location, b.derived_size,
       la.line_id, la.line_no, la.line_kind, la.si_id, la.snap_platform, la.normalized_platform, la.snap_group,
       la.snap_template_name, la.snap_role, la.selected_complexity, la.quantity, la.library_hours, la.is_adjusted,
       la.resolved_hours AS scope_hours, la.route, la.staffed_hours, la.revenue, la.cost,
       la.category, la.category_label, la.resolution_method, la.offering_id, la.capability_id, la.gap_cluster_id, la.service_type
  FROM analytics.v_estimate_basis b
  JOIN estimate.line_allocation la ON la.run_id = b.run_id;

-- the staffing rows of each basis run
CREATE OR REPLACE VIEW analytics.v_staffing_fact AS
SELECT b.estimate_id, b.owner_user_id, b.created_month, b.run_id, b.delivery_location, b.derived_size, b.complexity,
       s.row_key, s.seq, s.role_key, s.staffing_role, s.priced_as, s.platform_scope, s.row_type, s.headcount,
       s.hours, s.bill_rate, s.revenue, s.cost_rate, s.cost
  FROM analytics.v_estimate_basis b
  JOIN estimate.staffing_row s ON s.run_id = b.run_id;

-- ---------------------------------------------------------------------------
-- grants (conditional; on a fresh cluster the roles are created by roles.sql AFTER the
-- migrations, which carries the same grants guarded — document 10 §8, proposal R-1)
-- ---------------------------------------------------------------------------
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT USAGE ON SCHEMA analytics TO estimator_app;
    GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO estimator_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON estimate.staffing_row, estimate.line_allocation TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT USAGE ON SCHEMA analytics TO estimator_readonly;
    GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO estimator_readonly;
    GRANT SELECT ON estimate.staffing_row, estimate.line_allocation TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT USAGE ON SCHEMA analytics TO estimator_superuser;
    GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO estimator_superuser;
    GRANT SELECT, INSERT, UPDATE, DELETE ON estimate.staffing_row, estimate.line_allocation TO estimator_superuser;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT USAGE ON SCHEMA analytics TO estimator_sync;
    GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO estimator_sync;
    GRANT SELECT ON estimate.staffing_row, estimate.line_allocation TO estimator_sync;
  END IF;
END $grants$;
