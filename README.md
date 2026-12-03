# Rebalance

A quantitative trading system for **SSO** deployment with:
- MA200 regime filter (primary risk gate)
- VIX z-score amplifier inside uptrend regime
- Backtesting + live paper-trading orchestration scaffolds

## Strategy Overview

The system includes:

1. **Version 1 — Fixed Thresholds**: Linear allocation between full SSO and cash based on absolute VIX levels (buy below ~18, sell above ~25).
2. **Version 2 — Adaptive Z-Score**: Rolling 252-day z-score of VIX adapts thresholds to changing volatility regimes.
3. **Option B (validated live architecture)**:
   - SPY vs MA200 determines uptrend/downtrend regime
   - downtrend uses defensive fixed allocation
   - uptrend uses VIX z-score ramp for fear amplification

Both versions are combined with a **VIX term structure signal** (spot VIX / 3-month VIX):
- **Backwardation** (ratio > 1.1): Boost position — acute fear, likely mean reverts
- **Steep contango** (ratio < 0.9): Reduce position — persistent low fear

## Project Structure

```
rebalance/
├── data/          # Historical data fetching (yfinance)
├── backtest/      # Backtesting engine, metrics, charts
├── strategy/      # Regime logic and signal combination
├── broker/        # Alpaca API integration
├── alerts/        # Email/SMS notifications + webhook scaffold
├── sentiment/     # Phase 4 GDELT sentiment scaffold
├── dashboard/     # Streamlit & LLM sentiment scaffold
├── config/        # YAML configuration
└── main.py        # Entry point
```

## Setup

### Requirements

- Python 3.11+
- See `requirements.txt` for dependencies

### Installation

```bash
cd /path/to/rebalance
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Configuration

Edit `rebalance/config/config.yaml` to adjust:
- VIX buy/sell thresholds
- Z-score window and thresholds
- Term structure ratios
- Backtest parameters (capital, transaction costs, min holding period)
- Walk-forward validation periods
- Live trading Option B parameters (`live_trading.*`)
- Alerts behavior (`alerts.*`)

### Run Backtest (Phase 1)

```bash
python -m rebalance.main
```

Outputs:
- `output/charts/` — strategy and walk-forward visualizations
- `output/results/` — CSV metrics, equity curves, parameter sweep

### Run Tests

```bash
pytest tests/ -v
```

### Run Live Paper Trading (Phase 2)

```bash
python -m rebalance.main_live
```

Default behavior:
- runs weekdays at `09:31` ET
- computes Option B live signal (`MA200 + VIX z-score`)
- rebalances only when target/current delta exceeds `8%`
- logs decisions to `output/logs/decisions.csv`

### Run Optional TradingView Webhook Receiver

```bash
python -c "from rebalance.alerts.webhook import run_webhook_server; run_webhook_server()"
```

## Phase Roadmap

| Phase | Status | Description |
|-------|--------|-------------|
| 1 | **Complete** | Backtester with parameter sweep & walk-forward validation |
| 2 | Active | Alpaca paper trading at 9:31am ET daily |
| 3 | Active | Email/SMS alerts & daily summary |
| 4 | Scaffold | Streamlit dashboard & Claude/GDELT sentiment layer |

## Environment Variables (Phase 2+)

Copy `.env.example` to `.env` and fill in credentials:

```bash
ALPACA_API_KEY=your_key
ALPACA_SECRET_KEY=your_secret
ALPACA_BASE_URL=https://paper-api.alpaca.markets
TWILIO_ACCOUNT_SID=...
TWILIO_AUTH_TOKEN=...
TWILIO_FROM_NUMBER=...
TWILIO_TO_NUMBER=...
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=...
SMTP_PASSWORD=...
EMAIL_TO=alerts@example.com
ANTHROPIC_API_KEY=...
```

### Alpaca Setup Steps

1. Create an Alpaca paper trading account.
2. Generate API key/secret in Alpaca dashboard.
3. Copy `.env.example` to `.env` and set `ALPACA_*` values.
4. Ensure `ALPACA_BASE_URL=https://paper-api.alpaca.markets`.
5. Start live runner with `python -m rebalance.main_live`.

### Alerts Setup

- Enable email in `config.yaml`:
  - `alerts.email_enabled: true`
- Set `SMTP_*` and `EMAIL_TO` in `.env`.
- Optional SMS:
  - set `TWILIO_*` in `.env`
  - set `alerts.twilio_enabled: true`

### Phase 4 Status

`rebalance/sentiment/` currently contains scaffolds only (`pass` methods).
No production GDELT fetch or sentiment execution is wired into live trading yet.

## Disclaimer

This software is for educational and research purposes only. Past performance does not guarantee future results. Leveraged ETFs like SSO carry significant risk. Not financial advice.
