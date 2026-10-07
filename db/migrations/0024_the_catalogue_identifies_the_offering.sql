-- 0024  The catalogue identifies the offering being built (PLAN.md §45, v1.34.0)
--
-- The product owner, 2026-10-07, approved: A — adopt the matrix amendments the offering
-- mapping of record supports; B — rank the catalogue's candidates among the eight
-- productised offerings only, tech stack first, specificity-weighted; C — align the
-- catalogue's offering list with the productised offerings (eight offerings, Data
-- Modernization with its data products): the five catalogue offerings without a
-- productised counterpart stay in the reference data as evidence and no longer take
-- part in the derivation.
--
-- The catalogue reference tables (offref.*) are not written: the loader never invents
-- reference rows. Amendments live in their own governed table in schema mapping,
-- with the items that support each as evidence, and the effective matrix is a view.

-- 1. the amendments
CREATE TABLE IF NOT EXISTS mapping.offering_matrix_amendment (
  amendment_id          bigserial PRIMARY KEY,
  release_id            integer NOT NULL REFERENCES capref.capability_release(release_id),
  catalogue_offering_id text    NOT NULL,
  sub_cap_id            text    NOT NULL,
  action                text    NOT NULL CHECK (action IN ('ADD', 'REMOVE')),
  rationale             text    NOT NULL CHECK (length(btrim(rationale)) > 0),
  evidence_si_ids       text[]  NOT NULL DEFAULT '{}',
  mapping_status        text    NOT NULL DEFAULT 'PROPOSED' CHECK (mapping_status IN ('PROPOSED', 'APPROVED', 'REJECTED')),
  proposed_by           text    NOT NULL,
  proposed_at           timestamptz NOT NULL DEFAULT now(),
  reviewed_by           text,
  reviewed_at           timestamptz,
  CONSTRAINT offering_matrix_amendment_one_per_pair UNIQUE (release_id, catalogue_offering_id, sub_cap_id),
  CONSTRAINT offering_matrix_amendment_offering FOREIGN KEY (release_id, catalogue_offering_id) REFERENCES offref.productised_offering(release_id, offering_id),
  CONSTRAINT offering_matrix_amendment_sub_cap  FOREIGN KEY (release_id, sub_cap_id) REFERENCES capref.l2_subcapability(release_id, sub_cap_id),
  CONSTRAINT offering_matrix_amendment_reviewed CHECK (mapping_status = 'PROPOSED' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL))
);
COMMENT ON TABLE mapping.offering_matrix_amendment IS
  'PLAN.md §45: a governed change to the capability catalogue''s offering matrix (offref.offering_l2_link) that the loader never writes: ADD lists a sub-capability under a catalogue offering, REMOVE withdraws one. Only APPROVED rows take effect (mapping.v_offering_matrix). Each carries the Scope Items of record that support it. Seeded 2026-10-07 from the analysis of the offering mapping of record; the owner approved the rows two or more items support, the single-item rows await review.';

-- The amendment rows themselves arrive with the seed (seed/load_matrix_amendments.py from
-- handoff/sources/catalogue_amendments/matrix_amendments_2026-10-07.csv): they reference the
-- catalogue release, which a fresh database receives only after its migrations.

-- 2. the effective matrix: the catalogue's active rows plus approved additions, minus approved
--    removals, for the productised offerings only (the crosswalk) — C
CREATE OR REPLACE VIEW mapping.v_offering_matrix AS
SELECT l.release_id, l.offering_id, l.sub_cap_id, 'CATALOGUE'::text AS source
  FROM offref.offering_l2_link l
 WHERE l.source_status = 'Active'
   AND EXISTS (SELECT 1 FROM offering.offering_catalogue_crosswalk x WHERE x.catalogue_offering_id = l.offering_id)
   AND NOT EXISTS (SELECT 1 FROM mapping.offering_matrix_amendment a
                    WHERE a.release_id = l.release_id AND a.catalogue_offering_id = l.offering_id AND a.sub_cap_id = l.sub_cap_id
                      AND a.action = 'REMOVE' AND a.mapping_status = 'APPROVED')
