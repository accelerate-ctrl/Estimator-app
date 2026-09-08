#!/usr/bin/env bash
# Which Platform bridges can the catalogue not verify, and what depends on them?
#
# mapping.ground_provenance() demotes an APPROVED Platform bridge the catalogue
# cannot verify back to IN_REVIEW — but it runs only when migration 0008 is
# applied and in the Makefile's seed target. infra/scripts/approve_seeded_bridges.sh
# approves every Platform bridge in one statement, so a bulk approval run after
# the migration puts the unverifiable ones back to APPROVED and nothing demotes
# them again. groundcheck's row G is how you find out; this is how you decide.
#
# It prints three things:
#
#   1. the unverifiable-but-approved bridges themselves, by name
#   2. Group bridge rows sitting under those L3s — must be 0, because that is
#      exactly what makes demoting them safe (no Group can be orphaned)
#   3. Scope Items that would lose their offerings if they were demoted: items
#      whose offering rows ALL come through the platform declaration, on a
#      Platform whose bridge is one of these. This is the one real consequence,
#      and it is the number to look at before deciding.
#
# Read-only: SELECTs only, no transaction that writes. It creates a one-off
# Cloud Run job (the database is private-IP, so nothing outside the VPC can
# reach it), runs the query, and deletes the job.
#
#   infra/scripts/bridgecheck.sh <project-id> [region] [image-tag]
#
# The tag defaults to whatever the service is running, so the check always runs
# on the deployed image rather than one written into this file.
set -uo pipefail
PROJECT="${1:?usage: bridgecheck.sh <project-id> [region] [tag]}"
REGION="${2:-us-central1}"
INST="$PROJECT:$REGION:estimator-development"
API="estimator-api@$PROJECT.iam.gserviceaccount.com"
PGUSER_IAM="estimator-api@$PROJECT.iam"

if [ "${3:-}" != "" ]; then
  IMAGE="$REGION-docker.pkg.dev/$PROJECT/estimator/estimator:$3"
else
  IMAGE="$(gcloud run services describe estimator --project "$PROJECT" --region "$REGION" \
            --format='value(spec.template.spec.containers[0].image)' 2>/dev/null)"
  [ -n "$IMAGE" ] || { echo "could not read the deployed image; pass a tag as the third argument"; exit 1; }
fi

# Three separate queries, each passed as its own -c: psql -c takes one
# server-parsable string, so a backslash meta-command like \echo cannot be
# mixed in to caption them. Each query captions itself instead.
#
# No '~' anywhere in this SQL: it is the delimiter gcloud uses for --args.
SQL1="
select b.platform_name, b.l3_id, b.l3_platform_name as l3_says, b.origin
  from mapping.v_platform_bridge_verification b
 where b.grounding = 'UNVERIFIED' and b.mapping_status = 'APPROVED'
 order by b.platform_name, b.l3_id;
"
SQL2="
select 'Group bridge rows under those L3s (must be 0 to demote safely)' as check,
       coalesce(sum(b.witnessing_l4_rows), 0)::text as value
  from mapping.v_platform_bridge_verification b
 where b.grounding = 'UNVERIFIED' and b.mapping_status = 'APPROVED';
"
SQL3="
with unverified as (
  select b.platform_name, b.release_id
    from mapping.v_platform_bridge_verification b
   where b.grounding = 'UNVERIFIED' and b.mapping_status = 'APPROVED'),
platform_declared_only as (
  select o.si_id, o.release_id
    from mapping.v_scope_item_offering o
   group by o.si_id, o.release_id
  having bool_and(o.mapping_basis = 'CATALOGUE_L3'))
select 'Scope Items that would lose their offerings if these were demoted' as check,
       count(distinct s.si_id)::text as value
  from platform_declared_only p
  join gsim.scope_item s on s.si_id = p.si_id
  join unverified u on u.platform_name = s.platform_name and u.release_id = p.release_id;
