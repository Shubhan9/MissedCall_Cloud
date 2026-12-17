#!/usr/bin/env bash
set -euo pipefail

# All settings and secrets come from a local, git-ignored file (default: deploy.env).
# Copy deploy.env.example to deploy.env and fill it in. Every parameter is passed on
# every deploy, because parameters left out of an update can fall back to their
# empty template defaults and silently switch off real SMS.
ENV_FILE="${ENV_FILE:-deploy.env}"
if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE. Copy deploy.env.example to $ENV_FILE and fill it in." >&2
  exit 1
fi
set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

STACK_NAME="${STACK_NAME:-missedcall-cloud-dev}"
REGION="${AWS_REGION:-ap-south-1}"

if [[ "$STACK_NAME" == "missedcall-cloud" && -z "${TEXTBEE_API_KEY:-}" && "${ALLOW_EMPTY_TEXTBEE:-0}" != "1" ]]; then
  echo "Refusing to deploy the live stack without TextBee settings (they would be wiped)." >&2
  echo "Fill them in $ENV_FILE, or set ALLOW_EMPTY_TEXTBEE=1 if that is really intended." >&2
  exit 1
fi

# Windows: the SAM installer's folder is not always on Git Bash's PATH.
for d in "/c/Program Files/Amazon/AWSSAMCLI/bin" "/c/Program Files/Amazon/AWSCLIV2" "${LOCALAPPDATA:-}/Programs/Amazon/AWSCLIV2"; do
  [[ -d "$d" ]] && export PATH="$PATH:$d"
done
# Git Bash on Windows does not run sam.cmd as "sam".
if ! command -v sam >/dev/null 2>&1 && command -v sam.cmd >/dev/null 2>&1; then
  sam() { sam.cmd "$@"; }
fi

# sam build needs the Lambda runtime's Python (3.12) first on PATH.
if command -v py >/dev/null 2>&1 && py -3.12 --version >/dev/null 2>&1; then
  PY312_DIR="$(py -3.12 -c 'import os, sys; print(os.path.dirname(sys.executable))')"
  command -v cygpath >/dev/null 2>&1 && PY312_DIR="$(cygpath "$PY312_DIR")"
  export PATH="$PY312_DIR:$PATH"
fi

echo "==> [1/4] Building & deploying AWS SAM stack ($STACK_NAME in $REGION)..."
sam build
# SAM rejects "Key=" with an empty value, so only non-empty settings are passed.
# Empty ones fall back to their empty template defaults, which is the intended value.
PARAMS=()
# Skip empty values and parameters this template does not declare (lets this script deploy older versions).
add_param() { [[ -n "$2" ]] && grep -qE "^  $1:" template.yaml && PARAMS+=("$1=$2"); return 0; }
add_param SmsMode "${SMS_MODE:-EMULATOR_ONLY}"
add_param DataGovApiKey "${DATA_GOV_API_KEY:-}"
add_param RailRadarApiKey "${RAILRADAR_API_KEY:-}"
add_param TextBeeSendUrl "${TEXTBEE_SEND_URL:-}"
add_param TextBeeApiKey "${TEXTBEE_API_KEY:-}"
add_param TextBeeWebhookSecret "${TEXTBEE_WEBHOOK_SECRET:-}"
add_param TextBeeDeviceId "${TEXTBEE_DEVICE_ID:-}"
add_param TextBeeTestPhone "${TEXTBEE_TEST_PHONE:-}"
add_param DltEntityId "${DLT_ENTITY_ID:-}"
add_param DltTemplateId "${DLT_TEMPLATE_ID:-}"
add_param DemoOpenUntil "${DEMO_OPEN_UNTIL:-0}"
add_param MissedCallSecret "${MISSEDCALL_SECRET:-}"
add_param AssistantModelId "${ASSISTANT_MODEL_ID:-apac.amazon.nova-lite-v1:0}"
add_param EnableGuardrail "${ENABLE_GUARDRAIL:-false}"
add_param CreateFrontend "${CREATE_FRONTEND:-true}"
sam deploy --stack-name "$STACK_NAME" --region "$REGION" --no-confirm-changeset --resolve-s3 \
  --capabilities CAPABILITY_IAM --parameter-overrides "${PARAMS[@]}"

get_output() {
  aws cloudformation describe-stacks \
    --stack-name "$STACK_NAME" \
    --region "$REGION" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" \
    --output text
}

API_URL=$(get_output "ApiEndpoint")
BUCKET_NAME=$(get_output "FrontendBucketName")
CF_DIST_ID=$(get_output "CloudFrontDistributionId")
CF_URL=$(get_output "CloudFrontURL")

echo "==> API Endpoint: $API_URL"
echo "==> S3 Bucket:    $BUCKET_NAME"
echo "==> CloudFront:   $CF_URL"

if [[ -z "$BUCKET_NAME" || "$BUCKET_NAME" == "None" ]]; then
  echo "==> No frontend in this stack (CREATE_FRONTEND=false). Run it locally with:"
  echo "    cd frontend && VITE_API_URL=$API_URL npm run dev"
  exit 0
fi

echo "==> [2/4] Building React + Vite frontend with VITE_API_URL=$API_URL..."
pushd frontend >/dev/null
npm ci
VITE_API_URL="$API_URL" npm run build
popd >/dev/null

echo "==> [3/4] Syncing dist/ to s3://$BUCKET_NAME..."
aws s3 sync frontend/dist/ "s3://$BUCKET_NAME/" --delete --region "$REGION"

echo "==> [4/4] Invalidating CloudFront cache ($CF_DIST_ID)..."
aws cloudfront create-invalidation --distribution-id "$CF_DIST_ID" --paths "/*" >/dev/null

echo ""
echo "Deployment complete!"
echo "Live CloudFront URL: $CF_URL"
echo "API Health Check:    $API_URL/health"
