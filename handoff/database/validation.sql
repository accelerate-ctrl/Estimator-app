\set ON_ERROR_STOP on
\pset format aligned
-- ============ A. Source fidelity ============
SELECT 'GSIM rows = 387' AS check, count(*) = 387 AS pass FROM gsim.scope_item
UNION ALL SELECT 'SI_ID unique & well-formed', count(*) = count(DISTINCT si_id) AND bool_and(si_id ~ '^SI-(AGF|CHM|DC|DMG|EXP|FSC|MC|MCN|MS|PERS)-[0-9]{3}$') FROM gsim.scope_item
UNION ALL SELECT 'composite Platform+Group+Template unique (constraint)', count(*) = count(DISTINCT (platform_name, group_name, template_name)) FROM gsim.scope_item
UNION ALL SELECT '10 platforms / 6 roles / 72 groups / 149 factors', (SELECT count(*) FROM gsim.platform)=10 AND (SELECT count(*) FROM gsim.role)=6 AND (SELECT count(*) FROM gsim.scope_item_group)=72 AND (SELECT count(*) FROM gsim.estimating_factor)=149
UNION ALL SELECT 'blanks preserved: 13 EF / 188 Assumptions / 109 Guidance / 239 Questions', (SELECT count(*) FROM gsim.scope_item WHERE estimating_factor IS NULL)=13 AND (SELECT count(*) FROM gsim.scope_item WHERE assumptions IS NULL)=188 AND (SELECT count(*) FROM gsim.scope_item WHERE scoping_guidance IS NULL)=109 AND (SELECT count(*) FROM gsim.scope_item WHERE scoping_questions IS NULL)=239
UNION ALL SELECT 'hours monotonic, non-negative, 3 non-integer values kept', bool_and(level_1_hours<=level_2_hours AND level_2_hours<=level_3_hours AND level_1_hours>=0) AND (SELECT count(*) FROM (SELECT level_1_hours h FROM gsim.scope_item UNION ALL SELECT level_2_hours FROM gsim.scope_item UNION ALL SELECT level_3_hours FROM gsim.scope_item) x WHERE h<>trunc(h))=3 FROM gsim.scope_item
UNION ALL SELECT 'no capability/offering/L-columns on gsim.scope_item', NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='gsim' AND table_name='scope_item' AND column_name ~* 'cap|offer|l[1-4]_|feature')
UNION ALL SELECT 'key counters = supplied max per platform', bool_and(c.last_seq=m.mx) FROM gsim.si_key_counter c JOIN (SELECT split_part(si_id,'-',2) a, max(split_part(si_id,'-',3)::int) mx FROM gsim.scope_item GROUP BY 1) m ON m.a=c.platform_abbr
UNION ALL SELECT 'catalogue: 851 L2 / 136 L1 keys / 135 L1 names / 143 L3 / 5358 L2-L3 / 12201 L4 / 24 alias rows', (SELECT count(*) FROM capref.l2_subcapability)=851 AND (SELECT count(*) FROM capref.l1_capability)=136 AND (SELECT count(DISTINCT l1_name) FROM capref.l1_capability)=135 AND (SELECT count(*) FROM capref.l3_platform)=143 AND (SELECT count(*) FROM capref.l2_l3_link)=5358 AND (SELECT count(*) FROM capref.l4_feature)=12201 AND (SELECT count(*) FROM capref.l2_alias)=24
UNION ALL SELECT 'every L4 row sits on a Tab-2 (L2,L3) pair (FK) and every L2 cites >=1 L3', NOT EXISTS (SELECT 1 FROM capref.l2_subcapability s WHERE NOT EXISTS (SELECT 1 FROM capref.l2_l3_link p WHERE p.sub_cap_id=s.sub_cap_id))
UNION ALL SELECT 'offerings: 13 / 52 aliases / 854 L2 links / 393 L2 without offering', (SELECT count(*) FROM offref.productised_offering)=13 AND (SELECT count(*) FROM offref.offering_alias)=52 AND (SELECT count(*) FROM offref.offering_l2_link)=854 AND (SELECT count(*) FROM capref.l2_subcapability s WHERE NOT EXISTS (SELECT 1 FROM offref.offering_l2_link o WHERE o.sub_cap_id=s.sub_cap_id))=393
UNION ALL SELECT 'bridges are PROPOSED only: 61 platform->L3, group->L4 rows, item rows, 27 SERVICE_ACTIVITY; 0 APPROVED anywhere',
  (SELECT count(*) FROM mapping.platform_l3_link)=61 AND (SELECT count(*) FROM mapping.group_l4_link)>0 AND (SELECT count(*) FROM mapping.scope_item_feature_link)>0 AND (SELECT count(*) FROM mapping.scope_item_classification WHERE classification='SERVICE_ACTIVITY')=27
  AND (SELECT count(*) FROM mapping.group_l4_link WHERE mapping_status='APPROVED')=0 AND (SELECT count(*) FROM mapping.platform_l3_link WHERE mapping_status='APPROVED')=0
