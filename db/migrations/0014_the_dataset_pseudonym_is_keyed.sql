-- 0014 — the dataset's owner pseudonym stops being reversible (PLAN.md §25).
--
-- insight.v_training_line published owner_hash as
--   encode(sha256(convert_to(e.owner_user_id,'UTF8')),'hex')
-- an UNSALTED, UNKEYED SHA-256 of a @zennify.com address — over a domain that
-- is small, fixed and fully enumerable, because it is the staff list sitting in
-- auth.app_user. One query reverses the whole table:
--
--   SELECT user_id, encode(sha256(convert_to(user_id,'UTF8')),'hex') FROM auth.app_user
--
-- and the export also carries estimate_id, line_id and revision_created_at, so
-- individual estimates are re-identifiable once the owner is. Meanwhile
-- insight.dataset_snapshot.pseudonymised was recorded as true, and TRD-INT-041
-- was taken to be satisfied. It was not.
--
-- The fix is a keyed hash with a per-deployment pepper held in Secret Manager,
-- passed to the session as estimator.dataset_pepper by the job that reads the
-- view (backend/app/jobs/dataset_snapshot.py).
--
-- IT FAILS VISIBLY RATHER THAN QUIETLY. current_setting(..., true) returns NULL
-- when the pepper is not set, hmac(NULL) is NULL, and owner_hash comes out NULL
-- — an obviously empty column — instead of falling back to the reversible
-- digest, which nobody would notice. The job refuses to run without the pepper,
-- so the NULL is a backstop and not the normal path.
--
-- THE nullif IS NOT DECORATION. An unset custom GUC reads as NULL, but one that
-- has been SET and then RESET reads as the EMPTY STRING — and hmac(x, '',
-- 'sha256') is a perfectly good hash with a key everybody knows, which is the
-- reversible digest back again under another name. nullif collapses the two
-- cases so both produce NULL.
--
-- The pepper must be STABLE for a deployment: change it and snapshots taken
-- before and after cannot be joined on owner. Terraform creates it once and
-- keeps it, exactly as it does the download secret.
--
-- handoff/database/schema.sql is NOT edited. The view is replaced whole, and
-- its column list and order are unchanged, so CREATE OR REPLACE is enough and
-- this migration is re-runnable.

-- hmac() lives here. Available on Cloud SQL for PostgreSQL and in CI; the gate
-- runs as the database owner, which may create it.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE OR REPLACE VIEW insight.v_training_line AS
SELECT l.line_id, r.revision_id, e.estimate_id, r.revision_no, r.status AS revision_status,
       -- Keyed, not a bare digest. See the migration header.
       encode(hmac(e.owner_user_id, nullif(current_setting('estimator.dataset_pepper', true), ''), 'sha256'), 'hex') AS owner_hash,
       e.client_name IS NOT NULL AS has_client, r.created_at AS revision_created_at,
       l.line_kind, l.si_id, l.snap_platform, l.snap_group, l.snap_template_name, l.snap_role, l.snap_estimating_factor,
       l.snap_level_1_hours, l.snap_level_2_hours, l.snap_level_3_hours,
       l.selected_complexity, l.quantity, l.adjusted_hours, (l.adjusted_hours IS NOT NULL) AS overridden, l.adjustment_reason IS NOT NULL AS has_reason,
       estimate.line_resolved_hours(l) AS resolved_hours,
       r.overall_complexity, r.overall_size, r.risk_level, r.new_logo, r.delivery_location,
       r.capability_release_id, r.rule_version,
       (SELECT array_agg(DISTINCT a.sub_cap_id) FROM estimate.estimate_line_capability_attribution a WHERE a.line_id = l.line_id) AS sub_cap_ids,
       (SELECT array_agg(DISTINCT a.offering_id) FROM estimate.estimate_line_offering_attribution a WHERE a.line_id = l.line_id) AS offering_ids,
       (SELECT count(*) FROM estimate.estimate_line x WHERE x.revision_id = r.revision_id) AS lines_in_revision,
       o.outcome, o.delivered_hours
  FROM estimate.estimate_line l
  JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
  JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
  LEFT JOIN insight.estimate_outcome o ON o.estimate_id = e.estimate_id;
