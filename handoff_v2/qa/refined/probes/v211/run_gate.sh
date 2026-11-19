#!/bin/sh
# Run the db-gate job's script of a commit (extracted from infra/modules/estimator/main.tf) in a worktree of that commit,
# as the Cloud SQL-like user csql_admin (NOSUPERUSER, CREATEROLE, CREATEDB, member of cloudsqlsuperuser) on port 5433.
#   run_gate.sh <commit> <worktree>
S=/tmp/claude-0/-home-user-Estimator-app/2d47641a-4c66-5175-8b49-f8e0c97b49d1/scratchpad
C=$1; W=$2
sed -e 's/\${google_sql_user.api.name}/estimator-api@x.iam/; s/\${google_sql_user.jobs.name}/estimator-jobs@x.iam/' $S/qa/gate_$C.sh | sed 's/^          //' > $S/qa/csql/gate_$C.run.sh
cd $W
PATH=$S/qa/csql/bin:$PATH PYTHONPATH=$W/backend DATABASE_URL= PGHOST=localhost PGPORT=5433 PGUSER=csql_admin PGPASSWORD=pg PGDATABASE=estimator_qa ESTIMATOR_ENV=local ESTIMATOR_DB_USERS= \
  sh $S/qa/csql/gate_$C.run.sh