UNION ALL SELECT 'derived views empty while nothing is approved', (SELECT count(*) FROM mapping.v_scope_item_capability)=0 AND (SELECT count(*) FROM mapping.v_scope_item_offering)=0
UNION ALL SELECT 'no filter function depends on L4 names or on Pillar', NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='mapping' AND p.proname LIKE 'filter_by_%' AND (pg_get_functiondef(p.oid) ILIKE '%feature_name%' OR pg_get_functiondef(p.oid) ILIKE '%pillar%'))
UNION ALL SELECT 'estimate/govern/auth/audit schemas present; 8 app roles; rate card PSA-2026-10-16 (34 rates, active); rule versions v0+v1+v2.0.0, only v2.0.0 active', (SELECT count(*) FROM auth.app_role)=8 AND (SELECT count(*) FROM estimate.rate_card_rate)=34 AND (SELECT count(*) FROM estimate.rate_card_version WHERE is_active)=1 AND (SELECT rate_card_version FROM estimate.rate_card_version WHERE is_active)='PSA-2026-10-16' AND (SELECT count(*) FROM estimate.calculation_rule_version)=3 AND (SELECT count(*) FROM estimate.calculation_rule_version WHERE is_active)=1 AND (SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active)='v2.0.0' AND (SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('estimate','govern','audit'))>=15
UNION ALL SELECT 'every offering alias resolves to exactly one canonical offering (TRD-TST-003)', (SELECT bool_and(n=1) FROM (SELECT alias_code, source_file, count(DISTINCT offering_id) n FROM offref.offering_alias GROUP BY 1,2) a)
UNION ALL SELECT 'no derived view joins on display names (TRD-TST-002)', NOT EXISTS (SELECT 1 FROM pg_views WHERE schemaname='mapping' AND (definition ~* 'ON[^;]*\.l1_name\s*=' OR definition ~* 'ON[^;]*\.feature_name\s*=' OR definition ~* 'ON[^;]*\.offering_name\s*='))
UNION ALL SELECT 'sales play reserved and empty', (SELECT count(*) FROM mapping.sales_play)=0 AND (SELECT count(*) FROM mapping.scope_item_sales_play_link)=0;

