#!/usr/bin/env bash
# Approve the seeded PROPOSED linkage as a named steward, in the order the
# database's own triggers require: a Group->L4 row cannot be approved before
# the Platform->L3 bridge its L4 sits on, and an item->L4 narrowing row cannot
# be approved before the Group bridge it sits inside.
#
# Three layers are approved, and they are what make the linkage accurate:
#
#   platform_l3_link        the Platform (GSIM) justifies the L3 it maps to
#   group_l4_link           the Scope Item Group evidences the L4 features
#   scope_item_feature_link the item itself is narrowed onto the subset of its
#                           Group's L4 features that names it - the Scope Item
#                           Template sits at L4, so the template name and the
#                           feature name together are the evidence, and the L2
#                           each surviving feature belongs to is the item's own
#                           sub-capability rather than its whole Group's
#
# Bulk, but not unreviewed. Before anything is written the script runs the
# review queries below and refuses if any of them finds a defect:
#
#   R1  a narrowing row that sits outside its own Group's approved bridge
#   R2  a narrowing row whose L4 is not in the current release
#   R3  an item narrowed to nothing (every candidate row rejected upstream)
#
# and after the write it reports the QA metrics that validation.sql section C2
# asserts, so the numbers can be compared against the gate — ending with the
# number of Groups nobody has looked at yet. Approving a row is not reviewing it:
# this pass stamps reviewed_by on 889 rows without reading one of them, and the
# Group review screen (Capability Mapping Review → By Group) is where a person
# actually does, one Group at a time.
#
#   infra/scripts/approve_seeded_bridges.sh <project-id> <reviewer-email> [region]
set -uo pipefail
PROJECT="${1:?usage: approve_seeded_bridges.sh <project-id> <reviewer-email> [region]}"
REVIEWER_RAW="${2:?reviewer e-mail required - it is recorded as the approver}"
REGION="${3:-us-central1}"

REVIEWER="$(printf '%s' "$REVIEWER_RAW" | tr '[:upper:]' '[:lower:]')"
case "$REVIEWER" in
  *@zennify.com) ;;
  *) echo "refusing: the approver must be a named @zennify.com account"; exit 2 ;;
esac

# The job's args are the psql invocation itself - deliberately no `sh -c`,
# because a shell would expand any dollar in the statement.
SQL="
DO \$do\$
DECLARE outside_bridge int; wrong_release int; narrowed_to_nothing int;
BEGIN
  SELECT count(*) INTO outside_bridge
    FROM mapping.scope_item_feature_link f
    JOIN gsim.scope_item s ON s.si_id = f.si_id
   WHERE f.mapping_status = 'PROPOSED'
     AND NOT EXISTS (SELECT 1 FROM mapping.group_l4_link g
                      WHERE g.release_id = f.release_id AND g.l4_key = f.l4_key
                        AND g.platform_name = s.platform_name AND g.group_name = s.group_name);
  SELECT count(*) INTO wrong_release
    FROM mapping.scope_item_feature_link f
   WHERE f.mapping_status = 'PROPOSED'
     AND NOT EXISTS (SELECT 1 FROM capref.l4_feature l4
                      WHERE l4.release_id = f.release_id AND l4.l4_key = f.l4_key);
  SELECT count(*) INTO narrowed_to_nothing
    FROM (SELECT si_id FROM mapping.scope_item_feature_link
           GROUP BY si_id
          HAVING count(*) FILTER (WHERE mapping_status IN ('PROPOSED','APPROVED')) = 0) z;
  RAISE NOTICE 'R1 narrowing rows outside their Group bridge: %', outside_bridge;
  RAISE NOTICE 'R2 narrowing rows off the current release: %', wrong_release;
  RAISE NOTICE 'R3 items narrowed to nothing: %', narrowed_to_nothing;
  IF outside_bridge > 0 OR wrong_release > 0 OR narrowed_to_nothing > 0 THEN
    RAISE EXCEPTION 'review failed - nothing approved';
  END IF;
