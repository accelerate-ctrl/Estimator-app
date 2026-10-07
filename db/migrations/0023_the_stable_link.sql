-- 0023  The stable link: an estimate line's offering comes from the mapping of record only (PLAN.md §43, v1.33.0)
--
-- The product owner, 2026-10-07: the offering filter exists so a person can
-- build an estimate from an offering's Scope Items; it was never a declaration
-- of what the deal is sold as. Whichever rail found a Scope Item — Platform,
-- Capability or Offering — the line must carry the same offering, the same
-- offering capability and the same catalogue sub-capabilities, and the GSIM is
-- the only source of hours. The deal header (offering.estimate_deal_offering),
-- the lead offering and the "not among this deal's offerings" qualifier go out
-- of use; the tables stay (the schema of record is not changed to make code
-- easier; dropping them is a later PLAN proposal).
--
-- 1. one more resolution method, OF_RECORD: the item's primary approved offering
--    and capability. The header-dependent methods stay in the CHECK because
--    superseded revisions hold them as history.

ALTER TABLE offering.estimate_line_resolution DROP CONSTRAINT IF EXISTS estimate_line_resolution_method_check;
ALTER TABLE offering.estimate_line_resolution
  ADD CONSTRAINT estimate_line_resolution_method_check
  CHECK (method IN ('OVERRIDE','OF_RECORD','HEADER_MATCH','HEADER_ENABLING','OFF_HEADER_CAPABILITY','DELIVERY_SERVICE','NOT_PRODUCTISED','ENABLING','NEW_ROW'));
COMMENT ON TABLE offering.estimate_line_resolution IS
  'Exactly one offering decision per estimate line — offering, data-product offering and capability as separate fields, frozen with their names. Since v1.33.0 (PLAN.md §43) the answer comes from the mapping of record alone: OVERRIDE (the builder, with a reason) > OF_RECORD (the item''s primary approved offering and capability) > DELIVERY_SERVICE (its type, no offering) > NOT_PRODUCTISED (a gap, its cluster) > ENABLING (set-up, no offering) > NEW_ROW (a custom line, or no approved decision). HEADER_MATCH / HEADER_ENABLING / OFF_HEADER_CAPABILITY are history on superseded revisions. An editable revision follows the record; a superseded one never moves.';

-- 2. the sync invariant: for every library line of an EDITABLE revision, what the
--    line carries equals what the rails show for its Scope Item. Empty on a healthy
--    database; the gate checks it after the deploy-time repair, the console counts it.
CREATE OR REPLACE VIEW offering.v_line_sync_violations AS
WITH live AS (
  SELECT l.line_id, l.si_id, l.revision_id, r.estimate_id
    FROM estimate.estimate_line l
    JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
   WHERE l.line_kind = 'GSIM' AND l.si_id IS NOT NULL AND r.status IN ('DRAFT', 'CALCULATED')
), decision AS (
  SELECT m.si_id, m.status, m.offering_id, m.sub_offering_id, m.capability_id, m.gap_cluster_id, m.service_type
    FROM offering.scope_item_mapping m WHERE m.mapping_status = 'APPROVED'
)
-- a. unresolved while the decision is approved
SELECT live.line_id, live.si_id, live.revision_id, live.estimate_id,
       'line not resolved while its decision is approved'::text AS violation
  FROM live JOIN decision d ON d.si_id = live.si_id
  LEFT JOIN offering.estimate_line_resolution x ON x.line_id = live.line_id
 WHERE x.line_id IS NULL OR x.method = 'NEW_ROW'
UNION ALL
-- b. resolved to something other than the record (overrides excepted: explicit, reasoned, visible)
SELECT live.line_id, live.si_id, live.revision_id, live.estimate_id,
       'line offering differs from the mapping of record'
  FROM live JOIN decision d ON d.si_id = live.si_id
  JOIN offering.estimate_line_resolution x ON x.line_id = live.line_id
 WHERE x.method <> 'OVERRIDE' AND x.method <> 'NEW_ROW'
   AND (   (d.status = 'PRODUCTISED' AND (x.method <> 'OF_RECORD' OR x.offering_id IS DISTINCT FROM d.offering_id
                                          OR x.capability_id IS DISTINCT FROM d.capability_id OR x.sub_offering_id IS DISTINCT FROM d.sub_offering_id))
        OR (d.status = 'DELIVERY_SERVICE' AND (x.method <> 'DELIVERY_SERVICE' OR x.offering_id IS NOT NULL OR x.service_type IS DISTINCT FROM d.service_type))
        OR (d.status = 'GAP' AND (x.method <> 'NOT_PRODUCTISED' OR x.gap_cluster_id IS DISTINCT FROM d.gap_cluster_id))
        OR (d.status = 'ENABLING' AND (x.method <> 'ENABLING' OR x.offering_id IS NOT NULL)))
UNION ALL
-- c. the frozen offering attribution is not the rail's membership
SELECT live.line_id, live.si_id, live.revision_id, live.estimate_id,
       'line offering attribution differs from the offering rail'
  FROM live
 WHERE (SELECT coalesce(array_agg(a.offering_id ORDER BY a.offering_id), '{}') FROM estimate.estimate_line_offering_attribution a WHERE a.line_id = live.line_id)
    <> (SELECT coalesce(array_agg(o.offering_id ORDER BY o.offering_id), '{}') FROM offering.v_rail o WHERE o.si_id = live.si_id)
