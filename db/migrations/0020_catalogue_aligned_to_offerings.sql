-- 0020  The catalogue aligned to the productised offerings, evaluated per Scope Item (PLAN.md §38, v1.31.0)
--
-- The product owner, 2026-10-07: align the catalogue to the productised offerings and
-- evaluate the accuracy of the alignment per defined Scope Item — for this SI_ID, which
-- offerings does it offer and which sub-capabilities does it address.
--
-- Two things are measured for every published item, and only one of them is changed:
--
--   the OFFERING REACH  whether the catalogue's own derivation (mapping.v_scope_item_offering)
--                       reaches every offering of record (the approved DELIVERS links of
--                       offering.scope_item_link, through the crosswalk to the catalogue twin).
--                       Where the sub-capability matrix does not reach a twin, the schema of
--                       record's own lever aligns it: an APPROVED INCLUDE row in
--                       mapping.scope_item_offering_exception ("the only way commercial
--                       membership can deviate from the catalogue derivation", backend schema
--                       §mapping), written by the alignment endpoint under the reviewer's name
--                       with the offering of record as the rationale. MATRIX / EXCEPTION / NONE.
--
--   the SUB-CAPABILITY ACCURACY  whether the sub-capabilities the item addresses on the
--                       capability rail (mapping.v_scope_item_capability, through the reviewed
--                       Platform and Group bridges) are ones the offering's catalogue matrix
--                       (offref.offering_l2_link) lists for the twin. SUPPORTED / PARTIAL /
--                       UNSUPPORTED / NO_SUB_CAPABILITY. This is the measure of accuracy, and it
--                       is never changed by the alignment: the bridges and the matrix are the
--                       catalogue's, adjusted later by its steward from this worklist.
--
-- Views only, schema offering only (the isolation gate: 0 changed / 0 added / 0 removed
-- outside it). The exception table, the bridges and the matrix are read here, never written.

