#!/usr/bin/env bash
# Why is there no delete button, and did the synchronisation finish?
#
# Both questions have the same trap: the screen can only show what the RUNNING
# IMAGE decides, and that image may not be the one you think. So this runs
# inside the deployed image itself and prints, in order:
#
#   1. the version and the deletion rules the image actually carries — if
#      BLOCKERS still lists usage_stats or a bare pattern_changes, the running
#      image predates v1.14.0 whatever the tag says
#   2. for a sample of Scope Items, exactly what the API would count as
#      blocking a deletion — the same query the detail endpoint runs
#   3. the synchronisation runs the database holds, with their status
#
#   infra/scripts/admincheck.sh <project-id> [region]
set -uo pipefail
PROJECT="${1:?usage: admincheck.sh <project-id> [region]}"
REGION="${2:-us-central1}"
INST="$PROJECT:$REGION:estimator-development"
API="estimator-api@$PROJECT.iam.gserviceaccount.com"
PGUSER_IAM="estimator-api@$PROJECT.iam"

IMAGE="$(gcloud run services describe estimator --project "$PROJECT" --region "$REGION" \
          --format='value(spec.template.spec.containers[0].image)' 2>/dev/null)"
[ -n "$IMAGE" ] || { echo "could not read the deployed image"; exit 1; }
echo "== the image the service runs =="
echo "   $IMAGE"

# 1. what the image's own code says. No '~' anywhere: it delimits --args.
PY='import json
from app.modules import scope_item_admin as a
print("BLOCKERS:", [k for k, _ in a.BLOCKERS])
print("REMOVED_WITH_ITEM:", list(a.REMOVED_WITH_ITEM))
try:
    from app import config
    print("ESTIMATOR_SYNC_JOB set:", bool(config.sync_job()))
except Exception as e:
    print("config.sync_job missing (image predates v1.14.0):", e)'

# 2. the dependants query, for the items most likely to be looked at
SQL1="
select s.si_id, s.lifecycle_status,
       (select count(*) from estimate.estimate_line where si_id = s.si_id)            as est_lines,
       (select count(*) from insight.estimate_event where si_id = s.si_id)            as est_events,
       (select count(*) from estimate.import_row where matched_si_id = s.si_id)       as imports,
       (select count(*) from govern.publication_event where si_id = s.si_id)          as publications,
       (select count(*) from govern.scope_item_candidate where published_si_id = s.si_id) as candidates,
       (select count(*) from insight.pattern_change where si_id = s.si_id and status <> 'OPEN')  as decided_changes,
       (select count(*) from insight.pattern_change where si_id = s.si_id and status =  'OPEN')  as open_changes,
       (select count(*) from insight.scope_item_usage_stats where si_id = s.si_id)    as usage_stats
  from gsim.scope_item s order by s.si_id limit 8;
"
SQL2="
select 'Scope Items with NOTHING blocking a deletion (v1.14.0 rules)' as check, count(*)::text as value
  from gsim.scope_item s
 where not exists (select 1 from estimate.estimate_line where si_id = s.si_id)
   and not exists (select 1 from insight.estimate_event where si_id = s.si_id)
   and not exists (select 1 from estimate.import_row where matched_si_id = s.si_id)
   and not exists (select 1 from govern.publication_event where si_id = s.si_id)
   and not exists (select 1 from govern.scope_item_candidate where published_si_id = s.si_id)
   and not exists (select 1 from insight.pattern_change where si_id = s.si_id and status <> 'OPEN')
union all
select 'Scope Items in total', count(*)::text from gsim.scope_item
union all
select 'rows the nightly job has written (usage stats)', count(*)::text from insight.scope_item_usage_stats
union all
select 'OPEN pattern changes', count(*)::text from insight.pattern_change where status = 'OPEN';
"
SQL3="
select sync_run_id, status, started_by, started_at::timestamp(0) as started,
       finished_at::timestamp(0) as finished,
       coalesce(impact_report->>'unchanged','-') as unchanged
  from capref.capability_sync_run order by sync_run_id desc limit 10;
"

gcloud run jobs delete estimator-admincheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
gcloud run jobs create estimator-admincheck --region "$REGION" --project "$PROJECT" \
  --image="$IMAGE" --service-account="$API" \
  --network=estimator-vpc --subnet=estimator-vpc --vpc-egress=private-ranges-only \
  --max-retries=0 --task-timeout=5m \
  --set-env-vars="^~^CLOUDSQL_INSTANCE=$INST~CLOUDSQL_AUTO_IAM=1~PGHOST=/cloudsql/$INST~PGDATABASE=estimator~PGUSER=$PGUSER_IAM" \
  --args="^~^sh~-c~cat /srv/VERSION 2>/dev/null || echo 'no VERSION in image'; python -c \"$PY\"; psql -v ON_ERROR_STOP=1 -c \"$SQL1\" -c \"$SQL2\" -c \"$SQL3\"" >/dev/null 2>&1 \
  || { echo "    job create FAILED"; exit 1; }

EXEC="$(gcloud run jobs execute estimator-admincheck --region "$REGION" --project "$PROJECT" --wait \
        --format='value(metadata.name)' 2>/dev/null)"
echo "   execution $EXEC"
echo
for _ in $(seq 1 18); do
  OUT="$(gcloud logging read "resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$EXEC\"" \
    --project "$PROJECT" --limit 120 --freshness=30m --order=asc --format='value(textPayload)' 2>/dev/null \
    | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|The proxy has")"
  case "$OUT" in *"sync_run_id"*|*"ERROR"*|*"Traceback"*) break ;; esac
  sleep 5
done
printf '%s\n' "${OUT:-    (logs not surfaced yet; re-read execution $EXEC)}"
gcloud run jobs delete estimator-admincheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1

echo
echo "== and the catalogue-sync job's own executions =="
gcloud run jobs executions list --job estimator-catalogue-sync --region "$REGION" --project "$PROJECT" \
  --limit 4 --format='table(metadata.name, status.runningCount, status.succeededCount, status.failedCount, metadata.creationTimestamp)' 2>&1 | head -7
LAST="$(gcloud run jobs executions list --job estimator-catalogue-sync --region "$REGION" --project "$PROJECT" \
        --limit 1 --format='value(metadata.name)' 2>/dev/null)"
if [ -n "$LAST" ]; then
  echo
  echo "== the tail of $LAST =="
  gcloud logging read "resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$LAST\"" \
    --project "$PROJECT" --limit 60 --freshness=6h --order=asc --format='value(textPayload)' 2>/dev/null \
    | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|The proxy has" | tail -25
else
  echo "   (the catalogue-sync job has never been executed)"
fi
