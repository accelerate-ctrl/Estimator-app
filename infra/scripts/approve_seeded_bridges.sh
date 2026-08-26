#!/usr/bin/env bash
# Approve the seeded PROPOSED bridges as a named steward, in the order the
# database's own triggers require: a Group->L4 row cannot be approved before
# the Platform->L3 bridge its L4 sits on.
#
# This is a governance action, recorded against the named reviewer. It does not
# touch scope_item_feature_link: those narrow an item to a subset of its
# Group's L4 rows and are a per-item judgement, left PROPOSED so every item
# inherits its whole Group (basis GROUP_INHERITED), matching validation.sql.
#
#   infra/scripts/approve_seeded_bridges.sh <project-id> <reviewer-email> [region]
set -uo pipefail
PROJECT="${1:?usage: approve_seeded_bridges.sh <project-id> <reviewer-email> [region]}"
REVIEWER="${2:?reviewer e-mail required - it is recorded as the approver}"
REGION="${3:-us-central1}"

SQL="
UPDATE mapping.platform_l3_link
   SET mapping_status='APPROVED', reviewed_by='$REVIEWER', reviewed_at=now()
 WHERE mapping_status='PROPOSED';
UPDATE mapping.group_l4_link
   SET mapping_status='APPROVED', reviewed_by='$REVIEWER', reviewed_at=now()
 WHERE mapping_status='PROPOSED';
UPDATE mapping.scope_item_classification
   SET mapping_status='APPROVED', reviewed_by='$REVIEWER', reviewed_at=now()
 WHERE mapping_status='PROPOSED';
SELECT 'platform bridges approved' AS metric, count(*)::text AS value FROM mapping.platform_l3_link WHERE mapping_status='APPROVED'
UNION ALL SELECT 'group bridges approved',  count(*)::text FROM mapping.group_l4_link WHERE mapping_status='APPROVED'
UNION ALL SELECT 'items with capability',   count(DISTINCT si_id)::text FROM mapping.v_scope_item_capability
UNION ALL SELECT 'items with an offering',  count(DISTINCT si_id)::text FROM mapping.v_scope_item_offering
UNION ALL SELECT 'item x offering pairs',   count(*)::text FROM mapping.v_scope_item_offering;
"

echo "Approving seeded bridges in $PROJECT as $REVIEWER ..."
gcloud run jobs execute estimator-db-gate --region "$REGION" --project "$PROJECT" --wait \
  --args="^~^sh~-c~psql -v ON_ERROR_STOP=1 -c \"$SQL\"" \
  || { echo "execution failed - see logs below"; }

echo
echo "Result:"
sleep 5
gcloud logging read "resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"estimator-db-gate\"" \
  --project "$PROJECT" --limit 30 --freshness=10m --format='value(textPayload)' \
  | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started"
