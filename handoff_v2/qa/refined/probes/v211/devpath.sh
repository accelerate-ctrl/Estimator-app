#!/bin/sh
# Development's path, the Cloud SQL way: 2.0.0 database with estimates and a NEW-row import -> a steward approval ->
# 2.1.0's gate (v2.0.0 stays active) -> the window on 2.1.0 -> 2.1.1's gate -> after.
S=/tmp/claude-0/-home-user-Estimator-app/2d47641a-4c66-5175-8b49-f8e0c97b49d1/scratchpad; V=/home/user/Estimator-app/handoff_v2/qa/refined/probes/v211
$S/qa/csql/build200.sh
export DATABASE_URL= PGHOST=localhost PGPORT=5433 PGPASSWORD=pg PGDATABASE=estimator_qa ESTIMATOR_ENV=local PYTHONDONTWRITEBYTECODE=1
(cd $S/w200/backend && PGUSER="estimator-api@x.iam" PYTHONPATH=$PWD ../.venv/bin/python $V/import_200.py $S/qa/csql/new_import.json)
PGUSER=csql_admin psql -qAtc "UPDATE mapping.platform_l3_link SET mapping_status='APPROVED', reviewed_by='steward@zennify.com', reviewed_at=now() WHERE ctid IN (SELECT ctid FROM mapping.platform_l3_link LIMIT 1)"
Q="SELECT r.run_id, md5(row_to_json(r)::text), (SELECT md5(coalesce(string_agg(row_to_json(s)::text,'|' ORDER BY s::text),'')) FROM estimate.staffing_row s WHERE s.run_id=r.run_id) FROM estimate.calculation_run r ORDER BY 1"
PGUSER=csql_admin psql -AtF'|' -c "$Q" > $S/qa/csql/dev_runs0.txt
$S/qa/csql/run_gate.sh 63ef7f7 $S/w210 > $S/qa/csql/dev_gate210.txt 2>&1; echo "2.1.0 gate EXIT $?: $(grep -E '^WARNING: the active|does not apply' $S/qa/csql/dev_gate210.txt | cut -c1-120 | tr '\n' ' ')"
echo "== on 2.1.0 with v2.0.0 active"; (cd $S/w210/backend && PGUSER="estimator-api@x.iam" PYTHONPATH=$PWD ../.venv/bin/python $V/check_dev_window.py $S/qa/csql/new_import.json 2>&1 | cut -c1-400)
$S/qa/csql/run_gate.sh 87c04c4 $S/w211 > $S/qa/csql/dev_gate211.txt 2>&1; echo "2.1.1 gate EXIT $?: $(grep -E '^rule set v2.1|^rule set:|does not apply|ABORT' $S/qa/csql/dev_gate211.txt | cut -c1-260 | tr '\n' ' ')"
echo "== on 2.1.1"; (cd $S/w211/backend && PGUSER="estimator-api@x.iam" PYTHONPATH=$PWD ../.venv/bin/python $V/check_dev_window.py $S/qa/csql/new_import.json 2>&1 | cut -c1-500)
PGUSER=csql_admin psql -AtF'|' -c "$Q" > $S/qa/csql/dev_runs1.txt
echo "earlier runs changed: $(join -t'|' $S/qa/csql/dev_runs0.txt $S/qa/csql/dev_runs1.txt | awk -F'|' '$2!=$4 || $3!=$5' | wc -l) of $(wc -l < $S/qa/csql/dev_runs0.txt)"
echo "== every estimate after 2.1.1 against the independent calculation"; (cd $S/w211/backend && PGUSER="estimator-api@x.iam" PYTHONPATH=$PWD ../.venv/bin/python $V/check_open_estimates.py 2>&1 | cut -c1-300)
$S/qa/csql/run_gate.sh 87c04c4 $S/w211 > $S/qa/csql/dev_gate211b.txt 2>&1; echo "second 2.1.1 deploy EXIT $?: $(grep -E '^rule set:' $S/qa/csql/dev_gate211b.txt)"
PGUSER=csql_admin psql -AtF'|' -c "$Q" > $S/qa/csql/dev_runs2.txt; cmp -s $S/qa/csql/dev_runs1.txt $S/qa/csql/dev_runs2.txt && echo "second deploy: every run byte for byte unchanged"