-- ============ B. Structural rejections (must fail: 1 to 3) and one acceptance (must succeed: 4) ============
DO $$ BEGIN
  BEGIN  -- Group bridge onto an L4 whose L3 is not bridged to the Group's platform
    INSERT INTO mapping.group_l4_link(platform_name,group_name,release_id,l4_key,mapping_status,origin,proposed_by)
    SELECT 'Data Cloud','Identity Resolution',1,l4_key,'PROPOSED','USER','t' FROM capref.l4_feature WHERE l3_id='L3-SF-FSC' LIMIT 1;
    RAISE EXCEPTION 'FAIL: unbridged L3 accepted';
  EXCEPTION WHEN others THEN RAISE NOTICE 'PASS(1) % ', SQLERRM; END;
  BEGIN  -- Item narrowed to a row outside its Group bridge (widening)
    INSERT INTO mapping.scope_item_feature_link(si_id,release_id,l4_key,mapping_status,origin,proposed_by)
    SELECT 'SI-DC-037',1,l4_key,'PROPOSED','USER','t' FROM capref.l4_feature f WHERE f.l3_id='L3-SF-DC-CORE' AND NOT EXISTS (SELECT 1 FROM mapping.group_l4_link g WHERE g.l4_key=f.l4_key) LIMIT 1;
    RAISE EXCEPTION 'FAIL: widening accepted';
  EXCEPTION WHEN others THEN RAISE NOTICE 'PASS(2) %', SQLERRM; END;
  BEGIN  -- Approve a Group bridge before its Platform bridge
    UPDATE mapping.group_l4_link SET mapping_status='APPROVED' WHERE platform_name='Data Cloud' AND group_name='Identity Resolution';
    RAISE EXCEPTION 'FAIL: approved over PROPOSED platform bridge';
  EXCEPTION WHEN others THEN RAISE NOTICE 'PASS(3) %', SQLERRM; END;
  BEGIN  -- Override without reason is ACCEPTED (reversed 2026-11-18, PLAN.md §52.11: a reason for adjusted hours is optional; migration 0026 drops line_override_needs_reason). The marker exception rolls the three rows back, so nothing persists
    INSERT INTO estimate.estimate(estimate_name,owner_user_id) VALUES ('t','u');
    INSERT INTO estimate.estimate_revision(estimate_id,revision_no,created_by) SELECT estimate_id,1,'u' FROM estimate.estimate WHERE estimate_name='t';
    INSERT INTO estimate.estimate_line(revision_id,line_no,line_kind,si_id,snap_platform,snap_group,snap_template_name,snap_role,snap_level_1_hours,snap_level_2_hours,snap_level_3_hours,adjusted_hours)
    SELECT revision_id,1,'GSIM','SI-DC-037','Data Cloud','Identity Resolution','x','Consultant',1,2,3,10 FROM estimate.estimate_revision LIMIT 1;
    RAISE EXCEPTION 'accepted' USING ERRCODE = 'ZA004';
  EXCEPTION
    WHEN SQLSTATE 'ZA004' THEN RAISE NOTICE 'ACCEPTED(4) an hours override without a reason is saved (the rows are rolled back)';
    WHEN others THEN RAISE NOTICE 'FAIL: an hours override without a reason was refused: %', SQLERRM;
  END;
END $$;

-- ============ C. Inheritance, convergence, publication (simulated approval, rolled back) ============
BEGIN;
UPDATE mapping.platform_l3_link SET mapping_status='APPROVED', reviewed_by='sim', reviewed_at=now();
UPDATE mapping.group_l4_link   SET mapping_status='APPROVED', reviewed_by='sim', reviewed_at=now();
UPDATE mapping.scope_item_classification SET mapping_status='APPROVED';
-- NB: item narrowing rows are left PROPOSED on purpose -> every item inherits its full Group set

