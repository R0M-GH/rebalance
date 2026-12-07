#!/usr/bin/env bash
# Deploy the v2 signal job (stack rebalance-v2). Needs: uv, AWS SAM CLI, AWS credentials. No Docker.
#   infrastructure/v2/deploy.sh            build + deploy
#   infrastructure/v2/deploy.sh --invoke   also run it once now
# Credentials: uses AWS_PROFILE if set, else the "rebalance" profile if it exists, else the default chain.
# The old rebalance-notify stack is untouched; delete it separately once v2 works.
set -euo pipefail
cd "$(dirname "$0")/../.."

STACK="rebalance-v2"
REGION="us-east-1"
BUILD=".aws-sam/v2-zip"

need() { command -v "$1" >/dev/null || { echo "Missing $1. $2" >&2; exit 1; }; }
need uv "Install: curl -LsSf https://astral.sh/uv/install.sh | sh"
need sam "Install: uv tool install aws-sam-cli"
need aws "Install the AWS CLI v2."

if [[ -z "${AWS_PROFILE:-}" ]] && aws configure get aws_access_key_id --profile rebalance >/dev/null 2>&1; then
  export AWS_PROFILE=rebalance
fi
aws sts get-caller-identity --query Arn --output text >/dev/null \
  || { echo "No working AWS credentials (profile: ${AWS_PROFILE:-default})." >&2; exit 1; }

# Build: arm64 Linux wheels for Lambda's Python 3.13 (boto3 comes with the runtime), plus only the v2 code.
# strategy/__init__.py pulls in old v1 modules, so trend_switch.py ships with an empty package init.
rm -rf "$BUILD"
mkdir -p "$BUILD/rebalance/strategy"
uv pip install --quiet --target "$BUILD" \
  --python-platform aarch64-manylinux_2_28 --python-version 3.13 --only-binary :all: \
  -r <(grep -v '^boto3' infrastructure/v2/requirements.txt)
cp rebalance/__init__.py "$BUILD/rebalance/"
cp rebalance/strategy/trend_switch.py "$BUILD/rebalance/strategy/"
: > "$BUILD/rebalance/strategy/__init__.py"
cp -r rebalance/sync rebalance/v2 "$BUILD/rebalance/"
find "$BUILD" -name __pycache__ -type d -prune -exec rm -rf {} +
echo "Built $BUILD ($(du -sh "$BUILD" | cut -f1); Lambda limit 250M unzipped)"

sam deploy \
  --template-file infrastructure/v2/template.yaml \
  --stack-name "$STACK" --region "$REGION" \
  --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM \
  --resolve-s3 \
  --no-confirm-changeset --no-fail-on-empty-changeset

cat <<'MSG'

Deployed. One-time setup if not done yet:
  (Commands below assume `export AWS_PROFILE=rebalance` if that is your profile.)
  1. Copy the HMAC key into Vercel without printing it:
       aws secretsmanager get-secret-value --region us-east-1 --secret-id rebalance/ingest --query SecretString --output text \
         | tr -d '\n' | (npx vercel link --yes --project rebalance --scope roms-projects-ae252737 >/dev/null \
            && npx vercel env add INGEST_SECRET production --sensitive --force \
            && npx vercel deploy --prod --yes >/dev/null)
     (Run from the repo root: the Vercel project's Root Directory is web/.)
  2. Connect Robinhood (opens a browser):
       AWS_PROFILE=rebalance .venv/bin/python scripts/robinhood_login.py --probe --to-aws rebalance/robinhood
MSG

if [[ "${1:-}" == "--invoke" ]]; then
  # fileb:// works on AWS CLI v1 and v2 alike.
  payload="$(mktemp)"; out="$(mktemp)"; printf '{}' > "$payload"
  aws lambda invoke --region "$REGION" --function-name rebalance-v2-signal \
    --payload "fileb://$payload" "$out" --query FunctionError --output text
  cat "$out"; echo
  rm -f "$payload" "$out"
fi
