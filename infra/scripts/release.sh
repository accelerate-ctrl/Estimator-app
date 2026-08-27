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
  echo "==> applying infra/${ENVIRONMENT} with that digest"
  terraform -chdir="infra/${ENVIRONMENT}" apply \
    -var "project_id=${PROJECT}" \
    -var "image=${PINNED}" \
    "${@:5}"
  echo
  echo "==> deployed image"
  gcloud run services describe estimator --project "$PROJECT" --region "$REGION" \
    --format='value(spec.template.spec.containers[0].image)'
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
