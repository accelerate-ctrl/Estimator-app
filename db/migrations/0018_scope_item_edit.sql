-- 0018 — editing a published Scope Item, and how far it reaches (PLAN.md §31.4, S40–S41).
--
-- WHY. The master is governed, so a correction to a published item — a
-- description that misleads, hours the business has re-based, a Template name
-- with a typo — needs a place to be made by an Administrator, with a reason,
-- recorded once: who changed what, from what to what, and how far it reached.
--
-- WHAT. govern.scope_item_edit is that record. Each row is one edit: the
-- before and after values of the changed fields, the reason, and the counts
-- of estimate lines refreshed, revisions touched and frozen lines left as
-- they were. It is written once and never rewritten (the scope_item_deletion
-- pattern: roles.sql revokes UPDATE and DELETE from the application role).
--
-- insight.estimate_event gains LINE_REFRESHED_FROM_LIBRARY: when an edit
-- refreshes the snapshot of a line in a DRAFT or CALCULATED revision, the
-- collective store records that the line moved because the library did and
-- an Administrator said so — not because the builder changed it, and not by
-- drift. This is the first alteration of a schema.sql CHECK by migration
-- (D-C3); it adds a value and removes none.
--
-- WHAT IS NOT TOUCHED. The rule "estimate lines are never re-read from the
-- GSIM" stands: no screen and no calculation reads a line from the master.
-- The refresh is an explicit, audited WRITE into revisions still being built;
-- a SUBMITTED, APPROVED, SUPERSEDED or REJECTED revision is never written.
-- gsim.scope_item gains no column. The edit recomputes source_row_hash the
-- way publish_candidate() computes it and leaves source_snapshot_id alone:
-- the row's lineage to the load that created it is kept.

-- ---------------------------------------------------------------------------
-- S40  the record of an edit
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS govern.scope_item_edit (
  edit_id              bigserial PRIMARY KEY,
  si_id                text NOT NULL REFERENCES gsim.scope_item(si_id),
  before               jsonb NOT NULL,
  after                jsonb NOT NULL,
  changed_fields       text[] NOT NULL CHECK (cardinality(changed_fields) > 0),
  reason               text NOT NULL CHECK (length(btrim(reason)) > 0),
  lines_refreshed      integer NOT NULL DEFAULT 0,
  revisions_refreshed  integer NOT NULL DEFAULT 0,
  lines_frozen_kept    integer NOT NULL DEFAULT 0,
  edited_by            text NOT NULL,
  edited_at            timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS scope_item_edit_si_idx ON govern.scope_item_edit (si_id, edited_at DESC);
COMMENT ON TABLE govern.scope_item_edit IS
  'One row per edit of a published Scope Item by an Administrator: the changed fields before and after, the reason, and how far the refresh reached (lines in editable revisions refreshed; lines in frozen revisions kept). Written once; never updated or deleted by the application.';
COMMENT ON COLUMN govern.scope_item_edit.lines_frozen_kept IS
  'Lines pointing at the item whose revision was SUBMITTED, APPROVED, SUPERSEDED or REJECTED at the time of the edit: not touched, by rule.';

-- ---------------------------------------------------------------------------
-- S41  the insight journal knows a refreshed line from a drifted one
-- ---------------------------------------------------------------------------
DO $$
DECLARE v_name text; v_def text;
BEGIN
  SELECT conname, pg_get_constraintdef(oid) INTO v_name, v_def FROM pg_constraint
   WHERE conrelid = 'insight.estimate_event'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%event_type%';
  IF v_name IS NOT NULL AND v_def NOT LIKE '%LINE_REFRESHED_FROM_LIBRARY%' THEN
    EXECUTE format('ALTER TABLE insight.estimate_event DROP CONSTRAINT %I', v_name);
    ALTER TABLE insight.estimate_event ADD CONSTRAINT estimate_event_event_type_check
      CHECK (event_type IN ('ESTIMATE_CREATED','REVISION_CREATED','LINE_ADDED','LINE_TIER_CHANGED','LINE_QTY_CHANGED',
                            'LINE_OVERRIDDEN','LINE_REMOVED','SETTINGS_CHANGED','CALCULATED','SUBMITTED','APPROVED','ARCHIVED','OUTCOME_RECORDED',
                            'LINE_REFRESHED_FROM_LIBRARY'));
  END IF;
END $$;
COMMENT ON COLUMN insight.estimate_event.event_type IS
  'The journal''s vocabulary. LINE_REFRESHED_FROM_LIBRARY (0018): the line''s snapshot was rewritten from the master by an Administrator''s audited edit; before_value/after_value carry the changed snapshot fields and the edit_id.';

-- ---------------------------------------------------------------------------
-- grants (conditional on the roles existing; migrations run before roles.sql on a fresh database)
-- ---------------------------------------------------------------------------
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT ON govern.scope_item_edit TO estimator_app;
    GRANT USAGE, SELECT ON SEQUENCE govern.scope_item_edit_edit_id_seq TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON govern.scope_item_edit TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON govern.scope_item_edit TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT, INSERT ON govern.scope_item_edit TO estimator_superuser;
    GRANT USAGE, SELECT ON SEQUENCE govern.scope_item_edit_edit_id_seq TO estimator_superuser;
  END IF;
END $grants$;

-- ---------------------------------------------------------------------------
-- performance: dq.v_offering_link_contradicts_catalogue computed the catalogue
-- derivation once per decision row (a correlated anti-join and a correlated
-- array_agg over mapping.v_scope_item_offering), which the planner nested at
-- 11 s for a 50-row page once the estimates filled in. The derivation is now
-- taken once, as a materialised CTE, and joined; same rows, same columns.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW dq.v_offering_link_contradicts_catalogue AS
WITH derived AS MATERIALIZED (
  SELECT d.si_id, array_agg(DISTINCT d.offering_id ORDER BY d.offering_id) AS offering_ids
    FROM mapping.v_scope_item_offering d
    JOIN capref.capability_release r ON r.release_id = d.release_id AND r.is_current
   GROUP BY d.si_id
)
SELECT l.si_id, s.platform_name, s.group_name, s.template_name, l.gtm_offering_id, o.catalogue_offering_id,
       d.offering_ids AS catalogue_reaches
  FROM mapping.scope_item_offering_link l
  JOIN gsim.scope_item s ON s.si_id = l.si_id AND s.lifecycle_status = 'PUBLISHED'
  JOIN offref.gtm_offering o ON o.gtm_offering_id = l.gtm_offering_id
  LEFT JOIN derived d ON d.si_id = l.si_id
 WHERE l.mapping_status = 'APPROVED' AND l.link_status = 'PRODUCTISED'
   AND o.catalogue_offering_id IS NOT NULL
   AND NOT (o.catalogue_offering_id = ANY(coalesce(d.offering_ids, ARRAY[]::text[])));
COMMENT ON VIEW dq.v_offering_link_contradicts_catalogue IS
  'Approved productised decisions whose offering the catalogue''s sub-capability derivation does not reach for the item. The decision stands; this is the evidence an SME may want to look at.';
