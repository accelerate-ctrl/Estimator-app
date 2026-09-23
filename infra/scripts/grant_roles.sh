#!/usr/bin/env bash
# Grant application roles to a Zennify account, through the in-VPC gate job.
#
# This is the bootstrap only: it exists so the first Administrator can reach
# the Access administration screen. Every later grant belongs in the
# application, where it is audited against the Administrator who made it.
#
#   infra/scripts/grant_roles.sh <project-id> <email> [ROLE ...] [--region us-central1]
#
# Default roles: ADMIN ESTIMATOR GSIM_STEWARD. The eight role codes are
# ESTIMATOR, GSIM_STEWARD, CAPABILITY_MAPPING_REVIEWER,
# OFFERING_MAPPING_REVIEWER, ESTIMATE_APPROVER, MARGIN_VIEWER, ADMIN, AUDITOR.
#
# The job's args are the psql invocation itself — deliberately no `sh -c`,
# because a shell would expand $$ and any other dollar in the statement.
set -uo pipefail
PROJECT="${1:?usage: grant_roles.sh <project-id> <email> [ROLE ...]}"
EMAIL_RAW="${2:?e-mail required}"
shift 2
REGION="us-central1"
ROLES=()
while [ $# -gt 0 ]; do
  case "$1" in
    --region) REGION="$2"; shift 2 ;;
    *) ROLES+=("$1"); shift ;;
  esac
done
[ ${#ROLES[@]} -eq 0 ] && ROLES=(ADMIN ESTIMATOR GSIM_STEWARD)

EMAIL="$(printf '%s' "$EMAIL_RAW" | tr '[:upper:]' '[:lower:]')"
case "$EMAIL" in
  *@zennify.com) ;;
  *) echo "refusing: the workspace is restricted to @zennify.com accounts"; exit 2 ;;
esac

ARRAY=""
for r in "${ROLES[@]}"; do
  case "$r" in
    ESTIMATOR|GSIM_STEWARD|CAPABILITY_MAPPING_REVIEWER|OFFERING_MAPPING_REVIEWER|ESTIMATE_APPROVER|MARGIN_VIEWER|ADMIN|AUDITOR) ;;
    *) echo "refusing: '$r' is not one of the application's role codes"; exit 2 ;;
  esac
  ARRAY="${ARRAY:+$ARRAY,}'$r'"
done

SQL="INSERT INTO auth.app_user (user_id, email) VALUES ('$EMAIL','$EMAIL') ON CONFLICT (user_id) DO NOTHING; \
INSERT INTO auth.user_role (user_id, role_code, granted_by) \
SELECT '$EMAIL', r, 'bootstrap' FROM unnest(ARRAY[$ARRAY]) r ON CONFLICT DO NOTHING; \
SELECT user_id AS account, string_agg(role_code, ', ' ORDER BY role_code) AS roles \
FROM auth.user_role WHERE user_id = '$EMAIL' GROUP BY user_id;"

echo "Granting ${ROLES[*]} to $EMAIL in $PROJECT ..."
gcloud run jobs execute estimator-db-gate --region "$REGION" --project "$PROJECT" --wait \
  --args="^~^psql~-v~ON_ERROR_STOP=1~-c~$SQL" \
  || echo "execution failed - the logs below say why"

echo
echo "Result:"
sleep 5
# Scope the log read to THIS execution.
#
# These scripts used to read `--freshness=10m` filtered only by job name, so the
# "proof" printed underneath could belong to somebody else's run of the same job
# minutes earlier — or to the previous attempt of this one. Two people applying
# grants at once, or a retry, and the output says the opposite of what just
# happened. The execution name is captured from the execute call and every log
# read is filtered by it (the pattern admincheck.sh already uses).
EXECUTION="$(gcloud run jobs executions list --job "estimator-db-gate" --region "$REGION" --project "$PROJECT" \
  --limit 1 --sort-by=~createTime --format='value(name)' 2>/dev/null || true)"
if [ -n "$EXECUTION" ]; then
  LOG_FILTER="labels.\"run.googleapis.com/execution_name\"=\"$EXECUTION\""
else
  LOG_FILTER="resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"estimator-db-gate\""
  echo "   (could not read the execution name; falling back to the job-wide log window,"
  echo "    which may show another run of the same job)"
fi
gcloud logging read "$LOG_FILTER" \
  --project "$PROJECT" --limit 30 --freshness=10m --format='value(textPayload)' \
  | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|GCSFuse|severity=INFO"
