#!/usr/bin/env bash
# Build the interface and the API into one image, push it, and apply Terraform
# with THAT image — one command, so the tag can never be stale or mistyped.
#
# The image tag is derived, never typed: <VERSION>-<short commit>, plus -dirty
# when the working tree has uncommitted changes. `terraform apply` is given the
# same reference, so what is deployed is always what was just built.
#
#   infra/scripts/release.sh <project-id> [environment] [-- extra terraform args]
#
# Environment defaults to development. Terraform variables it cannot derive
# (iap_members, domain, iap_audience) come from the environment's own
# terraform.tfvars, which is where they belong - see infra/README.md.
#
#   infra/scripts/release.sh my-project                 # build, push, apply
#   infra/scripts/release.sh my-project development --build-only
#   infra/scripts/release.sh my-project development --print-image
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
