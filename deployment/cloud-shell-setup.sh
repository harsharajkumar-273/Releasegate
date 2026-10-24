#!/bin/sh
# Run from the reviewed source checkout in Google Cloud Shell.
# No resource changes unless --apply is explicitly supplied.
set -eu
project_id=gitlab-511604
cloud_region=us-central1
service_name=checkout-release-recovery
repository_name=checkout-recovery
if [ "${1:-}" != '--apply' ]; then
  python3 scripts/cloud_preflight.py --project "$project_id"
  exit $?
fi
# This builds/stores an image and deploys a PRIVATE service; charges can apply.
# It never attaches billing or grants IAM. Existing services are not overwritten.
billing_status=$(gcloud billing projects describe "$project_id" --format='value(billingEnabled)')
[ "$billing_status" = True ] || [ "$billing_status" = true ] || { echo 'Billing must be linked first' >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo 'Use a clean reviewed checkout' >&2; exit 1; }
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com --project "$project_id"
existing=$(gcloud run services list --project "$project_id" --region "$cloud_region" --filter="metadata.name=$service_name" --format='value(metadata.name)')
[ -z "$existing" ] || { echo 'Service already exists; use cloud_release.py for candidates' >&2; exit 1; }
repositories=$(gcloud artifacts repositories list --project "$project_id" --location "$cloud_region" --filter="name:$repository_name" --format='value(name)')
if [ -z "$repositories" ]; then
  gcloud artifacts repositories create "$repository_name" --project "$project_id" --location "$cloud_region" --repository-format=docker
fi
source_sha=$(git rev-parse HEAD)
image_tag="$cloud_region-docker.pkg.dev/$project_id/$repository_name/checkout:$source_sha"
gcloud builds submit --project "$project_id" --tag "$image_tag" .
gcloud run deploy "$service_name" --project "$project_id" --region "$cloud_region" --image "$image_tag" --no-allow-unauthenticated --max-instances=1 --min-instances=0 --concurrency=16 --quiet
service_url=$(gcloud run services describe "$service_name" --project "$project_id" --region "$cloud_region" --format='value(status.url)')
python3 scripts/verify_live.py --authenticated "$service_url"
