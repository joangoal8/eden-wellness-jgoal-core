#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────
# One-time GCP bootstrap for deploying Eden Core to Cloud Run
# (.github/workflows/deploy.yml). Safe to re-run: it only creates what is missing.
#
# Creates, in the project:
#   - the APIs Cloud Run, Artifact Registry and Secret Manager need
#   - the Artifact Registry repository "eden"
#   - eden-core-runtime: the identity the service runs as (reads its secrets,
#     manages Firebase Auth users for account deletion)
#   - eden-core-deployer: the identity GitHub Actions deploys with
#   - the secrets, empty: their values are added by hand afterwards
#
# Usage:
#   ./scripts/setup-gcp.sh
#   ./scripts/setup-gcp.sh --project my-gcp-project
#
# Prerequisites:
#   - gcloud CLI authenticated as an owner of the project
# ─────────────────────────────────────────────────────────────────────
set -euo pipefail

# ── Defaults ────────────────────────────────────────────────────────
GCP_PROJECT="goalytics-app"
GCP_REGION="europe-southwest1"
REPOSITORY="eden"
RUNTIME_SA="eden-core-runtime"
DEPLOYER_SA="eden-core-deployer"
# Suffix convention: DATABASE_URL_STAGING, DATABASE_URL_PROD
ENV_SUFFIXES=("PROD" "STAGING")

# ── Parse args ──────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case $1 in
    --project) GCP_PROJECT="$2"; shift 2 ;;
    --help|-h)
      echo "Usage: $0 [--project GCP_PROJECT]"
      exit 0 ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

# ── Secrets (sensitive — stored in Secret Manager) ──────────────────
# Mounted as env vars at Cloud Run runtime via --set-secrets.
SECRETS=(
  "DATABASE_URL"
  "ANTHROPIC_API_KEY"
  "ANTHROPIC_WORKSPACE_ID"
  "EDEN_COACH_AGENT_ID"
)

# ── Plain env vars (non-sensitive — set via --set-env-vars) ─────────
# Listed here for documentation only; deploy.yml passes them.
#
#   ENVIRONMENT              staging | production
#   GOOGLE_CLOUD_PROJECT     goalytics-app (Firebase Admin's project)
#   LLM_PROVIDER             anthropic
#   COACH_MODEL              claude-opus-5-5
#   SAFETY_MODEL             claude-opus-5-5

RUNTIME_EMAIL="${RUNTIME_SA}@${GCP_PROJECT}.iam.gserviceaccount.com"
DEPLOYER_EMAIL="${DEPLOYER_SA}@${GCP_PROJECT}.iam.gserviceaccount.com"

echo "🔧 Eden Core GCP bootstrap"
echo "   Project: ${GCP_PROJECT}"
echo "   Region:  ${GCP_REGION}"
echo ""

# ── APIs ────────────────────────────────────────────────────────────
echo "── APIs ───────────────────────────────────────────"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
  --project="${GCP_PROJECT}" --quiet
echo "   ✓ run, artifactregistry, secretmanager"
echo ""

# ── Artifact Registry ───────────────────────────────────────────────
echo "── Artifact Registry ──────────────────────────────"
if gcloud artifacts repositories describe "${REPOSITORY}" --location="${GCP_REGION}" --project="${GCP_PROJECT}" &>/dev/null; then
  echo "   ✓ ${REPOSITORY} (exists)"
else
  gcloud artifacts repositories create "${REPOSITORY}" \
    --repository-format=docker \
    --location="${GCP_REGION}" \
    --project="${GCP_PROJECT}" \
    --quiet
  echo "   ✚ ${REPOSITORY} (created)"
fi
echo ""

