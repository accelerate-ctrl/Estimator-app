#!/usr/bin/env bash
# Did the Reference Synchronisation actually run, and what did it record?
#
# The screen's button starts the estimator-catalogue-sync job and then re-reads
# the run list for a couple of minutes. The job stages four Pillar workbooks
# from a GCS FUSE mount, which is not fast — so "the button said it started and
# nothing appeared" has two very different causes, and this tells them apart:
#
#   1. the job is still running, or finished after the screen stopped looking
#   2. the job failed, and the reason is in its log
#
# It prints the recent executions, the tail of the newest one's log, and the
# runs the database actually holds — the same list the screen reads.
#
#   infra/scripts/synccheck.sh <project-id> [region]
set -uo pipefail
PROJECT="${1:?usage: synccheck.sh <project-id> [region]}"
REGION="${2:-us-central1}"
INST="$PROJECT:$REGION:estimator-development"
API="estimator-api@$PROJECT.iam.gserviceaccount.com"
PGUSER_IAM="estimator-api@$PROJECT.iam"

echo "== recent executions of estimator-catalogue-sync =="
gcloud run jobs executions list --job estimator-catalogue-sync --region "$REGION" --project "$PROJECT" \
  --limit 5 --format='table(metadata.name, status.runningCount, status.succeededCount, status.failedCount, metadata.creationTimestamp)' 2>&1 | head -8

EXEC="$(gcloud run jobs executions list --job estimator-catalogue-sync --region "$REGION" --project "$PROJECT" \
        --limit 1 --format='value(metadata.name)' 2>/dev/null)"
if [ -n "$EXEC" ]; then
  echo
  echo "== what the newest execution ($EXEC) logged =="
  gcloud logging read "resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$EXEC\"" \
    --project "$PROJECT" --limit 60 --freshness=6h --order=asc --format='value(textPayload)' 2>/dev/null \
    | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|The proxy has" \
    | tail -30
else
  echo "    (no execution has ever been created — the button has not reached Cloud Run)"
fi

# The runs table is on a private-IP instance, so it is read from inside the VPC.
IMAGE="$(gcloud run services describe estimator --project "$PROJECT" --region "$REGION" \
          --format='value(spec.template.spec.containers[0].image)' 2>/dev/null)"
[ -n "$IMAGE" ] || { echo "could not read the deployed image"; exit 1; }

SQL="
select r.sync_run_id, r.status, r.started_by, r.started_at::timestamp(0) as started,
       r.finished_at::timestamp(0) as finished,
       coalesce(r.impact_report->>'unchanged', '-') as unchanged,
       coalesce((select count(*)::text from capref.capability_sync_issue i where i.sync_run_id = r.sync_run_id), '0') as issues
  from capref.capability_sync_run r order by r.sync_run_id desc limit 10;
"
echo
echo "== the runs the database holds (what the screen lists) =="
gcloud run jobs delete estimator-synccheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
gcloud run jobs create estimator-synccheck --region "$REGION" --project "$PROJECT" \
  --image="$IMAGE" --service-account="$API" \
  --network=estimator-vpc --subnet=estimator-vpc --vpc-egress=private-ranges-only \
  --max-retries=0 --task-timeout=5m \
  --set-env-vars="^~^CLOUDSQL_INSTANCE=$INST~CLOUDSQL_AUTO_IAM=1~PGHOST=/cloudsql/$INST~PGDATABASE=estimator~PGUSER=$PGUSER_IAM" \
  --args="^~^sh~-c~psql -v ON_ERROR_STOP=1 -c \"$SQL\"" >/dev/null 2>&1 \
  || { echo "    job create FAILED"; exit 1; }
E2="$(gcloud run jobs execute estimator-synccheck --region "$REGION" --project "$PROJECT" --wait \
      --format='value(metadata.name)' 2>/dev/null)"
for _ in $(seq 1 18); do
  OUT="$(gcloud logging read "resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$E2\"" \
    --project "$PROJECT" --limit 60 --freshness=30m --order=asc --format='value(textPayload)' 2>/dev/null \
    | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|The proxy has")"
  case "$OUT" in *"sync_run_id"*|*"ERROR:"*) break ;; esac
  sleep 5
done
printf '%s\n' "${OUT:-    (logs not surfaced yet; re-read execution $E2)}"
gcloud run jobs delete estimator-synccheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