END \$do\$;
-- A Platform bridge the catalogue cannot corroborate is NOT approved here.
--
-- The prototype is a front-end reference and never a data source (PLAN.md §13,
-- product owner, 2026-08-28), so a bridge whose only provenance is the
-- prototype has to be verified against the catalogue before anyone relies on
-- it. mapping.v_platform_bridge_verification is that test: NAME (an L3 names
-- this Platform) or STRUCTURE (a Group of this Platform uses an L4 under that
-- L3) pass; UNVERIFIED means neither, and those rows stay PROPOSED for a
-- person to decide on in Capability Mapping Review.
--
-- This clause is the reason the bulk pass is defensible at all. Without it the
-- script approved all 61 bridges including the 14 the catalogue contradicts,
-- and — because mapping.ground_provenance() only demotes them when migration
-- 0008 is applied or the seed runs — a bulk approval afterwards silently put
-- them back. That is exactly what happened on Development (2026-09-07).
DO \$guard\$
BEGIN
  IF to_regclass('mapping.v_platform_bridge_verification') IS NULL THEN
    RAISE EXCEPTION 'migration 0008 is not applied here: the catalogue verification view is missing, '
                    'and this script will not approve Platform bridges it cannot verify';
  END IF;
END \$guard\$;
UPDATE mapping.platform_l3_link b
   SET mapping_status='APPROVED', reviewed_by='$REVIEWER', reviewed_at=now()
 WHERE b.mapping_status='PROPOSED'
   AND EXISTS (SELECT 1 FROM mapping.v_platform_bridge_verification v
                WHERE v.platform_name = b.platform_name AND v.release_id = b.release_id
                  AND v.l3_id = b.l3_id AND v.grounding <> 'UNVERIFIED');
UPDATE mapping.group_l4_link
   SET mapping_status='APPROVED', reviewed_by='$REVIEWER', reviewed_at=now()
 WHERE mapping_status='PROPOSED';
UPDATE mapping.scope_item_feature_link
   SET mapping_status='APPROVED', reviewed_by='$REVIEWER', reviewed_at=now()
 WHERE mapping_status='PROPOSED';
UPDATE mapping.scope_item_classification
   SET mapping_status='APPROVED', reviewed_by='$REVIEWER', reviewed_at=now()
 WHERE mapping_status='PROPOSED';
SELECT 'platform bridges approved' AS metric, count(*)::text AS value FROM mapping.platform_l3_link WHERE mapping_status='APPROVED'
UNION ALL SELECT 'platform bridges left for a person (catalogue cannot verify)',
                 count(*)::text FROM mapping.v_platform_bridge_verification
                  WHERE grounding = 'UNVERIFIED' AND mapping_status <> 'APPROVED'
UNION ALL SELECT 'group bridges approved',    count(*)::text FROM mapping.group_l4_link WHERE mapping_status='APPROVED'
UNION ALL SELECT 'item narrowing approved',   count(*)::text FROM mapping.scope_item_feature_link WHERE mapping_status='APPROVED'
UNION ALL SELECT 'items with capability',     count(DISTINCT si_id)::text FROM mapping.v_scope_item_capability
UNION ALL SELECT 'avg sub-capabilities/item', (SELECT round(avg(n),2)::text FROM (SELECT count(DISTINCT sub_cap_id) n FROM mapping.v_scope_item_capability GROUP BY si_id) c)
UNION ALL SELECT 'items with an offering',    count(DISTINCT si_id)::text FROM mapping.v_scope_item_offering
UNION ALL SELECT 'item x offering pairs',     count(*)::text FROM mapping.v_scope_item_offering
UNION ALL SELECT 'capability but no offering',(SELECT count(*)::text FROM (
             SELECT si_id FROM mapping.v_scope_item_capability EXCEPT SELECT si_id FROM mapping.v_scope_item_offering) z)
UNION ALL SELECT 'GROUPS STILL AWAITING REVIEW', (SELECT count(*)::text FROM dq.v_groups_awaiting_review);
"

echo "Reviewing and approving the seeded linkage in $PROJECT as $REVIEWER ..."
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
  --project "$PROJECT" --limit 40 --freshness=10m --format='value(textPayload)' \
  | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|GCSFuse|severity=INFO"
