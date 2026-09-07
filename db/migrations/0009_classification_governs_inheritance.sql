-- 0009 — a capability classification of either kind governs inheritance (PLAN.md §15.2, S13 and S14).
--
-- mapping.scope_item_classification records the reviewed decision that an item
-- binds to nothing: SERVICE_ACTIVITY (sold as delivery work) or NO_CAPABILITY_LINK
-- (it genuinely maps to nothing). Migration 0004 taught the two derived views to
-- honour the first word and not the second. So an item classified
-- NO_CAPABILITY_LINK inside a bridged Group, with no narrowing rows of its own,
-- inherited that Group's whole approved set the moment the bridge was approved —
-- the fifteen delivery activities the prototype left unbound became the widest
-- items in the master, reached both rails, and the trace showed capability rows
-- beside a classification that said there were none.
--
-- Migration 0007 corrected the data half of that defect: the seeded rows that
-- said NO_CAPABILITY_LINK on the prototype's svc=1 evidence now say
-- SERVICE_ACTIVITY, which the views already honoured. This migration closes the
-- other half, in the views: an approved row of EITHER kind means the item
-- carries no capability and no offering, however its Group is bridged — so a
-- NO_CAPABILITY_LINK a reviewer records tomorrow, on Scope Item Maintenance or
-- through publication, is honoured exactly as the seed's rows are. Nothing else
-- changes. No GSIM row, no seed reading, no mapping row is rewritten; the
-- deployed database is corrected by the view alone. Where a classification and
-- a live bridge disagree, the new dq view says so, and the reviewer decides
-- which side is right on Scope Item Maintenance.
--
-- No DDL in handoff/database/schema.sql is edited.

CREATE OR REPLACE VIEW mapping.v_scope_item_feature AS
SELECT s.si_id, g.release_id, g.l4_key,
       CASE WHEN EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.mapping_status = 'APPROVED')
            THEN 'ITEM_SUBSET' ELSE 'GROUP_INHERITED' END AS basis
  FROM gsim.scope_item s
  JOIN mapping.group_l4_link g ON g.platform_name = s.platform_name AND g.group_name = s.group_name AND g.mapping_status = 'APPROVED'
 WHERE s.lifecycle_status = 'PUBLISHED'
   AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification k
                    WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY'
                      AND k.classification IN ('SERVICE_ACTIVITY', 'NO_CAPABILITY_LINK')
                      AND k.mapping_status = 'APPROVED')
   AND (NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.mapping_status = 'APPROVED')
        OR EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.l4_key = g.l4_key AND f.mapping_status = 'APPROVED'));

-- The platform-declared offering path (0003) reaches an item through its Platform
-- alone, so it needs the same exclusion, or a classified item would still collect
-- every offering its Platform is delivered on.
CREATE OR REPLACE VIEW mapping.v_scope_item_offering AS
SELECT d.si_id, d.release_id, d.offering_id, 'CATALOGUE_L2'::mapping.offering_basis AS mapping_basis,
       d.overlap_sub_cap_ids, d.overlap_count, d.item_l2_count, d.alignment_status, d.is_primary
  FROM mapping.v_scope_item_offering_derived d
 WHERE NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_exception e
                    WHERE e.si_id = d.si_id AND e.release_id = d.release_id AND e.offering_id = d.offering_id
                      AND e.exception_type = 'EXCLUDE' AND e.mapping_status = 'APPROVED')
UNION ALL
SELECT p.si_id, p.release_id, p.offering_id, 'CATALOGUE_L3'::mapping.offering_basis,
       ARRAY[]::text[], 0::bigint, 0::bigint, 'PLATFORM_DECLARED'::mapping.alignment_status, false
  FROM (
    SELECT DISTINCT s.si_id, b.release_id, ol.offering_id
      FROM gsim.scope_item s
      JOIN mapping.platform_l3_link b
        ON b.platform_name = s.platform_name AND b.mapping_status = 'APPROVED'
      JOIN offref.offering_l3_link ol
        ON ol.release_id = b.release_id AND ol.l3_id = b.l3_id
     WHERE s.lifecycle_status = 'PUBLISHED'
       AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification k
                        WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY'
                          AND k.classification IN ('SERVICE_ACTIVITY', 'NO_CAPABILITY_LINK')
                          AND k.mapping_status = 'APPROVED')
  ) p
 WHERE NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering_derived d
                    WHERE d.si_id = p.si_id AND d.release_id = p.release_id)
   AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_exception e
                    WHERE e.si_id = p.si_id AND e.release_id = p.release_id AND e.offering_id = p.offering_id
                      AND e.exception_type = 'EXCLUDE' AND e.mapping_status = 'APPROVED')
UNION ALL
SELECT e.si_id, e.release_id, e.offering_id, 'COMMERCIAL_EXCEPTION'::mapping.offering_basis,
       ARRAY[]::text[], 0::bigint, 0::bigint, 'COMMERCIAL_EXCEPTION'::mapping.alignment_status, false
  FROM mapping.scope_item_offering_exception e
 WHERE e.exception_type = 'INCLUDE' AND e.mapping_status = 'APPROVED'
   AND NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering_derived d
                    WHERE d.si_id = e.si_id AND d.release_id = e.release_id AND d.offering_id = e.offering_id);

-- Where a classification and a live bridge disagree. An approved classification
-- wins in the views above; this says where it is winning, and what the item
-- would carry if it were cleared — so the reviewer sees the disagreement as a
-- count on Data Quality rather than by opening one item at a time.
CREATE OR REPLACE VIEW dq.v_classification_overrides_bridge AS
SELECT s.si_id, s.platform_name, s.group_name, s.template_name,
       k.classification, k.reviewed_by AS classified_by, k.reviewed_at AS classified_at,
       array_agg(DISTINCT l4.sub_cap_id ORDER BY l4.sub_cap_id) AS would_resolve_to
  FROM gsim.scope_item s
  JOIN mapping.scope_item_classification k
    ON k.si_id = s.si_id AND k.domain = 'CAPABILITY' AND k.mapping_status = 'APPROVED'
   AND k.classification IN ('SERVICE_ACTIVITY', 'NO_CAPABILITY_LINK')
  JOIN capref.capability_release r ON r.is_current
  JOIN mapping.group_l4_link g
    ON g.platform_name = s.platform_name AND g.group_name = s.group_name
   AND g.release_id = r.release_id AND g.mapping_status = 'APPROVED'
  JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
 WHERE s.lifecycle_status = 'PUBLISHED'
   AND (NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                     WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.mapping_status = 'APPROVED')
        OR EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f
                    WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.l4_key = g.l4_key
                      AND f.mapping_status = 'APPROVED'))
 GROUP BY s.si_id, s.platform_name, s.group_name, s.template_name, k.classification, k.reviewed_by, k.reviewed_at;

COMMENT ON VIEW dq.v_classification_overrides_bridge IS
  'Published items whose approved capability classification suppresses an approved Group bridge, with the sub-capabilities the bridge would give them. The classification wins in the derived views; a reviewer decides on Scope Item Maintenance whether it should.';

-- Migrations run before db/bootstrap/roles.sql on a fresh database, so the grants
-- are conditional on the roles existing (the same guard as 0004 to 0006).
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT ON dq.v_classification_overrides_bridge TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON dq.v_classification_overrides_bridge TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON dq.v_classification_overrides_bridge TO estimator_sync;
  END IF;
END $grants$;