UNION ALL
-- d. the frozen sub-capabilities are not the capability rail's
SELECT live.line_id, live.si_id, live.revision_id, live.estimate_id,
       'line sub-capabilities differ from the capability catalogue'
  FROM live
 WHERE (SELECT coalesce(array_agg(DISTINCT a.sub_cap_id ORDER BY a.sub_cap_id), '{}') FROM estimate.estimate_line_capability_attribution a WHERE a.line_id = live.line_id)
    <> (SELECT coalesce(array_agg(DISTINCT c.sub_cap_id ORDER BY c.sub_cap_id), '{}')
          FROM mapping.v_scope_item_capability c JOIN capref.capability_release rel ON rel.release_id = c.release_id AND rel.is_current
         WHERE c.si_id = live.si_id);
COMMENT ON VIEW offering.v_line_sync_violations IS
  'PLAN.md §43: every library line of an editable revision carries exactly what the rails show for its Scope Item — the offering of record, the offering rail''s membership, the capability catalogue''s sub-capabilities. Must be empty; the gate checks it after the repair, the console counts it.';

-- 3. hours: the GSIM is the only source. A line''s three library hours are its
--    Scope Item''s; an Administrator''s edit refreshes editable lines by default
--    (0018) and may be declined with a reason, so this is a worklist, not a gate.
CREATE OR REPLACE VIEW dq.v_lines_behind_the_master AS
SELECT l.line_id, l.si_id, l.revision_id, r.estimate_id,
       l.snap_level_1_hours, l.snap_level_2_hours, l.snap_level_3_hours,
       s.level_1_hours, s.level_2_hours, s.level_3_hours
  FROM estimate.estimate_line l
  JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
  JOIN gsim.scope_item s ON s.si_id = l.si_id
 WHERE l.line_kind = 'GSIM' AND r.status IN ('DRAFT', 'CALCULATED')
   AND (l.snap_level_1_hours IS DISTINCT FROM s.level_1_hours
     OR l.snap_level_2_hours IS DISTINCT FROM s.level_2_hours
     OR l.snap_level_3_hours IS DISTINCT FROM s.level_3_hours);
COMMENT ON VIEW dq.v_lines_behind_the_master IS
  'PLAN.md §43: a library line in an editable revision whose three library hours are not its Scope Item''s current hours — an Administrator''s edit that was not propagated. Worklist; hours come from the GSIM only.';

-- 4. the console counts it (offering.v_overview re-stated from 0019, one column appended)
CREATE OR REPLACE VIEW offering.v_overview AS
SELECT
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status IN ('PROPOSED','IN_REVIEW'))                      AS offering_links_pending,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED' AND reviewed_by = 'autolink')         AS offering_links_unconfirmed,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED' AND NOT capability_confirmed)         AS offering_capabilities_to_confirm,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED')                                     AS offering_links_approved,
  (SELECT count(*) FROM offering.v_dq_items_without_decision)                                                               AS items_without_offering_link,
  (SELECT count(DISTINCT ruling_id) FROM offering.scope_item_mapping WHERE decision_status = 'PENDING_RULING')              AS offering_rulings_pending,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE decision_status = 'PENDING_RULING')                              AS offering_rows_pending_ruling,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE status = 'DELIVERY_SERVICE')                                     AS offering_links_delivery_service,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED' AND reviewed_by = 'autolink')         AS offering_links_auto_unconfirmed,
  (SELECT count(*) FROM offering.scope_item_link WHERE NOT is_primary AND mapping_status = 'PROPOSED' AND origin = 'AUTOLINK') AS offering_companion_proposals_pending,
  (SELECT count(*) FROM offering.reference_change WHERE status = 'PENDING')                                                 AS offering_reference_changes_pending,
  (SELECT count(*) FROM offering.v_not_estimable)                                                                           AS offering_targets_not_estimable,
  (SELECT count(*) FROM offering.v_delivery_service_disagreement)                                                           AS offering_delivery_service_disagreements,
  (SELECT count(*) FROM offering.v_relationship_violations)                                                                 AS offering_relationship_violations,
  (SELECT count(*) FROM offering.v_integrity_violations)                                                                    AS offering_integrity_violations,
  (SELECT count(*) FROM offering.v_dq_catalogue_to_align)                                                                   AS offering_catalogue_to_align,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE status = 'GAP' AND mapping_status <> 'REJECTED')                   AS offering_gap_items,
  (SELECT coalesce(sum(estimate_lines), 0) FROM offering.v_gap_register)                                                    AS offering_gap_estimate_lines,
  (SELECT count(*) FROM offering.v_catalogue_offering_coverage WHERE NOT is_contracted)                                      AS offering_catalogue_offerings_uncontracted,
  (SELECT count(*) FROM offering.v_line_sync_violations)                                                                    AS offering_line_sync_violations;

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT ON offering.v_line_sync_violations, dq.v_lines_behind_the_master TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON offering.v_line_sync_violations, dq.v_lines_behind_the_master TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON offering.v_line_sync_violations, dq.v_lines_behind_the_master TO estimator_sync;
  END IF;
END $$;