SELECT 'groups bridged' AS metric, count(DISTINCT (platform_name,group_name))::text AS value FROM mapping.group_l4_link WHERE mapping_status='APPROVED'
UNION ALL SELECT 'items with capability (inherited from Group)', count(DISTINCT si_id)::text FROM mapping.v_scope_item_capability
UNION ALL SELECT 'items with GROUP_INHERITED basis / ITEM_SUBSET basis', (SELECT count(DISTINCT si_id) FROM mapping.v_scope_item_feature WHERE basis='GROUP_INHERITED')::text||' / '||(SELECT count(DISTINCT si_id) FROM mapping.v_scope_item_feature WHERE basis='ITEM_SUBSET')::text
UNION ALL SELECT 'items with >=1 offering', count(DISTINCT si_id)::text FROM mapping.v_scope_item_offering
UNION ALL SELECT 'offering rows (many-to-many, item x offering)', count(*)::text FROM mapping.v_scope_item_offering
UNION ALL SELECT 'items without capability and unclassified (need NO_CAPABILITY_LINK review)', count(*)::text FROM dq.v_items_without_capability
UNION ALL SELECT 'groups still without a bridge', count(*)::text FROM dq.v_groups_without_l4
UNION ALL SELECT 'platforms without L3 (expected: Change Management, Data Migration)', string_agg(platform_name, ', ') FROM dq.v_platforms_without_l3;

-- every L3 justification is bridged to the item's own platform (structural guarantee, checked anyway)
SELECT 'every item L3 justification is bridged to its own platform' AS check,
       NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_capability c JOIN gsim.scope_item s ON s.si_id=c.si_id
                    WHERE NOT EXISTS (SELECT 1 FROM mapping.platform_l3_link b WHERE b.platform_name=s.platform_name AND b.release_id=c.release_id AND b.l3_id=c.l3_id AND b.mapping_status='APPROVED')) AS pass
UNION ALL SELECT 'all items in a Group share the same L2 set when none is narrowed',
       NOT EXISTS (SELECT 1 FROM (SELECT s.platform_name, s.group_name, count(DISTINCT t.sub_cap_ids) n FROM mapping.v_scope_item_trace t JOIN gsim.scope_item s ON s.si_id=t.si_id WHERE t.sub_cap_ids IS NOT NULL GROUP BY 1,2) g WHERE n>1)
UNION ALL SELECT 'offering filter == item trace for every item',
       NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_trace t WHERE coalesce(t.offering_ids,ARRAY[]::text[]) IS DISTINCT FROM
             coalesce((SELECT array_agg(o.offering_id ORDER BY o.is_primary DESC, o.overlap_count DESC, o.offering_id) FROM offref.productised_offering po
                         JOIN LATERAL mapping.filter_by_offering(t.release_id, po.offering_id) f ON f.si_id=t.si_id
                         JOIN mapping.v_scope_item_offering o ON o.si_id=t.si_id AND o.offering_id=po.offering_id AND o.release_id=t.release_id), ARRAY[]::text[]))
UNION ALL SELECT 'capability filter (all L1) == every item with capability', (SELECT count(*) FROM mapping.filter_by_capability(1,NULL,NULL)) = (SELECT count(DISTINCT si_id) FROM mapping.v_scope_item_capability)
UNION ALL SELECT 'platform filter (all) == 387 distinct', (SELECT count(*) FROM mapping.filter_by_platform(NULL,NULL)) = 387
UNION ALL SELECT 'no duplicate si_id from fan-out (L1 P4C1.4)', (SELECT count(*) FROM mapping.filter_by_capability(1,'P4C1.4',NULL)) = (SELECT count(DISTINCT si_id) FROM mapping.filter_by_capability(1,'P4C1.4',NULL));

-- Narrowing test: approve SI-DC-037's own witness rows -> it drops to its subset, siblings keep the Group set
UPDATE mapping.scope_item_feature_link SET mapping_status='APPROVED' WHERE si_id='SI-DC-037';
SELECT si_id, basis, count(*) AS l4_rows FROM mapping.v_scope_item_feature WHERE si_id IN ('SI-DC-037','SI-DC-038') GROUP BY 1,2 ORDER BY 1;

