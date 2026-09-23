#!/usr/bin/env bash
# Prove a person's database access, end to end, the way the console describes it.
#
# Three things must agree for someone to log in to the database as themselves:
#   1. a Cloud SQL IAM user with their address exists on the instance
#   2. their account holds roles/cloudsql.client and roles/cloudsql.instanceUser
#   3. the database has them as a member of estimator_readonly (READ) or
#      estimator_superuser (READ_WRITE)
# Terraform does 1 and 2 from database_users; the gate job does 3. This checks
# all three and prints one line per address, or the whole list with no address.
#
#   infra/scripts/db_access_check.sh <project-id> [email] [--region us-central1]
set -uo pipefail
PROJECT="${1:?usage: db_access_check.sh <project-id> [email] [--region us-central1]}"
shift
EMAIL=""
REGION="us-central1"
while [ $# -gt 0 ]; do
  case "$1" in
    --region) REGION="$2"; shift 2 ;;
    *) EMAIL="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')"; shift ;;
  esac
done
JOB=estimator-db-gate
INSTANCE="$(gcloud sql instances list --project "$PROJECT" --filter='name~^estimator-' --format='value(name)' | head -1)"
if [ -z "$INSTANCE" ]; then echo "no estimator-* Cloud SQL instance in $PROJECT"; exit 2; fi
STATE="$(gcloud sql instances describe "$INSTANCE" --project "$PROJECT" --format='value(state,settings.activationPolicy)')"
echo "== $INSTANCE ($STATE) =="

echo
echo "== 1. Cloud SQL IAM users =="
gcloud sql users list --instance "$INSTANCE" --project "$PROJECT" --filter='type=CLOUD_IAM_USER' --format='table(name,type)' \
  | { if [ -n "$EMAIL" ]; then grep -i -E "NAME|$EMAIL" || echo "   $EMAIL: NO Cloud SQL user (terraform apply with the address in database_users)"; else cat; fi; }

echo
echo "== 2. IAM bindings on the project =="
for role in roles/cloudsql.client roles/cloudsql.instanceUser; do
  MEMBERS="$(gcloud projects get-iam-policy "$PROJECT" --flatten='bindings[].members' \
    --filter="bindings.role=$role AND bindings.members~^user:" --format='value(bindings.members)' | sed 's/^user://')"
  if [ -n "$EMAIL" ]; then
    if printf '%s\n' "$MEMBERS" | grep -qix "$EMAIL"; then echo "   $role: $EMAIL yes"; else echo "   $role: $EMAIL NO"; fi
  else
    echo "   $role:"; printf '%s\n' "$MEMBERS" | sed 's/^/      /'
  fi
done

echo
echo "== 3. in-database membership (through the gate job, as postgres) =="
WHERE="m.rolname LIKE '%@%' AND m.rolname NOT LIKE '%.iam'"
[ -n "$EMAIL" ] && WHERE="m.rolname = '$EMAIL'"
SQL="SELECT m.rolname AS account, string_agg(r.rolname, ', ' ORDER BY r.rolname) AS member_of \
FROM pg_auth_members am \
JOIN pg_roles r ON r.oid = am.roleid AND r.rolname IN ('estimator_readonly','estimator_superuser') \
JOIN pg_roles m ON m.oid = am.member WHERE $WHERE GROUP BY m.rolname ORDER BY 1;"
gcloud run jobs execute "$JOB" --region "$REGION" --project "$PROJECT" --wait \
  --args="^~^psql~-v~ON_ERROR_STOP=1~-c~$SQL" \
  || echo "   the execution failed (a stopped Development instance is the usual reason; RUNBOOK.md §2)"
sleep 5
# Scope the log read to THIS execution.
#
# These scripts used to read `--freshness=10m` filtered only by job name, so the
# "proof" printed underneath could belong to somebody else's run of the same job
# minutes earlier — or to the previous attempt of this one. Two people applying
# grants at once, or a retry, and the output says the opposite of what just
# happened. The execution name is captured from the execute call and every log
# read is filtered by it (the pattern admincheck.sh already uses).
EXECUTION="$(gcloud run jobs executions list --job "$JOB" --region "$REGION" --project "$PROJECT" \
  --limit 1 --sort-by=~createTime --format='value(name)' 2>/dev/null || true)"
if [ -n "$EXECUTION" ]; then
  LOG_FILTER="labels.\"run.googleapis.com/execution_name\"=\"$EXECUTION\""
else
  LOG_FILTER="resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"$JOB\""
  echo "   (could not read the execution name; falling back to the job-wide log window,"
  echo "    which may show another run of the same job)"
fi
gcloud logging read "$LOG_FILTER" \
  --project "$PROJECT" --limit 30 --freshness=10m --format='value(textPayload)' \
  | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|GCSFuse|severity=INFO" \
  | tac

echo
echo "All three must hold. Then, from Cloud Shell or any machine with a route to the VPC:"
echo "  ./cloud-sql-proxy --auto-iam-authn --private-ip --port 5433 $PROJECT:$REGION:$INSTANCE &"
echo "  psql \"host=127.0.0.1 port=5433 dbname=estimator user=${EMAIL:-name@zennify.com} sslmode=disable\""
echo "or Cloud SQL Studio: https://console.cloud.google.com/sql/instances/$INSTANCE/studio?project=$PROJECT"
