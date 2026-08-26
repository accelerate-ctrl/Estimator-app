#!/usr/bin/env bash
# Verify the deployed IAM against what each component actually needs.
# Read-only: every call is a describe/get. Usage:
#   infra/scripts/verify_iam.sh <project-id> [region]
set -uo pipefail

PROJECT="${1:?usage: verify_iam.sh <project-id> [region]}"
REGION="${2:-us-central1}"
NUM=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
API="estimator-api@${PROJECT}.iam.gserviceaccount.com"
JOBS="estimator-jobs@${PROJECT}.iam.gserviceaccount.com"
IAP="service-${NUM}@gcp-sa-iap.iam.gserviceaccount.com"
fail=0

ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail+1)); }
warn() { printf '  \033[33mWARN\033[0m %s\n' "$1"; }

# expect <描述> <haystack> <needle-role> <needle-member>
expect() {
  local desc="$1" policy="$2" role="$3" member="$4"
  if printf '%s' "$policy" | grep -q "$role" && printf '%s' "$policy" | grep -q "$member"; then
    ok "$desc"
  else
    bad "$desc"
  fi
}

echo "== Secret Manager: only the reading identity may access each secret =="
for pair in "estimator-download-secret:$API:$JOBS" "estimator-db-admin-password:$JOBS:$API"; do
  secret="${pair%%:*}"; rest="${pair#*:}"; want="${rest%%:*}"; unwanted="${rest#*:}"
  pol=$(gcloud secrets get-iam-policy "$secret" --project "$PROJECT" --format=json 2>/dev/null)
  if [ -z "$pol" ]; then bad "$secret exists"; continue; fi
  expect "$secret -> ${want%%@*} has secretAccessor" "$pol" "roles/secretmanager.secretAccessor" "$want"
  if printf '%s' "$pol" | grep -q "$unwanted"; then
    bad "$secret does NOT grant ${unwanted%%@*} (unexpected access)"
  else
    ok "$secret does not grant ${unwanted%%@*}"
  fi
  if printf '%s' "$pol" | grep -qE 'allUsers|allAuthenticatedUsers'; then
    bad "$secret is not exposed to allUsers/allAuthenticatedUsers"
  else
    ok "$secret is not exposed to allUsers/allAuthenticatedUsers"
  fi
  vers=$(gcloud secrets versions list "$secret" --project "$PROJECT" --filter='state=ENABLED' --format='value(name)' | wc -l)
  [ "$vers" -ge 1 ] && ok "$secret has $vers enabled version(s)" || bad "$secret has an enabled version"
done

echo "== Secret Manager: no project-wide path to the secrets =="
proj=$(gcloud projects get-iam-policy "$PROJECT" --format=json)
# explicit Secret Manager roles, the basic roles that contain them, and the
# deploy-as escalation path (act as an identity that already has access)
printf '%s' "$proj" | python3 -c '
import json, sys
p = json.load(sys.stdin)
direct, basic, escalate = [], [], []
for b in p.get("bindings", []):
    r, m = b["role"], b.get("members", [])
    if r.startswith("roles/secretmanager"):
        direct.append((r, m))
    elif r in ("roles/owner", "roles/editor"):
        basic.append((r, m))
    elif r in ("roles/run.admin", "roles/iam.serviceAccountUser", "roles/iam.serviceAccountAdmin"):
        escalate.append((r, m))
def show(label, rows):
    if rows:
        print(label)
        for r, m in rows:
            for x in m:
                print("         ", r, "->", x)
show("DIRECT", direct); show("BASIC", basic); show("ESCALATE", escalate)
' > /tmp/secret_reach.txt 2>/dev/null

if grep -q DIRECT /tmp/secret_reach.txt; then
  bad "no project-level Secret Manager role"
  sed -n "/DIRECT/,/^\(BASIC\|ESCALATE\)/p" /tmp/secret_reach.txt | grep -v '^\(BASIC\|ESCALATE\)'
else
  ok "no project-level Secret Manager role"
fi
if grep -q BASIC /tmp/secret_reach.txt; then
  warn "basic role (owner/editor) held - these usually include secretmanager.versions.access:"
  sed -n "/BASIC/,/^ESCALATE/p" /tmp/secret_reach.txt | grep -v '^ESCALATE'
  echo "        confirm: gcloud iam roles describe roles/editor --format='value(includedPermissions)' | tr ';' '\\n' | grep secretmanager"
else
  ok "no basic roles (owner/editor) on the project"