UNION
SELECT a.release_id, a.catalogue_offering_id, a.sub_cap_id, 'AMENDMENT'
  FROM mapping.offering_matrix_amendment a
 WHERE a.action = 'ADD' AND a.mapping_status = 'APPROVED'
   AND EXISTS (SELECT 1 FROM offering.offering_catalogue_crosswalk x WHERE x.catalogue_offering_id = a.catalogue_offering_id);
COMMENT ON VIEW mapping.v_offering_matrix IS
  'PLAN.md §45: the sub-capability matrix the derivation reads — the catalogue''s active rows for the eight productised offerings (offering.offering_catalogue_crosswalk) plus approved ADD amendments, minus approved REMOVE amendments. The five catalogue offerings with no productised counterpart are not in it.';

-- 3. the derivation, re-stated on the effective matrix with the approved ranking — B.
--    Same columns and types as before (every dependent view keeps working). is_primary:
--    the item''s Platform in the offering''s declared tech stack first, then overlap
--    weighted by how specific each shared sub-capability is to the offering, then raw
--    overlap, then the id. A tie on all of that is MULTIPLE_CANDIDATES: the catalogue
--    cannot tell the two apart and says so, rather than picking one by the alphabet.
CREATE OR REPLACE VIEW mapping.v_scope_item_offering_derived AS
WITH df AS (
  SELECT release_id, sub_cap_id, count(*) AS n_off FROM mapping.v_offering_matrix GROUP BY 1, 2
), ov AS (
  SELECT c.si_id, c.release_id, o.offering_id,
         array_agg(DISTINCT c.sub_cap_id ORDER BY c.sub_cap_id) AS overlap_sub_cap_ids,
         count(DISTINCT c.sub_cap_id) AS overlap_count,
         sum(1.0 / d.n_off) AS weighted_overlap
    FROM mapping.v_scope_item_capability c
    JOIN mapping.v_offering_matrix o ON o.release_id = c.release_id AND o.sub_cap_id = c.sub_cap_id
    JOIN df d ON d.release_id = o.release_id AND d.sub_cap_id = o.sub_cap_id
   GROUP BY c.si_id, c.release_id, o.offering_id
), tot AS (
  SELECT si_id, release_id, count(DISTINCT sub_cap_id) AS item_l2_count FROM mapping.v_scope_item_capability GROUP BY 1, 2
), stacked AS (
  SELECT ov.*, tot.item_l2_count,
         EXISTS (SELECT 1 FROM gsim.scope_item s
                   JOIN offering.offering_catalogue_crosswalk x ON x.catalogue_offering_id = ov.offering_id
                   JOIN offering.offering_tech_stack t ON t.offering_id = x.offering_id AND t.gsim_platform = s.platform_name
                  WHERE s.si_id = ov.si_id) AS in_stack
    FROM ov JOIN tot ON tot.si_id = ov.si_id AND tot.release_id = ov.release_id
), ranked AS (
  SELECT st.*,
         row_number() OVER (PARTITION BY st.si_id, st.release_id ORDER BY st.in_stack DESC, st.weighted_overlap DESC, st.overlap_count DESC, st.offering_id) AS rn,
         rank()       OVER (PARTITION BY st.si_id, st.release_id ORDER BY st.in_stack DESC, st.weighted_overlap DESC, st.overlap_count DESC) AS rk
    FROM stacked st
), tied AS (
  SELECT r.*, count(*) OVER (PARTITION BY r.si_id, r.release_id, r.rk) AS n_same_rank FROM ranked r
)
SELECT r.si_id, r.release_id, r.offering_id, r.overlap_sub_cap_ids, r.overlap_count, r.item_l2_count,
       CASE WHEN r.rk = 1 AND r.n_same_rank > 1            THEN 'MULTIPLE_CANDIDATES'   -- every offering tied at the top, the primary included
            WHEN r.overlap_count = r.item_l2_count         THEN 'ALIGNED'
            ELSE 'PARTIALLY_ALIGNED' END::mapping.alignment_status AS alignment_status,
       (r.rn = 1) AS is_primary
  FROM tied r;
