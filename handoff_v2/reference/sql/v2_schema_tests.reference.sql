-- v2_schema_tests.sql — proves migration 0025 behaves as document 10 says.
-- Runs on a fresh, seeded database after 0025 (make db-gate), entirely inside one
-- transaction that is rolled back. Every check prints a row (check, pass); every
-- rejection prints NOTICE V2PASS(n). A checker asserts 0 'f' rows and EXPECTED_V2_REJECTIONS.
\set ON_ERROR_STOP 1
BEGIN;
SET LOCAL estimator.dataset_pepper = 'v2-schema-test';

INSERT INTO auth.app_user VALUES ('t-admin','admin@zennify.com','A'), ('t-est','est@zennify.com','E');

-- 1. a rule set: draft -> published; one active
INSERT INTO estimate.calculation_rule_version(rule_version, description, is_active, state, params, source_file, source_sha256, created_by)
VALUES ('v2.0.0','Estimating Rule Model (workbook)', false, 'DRAFT', '{"parameters":{}}', 'Estimating_Rule_Model.xlsx', repeat('a',64), 't-admin');
UPDATE estimate.calculation_rule_version SET publish_summary = '{"recalculated":0}' WHERE rule_version = 'v2.0.0';
UPDATE estimate.calculation_rule_version SET state='PUBLISHED', published_by='t-admin', published_at=now() WHERE rule_version='v2.0.0';
UPDATE estimate.calculation_rule_version SET is_active=false WHERE rule_version='v1-hours-only';
UPDATE estimate.calculation_rule_version SET is_active=true  WHERE rule_version='v2.0.0';

-- 2. a rate card: rows load while it is a draft, publishing sets effective_from
INSERT INTO estimate.rate_card_version VALUES ('PSA-2026-10','Professional Services rate card (as exported)', NULL, NULL, false);
INSERT INTO estimate.rate_card_rate VALUES ('PSA-2026-10','Developer',230,95), ('PSA-2026-10','Consultant',230,80),
  ('PSA-2026-10','Offshore Developer',85,30), ('PSA-2026-10','Project Manager',230,100);
UPDATE estimate.rate_card_version SET effective_from = DATE '2026-10-20', is_active = true WHERE rate_card_version='PSA-2026-10';

-- 3. an estimate with two GSIM lines, calculated as a full estimate
INSERT INTO estimate.estimate(estimate_id,estimate_name,client_name,owner_user_id)
VALUES ('00000000-0000-0000-0000-0000000000e1','Secret deal','Secret client','t-est');
INSERT INTO estimate.estimate_revision(revision_id,estimate_id,revision_no,created_by,rule_version,rate_card_version,status)
VALUES ('00000000-0000-0000-0000-0000000000a1','00000000-0000-0000-0000-0000000000e1',1,'t-est','v2.0.0','PSA-2026-10','CALCULATED');
INSERT INTO estimate.estimate_line(line_id,revision_id,line_no,line_kind,si_id,snap_platform,snap_group,snap_template_name,snap_role,
                                   snap_level_1_hours,snap_level_2_hours,snap_level_3_hours,selected_complexity,quantity,resolved_hours)
SELECT ('00000000-0000-0000-0000-00000000010'||n)::uuid,'00000000-0000-0000-0000-0000000000a1',n,'GSIM',si_id,platform_name,group_name,
       template_name,role_name,level_1_hours,level_2_hours,level_3_hours,2,1,level_2_hours
  FROM (SELECT si_id, platform_name, group_name, template_name, role_name, level_1_hours, level_2_hours, level_3_hours,
               row_number() OVER (ORDER BY si_id) AS n
          FROM gsim.scope_item WHERE platform_name='Financial Services Cloud' AND level_2_hours > 0) x WHERE n <= 2;

INSERT INTO estimate.calculation_run(run_id,revision_id,rule_version,rate_card_version,input_hash,status,warnings,run_by,triggered_by)
VALUES ('00000000-0000-0000-0000-0000000000f1','00000000-0000-0000-0000-0000000000a1','v2.0.0','PSA-2026-10',repeat('b',64),'SUCCEEDED','[]','t-est','USER');
INSERT INTO estimate.calculation_result(run_id,scope_hours,hours_by_role,hours_by_platform,total_weeks,sprints,phases,allocated_hours,
   revenue,cost,margin,build_hours,derived_size,role_tier,builders,build_weeks,contingency_pct,contingency,revenue_with_contingency,
   margin_before_contingency,calc_complexity,calc_risk_level,calc_new_logo,calc_delivery_location)
VALUES ('00000000-0000-0000-0000-0000000000f1',100,'{}','{}',10,2,'[]',140,32200,13300,0.6067,100,'Small',1,1,4,0.05,1610,33810,0.5870,
        'Medium','Medium',false,'Onshore');

