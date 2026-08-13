#!/usr/bin/env bash
# Deploy RouteLab (tutorial2) to Cloud Run.
#
# Builds the repo-root Dockerfile with Cloud Build and deploys it. The whole UI needs
# the Python server (OR-Tools, the Routes API key, the evolved heuristics), so this
# ships the server — app.html alone on a static bucket would only render the Dashboard.
#
#   ./tutorial2/deploy.sh                       # deploy with defaults
#   REGION=us-central1 ./tutorial2/deploy.sh    # override anything below
#
# Config comes from ../.env, overridable by real env vars. Required: GOOGLE_MAP_API.
set -euo pipefail

cd "$(dirname "$0")/.."   # repo root == the build context

# --- config -----------------------------------------------------------------
if [[ -f .env ]]; then
  while IFS='=' read -r k v; do
    [[ -z "$k" || "$k" == \#* ]] && continue
    [[ -z "${!k:-}" ]] && export "$k=$v"      # a real env var always wins
  done < <(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' .env)
fi

SERVICE="${SERVICE:-routelab}"
REGION="${REGION:-asia-southeast1}"
PROJECT="${PROJECT:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null)}}"
# OR-Tools burns ~3 CPU-seconds per solve, so keep per-instance concurrency low and
# cap the fleet — this endpoint is public and each /solve in driving mode also spends
# Routes API quota.
CONCURRENCY="${CONCURRENCY:-8}"
MAX_INSTANCES="${MAX_INSTANCES:-3}"
MEMORY="${MEMORY:-1Gi}"

if [[ -z "${GOOGLE_MAP_API:-}" ]]; then
  echo "GOOGLE_MAP_API is not set (needed for the Live Map tab). Add it to .env." >&2
  exit 1
fi
if [[ -z "$PROJECT" ]]; then
  echo "No project. Set GOOGLE_CLOUD_PROJECT in .env or run: gcloud config set project ID" >&2
  exit 1
fi

# The evolved heuristics ride along as plain files. Warn loudly if they are missing,
# because the deploy still "works" — it just serves the naive seed as both engines.
for f in run_results.json openevolve_results.json; do
  [[ -f "tutorial2/$f" ]] || echo "WARNING: tutorial2/$f missing — that engine will fall back to the seed heuristic."
done

echo "Deploying $SERVICE to $REGION in $PROJECT…"

# The browser key is embedded in the page, so it must be referrer-restricted; a
# referrer-restricted key cannot make the server-side Routes API calls. Pass a separate
# unrestricted-but-API-restricted key as GOOGLE_ROUTES_API_KEY if you have split them.
ENV_VARS="GOOGLE_MAP_API=${GOOGLE_MAP_API}"
[[ -n "${GOOGLE_ROUTES_API_KEY:-}" ]] && ENV_VARS="${ENV_VARS},GOOGLE_ROUTES_API_KEY=${GOOGLE_ROUTES_API_KEY}"

gcloud run deploy "$SERVICE" \
  --source . \
  --project "$PROJECT" \
  --region "$REGION" \
  --platform managed \
  --allow-unauthenticated \
  --memory "$MEMORY" \
  --cpu 1 \
  --concurrency "$CONCURRENCY" \
  --max-instances "$MAX_INSTANCES" \
  --timeout 120 \
  --set-env-vars "$ENV_VARS"

URL=$(gcloud run services describe "$SERVICE" --project "$PROJECT" --region "$REGION" \
        --format='value(status.url)')
echo
echo "Deployed: $URL"
echo
echo "Next: add ${URL}/* to the HTTP-referrer restrictions on your Maps key,"
echo "      or the Live Map tab will show 'This page didn't load Google Maps correctly'."
