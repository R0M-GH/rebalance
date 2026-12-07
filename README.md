# Rebalance

A private, read-only system that tells me what the S&P money in my Roth IRA should hold, and when
to switch. It never trades; I place the trades myself.

## The rule (Rule F, three tiers)

Two daily signals, each needing **5 closes in a row** to change:

- **Trend:** SPY above or below its 200-day moving average.
- **Swings:** SPY's daily moves over the last 20 sessions, annualized, below or above **25% a year**.

| Tier | Holds | Exposure |
|---|---|---|
| Uptrend, calm | 75% UPRO + 25% VOO | 2.5x the S&P |
| Uptrend, turbulent | 100% VOO | 1x |
| Downtrend | 50% VOO + 50% SGOV (0-3 month T-bills) | 0.5x |

- Leverage only pays while markets are calm; the swing signal takes it off within days of a violent
  turn, the trend signal keeps it off through long declines.
- Between switches the mix drifts; the app only asks for a rebalance if a fund is more than 15 points off target.
- Idle cash in the Roth goes into the current mix. Only the Roth's S&P money is managed; other positions
  (QLD, SMH, ...) and other accounts are left alone.
- Evidence (`scripts/trend_evidence.py`): tested on 1928-1998, data never used to choose it, plus 36
  exposure combinations and 12 swing settings. A one-day crash still hits the 2.5x tier hard.
- History: 2x SSO / VOO from 2026-12-01, 2.5x / VOO on 2026-12-06, three tiers from 2026-12-07.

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
