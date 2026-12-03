# AWS Lambda + Dashboard Deploy

Private repo friendly: everything stays in your AWS account. Portfolio values go in **CloudFormation parameters** (encrypted), never committed.

## Architecture

```
EventBridge (4× weekday) → Lambda (container)
                              ├─ fetch QQQ/VIX → compute QLD signal
                              ├─ write latest.json + history.json + index.html → S3
                              └─ HTML email (only when action/regime/target changes)
S3 bucket → dashboard URL (index.html reads latest.json)
```

**Schedule (UTC, ≈ EDT):** 13:35, 16:00, 19:00, 20:30 Mon–Fri  
Adjust cron in `template.yaml` when DST changes, or accept ~1hr drift in EST winter.

## Prerequisites

- AWS CLI + SAM CLI (`pip install aws-sam-cli`)
- Docker (for building Lambda image)
- SMTP credentials (Gmail app password works)

**ARM Mac / ARM WSL:** Template uses Lambda **arm64** (Graviton) — builds natively, no emulation.

**Intel-only:** In `template.yaml` change `Architectures` to `x86_64` and in Dockerfile use
`FROM --platform=linux/amd64 public.ecr.aws/lambda/python:3.12`.

## Deploy

```bash
cd /path/to/rebalance

sam build -t infrastructure/template.yaml

sam deploy \
  --template-file .aws-sam/build/template.yaml \
  --stack-name rebalance-notify \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --resolve-image-repos \
  --parameter-overrides \
    QldValueUsd=YOUR_QLD_VALUE \
    TotalRothValueUsd=YOUR_ROTH_TOTAL \
    SmtpUser=you@gmail.com \
    "SmtpPassword=YOUR_APP_PASSWORD" \
    EmailTo=you@gmail.com
```

`--resolve-s3` creates/uses a SAM-managed bucket for deployment artifacts (required on first deploy).

If deploy fails with `ROLLBACK_COMPLETE`, delete the stack and retry:

```bash
aws cloudformation delete-stack --stack-name rebalance-notify
aws cloudformation wait stack-delete-complete --stack-name rebalance-notify
```

Or run `./infrastructure/deploy.sh` (auto-deletes failed stacks).

After deploy, open **DashboardUrl** from stack outputs.

## Test manually

```bash
aws lambda invoke --function-name rebalance-notify-NotifyFunction-XXXX out.json && cat out.json
```

Or with force email:

```bash
aws lambda invoke --function-name ... --payload '{"force_email": true}' out.json
```

## Update positions

Redeploy with new parameter values, or use SSM later:

```bash
sam deploy --parameter-overrides QldValueUsd=13000 TotalRothValueUsd=25000 ...
```

## Local preview (no AWS)

```bash
source .venv/bin/activate
# writes output/notify/latest.json + index.html
python -m rebalance.main_notify --once
# open output/notify/index.html in browser
```

Enable email locally: set `alerts.email_enabled: true` in config + `.env` SMTP vars.

## Email behavior

- **UI:** updates every Lambda run (4×/day)
- **Email:** only when action, regime, or target changes (`notify.email_on_change_only: true`)
- Use `--force-email` locally to test HTML template

## Cost

Well within free tier / credits: ~88 Lambda runs/month, tiny S3 storage, negligible data transfer.

## Security notes

- S3 objects `index.html`, `latest.json`, `history.json` are **public read** (unlisted URL). No portfolio $ in JSON if you prefer — remove those fields from publish later.
- For stricter access: add CloudFront + Cognito or basic auth (future).
