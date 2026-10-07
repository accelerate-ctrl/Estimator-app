-- 0019  The offering mapping is the mapping of record (PLAN.md §37, v1.30.0)
--
-- The product owner, 2026-10-07: the established offering mapping is the most accurate
-- statement of what is being built and under which productised offering it is sold; the
-- capability mapping was meant to be aligned to it, and the capability catalogue's
-- description of client needs (an older naming convention) is adjusted later. So the
-- traceability the estimator carries is Scope Item → offering capability / data product →
-- productised offering, and the catalogue's own derivation (mapping.v_scope_item_offering)
-- is no longer presented as a competing claim about the offering: where it reaches a
-- different offering, that is the catalogue's bridge to align, a worklist for the
-- catalogue steward; where no productised offering covers an item, that is a gap — an IP
-- signal, never a discrepancy in the quote.
--
-- Additive to schema offering only (the isolation gate: 0 changed / 0 added / 0 removed
-- outside it). 0016 is deployed and in the ledger, so its views are replaced here rather
-- than edited. mapping.v_scope_item_offering is read, never written.

-- S70  the verdict: the catalogue aligned, to align, or unmapped; a gap is a gap
-- ---------------------------------------------------------------------------
DROP VIEW IF EXISTS offering.v_overview;
DROP VIEW IF EXISTS offering.v_dq_contradicts_catalogue;
DROP VIEW IF EXISTS offering.v_gap_register;

