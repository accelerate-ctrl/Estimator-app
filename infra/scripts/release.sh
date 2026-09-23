#!/usr/bin/env bash
# Build the interface and the API into one image, push it, and apply Terraform
# with THAT image — one command, so the tag can never be stale or mistyped.
#
# The image tag is derived, never typed: <VERSION>-<short commit>, plus -dirty
# when the working tree has uncommitted changes. `terraform apply` is given the
# same reference, so what is deployed is always what was just built.
#
#   infra/scripts/release.sh <project-id> [environment] [mode] [-- extra terraform args]
#
# Environment defaults to development. Terraform variables it cannot derive
# (iap_members, domain, iap_audience) come from the environment's own
# terraform.tfvars, which is where they belong - see infra/README.md.
#
#   infra/scripts/release.sh my-project                       # build, push, apply
#   infra/scripts/release.sh my-project development --build-only
#   infra/scripts/release.sh my-project development --print-image
#
# PROMOTION. Staging and production do not rebuild: they run the image that was
# already built and tested, byte for byte, resolved to its digest so the tag
# cannot be moved underneath them.
#
#   infra/scripts/release.sh my-project staging    --promote-from development
#   infra/scripts/release.sh my-project production --promote-from staging
#
# THE DATABASE GATE RUNS AS PART OF EVERY RELEASE, promotions included. A
# release used to build an image and apply Terraform and touch the database not
# at all, so a release carrying a migration put the new code live against the
# old schema — the roles.sql incident described at the foot of this file, one
# size larger. The gate job (estimator-db-gate) applies migrations, roles.sql
# and the database-user map, and re-seeds only an empty database, so running it
# every time is safe and makes both gaps impossible. Its image is brought
# forward first, in a targeted apply, so the schema is migrated BEFORE the new
# revision starts taking traffic rather than after.
#
#   SKIP_GATE=1 infra/scripts/release.sh ...   # only when you know why
set -euo pipefail

PROJECT="${1:?usage: release.sh <project-id> [environment] [--build-only|--print-image]}"
ENVIRONMENT="${2:-development}"
MODE="${3:-full}"
REGION="${REGION:-us-central1}"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

case "$ENVIRONMENT" in
  development|staging|production) ;;
  *) echo "refusing: '$ENVIRONMENT' is not one of development, staging, production"; exit 2 ;;
esac

# Bring the gate job up to the image being released, then run it, then let the
# caller apply the rest. Two steps, in this order, because the job runs
# var.image: applied second, it would migrate with the PREVIOUS image and so
# not carry the migration this release adds.
# What is still worth saying is when the gate did NOT run.
skip_gate_banner() {
  [ "${SKIP_GATE:-}" = "1" ] || return 0
  echo
  echo "  ================================================================"
  echo "  THE DATABASE GATE WAS SKIPPED for this release."
  echo "  Migrations, db/bootstrap/roles.sql and the database-user map have"
  echo "  NOT been applied. If this image carries any of them, the schema is"
  echo "  behind the code that is now live. Apply them with:"
  echo
  echo "      gcloud run jobs execute estimator-db-gate \\"
  echo "          --project ${PROJECT} --region ${REGION} --wait"
  echo "  ================================================================"
}

run_db_gate() {
  local image="$1"
  shift
  # The operator's own `-- extra terraform args` reach this apply too. Without
  # them the gate job was rebuilt from the DEFAULTS — and it carries
  # ESTIMATOR_DB_USERS, whose default is an empty map, which the gate then
  # applies as "membership is exactly the map": every human's database role
  # revoked (PLAN.md §25.5).
  if [ "${SKIP_GATE:-}" = "1" ]; then
    echo "==> SKIP_GATE=1: not running estimator-db-gate."
    echo "    If this release carries a migration, the schema is now behind the code."
    return 0
  fi
  echo "==> bringing estimator-db-gate to this image"
  terraform -chdir="infra/${ENVIRONMENT}" apply -auto-approve \
    -target=module.estimator.google_cloud_run_v2_job.db_gate \
    -var "project_id=${PROJECT}" \
    -var "image=${image}" \
    "$@"

  echo "==> running estimator-db-gate (migrations, roles.sql, database users)"
  if ! gcloud run jobs execute estimator-db-gate \
         --project "$PROJECT" --region "$REGION" --wait; then
    echo
    echo "  ================================================================"
    echo "  THE DATABASE GATE FAILED. Nothing has been deployed."
    echo "  The running revision is untouched — but the SCHEMA MAY HAVE MOVED:"
    echo "  db/migrate.py commits each migration as it applies it, so a gate"
    echo "  that applied one and failed on the next has left the first in"
    echo "  place. Read the job's logs before retrying, and do not assume the"
    echo "  database is as it was:"
    echo "    gcloud run jobs executions list --job estimator-db-gate \\"
    echo "        --project ${PROJECT} --region ${REGION} --limit 1"
    echo "  ================================================================"
    exit 1
  fi
}