-- Seamless publication test: a new item under an already-bridged Group
INSERT INTO auth.app_user VALUES ('u1','steward@zennify.com','Steward');
INSERT INTO govern.scope_item_candidate(platform_name,group_name,template_name,description,role_name,level_1_hours,level_2_hours,level_3_hours,status,created_by)
VALUES ('Data Cloud','Identity Resolution','Identity Resolution Ruleset - Test Only (rolled back)','Validation-only candidate; rolled back','Consultant',2,4,8,'APPROVED','u1');
SELECT govern.publish_candidate(candidate_id,'u1',(SELECT max(source_snapshot_id) FROM gsim.source_snapshot)) AS new_si_id FROM govern.scope_item_candidate;
SELECT t.si_id, t.l1_keys, t.sub_cap_ids, t.l3_ids, t.offering_ids FROM mapping.v_scope_item_trace t WHERE t.si_id = (SELECT published_si_id FROM govern.scope_item_candidate);
SELECT 'published item inherited capability and offerings with zero mapping steps' AS check,
       (SELECT sub_cap_ids IS NOT NULL AND offering_ids IS NOT NULL FROM mapping.v_scope_item_trace WHERE si_id=(SELECT published_si_id FROM govern.scope_item_candidate)) AS pass
UNION ALL SELECT 'new SI_ID = next Data Cloud sequence (SI-DC-058)', (SELECT published_si_id='SI-DC-058' FROM govern.scope_item_candidate)
UNION ALL SELECT 'audit event written', EXISTS (SELECT 1 FROM audit.audit_event WHERE action='PUBLISH_SCOPE_ITEM');
ROLLBACK;

-- ============ C2. Per-item accuracy: the item's own narrowing, approved ============
-- Section C proves inheritance: with no item narrowed, a Group's whole set flows
-- to every item, which is what makes a newly published item linked the moment it
-- is saved. This section proves the other half: where the source carries item
-- level evidence, the item binds to its own sub-capabilities and no longer to
-- its neighbours'. Both are rolled back.
BEGIN;
UPDATE mapping.platform_l3_link SET mapping_status='APPROVED', reviewed_by='sim', reviewed_at=now();
UPDATE mapping.group_l4_link   SET mapping_status='APPROVED', reviewed_by='sim', reviewed_at=now();
UPDATE mapping.scope_item_feature_link SET mapping_status='APPROVED', reviewed_by='sim', reviewed_at=now();
UPDATE mapping.scope_item_classification SET mapping_status='APPROVED';

SELECT 'items with capability when items are narrowed' AS metric, count(DISTINCT si_id)::text AS value FROM mapping.v_scope_item_capability
UNION ALL SELECT 'average sub-capabilities per item when narrowed', round(avg(c),2)::text FROM (SELECT si_id, count(DISTINCT sub_cap_id) c FROM mapping.v_scope_item_capability GROUP BY 1) x
UNION ALL SELECT 'groups whose items carry different sub-capability sets', count(*)::text FROM (
  SELECT s.platform_name, s.group_name
    FROM gsim.scope_item s
    JOIN LATERAL (SELECT string_agg(DISTINCT c.sub_cap_id, ',') AS sig FROM mapping.v_scope_item_capability c WHERE c.si_id=s.si_id) g ON true
   WHERE g.sig IS NOT NULL GROUP BY 1,2 HAVING count(DISTINCT g.sig) > 1) d
UNION ALL SELECT 'items with an offering when narrowed', count(DISTINCT si_id)::text FROM mapping.v_scope_item_offering
UNION ALL SELECT 'items with a capability but no offering', count(*)::text FROM (SELECT si_id FROM mapping.v_scope_item_capability EXCEPT SELECT si_id FROM mapping.v_scope_item_offering) z
UNION ALL SELECT 'items reached through the sub-capability matrix', (SELECT count(DISTINCT si_id) FROM mapping.v_scope_item_offering WHERE mapping_basis='CATALOGUE_L2')::text
UNION ALL SELECT 'items reached only through the offering platform declaration', (SELECT count(DISTINCT si_id) FROM mapping.v_scope_item_offering WHERE mapping_basis='CATALOGUE_L3')::text;

