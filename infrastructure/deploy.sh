#!/usr/bin/env bash
# Deploy rebalance-notify to AWS. Reads SMTP from .env; positions from args or env.
set -euo pipefail
cd "$(dirname "$0")/.."

QLD_VALUE="${QLD_VALUE_USD:-0}"
ROTH_TOTAL="${TOTAL_ROTH_VALUE_USD:-24200}"

if [[ -f .env ]]; then
  # Safe load: handles spaces in SMTP_PASSWORD (Gmail app passwords).
  eval "$(python3 -c "
from dotenv import dotenv_values
import shlex
for k, v in dotenv_values('.env').items():
    if v is not None:
        print(f'export {k}={shlex.quote(str(v))}')
")"
fi

: "${SMTP_USER:?Set SMTP_USER in .env}"
: "${SMTP_PASSWORD:?Set SMTP_PASSWORD in .env}"
: "${EMAIL_TO:?Set EMAIL_TO in .env}"

UPDATE_TOKEN="${UPDATE_TOKEN:-$(openssl rand -hex 16)}"
echo "Update token (save as UPDATE_TOKEN in .env): ${UPDATE_TOKEN}"

DASHBOARD_PASSWORD="${DASHBOARD_PASSWORD:-$(openssl rand -hex 12)}"
DASHBOARD_PASSWORD_HASH="$(printf '%s' "$DASHBOARD_PASSWORD" | sha256sum | awk '{print $1}')"
echo "Dashboard login password: ${DASHBOARD_PASSWORD}"
echo "  (set DASHBOARD_PASSWORD in .env to choose your own; any characters are fine)"

STACK="rebalance-notify"
STATUS="$(aws cloudformation describe-stacks --stack-name "$STACK" \
  --query "Stacks[0].StackStatus" --output text 2>/dev/null || echo "NONE")"
if [[ "$STATUS" == "ROLLBACK_COMPLETE" ]]; then
  echo "Removing failed stack ($STATUS) before redeploy..."
  aws cloudformation delete-stack --stack-name "$STACK"
  aws cloudformation wait stack-delete-complete --stack-name "$STACK"
fi

echo "Building..."
sam build -t infrastructure/template.yaml

echo "Deploying stack $STACK..."
sam deploy \
  --template-file .aws-sam/build/template.yaml \
  --stack-name "$STACK" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --resolve-image-repos \
  --no-confirm-changeset \
  --parameter-overrides \
    "QldValueUsd=${QLD_VALUE}" \
    "TotalRothValueUsd=${ROTH_TOTAL}" \
    "SmtpUser=${SMTP_USER}" \
    "SmtpPassword=\"${SMTP_PASSWORD}\"" \
    "EmailTo=${EMAIL_TO}" \
    "UpdateToken=${UPDATE_TOKEN}" \
    "DashboardPasswordHash=${DASHBOARD_PASSWORD_HASH}"

echo ""
echo "Done. Dashboard URL (log in with the password above):"
aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='DashboardUrl'].OutputValue" \
  --output text
echo "Update URL (also set NOTIFY_UPDATE_URL in .env):"
UPDATE_URL="$(aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='UpdateUrl'].OutputValue" \
  --output text)"
echo "$UPDATE_URL"

BUCKET="$(aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='NotifyBucketName'].OutputValue" \
  --output text)"
if [[ -n "$BUCKET" && -n "$UPDATE_URL" ]]; then
  printf '{"updateUrl":"%s"}\n' "$UPDATE_URL" | aws s3 cp - "s3://${BUCKET}/config.json" \
    --content-type "application/json"
  echo "Wrote s3://${BUCKET}/config.json"
fi

# Safety: CloudFormation/SAM can split parameter values on spaces (e.g. Gmail app
# passwords). Verify the Lambda's SMTP_PASSWORD survived and correct it in place if not.
FN_NAME="$(aws cloudformation describe-stack-resources --stack-name "$STACK" \
  --query "StackResources[?ResourceType=='AWS::Lambda::Function'].PhysicalResourceId" \
  --output text 2>/dev/null || true)"
if [[ -n "${FN_NAME:-}" ]]; then
  LIVE_PW="$(aws lambda get-function-configuration --function-name "$FN_NAME" \
    --query "Environment.Variables.SMTP_PASSWORD" --output text 2>/dev/null || true)"
  if [[ "$LIVE_PW" != "$SMTP_PASSWORD" ]]; then
    echo "Correcting SMTP_PASSWORD on Lambda (CFN altered it)..."
    aws lambda get-function-configuration --function-name "$FN_NAME" \
      --query "Environment.Variables" --output json > /tmp/_rb_env.json
    SMTP_PASSWORD="$SMTP_PASSWORD" python3 - <<'PY'
import json, os
env = json.load(open("/tmp/_rb_env.json"))
env["SMTP_PASSWORD"] = os.environ["SMTP_PASSWORD"]
json.dump({"Variables": env}, open("/tmp/_rb_env.json", "w"))
PY
    aws lambda update-function-configuration --function-name "$FN_NAME" \
      --environment file:///tmp/_rb_env.json >/dev/null
    aws lambda wait function-updated --function-name "$FN_NAME"
    rm -f /tmp/_rb_env.json
    echo "  SMTP_PASSWORD corrected."
  fi
fi

# Publish the dashboard now (generate latest.json/index.html/etc) by invoking the Lambda once.
FUNC_ARN="$(aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='NotifyFunctionArn'].OutputValue" \
  --output text)"
if [[ -n "$FUNC_ARN" ]]; then
  echo "Publishing dashboard (invoking Lambda once)..."
  aws lambda invoke --function-name "$FUNC_ARN" \
    --payload '{"source":"deploy"}' --cli-binary-format raw-in-base64-out \
    /tmp/rebalance-deploy-invoke.json >/dev/null 2>&1 \
    && echo "  published." || echo "  invoke skipped (publish on next schedule)."
fi

# Invalidate CloudFront so the new dashboard + login show immediately.
DIST_ID="$(aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='DistributionId'].OutputValue" \
  --output text 2>/dev/null || true)"
if [[ -n "${DIST_ID:-}" && "$DIST_ID" != "None" ]]; then
  echo "Invalidating CloudFront cache ($DIST_ID)..."
  aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths "/*" \
    --query "Invalidation.Id" --output text || true
fi

echo ""
echo "CloudFront can take ~5-15 min on first deploy. Then open the Dashboard URL above."
