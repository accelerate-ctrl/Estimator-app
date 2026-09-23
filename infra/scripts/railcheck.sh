#!/usr/bin/env bash
# Why does the Platform rail work while Capability and Offering return nothing?
#
# The three filters do not rest on the same thing. filter_by_platform reads the
# GSIM directly, so it works on a bare seed. filter_by_capability and
# filter_by_offering both read mapping.v_scope_item_feature, which joins
# mapping.group_l4_link ON mapping_status = 'APPROVED', and both are keyed on a
# release_id. So the rails go empty for exactly two reasons, and this tells them
# apart without changing anything:
#
#   1. the Group bridges are not APPROVED on this database, or
#   2. they are APPROVED against a release that is no longer the current one
#      (a catalogue synchronisation moved it forward underneath them).
#
# Read-only. It creates a one-off Cloud Run job, runs SELECTs, and deletes it.
#   infra/scripts/railcheck.sh <project-id> [region] [image-tag]
set -uo pipefail
PROJECT="${1:?usage: railcheck.sh <project-id> [region] [tag]}"
REGION="${2:-us-central1}"
TAG="${3:-v1.6.0-2f9dfd5}"
INST="$PROJECT:$REGION:estimator-development"
API="estimator-api@$PROJECT.iam.gserviceaccount.com"
PGUSER_IAM="estimator-api@$PROJECT.iam"
IMAGE="$REGION-docker.pkg.dev/$PROJECT/estimator/estimator:$TAG"

SQL="
select 'A current release' as check, release_label || ' (release_id ' || release_id || ')' as value
  from capref.capability_release where is_current
union all
select 'B releases present', string_agg(release_label || case when is_current then ' CURRENT' else '' end, ', ' order by release_id)
  from capref.capability_release
union all
select 'C platform_l3_link by status+release', string_agg(mapping_status || ' rel' || release_id || '=' || n, ', ')
  from (select mapping_status, release_id, count(*) n from mapping.platform_l3_link group by 1,2) z
union all
select 'D group_l4_link by status+release', string_agg(mapping_status || ' rel' || release_id || '=' || n, ', ')
  from (select mapping_status, release_id, count(*) n from mapping.group_l4_link group by 1,2) z
union all
select 'E feature_link by status+release', string_agg(mapping_status || ' rel' || release_id || '=' || n, ', ')
  from (select mapping_status, release_id, count(*) n from mapping.scope_item_feature_link group by 1,2) z
union all
select 'F items the CAPABILITY rail can return', count(distinct c.si_id)::text
  from mapping.v_scope_item_capability c
  join capref.capability_release r on r.release_id = c.release_id and r.is_current
union all
select 'G items the OFFERING rail can return', count(distinct o.si_id)::text
  from mapping.v_scope_item_offering o
  join capref.capability_release r on r.release_id = o.release_id and r.is_current
union all
select 'H items the PLATFORM rail returns', count(*)::text from mapping.filter_by_platform(NULL, NULL)
union all
select 'I published scope items', count(*)::text from gsim.scope_item where lifecycle_status = 'PUBLISHED'
order by 1;
"

echo "== rail diagnosis on $INST =="
gcloud run jobs delete estimator-railcheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
gcloud run jobs create estimator-railcheck --region "$REGION" --project "$PROJECT" \
  --image="$IMAGE" --service-account="$API" \
  --network=estimator-vpc --subnet=estimator-vpc --vpc-egress=private-ranges-only \
  --max-retries=0 --task-timeout=5m \
  --set-env-vars="^~^CLOUDSQL_INSTANCE=$INST~CLOUDSQL_AUTO_IAM=1~PGHOST=/cloudsql/$INST~PGDATABASE=estimator~PGUSER=$PGUSER_IAM" \
  --args="^~^sh~-c~psql -v ON_ERROR_STOP=1 -c \"$SQL\"" \
  || { echo "    job create FAILED (see error above)"; exit 1; }

gcloud run jobs execute estimator-railcheck --region "$REGION" --project "$PROJECT" --wait \
  && echo "    execution reported SUCCESS" || echo "    execution reported FAILURE"

echo
echo "== what it printed =="
sleep 5
# Scope the log read to THIS execution.
#
# These scripts used to read `--freshness=10m` filtered only by job name, so the
# "proof" printed underneath could belong to somebody else's run of the same job
# minutes earlier — or to the previous attempt of this one. Two people applying
# grants at once, or a retry, and the output says the opposite of what just
# happened. The execution name is captured from the execute call and every log
# read is filtered by it (the pattern admincheck.sh already uses).
EXECUTION="$(gcloud run jobs executions list --job "estimator-railcheck" --region "$REGION" --project "$PROJECT" \
  --limit 1 --sort-by=~createTime --format='value(name)' 2>/dev/null || true)"
if [ -n "$EXECUTION" ]; then
  LOG_FILTER="labels.\"run.googleapis.com/execution_name\"=\"$EXECUTION\""
else
  LOG_FILTER="resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"estimator-railcheck\""
  echo "   (could not read the execution name; falling back to the job-wide log window,"
  echo "    which may show another run of the same job)"
fi
gcloud logging read "$LOG_FILTER" \
  --project "$PROJECT" --limit 60 --freshness=10m --format='value(textPayload)' \
  | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|The proxy has"

gcloud run jobs delete estimator-railcheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