CREATE OR REPLACE VIEW offering.v_rail_agreement AS
WITH derived AS (
  -- the sub-capability matrix (CATALOGUE_L2) and an approved commercial exception are evidence
  -- about what the item builds; a PLATFORM_DECLARED row says only that the offering uses the
  -- item's Platform and is kept apart, never a reason to call a decision contested
  SELECT d.si_id,
         array_agg(DISTINCT d.offering_id ORDER BY d.offering_id) FILTER (WHERE d.mapping_basis <> 'CATALOGUE_L3') AS catalogue_reaches,
         array_agg(DISTINCT d.offering_id ORDER BY d.offering_id) FILTER (WHERE d.mapping_basis = 'CATALOGUE_L3') AS catalogue_platform_declared,
         (array_agg(d.offering_id ORDER BY d.is_primary DESC, d.overlap_count DESC, d.offering_id) FILTER (WHERE d.mapping_basis <> 'CATALOGUE_L3'))[1] AS catalogue_first,
         bool_or(d.is_primary AND d.alignment_status = 'MULTIPLE_CANDIDATES') AS catalogue_first_is_tie_break
    FROM mapping.v_scope_item_offering d
    JOIN capref.capability_release r ON r.release_id = d.release_id AND r.is_current
   GROUP BY d.si_id
), caps AS (
  SELECT c.si_id, count(DISTINCT c.sub_cap_id) AS sub_capabilities, count(DISTINCT c.l3_id) AS l3_platforms
    FROM mapping.v_scope_item_capability c
    JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current
   GROUP BY c.si_id
), base AS (
  SELECT s.si_id, s.platform_name, s.group_name, s.template_name,
         m.status AS link_status, m.mapping_status, m.offering_id, m.sub_offering_id AS data_product_offering_id,
         m.capability_id, m.gap_cluster_id, m.service_type,
         x.catalogue_offering_id,
         coalesce(d.catalogue_reaches, ARRAY[]::text[]) AS catalogue_reaches,
         coalesce(d.catalogue_platform_declared, ARRAY[]::text[]) AS catalogue_platform_declared,
         d.catalogue_first, coalesce(d.catalogue_first_is_tie_break, false) AS catalogue_first_is_tie_break,
         (SELECT array_agg(c ORDER BY c) FROM unnest(coalesce(d.catalogue_reaches, ARRAY[]::text[])) c
           WHERE EXISTS (SELECT 1 FROM offering.offering_catalogue_crosswalk k WHERE k.catalogue_offering_id = c)) AS catalogue_reaches_contracted,
         (SELECT array_agg(c ORDER BY c) FROM unnest(coalesce(d.catalogue_reaches, ARRAY[]::text[])) c
           WHERE NOT EXISTS (SELECT 1 FROM offering.offering_catalogue_crosswalk k WHERE k.catalogue_offering_id = c)) AS catalogue_reaches_uncontracted,
         coalesce(cp.sub_capabilities, 0) AS sub_capabilities, coalesce(cp.l3_platforms, 0) AS l3_platforms,
         (SELECT k.classification FROM mapping.scope_item_classification k
           WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY' AND k.mapping_status = 'APPROVED') AS capability_classification
    FROM gsim.scope_item s
    LEFT JOIN offering.scope_item_mapping m ON m.si_id = s.si_id
    LEFT JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = m.offering_id
    LEFT JOIN derived d ON d.si_id = s.si_id
    LEFT JOIN caps cp ON cp.si_id = s.si_id
   WHERE s.lifecycle_status = 'PUBLISHED'
)
SELECT b.*,
       (b.sub_capabilities > 0) AS capability_reached,
       CASE
         WHEN b.link_status IS NULL                                                   THEN 'NO_DECISION'
         WHEN b.link_status IN ('ENABLING', 'DELIVERY_SERVICE')                       THEN 'NOT_APPLICABLE'
         WHEN b.link_status = 'GAP'                                                   THEN 'GAP'
         WHEN b.link_status = 'PRODUCTISED' AND b.catalogue_offering_id = ANY(b.catalogue_reaches) THEN 'ALIGNED'
         WHEN b.link_status = 'PRODUCTISED' AND cardinality(b.catalogue_reaches) = 0  THEN 'CATALOGUE_UNMAPPED'
         WHEN b.link_status = 'PRODUCTISED'                                           THEN 'CATALOGUE_TO_ALIGN'
       END AS verdict
  FROM base b;
COMMENT ON VIEW offering.v_rail_agreement IS 'One row per published Scope Item: the reviewed offering decision (the mapping of record) beside what the catalogue''s own derivation reaches, with a verdict: ALIGNED (the catalogue reaches the offering of record), CATALOGUE_TO_ALIGN (it reaches other offerings: the catalogue bridge is the one to adjust), CATALOGUE_UNMAPPED (it reaches none), GAP (no productised offering covers the item: an IP signal), NOT_APPLICABLE (enabling, delivery service), NO_DECISION. The catalogue is read, never written (PLAN.md §37, DEVIATIONS D-29.11).';

-- the catalogue steward's worklist for the later adjustment of the capability catalogue: the
-- approved productised decisions whose catalogue bridges do not yet reach the offering of record
CREATE VIEW offering.v_dq_catalogue_to_align AS
SELECT a.si_id, a.platform_name, a.group_name, a.template_name, a.offering_id, a.capability_id, a.catalogue_offering_id,
       a.catalogue_reaches, a.catalogue_platform_declared, a.sub_capabilities, a.verdict
  FROM offering.v_rail_agreement a
 WHERE a.mapping_status = 'APPROVED' AND a.verdict IN ('CATALOGUE_TO_ALIGN', 'CATALOGUE_UNMAPPED');
COMMENT ON VIEW offering.v_dq_catalogue_to_align IS 'Approved productised decisions whose capability-catalogue bridges reach a different catalogue offering (CATALOGUE_TO_ALIGN) or none (CATALOGUE_UNMAPPED). The offering decision is the mapping of record; these are the catalogue side''s bridges to adjust (PLAN.md §37). Read from mapping.v_scope_item_offering, never written.';

-- S71  the gap register: what the team builds that no productised offering covers — the IP signal
-- ---------------------------------------------------------------------------
CREATE VIEW offering.v_gap_register AS
WITH items AS (
  SELECT a.gap_cluster_id,
         count(*) AS item_count,
         array_agg(a.si_id ORDER BY a.si_id) AS si_ids,
         (SELECT array_agg(DISTINCT c ORDER BY c) FROM offering.v_rail_agreement a2, unnest(a2.catalogue_reaches) c
           WHERE a2.gap_cluster_id = a.gap_cluster_id AND a2.link_status = 'GAP' AND a2.mapping_status <> 'REJECTED') AS catalogue_reaches
    FROM offering.v_rail_agreement a
   WHERE a.link_status = 'GAP' AND a.mapping_status <> 'REJECTED'
   GROUP BY a.gap_cluster_id
), lines AS (
  SELECT r.gap_cluster_id,
         count(DISTINCT v.estimate_id) AS estimates,
         count(*) AS estimate_lines,
         coalesce(sum(coalesce(l.resolved_hours, estimate.line_resolved_hours(l))), 0) AS estimate_hours   -- what the line says now, as the revision screen prints it
    FROM offering.estimate_line_resolution r
    JOIN estimate.estimate_line l ON l.line_id = r.line_id
    JOIN estimate.estimate_revision v ON v.revision_id = l.revision_id AND v.status <> 'SUPERSEDED'
   WHERE r.method = 'NOT_PRODUCTISED'
   GROUP BY r.gap_cluster_id
)
SELECT g.gap_cluster_id, g.candidate_offering, g.finding, g.is_active, g.retired_version, g.source_version,
       coalesce(i.item_count, 0) AS item_count, coalesce(i.si_ids, ARRAY[]::text[]) AS si_ids,
       coalesce(i.catalogue_reaches, ARRAY[]::text[]) AS catalogue_reaches,
       (SELECT p.offering_id FROM offref.productised_offering p
          JOIN capref.capability_release r ON r.release_id = p.release_id AND r.is_current
         WHERE lower(p.offering_name) = lower(g.candidate_offering)
            OR EXISTS (SELECT 1 FROM offref.offering_alias al
                        WHERE al.release_id = p.release_id AND al.offering_id = p.offering_id
                          AND lower(al.alias_name) = lower(g.candidate_offering))
         ORDER BY p.offering_id LIMIT 1) AS catalogue_offering_named_alike,
       coalesce(e.estimates, 0) AS estimates, coalesce(e.estimate_lines, 0) AS estimate_lines,
       coalesce(e.estimate_hours, 0) AS estimate_hours
  FROM offering.gap_cluster g
  LEFT JOIN items i ON i.gap_cluster_id = g.gap_cluster_id
  LEFT JOIN lines e ON e.gap_cluster_id = g.gap_cluster_id;
COMMENT ON VIEW offering.v_gap_register IS 'Every gap cluster: the items decided to it, the estimate lines (live revisions) and hours resolved to it, what the catalogue reaches for those items (for the catalogue steward), and a name-equality hint when the candidate offering is already a catalogue offering. What the team builds that no productised offering covers — the IP signal (PLAN.md §37).';

-- S72  the overview
-- ---------------------------------------------------------------------------
CREATE VIEW offering.v_overview AS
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
  (SELECT count(*) FROM offering.v_catalogue_offering_coverage WHERE NOT is_contracted)                                      AS offering_catalogue_offerings_uncontracted;
COMMENT ON VIEW offering.v_overview IS 'The offering layer''s counts for the Admin Console overview, merged by the API with mapping.v_console_overview (which the offering layer never touches).';

-- S73  grants (conditional on the roles existing; roles.sql re-asserts the same on every deploy)
-- ---------------------------------------------------------------------------
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT ON offering.v_rail_agreement, offering.v_dq_catalogue_to_align, offering.v_gap_register, offering.v_overview TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON offering.v_rail_agreement, offering.v_dq_catalogue_to_align, offering.v_gap_register, offering.v_overview TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON offering.v_rail_agreement, offering.v_dq_catalogue_to_align, offering.v_gap_register, offering.v_overview TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT ON offering.v_rail_agreement, offering.v_dq_catalogue_to_align, offering.v_gap_register, offering.v_overview TO estimator_superuser;
  END IF;
END $grants$;