fi
if grep -q ESCALATE /tmp/secret_reach.txt; then
  warn "identities that can deploy as, or act as, a service account can reach whatever it can read:"
  sed -n "/ESCALATE/,\$p" /tmp/secret_reach.txt
else
  ok "no deploy-as path to the runtime identities"
fi
rm -f /tmp/secret_reach.txt

echo "== Cloud Run service: IAP may invoke, the public may not =="
svc=$(gcloud run services get-iam-policy estimator --region "$REGION" --project "$PROJECT" --format=json 2>/dev/null)
expect "IAP service agent has run.invoker" "$svc" "roles/run.invoker" "$IAP"
if printf '%s' "$svc" | grep -qE 'allUsers|allAuthenticatedUsers'; then
  warn "service still grants allUsers run.invoker (safe behind IAP ingress, but remove once sign-in is confirmed)"
else
  ok "service does not grant allUsers"
fi
# the setting surfaces either as the v1 annotation or the v2 enum, depending
# on the gcloud release; accept both spellings of "load balancer only"
ing=$(gcloud run services describe estimator --region "$REGION" --project "$PROJECT" \
      --format='value(metadata.annotations."run.googleapis.com/ingress")' 2>/dev/null)
[ -z "$ing" ] && ing=$(gcloud run services describe estimator --region "$REGION" --project "$PROJECT" \
      --format='value(ingress)' 2>/dev/null)
case "$ing" in
  INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER|internal-and-cloud-load-balancing)
    ok "ingress restricted to the load balancer ($ing)" ;;
  "") warn "could not read the ingress setting from this gcloud version - check by hand:
        gcloud run services describe estimator --region $REGION --format=yaml | grep -i ingress" ;;
  *)  bad "ingress restricted to the load balancer (found: $ing)" ;;
esac

echo "== Cloud Run jobs: the jobs identity may invoke only the estimator's jobs =="
if printf '%s' "$proj" | python3 -c 'import json,sys
p=json.load(sys.stdin)
import os
sys.exit(0 if any(b["role"]=="roles/run.invoker" and os.environ["JOBS_SA"] in b.get("members",[]) for b in p.get("bindings",[])) else 1)' JOBS_SA="$JOBS" 2>/dev/null; then
  bad "no PROJECT-level run.invoker for the jobs identity (it can invoke every service in the project)"
else
  ok "no project-level run.invoker for the jobs identity"
fi
for j in estimator-catalogue-sync estimator-insight-nightly estimator-dataset-snapshot; do
  pol=$(gcloud run jobs get-iam-policy "$j" --region "$REGION" --project "$PROJECT" --format=json 2>/dev/null)
  if [ -z "$pol" ]; then
    bad "$j exists (job not found)"
  elif printf '%s' "$pol" | grep -q "bindings"; then
    expect "$j -> jobs identity has run.invoker" "$pol" "roles/run.invoker" "$JOBS"
  else
    bad "$j -> jobs identity has run.invoker (no bindings yet - run terraform apply)"
  fi
done

echo "== Database and storage least privilege =="
expect "api identity has cloudsql.client"  "$proj" "roles/cloudsql.client" "$API"
expect "jobs identity has cloudsql.client" "$proj" "roles/cloudsql.client" "$JOBS"
# client alone connects but cannot log in as an IAM database user
expect "api identity has cloudsql.instanceUser (IAM database login)"  "$proj" "roles/cloudsql.instanceUser" "$API"
expect "jobs identity has cloudsql.instanceUser (IAM database login)" "$proj" "roles/cloudsql.instanceUser" "$JOBS"
src=$(gcloud storage buckets get-iam-policy "gs://${PROJECT}-estimator-sources" --format=json 2>/dev/null)
expect "sources bucket -> jobs identity is objectViewer (read-only)" "$src" "roles/storage.objectViewer" "$JOBS"
printf '%s' "$src" | grep -q "roles/storage.objectAdmin.*$JOBS" \
  && bad "sources bucket is read-only for the jobs identity" \
  || ok "sources bucket is read-only for the jobs identity"

echo "== Cloud SQL is not reachable from the internet =="
ip=$(gcloud sql instances describe estimator-development --project "$PROJECT" --format='value(settings.ipConfiguration.ipv4Enabled)')
[ "$ip" = "False" ] && ok "public IP disabled on the database" || bad "public IP disabled on the database (found: $ip)"

echo
[ "$fail" -eq 0 ] && echo "ALL CHECKS PASSED" || echo "$fail CHECK(S) FAILED"
exit "$fail"
