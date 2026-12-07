# Rebalance

A private, read-only system that tells me when to switch the S&P money in my Roth IRA between
a **2.5x mix** (75% UPRO, the 3x S&P fund, + 25% VOO) and plain **VOO** (1x). It never trades;
I place the trades myself.

## The rule (Rule F)

- Hold **75% UPRO + 25% VOO** (2.5x the S&P) while SPY closes above its 200-day moving average.
- Switch to **100% VOO** after SPY closes on the other side **5 days in a row** (and back the same way).
- Between switches the mix drifts; the app only asks for a rebalance if a fund is more than 15 points off target.
- Never sit in cash: idle cash in the Roth goes into the mix the rule holds.
- The mixes are `MIX_ON` / `MIX_OFF` in `trend_switch.py`; the Lambda sends them with every signal. Until
  2026-12-06 the rule held 2x SSO instead (the app still reads those older days correctly).
- Only the Roth's S&P fund is managed. Other positions (QLD, SMH, ...) and other accounts are left alone.

Code: `rebalance/strategy/trend_switch.py` (tests in `tests/test_trend_switch.py`).

## How it runs

```
AWS Lambda (rebalance-v2)  --signed POST-->  Vercel app (rebalance.rohanmalla.com)  --Web Push-->  phone
  after each close:                           stores the day in Supabase (schema rebalance),
  signal from daily closes,                   works out the exact trades, sends calm pushes
  read-only Robinhood positions
```

- **After the close** (4:30 pm ET, retry 6:30 pm): the day's signal from completed closes. The only run
  that can change the rule or send a switch push.
- **Every 30 min in market hours**, and when **Sync now** is tapped on Today: a fresh Robinhood sync plus
  a live SPY quote and an "if it closed now" preview. It never changes the signal or pushes.
  Sync now reaches AWS through Vercel OIDC: the production deployment assumes `rebalance-web-sync`,
  which can only invoke this one function. No AWS keys on Vercel, no public endpoint on AWS.

- **`infrastructure/v2/`**: SAM stack `rebalance-v2`. A scheduled Lambda (Python 3.13, arm64 zip) computes the
  signal, reads Robinhood through its MCP server with a read-only tool allowlist (`rebalance/sync/`), drops account
  numbers, and POSTs an HMAC-signed report (`rebalance/v2/`). The Robinhood token lives only in Secrets Manager.
- **`web/`**: Next.js PWA on Vercel. Password login, Today / History / Settings, Web Push. Deploys on push to `main`
  (Vercel Root Directory is `web/`).

## Common tasks

```bash
# Deploy the AWS job (needs uv, AWS SAM CLI, and the `rebalance` AWS profile); --invoke runs it once
infrastructure/v2/deploy.sh [--invoke]

# Reconnect Robinhood when the app says so (opens a browser; callback on 127.0.0.1:8779)
AWS_PROFILE=rebalance .venv/bin/python scripts/robinhood_login.py --to-aws rebalance/robinhood

# Tests
.venv/bin/python -m pytest -q
cd web && npm test
```

## Research

`scripts/` and `rebalance/{backtest,data,strategy,portfolio}` hold the backtests that led to Rule F
(e.g. `scripts/strategy_v2_compare.py`). `rebalance/{broker,alerts,dashboard,sentiment}` and `main*.py` are
earlier experiments (Alpaca paper trading, email alerts, Streamlit) and are not part of the live system.

Not financial advice. Leveraged ETFs can lose a lot quickly.
