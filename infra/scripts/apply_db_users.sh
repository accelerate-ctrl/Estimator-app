#!/usr/bin/env bash
# Apply the environment's database_users to the database now, without a deploy.
#
# Terraform creates the Cloud SQL IAM users and the two IAM bindings; the
# in-database level (estimator_readonly / estimator_superuser) is granted by
# db/bootstrap/apply_db_users.sh inside the gate job, which runs on every deploy.
# Between deploys — a request marked to be applied under Access → Database
# access — this executes that one step, then prints what the database says.
#
#   infra/scripts/apply_db_users.sh <project-id> [region]
#
# The path is relative because the image's working directory is /srv, where db/
# sits (Dockerfile: WORKDIR /srv, COPY db db), and qa/infra/check_scripts.py runs
# the same command from the repository root.
#
# Run it AFTER `terraform apply` in the environment's directory: the script
# reads ESTIMATOR_DB_USERS from the gate job's own environment, which is where
# Terraform put the map. Then mark the request applied in the console; the
# console checks pg_auth_members before it accepts the mark.
set -uo pipefail
PROJECT="${1:?usage: apply_db_users.sh <project-id> [region]}"
REGION="${2:-us-central1}"
JOB=estimator-db-gate

echo "== applying database_users in $PROJECT ($REGION) =="
gcloud run jobs execute "$JOB" --region "$REGION" --project "$PROJECT" --wait \
  --args="^~^sh~-c~sh db/bootstrap/apply_db_users.sh" \
  || echo "   the execution failed - the log below says why (a stopped Development instance is the usual reason; RUNBOOK.md §2)"

echo
echo "== output =="
sleep 5
gcloud logging read "resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"$JOB\"" \
  --project "$PROJECT" --limit 40 --freshness=10m --format='value(textPayload)' \
  | grep "apply_db_users" | tac

echo
echo "Every address in database_users must appear as a member above at its level."
echo "One reported 'has no database login yet' means terraform apply has not created"
echo "the Cloud SQL user: apply, then run this again."
