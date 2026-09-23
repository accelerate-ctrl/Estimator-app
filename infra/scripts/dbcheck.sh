#!/usr/bin/env bash
# Prove (or disprove) that the API service account can log in to Cloud SQL,
# isolated from IAP, the browser and the application code.
#   infra/scripts/dbcheck.sh <project-id> [region] [image-tag]
set -uo pipefail
PROJECT="${1:?usage: dbcheck.sh <project-id> [region] [tag]}"
REGION="${2:-us-central1}"
TAG="${3:-v1.0.0}"
INST="$PROJECT:$REGION:estimator-development"
API="estimator-api@$PROJECT.iam.gserviceaccount.com"
PGUSER_IAM="estimator-api@$PROJECT.iam"
IMAGE="$REGION-docker.pkg.dev/$PROJECT/estimator/estimator:$TAG"

echo "== A. environment on the serving revision =="
gcloud run services describe estimator --region "$REGION" --project "$PROJECT" --format=json \
| python3 -c '
import json, sys
c = json.load(sys.stdin)["spec"]["template"]["spec"]["containers"][0]
for e in c.get("env", []):
    v = e.get("value")
    print("   ", e["name"], "=", repr(v) if v is not None else "<from secret>")
required = {e["name"] for e in c.get("env", [])}
for want in ("CLOUDSQL_INSTANCE", "CLOUDSQL_AUTO_IAM", "ESTIMATOR_IAP_AUDIENCE", "DATABASE_URL"):
    print(("    OK  " if want in required else "    MISSING  ") + want)
'

echo
echo "== B. IAM roles held by the API identity =="
for R in cloudsql.client cloudsql.instanceUser; do
  if gcloud projects get-iam-policy "$PROJECT" --flatten='bindings[].members' \
       --filter="bindings.role:$R AND bindings.members:$API" --format='value(bindings.role)' | grep -q .; then
    echo "    OK  roles/$R"
  else
    echo "    MISSING  roles/$R"
  fi
done

echo
echo "== C. isolated login test (bare psql as the API identity) =="
gcloud run jobs delete estimator-dbcheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
gcloud run jobs create estimator-dbcheck --region "$REGION" --project "$PROJECT" \
  --image="$IMAGE" --service-account="$API" \
  --network=estimator-vpc --subnet=estimator-vpc --vpc-egress=private-ranges-only \
  --max-retries=0 --task-timeout=3m \
  --set-env-vars="^~^CLOUDSQL_INSTANCE=$INST~CLOUDSQL_AUTO_IAM=1~PGHOST=/cloudsql/$INST~PGDATABASE=estimator~PGUSER=$PGUSER_IAM" \
  --args="^~^sh~-c~psql -tAc 'select current_user' && echo DBCHECK_LOGIN_OK" \
  || { echo "    job create FAILED (see error above)"; exit 1; }

gcloud run jobs execute estimator-dbcheck --region "$REGION" --project "$PROJECT" --wait \
  && echo "    execution reported SUCCESS" || echo "    execution reported FAILURE"

echo
echo "== D. what the test actually printed =="
sleep 5
# Scope the log read to THIS execution.
#
# These scripts used to read `--freshness=10m` filtered only by job name, so the
# "proof" printed underneath could belong to somebody else's run of the same job
# minutes earlier — or to the previous attempt of this one. Two people applying
# grants at once, or a retry, and the output says the opposite of what just
# happened. The execution name is captured from the execute call and every log
# read is filtered by it (the pattern admincheck.sh already uses).
EXECUTION="$(gcloud run jobs executions list --job "estimator-dbcheck" --region "$REGION" --project "$PROJECT" \
  --limit 1 --sort-by=~createTime --format='value(name)' 2>/dev/null || true)"
if [ -n "$EXECUTION" ]; then
  LOG_FILTER="labels.\"run.googleapis.com/execution_name\"=\"$EXECUTION\""
else
  LOG_FILTER="resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"estimator-dbcheck\""
  echo "   (could not read the execution name; falling back to the job-wide log window,"
  echo "    which may show another run of the same job)"
fi
gcloud logging read "$LOG_FILTER" \
  --project "$PROJECT" --limit 25 --freshness=10m --format='value(textPayload)' \
  | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started"