-- S73  the alignment per Scope Item
-- ---------------------------------------------------------------------------
CREATE VIEW offering.v_scope_item_alignment AS
WITH rel AS (
  SELECT release_id FROM capref.capability_release WHERE is_current
), delivers AS (
  -- every offering the item is approved to DELIVER, once, however many of its capabilities the item builds
  SELECT l.si_id, l.offering_id, bool_or(l.is_primary) AS is_primary
    FROM offering.v_membership l
   WHERE l.link_type = 'DELIVERS'
   GROUP BY l.si_id, l.offering_id
), of_record AS (
  -- primary first, with the catalogue twins
  SELECT d.si_id,
         array_agg(d.offering_id ORDER BY d.is_primary DESC, d.offering_id) AS offerings_of_record,
         array_agg(DISTINCT x.catalogue_offering_id ORDER BY x.catalogue_offering_id) FILTER (WHERE x.catalogue_offering_id IS NOT NULL) AS catalogue_twins
    FROM delivers d
    LEFT JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = d.offering_id
   GROUP BY d.si_id
), caps AS (
  SELECT c.si_id,
         array_agg(DISTINCT c.sub_cap_id ORDER BY c.sub_cap_id) AS sub_cap_ids,
         array_agg(DISTINCT (c.sub_cap_id || ' ' || c.sub_cap_name) ORDER BY (c.sub_cap_id || ' ' || c.sub_cap_name)) AS sub_cap_names
    FROM mapping.v_scope_item_capability c
    JOIN rel ON rel.release_id = c.release_id
   GROUP BY c.si_id
), derived AS (
  SELECT d.si_id,
         array_agg(DISTINCT d.offering_id ORDER BY d.offering_id) FILTER (WHERE d.mapping_basis = 'CATALOGUE_L2')         AS matrix_reaches,
         array_agg(DISTINCT d.offering_id ORDER BY d.offering_id) FILTER (WHERE d.mapping_basis = 'COMMERCIAL_EXCEPTION') AS exception_reaches
    FROM mapping.v_scope_item_offering d
    JOIN rel ON rel.release_id = d.release_id
   GROUP BY d.si_id
), base AS (
  SELECT s.si_id, s.platform_name, s.group_name, s.template_name,
         m.status AS link_status, m.mapping_status, m.offering_id, m.sub_offering_id AS data_product_offering_id, m.capability_id,
         coalesce(o.offerings_of_record, ARRAY[]::text[]) AS offerings_of_record,
         coalesce(o.catalogue_twins, ARRAY[]::text[])     AS catalogue_twins,
         coalesce(c.sub_cap_ids, ARRAY[]::text[])         AS sub_cap_ids,
         coalesce(c.sub_cap_names, ARRAY[]::text[])       AS sub_cap_names,
         coalesce(d.matrix_reaches, ARRAY[]::text[])      AS matrix_reaches,
         coalesce(d.exception_reaches, ARRAY[]::text[])   AS exception_reaches
    FROM gsim.scope_item s
    LEFT JOIN offering.scope_item_mapping m ON m.si_id = s.si_id
    LEFT JOIN of_record o ON o.si_id = s.si_id
    LEFT JOIN caps c ON c.si_id = s.si_id
    LEFT JOIN derived d ON d.si_id = s.si_id
   WHERE s.lifecycle_status = 'PUBLISHED'
), measured AS (
  SELECT b.*,
         (SELECT coalesce(array_agg(t ORDER BY t), ARRAY[]::text[]) FROM unnest(b.catalogue_twins) t WHERE t = ANY(b.matrix_reaches))                                               AS twins_reached_by_matrix,
         (SELECT coalesce(array_agg(t ORDER BY t), ARRAY[]::text[]) FROM unnest(b.catalogue_twins) t WHERE NOT t = ANY(b.matrix_reaches) AND t = ANY(b.exception_reaches))         AS twins_reached_by_exception,
         (SELECT coalesce(array_agg(t ORDER BY t), ARRAY[]::text[]) FROM unnest(b.catalogue_twins) t WHERE NOT t = ANY(b.matrix_reaches) AND NOT t = ANY(b.exception_reaches))     AS twins_unreached,
         -- the sub-capabilities the item addresses that some offering of record's catalogue matrix lists, and the ones none does
         (SELECT coalesce(array_agg(sc ORDER BY sc), ARRAY[]::text[]) FROM unnest(b.sub_cap_ids) sc
           WHERE EXISTS (SELECT 1 FROM offref.offering_l2_link ol JOIN rel ON rel.release_id = ol.release_id
                          WHERE ol.sub_cap_id = sc AND ol.source_status = 'Active' AND ol.offering_id = ANY(b.catalogue_twins)))                                                   AS sub_caps_in_matrix,
         (SELECT coalesce(array_agg(sc ORDER BY sc), ARRAY[]::text[]) FROM unnest(b.sub_cap_ids) sc
           WHERE NOT EXISTS (SELECT 1 FROM offref.offering_l2_link ol JOIN rel ON rel.release_id = ol.release_id
                              WHERE ol.sub_cap_id = sc AND ol.source_status = 'Active' AND ol.offering_id = ANY(b.catalogue_twins)))                                               AS sub_caps_outside_matrix
    FROM base b
)
SELECT m.si_id, m.platform_name, m.group_name, m.template_name,
       m.link_status, m.mapping_status, m.offering_id, m.data_product_offering_id, m.capability_id,
       m.offerings_of_record, m.catalogue_twins,
       m.sub_cap_ids, m.sub_cap_names, cardinality(m.sub_cap_ids) AS sub_capabilities,
       m.matrix_reaches, m.exception_reaches,
       m.twins_reached_by_matrix, m.twins_reached_by_exception, m.twins_unreached,
       m.sub_caps_in_matrix, m.sub_caps_outside_matrix,
       (m.link_status = 'PRODUCTISED' AND m.mapping_status = 'APPROVED') AS is_of_record,
       CASE
         WHEN NOT (m.link_status = 'PRODUCTISED' AND m.mapping_status = 'APPROVED') THEN NULL
         WHEN cardinality(m.catalogue_twins) = 0                                    THEN 'NONE'        -- an offering with no catalogue twin cannot be reached
         WHEN cardinality(m.twins_unreached) > 0                                    THEN 'NONE'
         WHEN cardinality(m.twins_reached_by_exception) > 0                         THEN 'EXCEPTION'
         ELSE                                                                            'MATRIX'
       END AS offering_reach,
       CASE
         WHEN NOT (m.link_status = 'PRODUCTISED' AND m.mapping_status = 'APPROVED') THEN 'NOT_APPLICABLE'
         WHEN cardinality(m.sub_cap_ids) = 0                                        THEN 'NO_SUB_CAPABILITY'
         WHEN cardinality(m.sub_caps_outside_matrix) = 0                            THEN 'SUPPORTED'
         WHEN cardinality(m.sub_caps_in_matrix) > 0                                 THEN 'PARTIAL'
         ELSE                                                                            'UNSUPPORTED'
       END AS accuracy
  FROM measured m;
