#!/usr/bin/env bash
# What did migration 0008 actually do to this database?
#
# migrate.py applies each migration through psycopg2 and never echoes result
# rows, so the two functions at the end of 0008 — sync_estimating_factor_config
# and ground_provenance — run silently. Their effect is visible only in the data,
# which is what this reads:
#
#   * the estimating factor is classified two ways (FIXED / PER_UNIT)
#   * every Platform bridge is graded against the catalogue alone
#     (NAME / STRUCTURE / UNVERIFIED) and the unverifiable ones no longer sit
#     APPROVED
#   * nothing in the mapping layer still cites the prototype as its reason
#   * the three rails still return what they returned before
#
# Read-only. It creates a one-off Cloud Run job, runs SELECTs, and deletes it.
#   infra/scripts/groundcheck.sh <project-id> [region] [image-tag]
set -uo pipefail
PROJECT="${1:?usage: groundcheck.sh <project-id> [region] [tag]}"
REGION="${2:-us-central1}"
TAG="${3:-v1.9.1-7882c7d}"
INST="$PROJECT:$REGION:estimator-development"
API="estimator-api@$PROJECT.iam.gserviceaccount.com"
PGUSER_IAM="estimator-api@$PROJECT.iam"
IMAGE="$REGION-docker.pkg.dev/$PROJECT/estimator/estimator:$TAG"

# No '~' anywhere in this SQL: it is the delimiter gcloud uses for --args.
SQL="
select 'A current release' as check, release_label || ' (release_id ' || release_id || ')' as value
  from capref.capability_release where is_current
union all
select 'B estimating factor: governed texts', count(*)::text from gsim.estimating_factor
union all
select 'C estimating factor: classified', string_agg(behaviour || '=' || n, ', ' order by behaviour)
  from (select behaviour, count(*) n from gsim.estimating_factor_config group by 1) z
union all
select 'D factor texts with no classification', count(*)::text
  from gsim.estimating_factor f
  left join gsim.estimating_factor_config c on c.factor_text = f.factor_text
 where c.factor_text is null
union all
select 'E platform bridges by grounding', string_agg(grounding || '=' || n, ', ' order by grounding)
  from (select grounding, count(*) n from mapping.v_platform_bridge_verification group by 1) z
union all
select 'F platform bridges by status', string_agg(mapping_status || '=' || n, ', ' order by mapping_status)
  from (select mapping_status, count(*) n from mapping.platform_l3_link group by 1) z
union all
select 'G unverifiable bridges still APPROVED (must be 0)', count(*)::text
  from mapping.v_platform_bridge_verification
 where grounding = 'UNVERIFIED' and witnessing_l4_rows = 0 and mapping_status = 'APPROVED'
union all
select 'H rows still citing the prototype (must be 0)',
       ( (select count(*) from mapping.platform_l3_link where rationale like 'Prototype%')
       + (select count(*) from mapping.group_l4_link where evidence like 'witnessed by SI-%')
       + (select count(*) from mapping.scope_item_feature_link where rationale like 'Prototype%')
       + (select count(*) from mapping.scope_item_classification where rationale like 'Prototype%') )::text
union all
select 'I items the CAPABILITY rail can return', count(distinct c.si_id)::text
  from mapping.v_scope_item_capability c
  join capref.capability_release r on r.release_id = c.release_id and r.is_current
union all
select 'J items the OFFERING rail can return', count(distinct o.si_id)::text
  from mapping.v_scope_item_offering o
  join capref.capability_release r on r.release_id = o.release_id and r.is_current
union all
select 'K items the PLATFORM rail returns', count(*)::text from mapping.filter_by_platform(NULL, NULL)
union all
select 'L migration 0008 objects present',
       (to_regclass('mapping.v_platform_bridge_verification') is not null
        and exists (select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                     where n.nspname = 'gsim' and p.proname = 'sync_estimating_factor_config'))::text
order by 1;
"

echo "== grounding check on $INST =="
gcloud run jobs delete estimator-groundcheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
gcloud run jobs create estimator-groundcheck --region "$REGION" --project "$PROJECT" \
  --image="$IMAGE" --service-account="$API" \
  --network=estimator-vpc --subnet=estimator-vpc --vpc-egress=private-ranges-only \
  --max-retries=0 --task-timeout=5m \
  --set-env-vars="^~^CLOUDSQL_INSTANCE=$INST~CLOUDSQL_AUTO_IAM=1~PGHOST=/cloudsql/$INST~PGDATABASE=estimator~PGUSER=$PGUSER_IAM" \
  --args="^~^sh~-c~psql -v ON_ERROR_STOP=1 -c \"$SQL\"" \
  || { echo "    job create FAILED (see error above)"; exit 1; }

gcloud run jobs execute estimator-groundcheck --region "$REGION" --project "$PROJECT" --wait \
  && echo "    execution reported SUCCESS" || echo "    execution reported FAILURE"

echo
echo "== what it printed =="
# Cloud Logging ingests asynchronously: a job that has only just exited usually
# has nothing readable yet, and a fixed short wait prints an empty table while
# the numbers sit in Logging unread. Poll until the first row of the result
# appears (up to ~90s), and read oldest-first so the table reads top to bottom.
LOGS=""
for _ in $(seq 1 18); do
  LOGS="$(gcloud logging read "resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"estimator-groundcheck\"" \
    --project "$PROJECT" --limit 60 --freshness=10m --order=asc --format='value(textPayload)' 2>/dev/null \
    | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|The proxy has")"
  case "$LOGS" in
    *"A current release"*) break ;;
    *"ERROR:"*)            break ;;
  esac
  sleep 5
done
if [ -z "$LOGS" ]; then
  echo "    (Cloud Logging has not surfaced the output yet — re-read it with:)"
  echo "    gcloud logging read 'resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"estimator-groundcheck\"' \\"
  echo "      --project $PROJECT --limit 60 --freshness=30m --order=asc --format='value(textPayload)'"
else
  printf '%s\n' "$LOGS"
fi

gcloud run jobs delete estimator-groundcheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
