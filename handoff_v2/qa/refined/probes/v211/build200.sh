#!/bin/sh
# A release 2.0.0 database built and used the Cloud SQL way: gate as csql_admin, estimates through the 2.0.0 API as the API user.
S=/tmp/claude-0/-home-user-Estimator-app/2d47641a-4c66-5175-8b49-f8e0c97b49d1/scratchpad; P=/home/user/Estimator-app/handoff_v2/qa/refined/probes
su postgres -c "psql -p 5433 -qc 'DROP DATABASE IF EXISTS estimator_qa' -c \"CREATE DATABASE estimator_qa OWNER csql_admin ENCODING 'UTF8' TEMPLATE template0 LC_COLLATE 'C.UTF-8' LC_CTYPE 'C.UTF-8'\""
$S/qa/csql/run_gate.sh 13948ec $S/w200 > $S/qa/csql/gate200.txt 2>&1; echo "2.0.0 gate EXIT $? $(tail -1 $S/qa/csql/gate200.txt)"
export DATABASE_URL= PGHOST=localhost PGPORT=5433 PGUSER="estimator-api@x.iam" PGPASSWORD=pg PGDATABASE=estimator_qa ESTIMATOR_ENV=local PYTHONDONTWRITEBYTECODE=1
cd $S/w200/backend && PYTHONPATH=$PWD ../.venv/bin/python $S/w211/qa/release/populate_2_0_0.py $S/w200 $S/qa/csql/populated.json > /dev/null 2>&1; echo "populate EXIT $?"
PYTHONPATH=$PWD ../.venv/bin/python $P/p12/upg200_seed_p12.py $S/qa/csql/upg.json > /dev/null 2>&1; echo "seed EXIT $?"