-- the T08 shape: two rows staffed by the same role on the same platform label (the 0001 key could not hold it)
INSERT INTO estimate.staffing_row VALUES
 ('00000000-0000-0000-0000-0000000000f1','lane:Financial Services Cloud|developer|ft',1,'build','Offshore Developer','Offshore Developer',
  'Financial Services Cloud','Build, full-time',1,60,85,5100,30,1800,ARRAY['00000000-0000-0000-0000-000000000101']::uuid[]),
 ('00000000-0000-0000-0000-0000000000f1','lane:Financial Services Cloud|consultant|ft',2,'build','Offshore Developer','Offshore Developer',
  'Financial Services Cloud','Build, full-time',1,40,85,3400,30,1200,ARRAY['00000000-0000-0000-0000-000000000102']::uuid[]),
 ('00000000-0000-0000-0000-0000000000f1','pm',3,'projectManager','Project Manager','Project Manager','All','Share of build hours',1,40,
  230,9200,100,4000,ARRAY['00000000-0000-0000-0000-000000000101','00000000-0000-0000-0000-000000000102']::uuid[]);
INSERT INTO estimate.role_allocation(run_id,row_key,staffing_role,platform_scope,week_no,hours)
SELECT '00000000-0000-0000-0000-0000000000f1', k, 'Offshore Developer', 'Financial Services Cloud', w, 20
  FROM unnest(ARRAY['lane:Financial Services Cloud|developer|ft','lane:Financial Services Cloud|consultant|ft']) k, generate_series(1,2) w;

INSERT INTO estimate.line_allocation(run_id,line_id,line_no,line_kind,si_id,snap_platform,normalized_platform,snap_group,snap_template_name,
   snap_role,selected_complexity,quantity,library_hours,is_adjusted,resolved_hours,resolution_method,offering_id,category,category_label,
   capability_id,gap_cluster_id,service_type,route,staffed_hours,revenue,cost)
SELECT '00000000-0000-0000-0000-0000000000f1', l.line_id, l.line_no, l.line_kind, l.si_id, l.snap_platform, l.snap_platform, l.snap_group,
       l.snap_template_name, l.snap_role, l.selected_complexity, l.quantity, l.snap_level_2_hours, false, l.resolved_hours, NULL, NULL,
       'NOT_RESOLVED','Not resolved to an offering', NULL, NULL, NULL, 'lane:Financial Services Cloud|developer', 70, 16100, 6650
  FROM estimate.estimate_line l WHERE l.revision_id = '00000000-0000-0000-0000-0000000000a1';

SELECT 'two staffing rows with the same role and platform coexist (role_allocation keyed by row_key)' AS check,
       (SELECT count(DISTINCT row_key) = 2 FROM estimate.role_allocation WHERE run_id='00000000-0000-0000-0000-0000000000f1') AS pass
UNION ALL SELECT 'analytics basis: one row per estimate, carrying the run''s settings',
       (SELECT count(*) = 1 AND bool_and(complexity='Medium' AND staffed_hours=140) FROM analytics.v_estimate_basis
         WHERE estimate_id='00000000-0000-0000-0000-0000000000e1')
UNION ALL SELECT 'analytics never exposes estimate or client names',
       NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='analytics' AND column_name IN ('estimate_name','client_name'))
UNION ALL SELECT 'line facts reconcile to the run (staffed 140, revenue 32,200, cost 13,300)',
       (SELECT sum(staffed_hours)=140 AND sum(revenue)=32200 AND sum(cost)=13300 FROM analytics.v_line_fact
         WHERE run_id='00000000-0000-0000-0000-0000000000f1')
UNION ALL SELECT 'analytics schema holds views only, no functions',
       NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='analytics' AND table_type<>'VIEW')
       AND NOT EXISTS (SELECT 1 FROM information_schema.routines WHERE routine_schema='analytics')
UNION ALL SELECT 'insight schema unchanged by v2 (9 tables, no routines)',
       (SELECT count(*)=9 FROM information_schema.tables WHERE table_schema='insight' AND table_type='BASE TABLE')
       AND NOT EXISTS (SELECT 1 FROM information_schema.routines WHERE routine_schema='insight');

-- 4. removing a line after calculating leaves the stored run whole (the revision is merely stale)
DELETE FROM estimate.estimate_line WHERE line_id='00000000-0000-0000-0000-000000000102';
SELECT 'a stored run still reconciles after a line is removed from its revision' AS check,
       (SELECT count(*)=2 AND sum(staffed_hours)=140 FROM estimate.line_allocation WHERE run_id='00000000-0000-0000-0000-0000000000f1') AS pass;