COMMENT ON VIEW offering.v_scope_item_alignment IS 'One row per published Scope Item: the offerings of record it delivers (approved DELIVERS links, primary first) and their catalogue twins; the sub-capabilities it addresses on the capability rail; whether the catalogue''s own derivation reaches every twin (offering_reach MATRIX / EXCEPTION / NONE — an approved INCLUDE exception is how the catalogue is aligned to the offering of record); and whether the sub-capabilities it addresses are ones the twins'' catalogue matrix lists (accuracy SUPPORTED / PARTIAL / UNSUPPORTED / NO_SUB_CAPABILITY — the catalogue steward''s measure, never changed by the alignment). PLAN.md §38.';

-- S74  the accuracy per offering of record
-- ---------------------------------------------------------------------------
CREATE VIEW offering.v_alignment_summary AS
WITH per AS MATERIALIZED (
  -- one pass over the item view: each item of record once per offering it delivers
  SELECT a.si_id, a.accuracy, a.offering_reach, a.sub_caps_outside_matrix, o.offering_id
    FROM offering.v_scope_item_alignment a, unnest(a.offerings_of_record) AS o(offering_id)
   WHERE a.is_of_record
)
SELECT o.offering_id, o.offering_name, x.catalogue_offering_id,
       count(p.si_id)                                                        AS items,
       count(*) FILTER (WHERE p.accuracy = 'SUPPORTED')                      AS supported,
       count(*) FILTER (WHERE p.accuracy = 'PARTIAL')                        AS partial,
       count(*) FILTER (WHERE p.accuracy = 'UNSUPPORTED')                    AS unsupported,
       count(*) FILTER (WHERE p.accuracy = 'NO_SUB_CAPABILITY')              AS no_sub_capability,
       count(*) FILTER (WHERE p.offering_reach = 'MATRIX')                   AS reached_by_matrix,
       count(*) FILTER (WHERE p.offering_reach = 'EXCEPTION')                AS reached_by_exception,
       count(*) FILTER (WHERE p.offering_reach = 'NONE')                     AS unreached,
       CASE WHEN count(p.si_id) = 0 THEN NULL
            ELSE round(100.0 * count(*) FILTER (WHERE p.accuracy = 'SUPPORTED') / count(p.si_id), 1) END AS accuracy_pct,
       coalesce((SELECT array_agg(DISTINCT sc ORDER BY sc) FROM per p2, unnest(p2.sub_caps_outside_matrix) sc WHERE p2.offering_id = o.offering_id),
                ARRAY[]::text[])                                             AS sub_caps_outside_matrix
  FROM offering.offering o
  LEFT JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = o.offering_id
  LEFT JOIN per p ON p.offering_id = o.offering_id
 WHERE o.parent_offering_id IS NULL   -- the productised offerings; a data product is reached through its parent
 GROUP BY o.offering_id, o.offering_name, x.catalogue_offering_id;
COMMENT ON VIEW offering.v_alignment_summary IS 'Per offering of record: how many of the items it delivers address sub-capabilities its catalogue twin''s matrix lists (accuracy_pct = supported / items), how each is reached by the catalogue (matrix, exception, not yet), and the sub-capabilities the delivered items address that the twin''s matrix does not list — the catalogue adjustment the steward makes later (PLAN.md §38).';

-- S75  the catalogue steward's worklist after the alignment: items whose sub-capabilities the
--      offering's matrix does not (fully) list, or that address none
-- ---------------------------------------------------------------------------
CREATE VIEW offering.v_dq_alignment_unsupported AS
SELECT a.si_id, a.platform_name, a.group_name, a.template_name, a.offering_id, a.capability_id,
       a.offerings_of_record, a.catalogue_twins, a.sub_cap_names, a.sub_caps_outside_matrix, a.accuracy, a.offering_reach
  FROM offering.v_scope_item_alignment a
 WHERE a.is_of_record AND a.accuracy <> 'SUPPORTED';
COMMENT ON VIEW offering.v_dq_alignment_unsupported IS 'Approved productised decisions whose item addresses sub-capabilities the offering''s catalogue matrix does not list (PARTIAL, UNSUPPORTED) or addresses none (NO_SUB_CAPABILITY). The decision is the mapping of record; the catalogue matrix or the bridges are what the steward adjusts (PLAN.md §38). Read only.';

DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT ON offering.v_scope_item_alignment, offering.v_alignment_summary, offering.v_dq_alignment_unsupported TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON offering.v_scope_item_alignment, offering.v_alignment_summary, offering.v_dq_alignment_unsupported TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON offering.v_scope_item_alignment, offering.v_alignment_summary, offering.v_dq_alignment_unsupported TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT ON offering.v_scope_item_alignment, offering.v_alignment_summary, offering.v_dq_alignment_unsupported TO estimator_superuser;
  END IF;
END $grants$;