# ── Service accounts ────────────────────────────────────────────────
echo "── Service accounts ───────────────────────────────"
for SA in "${RUNTIME_SA}" "${DEPLOYER_SA}"; do
  if gcloud iam service-accounts describe "${SA}@${GCP_PROJECT}.iam.gserviceaccount.com" --project="${GCP_PROJECT}" &>/dev/null; then
    echo "   ✓ ${SA} (exists)"
  else
    gcloud iam service-accounts create "${SA}" --project="${GCP_PROJECT}" --quiet
    echo "   ✚ ${SA} (created)"
  fi
done

# Runtime: Firebase Auth admin (verify tokens, delete users with their account)
gcloud projects add-iam-policy-binding "${GCP_PROJECT}" \
  --member="serviceAccount:${RUNTIME_EMAIL}" --role="roles/firebaseauth.admin" \
  --condition=None --quiet >/dev/null
echo "   ✓ ${RUNTIME_SA}: roles/firebaseauth.admin"

# Deployer: push images, deploy the service, and run it as the runtime account
for ROLE in roles/run.admin roles/artifactregistry.writer; do
  gcloud projects add-iam-policy-binding "${GCP_PROJECT}" \
    --member="serviceAccount:${DEPLOYER_EMAIL}" --role="${ROLE}" \
    --condition=None --quiet >/dev/null
  echo "   ✓ ${DEPLOYER_SA}: ${ROLE}"
done
gcloud iam service-accounts add-iam-policy-binding "${RUNTIME_EMAIL}" \
  --member="serviceAccount:${DEPLOYER_EMAIL}" --role="roles/iam.serviceAccountUser" \
  --project="${GCP_PROJECT}" --quiet >/dev/null
echo "   ✓ ${DEPLOYER_SA}: roles/iam.serviceAccountUser on ${RUNTIME_SA}"
echo ""

# ── Secrets ─────────────────────────────────────────────────────────
CREATED=0
SKIPPED=0

for SUFFIX in "${ENV_SUFFIXES[@]}"; do
  echo "── Secrets ${SUFFIX} ──────────────────────────────"
  for SECRET_NAME in "${SECRETS[@]}"; do
    # Convention: <SECRET_NAME>_<SUFFIX> (e.g., DATABASE_URL_STAGING)
    FULL_NAME="${SECRET_NAME}_${SUFFIX}"

    if gcloud secrets describe "${FULL_NAME}" --project="${GCP_PROJECT}" &>/dev/null; then
      echo "   ✓ ${FULL_NAME} (exists)"
      SKIPPED=$((SKIPPED + 1))
    else
      LABEL_ENV=$(echo "${SUFFIX}" | tr '[:upper:]' '[:lower:]')
      gcloud secrets create "${FULL_NAME}" \
        --project="${GCP_PROJECT}" \
        --replication-policy="automatic" \
        --labels="env=${LABEL_ENV},app=eden-core,managed-by=setup-script" \
        --quiet
      echo "   ✚ ${FULL_NAME} (created)"
      CREATED=$((CREATED + 1))
    fi
    # Only the runtime account reads them
    gcloud secrets add-iam-policy-binding "${FULL_NAME}" \
      --member="serviceAccount:${RUNTIME_EMAIL}" --role="roles/secretmanager.secretAccessor" \
      --project="${GCP_PROJECT}" --quiet >/dev/null
  done
  echo ""
done

echo "─────────────────────────────────────────────────"
echo "✅ Done. Secrets created: ${CREATED} | Skipped: ${SKIPPED}"
echo ""
echo "Next steps:"
echo "  1. Set each secret's value for each environment (all 8 need one before the first deploy):"
echo "     echo -n 'postgresql://...' | \\"
echo "       gcloud secrets versions add DATABASE_URL_PROD --data-file=- --project=${GCP_PROJECT}"
echo ""
echo "  2. Create a key for the deployer and store it as the GCP_SA_KEY secret of the GitHub repository:"
echo "     gcloud iam service-accounts keys create deployer-key.json \\"
echo "       --iam-account=${DEPLOYER_EMAIL} --project=${GCP_PROJECT}"
echo "     gh secret set GCP_SA_KEY < deployer-key.json && rm deployer-key.json"