COMMENT ON VIEW mapping.v_scope_item_offering_derived IS
  'PLAN.md §45 (was schema.sql §): the catalogue''s own derivation of the offerings a Scope Item builds for, from mapping.v_offering_matrix (the eight productised offerings only, with approved amendments). is_primary ranks the item''s Platform in the offering''s tech stack first, then specificity-weighted overlap, then raw overlap; a tie is MULTIPLE_CANDIDATES. Evidence beside the offering mapping of record (§37), never the record itself.';

-- 3b. the alignment measure (0020, S73) reads the effective matrix too, so accuracy
--     (SUPPORTED / PARTIAL / UNSUPPORTED) and reach agree on what the matrix is.
--     Same columns; only the two sub-capability subqueries change.
CREATE OR REPLACE VIEW offering.v_scope_item_alignment AS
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
         -- the sub-capabilities the item addresses that some offering of record's EFFECTIVE matrix lists (0024: catalogue rows + approved amendments), and the ones none does
         (SELECT coalesce(array_agg(sc ORDER BY sc), ARRAY[]::text[]) FROM unnest(b.sub_cap_ids) sc
           WHERE EXISTS (SELECT 1 FROM mapping.v_offering_matrix ol JOIN rel ON rel.release_id = ol.release_id
                          WHERE ol.sub_cap_id = sc AND ol.offering_id = ANY(b.catalogue_twins)))                                                   AS sub_caps_in_matrix,
         (SELECT coalesce(array_agg(sc ORDER BY sc), ARRAY[]::text[]) FROM unnest(b.sub_cap_ids) sc
           WHERE NOT EXISTS (SELECT 1 FROM mapping.v_offering_matrix ol JOIN rel ON rel.release_id = ol.release_id
                              WHERE ol.sub_cap_id = sc AND ol.offering_id = ANY(b.catalogue_twins)))                                               AS sub_caps_outside_matrix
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
COMMENT ON VIEW offering.v_scope_item_alignment IS 'One row per published Scope Item: the offerings of record it delivers (approved DELIVERS links, primary first) and their catalogue twins; the sub-capabilities it addresses on the capability rail; whether the catalogue''s own derivation reaches every twin (offering_reach MATRIX / EXCEPTION / NONE — an approved INCLUDE exception is how the catalogue is aligned to the offering of record); and whether the sub-capabilities it addresses are ones the twins'' effective matrix (mapping.v_offering_matrix, 0024) lists (accuracy SUPPORTED / PARTIAL / UNSUPPORTED / NO_SUB_CAPABILITY — the catalogue steward''s measure, never changed by the alignment). PLAN.md §38, §45.';

-- 4. the worklist of amendments awaiting review
CREATE OR REPLACE VIEW mapping.v_offering_matrix_amendments_pending AS
SELECT a.amendment_id, a.release_id, a.catalogue_offering_id, p.offering_name AS catalogue_offering_name, a.sub_cap_id, s.sub_cap_name,
       a.action, a.rationale, a.evidence_si_ids, cardinality(a.evidence_si_ids) AS supporting_items, a.proposed_by, a.proposed_at
  FROM mapping.offering_matrix_amendment a
  JOIN offref.productised_offering p ON p.release_id = a.release_id AND p.offering_id = a.catalogue_offering_id
  JOIN capref.l2_subcapability s ON s.release_id = a.release_id AND s.sub_cap_id = a.sub_cap_id
 WHERE a.mapping_status = 'PROPOSED'
 ORDER BY a.catalogue_offering_id, a.sub_cap_id;
COMMENT ON VIEW mapping.v_offering_matrix_amendments_pending IS 'PLAN.md §45: matrix amendments a person has not yet approved or rejected — the single-item rows of the 2026-10-07 analysis. Worklist.';

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT, UPDATE ON mapping.offering_matrix_amendment TO estimator_app;
    GRANT USAGE, SELECT ON SEQUENCE mapping.offering_matrix_amendment_amendment_id_seq TO estimator_app;
    GRANT SELECT ON mapping.v_offering_matrix, mapping.v_offering_matrix_amendments_pending TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON mapping.offering_matrix_amendment, mapping.v_offering_matrix, mapping.v_offering_matrix_amendments_pending TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON mapping.offering_matrix_amendment, mapping.v_offering_matrix, mapping.v_offering_matrix_amendments_pending TO estimator_sync;
  END IF;
END $$;