VERSION="$(tr -d '[:space:]' < VERSION)"
SHA="$(git rev-parse --short HEAD 2>/dev/null || echo nogit)"
DIRTY=""
if ! git diff --quiet HEAD 2>/dev/null; then DIRTY="-dirty"; fi
TAG="v${VERSION}-${SHA}${DIRTY}"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT}/estimator/estimator:${TAG}"

if [ "$MODE" = "--print-image" ]; then echo "$IMAGE"; exit 0; fi

if [ "$MODE" = "--promote-from" ]; then
  FROM="${4:?--promote-from needs the environment to promote from, e.g. development}"
  case "$FROM" in
    development|staging|production) ;;
    *) echo "refusing: '$FROM' is not one of development, staging, production"; exit 2 ;;
  esac
  if [ "$FROM" = "$ENVIRONMENT" ]; then
    echo "refusing: promoting $FROM to itself is not a promotion"; exit 2
  fi
  echo "==> reading the image ${FROM} is running"
  RUNNING="$(terraform -chdir="infra/${FROM}" output -raw deployed_image 2>/dev/null || true)"
  if [ -z "$RUNNING" ]; then
    echo "could not read infra/${FROM}'s deployed_image output."
    echo "Run terraform init there first, or apply once so the output exists."
    exit 1
  fi
  # Resolve the tag to its digest: a tag can be moved, a digest cannot, and what
  # production runs must be exactly what staging was tested on.
  DIGEST="$(gcloud artifacts docker images describe "$RUNNING" --project "$PROJECT" \
              --format='value(image_summary.digest)' 2>/dev/null || true)"
  if [ -z "$DIGEST" ]; then
    echo "could not resolve $RUNNING to a digest - is it pushed to this project's registry?"; exit 1
  fi
  PINNED="${RUNNING%%:*}@${DIGEST}"
  echo "    ${FROM} runs ${RUNNING}"
  echo "    promoting as ${PINNED}"
  run_db_gate "$PINNED" "${@:5}"
  echo "==> applying infra/${ENVIRONMENT} with that digest"
  terraform -chdir="infra/${ENVIRONMENT}" apply \
    -var "project_id=${PROJECT}" \
    -var "image=${PINNED}" \
    "${@:5}"
  echo
  echo "==> deployed image"
  gcloud run services describe estimator --project "$PROJECT" --region "$REGION" \
    --format='value(spec.template.spec.containers[0].image)'
  # the promote path used to exit here, so the one route where skipping the
  # gate is most dangerous — production — got the quietest notice of all
  skip_gate_banner
  exit 0
fi

if [ -n "$DIRTY" ]; then
  echo "WARNING: the working tree has uncommitted changes; the tag is marked -dirty."
  echo "         Commit first if this image is going anywhere but development."
fi

echo "==> building ${IMAGE}"
echo "    (the Dockerfile builds frontend/dist into the image, so the interface"
echo "     in this image is the interface in this commit — landing page included)"
gcloud builds submit --project "$PROJECT" --tag "$IMAGE" .

if [ "$MODE" = "--build-only" ]; then
  echo
  echo "Built and pushed. Apply it with:"
  echo "  terraform -chdir=infra/${ENVIRONMENT} apply -var project_id=${PROJECT} -var image=${IMAGE}"
  exit 0
fi

# What the environment is running BEFORE this apply. Read now, used after, to
# answer a question a release cannot otherwise answer: has anything changed that
# a release does not carry?
PREVIOUS="$(terraform -chdir="infra/${ENVIRONMENT}" output -raw deployed_image 2>/dev/null || true)"

run_db_gate "$IMAGE" "${@:4}"

echo "==> applying infra/${ENVIRONMENT} with that image"
terraform -chdir="infra/${ENVIRONMENT}" apply \
  -var "project_id=${PROJECT}" \
  -var "image=${IMAGE}" \
  "${@:4}"

echo
echo "==> deployed image"
gcloud run services describe estimator --project "$PROJECT" --region "$REGION" \
  --format='value(spec.template.spec.containers[0].image)'
echo "If that is not ${IMAGE}, the apply did not take — check the Terraform output above."

# GRANTS USED NOT TO BE PART OF A RELEASE, and that once cost three releases
# and a fortnight. v1.14.0 added a GRANT to db/bootstrap/roles.sql because
# deleting a Scope Item takes its derived insight rows with it. The grant
# reached CI and every local database and never reached Development, and every
# deletion answered 403 "Not permitted." for a fortnight before anyone
# connected the two.
#
# They are part of a release now: run_db_gate above applies roles.sql on every
# deployment, alongside the migrations and the database-user map, which is why
# this used to end in a warning and no longer does. The warning was also the
# wrong shape — it derived a commit from the previous image's tag, and a
# promotion pins by digest, so on Staging and Production (the two environments
# that promote) ${PREVIOUS##*:} is a sha256 and it could never resolve. It said
# "unchecked" every time and meant nothing.
#
skip_gate_banner

if [ -n "${PREVIOUS:-}" ]; then
  echo
  echo "  (was running ${PREVIOUS})"
fi
