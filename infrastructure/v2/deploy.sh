#!/usr/bin/env bash
# Deploy the v2 signal job (stack rebalance-v2). Run from anywhere on the laptop with AWS + SAM set up.
#   infrastructure/v2/deploy.sh            build + deploy
#   infrastructure/v2/deploy.sh --invoke   also run it once now
# The old rebalance-notify stack is untouched; delete it separately once v2 works.
set -euo pipefail
cd "$(dirname "$0")/../.."

STACK="rebalance-v2"
sam build -t infrastructure/v2/template.yaml --build-dir .aws-sam/v2
sam deploy \
  --template-file .aws-sam/v2/template.yaml \
  --stack-name "$STACK" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 --resolve-image-repos \
  --no-confirm-changeset --no-fail-on-empty-changeset

cat <<'MSG'

Deployed. One-time setup if not done yet:
  1. Copy the HMAC key into Vercel without printing it:
       aws secretsmanager get-secret-value --secret-id rebalance/ingest --query SecretString --output text \
         | (cd web && npx vercel link --yes --project rebalance --scope roms-projects-ae252737 >/dev/null \
            && npx vercel env add INGEST_SECRET production --sensitive --force \
            && npx vercel deploy --prod --yes >/dev/null)
  2. Connect Robinhood (opens a browser):
       .venv/bin/python scripts/robinhood_login.py --probe --to-aws rebalance/robinhood
MSG

if [[ "${1:-}" == "--invoke" ]]; then
  aws lambda invoke --function-name rebalance-v2-signal --cli-binary-format raw-in-base64-out \
    --payload '{}' /dev/stdout
  echo
fi