-- the witness the product owner named: one Agentforce item, one sub-capability
SELECT 'SI-AGF-001 binds to exactly its own evidence (P4C2.7.4 via L3-SF-AGENTFORCE)' AS check,
       (SELECT count(*)=1 AND bool_and(sub_cap_id='P4C2.7.4' AND l3_id='L3-SF-AGENTFORCE')
          FROM mapping.v_scope_item_capability WHERE si_id='SI-AGF-001') AS pass
UNION ALL SELECT 'every narrowed item stays inside its Group''s approved rows',
       NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_feature f JOIN gsim.scope_item s ON s.si_id=f.si_id
                    WHERE NOT EXISTS (SELECT 1 FROM mapping.group_l4_link g
                                       WHERE g.platform_name=s.platform_name AND g.group_name=s.group_name
                                         AND g.release_id=f.release_id AND g.l4_key=f.l4_key AND g.mapping_status='APPROVED'))
UNION ALL SELECT 'every offering row names the catalogue path it came from',
       NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering WHERE mapping_basis IS NULL);
ROLLBACK;
SELECT 'state after rollback: nothing approved, 387 items' AS check, (SELECT count(*) FROM mapping.group_l4_link WHERE mapping_status='APPROVED')=0 AND (SELECT count(*) FROM gsim.scope_item)=387 AS pass;

-- ============ D. Insight schema (collective dataset seam) ============
SELECT 'insight schema: 9 tables, training view present, empty at seed' AS check,
       (SELECT count(*) FROM information_schema.tables WHERE table_schema='insight' AND table_type='BASE TABLE')=9
   AND EXISTS (SELECT 1 FROM information_schema.views WHERE table_schema='insight' AND table_name='v_training_line')
   AND (SELECT count(*) FROM insight.estimate_event)=0 AS pass
UNION ALL SELECT 'training view pseudonymises the owner (no raw user id column)', NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='insight' AND table_name='v_training_line' AND column_name IN ('owner_user_id','email'))
UNION ALL SELECT 'insight schema never references gsim for writing (only FK reads)', NOT EXISTS (SELECT 1 FROM information_schema.routines WHERE routine_schema='insight');
-- training record smoke test (rolled back): one estimate, one line -> one self-describing training row
BEGIN;
INSERT INTO auth.app_user VALUES ('u9','estimator@zennify.com','E');
INSERT INTO estimate.estimate(estimate_id,estimate_name,client_name,owner_user_id) VALUES ('00000000-0000-0000-0000-000000000001','t','c','u9');
INSERT INTO estimate.estimate_revision(revision_id,estimate_id,revision_no,created_by,rule_version) VALUES ('00000000-0000-0000-0000-000000000002','00000000-0000-0000-0000-000000000001',1,'u9','v1-hours-only');
INSERT INTO estimate.estimate_line(revision_id,line_no,line_kind,si_id,snap_platform,snap_group,snap_template_name,snap_role,snap_level_1_hours,snap_level_2_hours,snap_level_3_hours,selected_complexity,quantity)
SELECT '00000000-0000-0000-0000-000000000002',1,'GSIM',si_id,platform_name,group_name,template_name,role_name,level_1_hours,level_2_hours,level_3_hours,2,3 FROM gsim.scope_item WHERE si_id='SI-DC-037';
SELECT 'training row: resolved hours = level_2 x 3, owner pseudonymised' AS check,
       (SELECT resolved_hours = snap_level_2_hours*3 AND owner_hash <> 'u9' AND length(owner_hash)=64 FROM insight.v_training_line) AS pass;
ROLLBACK;

-- ============ D2. Version 2 seam (PLAN.md §49, migration 0025): the full estimate ============
SELECT 'analytics schema holds views only (no tables, no routines)' AS check,
       NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='analytics' AND table_type<>'VIEW')
   AND NOT EXISTS (SELECT 1 FROM information_schema.routines WHERE routine_schema='analytics')
   AND (SELECT count(*) FROM information_schema.views WHERE table_schema='analytics' AND table_name IN ('v_estimate_basis','v_line_fact','v_staffing_fact'))=3 AS pass