-- 5. rejections: each must raise, and each is caught and announced
DO $$
DECLARE n int := 0;
BEGIN
  BEGIN UPDATE estimate.calculation_rule_version SET params='{"x":1}' WHERE rule_version='v2.0.0';
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) published rule set params are immutable', n; END;
  BEGIN DELETE FROM estimate.calculation_rule_version WHERE rule_version='v2.0.0';
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) a published rule set is never deleted', n; END;
  BEGIN INSERT INTO estimate.calculation_rule_version(rule_version,description,state,params) VALUES ('v2.0.1','x','DRAFT','{}'),('v2.0.2','y','DRAFT','{}');
  EXCEPTION WHEN unique_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) only one draft rule set at a time', n; END;
  BEGIN INSERT INTO estimate.calculation_rule_version(rule_version,description,state) VALUES ('v2.9.9','no params','DRAFT');
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) a v2 rule set carries params', n; END;
  BEGIN UPDATE estimate.rate_card_rate SET bill_rate=1 WHERE rate_card_version='PSA-2026-10' AND staffing_role='Developer';
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) rates of a published card are immutable', n; END;
  BEGIN INSERT INTO estimate.rate_card_rate VALUES ('PSA-2026-10','Architect',275,105);
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) no rate is added to a published card', n; END;
  BEGIN UPDATE estimate.rate_card_version SET effective_from=DATE '2026-01-01' WHERE rate_card_version='PSA-2026-10';
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) a published card''s effective date is fixed', n; END;
  BEGIN INSERT INTO estimate.rate_card_version VALUES ('X','not published',NULL,NULL,true);
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) only a published card can be active', n; END;
  BEGIN UPDATE estimate.staffing_row SET hours=1 WHERE row_key='pm';
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) run outputs are immutable', n; END;
  BEGIN INSERT INTO estimate.calculation_result(run_id,scope_hours,hours_by_role,hours_by_platform,total_weeks)
        SELECT run_id,'0','{}','{}',5 FROM estimate.calculation_run WHERE run_id='00000000-0000-0000-0000-0000000000f1';
  EXCEPTION WHEN check_violation OR unique_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) a result is hours-only or complete', n; END;
  BEGIN INSERT INTO estimate.line_allocation(run_id,line_id,line_no,line_kind,si_id,snap_platform,normalized_platform,snap_group,
          snap_template_name,snap_role,selected_complexity,quantity,library_hours,is_adjusted,resolved_hours,category,category_label,route,
          staffed_hours,revenue,cost)
        VALUES ('00000000-0000-0000-0000-0000000000f1',gen_random_uuid(),9,'CUSTOM',NULL,'X','X','g','t','Developer',2,1,0,false,0,
          'NOT_RESOLVED','x','none',0,0,0);
  EXCEPTION WHEN foreign_key_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) a line allocation must be a line of the run''s revision', n; END;
  BEGIN UPDATE estimate.estimate_revision SET status='SUPERSEDED' WHERE revision_id='00000000-0000-0000-0000-0000000000a1';
        INSERT INTO estimate.line_allocation(run_id,line_id,line_no,line_kind,si_id,snap_platform,normalized_platform,snap_group,
          snap_template_name,snap_role,selected_complexity,quantity,library_hours,is_adjusted,resolved_hours,category,category_label,route,
          staffed_hours,revenue,cost)
        SELECT '00000000-0000-0000-0000-0000000000f1', line_id, line_no+0, line_kind, si_id, snap_platform, snap_platform, snap_group,
          snap_template_name, snap_role, 2, 1, 0, false, 0, 'NOT_RESOLVED','x','none',0,0,0
          FROM estimate.estimate_line WHERE line_id='00000000-0000-0000-0000-000000000101';
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) nothing is written to a frozen revision''s run', n; END;
  BEGIN INSERT INTO estimate.calculation_run(revision_id,rule_version,input_hash,status,run_by,triggered_by)
        VALUES ('00000000-0000-0000-0000-0000000000a1','v2.0.0','h','SUCCEEDED','t-est','CONNECTOR');
  EXCEPTION WHEN check_violation THEN n:=n+1; RAISE NOTICE 'V2PASS(%) triggered_by is a closed vocabulary', n; END;
  IF n <> 13 THEN RAISE EXCEPTION 'expected 13 rejections, got %', n; END IF;
END $$;

-- 6. deleting the run (as delete_estimate does) removes every v2 output with it
DELETE FROM estimate.calculation_result WHERE run_id='00000000-0000-0000-0000-0000000000f1';
DELETE FROM estimate.calculation_run   WHERE run_id='00000000-0000-0000-0000-0000000000f1';
SELECT 'deleting a run cascades to staffing rows, weekly grid and line allocations' AS check,
       NOT EXISTS (SELECT 1 FROM estimate.staffing_row WHERE run_id='00000000-0000-0000-0000-0000000000f1')
   AND NOT EXISTS (SELECT 1 FROM estimate.role_allocation WHERE run_id='00000000-0000-0000-0000-0000000000f1')
   AND NOT EXISTS (SELECT 1 FROM estimate.line_allocation WHERE run_id='00000000-0000-0000-0000-0000000000f1') AS pass;
ROLLBACK;
