#!/usr/bin/env bash
# Deploy the website as a public demo on Cloud Run (see README.md next to this file). Safe to run again: it creates
# what is missing, then builds the source folder with Cloud Build and deploys it as a new revision.
#
#   PROJECT=<project id> deploy/cloudrun/deploy.sh [source folder, default: this repository]
#
# The first run needs OPENROUTER_API_KEY in the environment; it is stored in Secret Manager and never in the image.
# UPDATE_KEY=1 stores the current OPENROUTER_API_KEY as a new version of that secret.
# TAG=<name> (3 or more lowercase letters, e.g. preview) deploys a preview: the new revision gets its own URL (https://<name>---...run.app) and no visitors;
# once it works, send visitors to it (and to every later deploy) with:
#   gcloud run services update-traffic agentic-analyst --region <region> --to-latest
set -euo pipefail

PROJECT="${PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${REGION:-europe-west6}"
SERVICE="${SERVICE:-agentic-analyst}"
SOURCE="${1:-$(cd "$(dirname "$0")/../.." && pwd)}"
NAME=analyst-demo                                  # every other resource this script makes starts with this
SA="$NAME-run@$PROJECT.iam.gserviceaccount.com"
SECRET=openrouter-api-key
IMAGE="$REGION-docker.pkg.dev/$PROJECT/$NAME/$SERVICE:$(date -u +%Y%m%d-%H%M%S)"

[ -n "$PROJECT" ] || { echo "Set PROJECT=<project id>" >&2; exit 1; }
g() { gcloud --project "$PROJECT" --quiet "$@"; }
exists() { g "$@" >/dev/null 2>&1; }

echo "== APIs"
g services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com compute.googleapis.com

echo "== The OpenRouter key, in Secret Manager"
if ! exists secrets describe "$SECRET"; then
  [ -n "${OPENROUTER_API_KEY:-}" ] || { echo "Set OPENROUTER_API_KEY to create the secret" >&2; exit 1; }
  printf %s "$OPENROUTER_API_KEY" | g secrets create "$SECRET" --replication-policy automatic --data-file -
elif [ "${UPDATE_KEY:-0}" = 1 ]; then
  printf %s "$OPENROUTER_API_KEY" | g secrets versions add "$SECRET" --data-file -
fi

echo "== The service's identity: no project roles, it may read only the key"
exists iam service-accounts describe "$SA" \
  || g iam service-accounts create "$NAME-run" --display-name "Agentic Analyst public demo (Cloud Run)"
g secrets add-iam-policy-binding "$SECRET" --member "serviceAccount:$SA" \
  --role roles/secretmanager.secretAccessor >/dev/null

# The analysis code runs in this container. Its OS boundary is the sandbox's own kernel filter
# (ANALYST_SANDBOX_ISOLATION=seccomp): no network, no new processes, no access to the server's memory or environment,
# where the key is. The server itself reaches the internet directly, with no VPC to pay for.

echo "== Build $IMAGE"
exists artifacts repositories describe "$NAME" --location "$REGION" \
  || g artifacts repositories create "$NAME" --repository-format docker --location "$REGION"
# Cloud Build runs as the Compute Engine default service account: it needs to read the uploaded source, write the
# image and write logs (Google's documented role for source builds)
NUMBER="$(g projects describe "$PROJECT" --format "value(projectNumber)")"
g projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$NUMBER-compute@developer.gserviceaccount.com" \
  --role roles/run.builder --condition None >/dev/null
g builds submit "$SOURCE" --tag "$IMAGE"

# One instance: the datasets live in its memory, so every visitor sees the same ones; it stops when nobody visits.
# Streamlit keeps a WebSocket open per visitor, hence the long timeout and session affinity.
echo "== Deploy $SERVICE"
g run deploy "$SERVICE" --image "$IMAGE" --region "$REGION" --service-account "$SA" \
  --clear-network \
  --set-secrets "OPENROUTER_API_KEY=$SECRET:latest" \
  --set-env-vars ANALYST_SANDBOX_ISOLATION=seccomp,ANALYST_PUBLIC_DEMO=1 \
  --execution-environment gen2 --cpu 2 --memory 4Gi --cpu-boost \
  --min-instances 0 --max-instances 1 --concurrency 80 --timeout 3600 --session-affinity \
  --port 8080 --allow-unauthenticated ${TAG:+--no-traffic --tag "$TAG"}
if [ -n "${TAG:-}" ]; then
  g run services describe "$SERVICE" --region "$REGION" --format json \
    | grep -o "\"url\": \"https://$TAG---[^\"]*\"" | head -1
else
  g run services describe "$SERVICE" --region "$REGION" --format "value(status.url)"
fi