UNION ALL SELECT 'role_allocation keyed by (run_id, row_key, week_no)',
       (SELECT array_agg(a.attname::text ORDER BY k.ord) FROM pg_constraint c
          JOIN LATERAL unnest(c.conkey) WITH ORDINALITY k(attnum, ord) ON true
          JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.attnum
         WHERE c.conrelid='estimate.role_allocation'::regclass AND c.contype='p') = ARRAY['run_id','row_key','week_no']
UNION ALL SELECT 'v2 run outputs empty at seed (staffing_row, role_allocation, line_allocation, phase_allocation)',
       (SELECT count(*) FROM estimate.staffing_row)=0 AND (SELECT count(*) FROM estimate.role_allocation)=0
   AND (SELECT count(*) FROM estimate.line_allocation)=0 AND (SELECT count(*) FROM estimate.phase_allocation)=0
UNION ALL SELECT 'v2.0.0 params carry every top-level key of document 10 §4.1',
       (SELECT params ?& ARRAY['schema','time','rounding','buildRoles','ratioRoles','fixedRoles','scopedRoles','size','contingencyPct','phases',
                               'scopeRoleLabels','platformLabels','builderLadder','locationMap','staffing','platforms']
          FROM estimate.calculation_rule_version WHERE rule_version='v2.0.0')
UNION ALL SELECT 'v2.0.0 is PUBLISHED, stamped, sourced from the checksummed workbook',
       (SELECT state='PUBLISHED' AND published_by IS NOT NULL AND published_at IS NOT NULL
               AND source_file='Estimating_Rule_Model.xlsx'
               AND source_sha256='9f714353d92a2b0ae723567c114963c06d5cf9252bdae4d4bcb4bb82c19424e5'
          FROM estimate.calculation_rule_version WHERE rule_version='v2.0.0')
UNION ALL SELECT 'every staffed role (through pricedAs) and every lane role has a rate on PSA-2026-10-16 (8 staffed + 6 lane roles)',
       (SELECT count(*) FROM estimate.calculation_rule_version p
         WHERE p.rule_version='v2.0.0' AND jsonb_typeof(p.params->'staffing'->'roleNames')='object' AND jsonb_typeof(p.params->'locationMap')='object')=1
   AND NOT EXISTS (
         SELECT 1 FROM (
           SELECT coalesce(p.params->'staffing'->'pricedAs'->>r.name, r.name) AS role
             FROM estimate.calculation_rule_version p
             CROSS JOIN LATERAL (SELECT rn.value AS name FROM jsonb_each_text(p.params->'staffing'->'roleNames') rn
                                 UNION ALL SELECT lm.value FROM jsonb_each(p.params->'locationMap') m, jsonb_each_text(m.value) lm) r
            WHERE p.rule_version='v2.0.0') x
          WHERE NOT EXISTS (SELECT 1 FROM estimate.rate_card_rate rr WHERE rr.rate_card_version='PSA-2026-10-16' AND rr.staffing_role=x.role))
UNION ALL SELECT 'platforms.canonical covers every gsim.platform',
       NOT EXISTS (SELECT 1 FROM gsim.platform g WHERE NOT EXISTS (
           SELECT 1 FROM estimate.calculation_rule_version p, jsonb_array_elements_text(p.params->'platforms'->'canonical') c
            WHERE p.rule_version='v2.0.0' AND c = g.platform_name))
UNION ALL SELECT 'v1 rule rows untouched: v0-prototype inactive, v1-hours-only inactive and PUBLISHED, both without params',
       (SELECT count(*)=2 AND bool_and(NOT is_active AND state='PUBLISHED' AND params IS NULL)
          FROM estimate.calculation_rule_version WHERE rule_version IN ('v0-prototype','v1-hours-only'));