"
# Why did mapping.ground_provenance() not demote them? Its three guards are
# grounding = UNVERIFIED, witnessing_l4_rows = 0, and no decision on the bridge
# in the audit ledger. Query 1 shows the first, query 2 the second; these show
# the third, and whether the entity_id shape the guard assumes is the shape the
# ledger actually holds.
SQL4="
select coalesce(a.action, '(no audit rows for this entity at all)') as action,
       count(*)::text as rows, min(a.entity_id) as example_entity_id
  from audit.audit_event a
 where a.entity = 'mapping.platform_l3_link'
 group by a.action
 order by 1;
"
SQL5="
select b.platform_name, b.l3_id,
       (select count(*) from audit.audit_event a
         where a.entity = 'mapping.platform_l3_link'
           and a.entity_id = b.platform_name || '/' || b.l3_id) as audit_rows_matching_the_guard,
       coalesce((select string_agg(distinct a.action, ', ') from audit.audit_event a
                  where a.entity = 'mapping.platform_l3_link'
                    and a.entity_id = b.platform_name || '/' || b.l3_id), '(none)') as actions
  from mapping.v_platform_bridge_verification b
 where b.grounding = 'UNVERIFIED' and b.mapping_status = 'APPROVED'
 order by 1, 2;
"

SQL6="
select a.actor, a.occurred_at::timestamp(0) as decided_at, a.entity_id,
       b.reviewed_by as bridge_says_reviewed_by,
       b.reviewed_at::timestamp(0) as bridge_says_reviewed_at,
       b.mapping_status
  from audit.audit_event a
  join mapping.platform_l3_link b
    on b.platform_name = split_part(a.entity_id, '/', 1)
   and b.l3_id = split_part(a.entity_id, '/', 2)
 where a.entity = 'mapping.platform_l3_link'
 order by a.occurred_at;
"

echo "== unverifiable Platform bridges on $INST =="
echo "   image: $IMAGE"
gcloud run jobs delete estimator-bridgecheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
gcloud run jobs create estimator-bridgecheck --region "$REGION" --project "$PROJECT" \
  --image="$IMAGE" --service-account="$API" \
  --network=estimator-vpc --subnet=estimator-vpc --vpc-egress=private-ranges-only \
  --max-retries=0 --task-timeout=5m \
  --set-env-vars="^~^CLOUDSQL_INSTANCE=$INST~CLOUDSQL_AUTO_IAM=1~PGHOST=/cloudsql/$INST~PGDATABASE=estimator~PGUSER=$PGUSER_IAM" \
  --args="^~^sh~-c~psql -v ON_ERROR_STOP=1 -c \"$SQL1\" -c \"$SQL2\" -c \"$SQL3\" -c \"$SQL4\" -c \"$SQL5\" -c \"$SQL6\"" \
  || { echo "    job create FAILED (see error above)"; exit 1; }

EXEC="$(gcloud run jobs execute estimator-bridgecheck --region "$REGION" --project "$PROJECT" --wait \
        --format='value(metadata.name)' 2>/dev/null)"
if [ -z "$EXEC" ]; then
  echo "    execution FAILED to start"
  gcloud run jobs delete estimator-bridgecheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
  exit 1
fi
echo "    execution $EXEC"

echo
echo "== what it printed =="
# Scoped to THIS execution, not to the job name: reading by job name pulls in
# every other run inside the freshness window and prints several tables with no
# way to tell them apart, which is how an old table was once mistaken for a new
# one. Cloud Logging ingests asynchronously, so poll until the first row shows.
LOGS=""
for _ in $(seq 1 18); do
  LOGS="$(gcloud logging read \
    "resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$EXEC\"" \
    --project "$PROJECT" --limit 100 --freshness=30m --order=asc --format='value(textPayload)' 2>/dev/null \
    | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|The proxy has")"
  case "$LOGS" in
    *"bridge_says_reviewed_by"*) break ;;   # the last of the six results
    *"ERROR:"*)                       break ;;
  esac
  sleep 5
done
if [ -z "$LOGS" ]; then
  echo "    (Cloud Logging has not surfaced the output yet — re-read it with:)"
  echo "    gcloud logging read 'resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$EXEC\"' \\"
  echo "      --project $PROJECT --limit 100 --freshness=30m --order=asc --format='value(textPayload)'"
else
  printf '%s\n' "$LOGS"
fi

gcloud run jobs delete estimator-bridgecheck --region "$REGION" --project "$PROJECT" --quiet >/dev/null 2>&1
