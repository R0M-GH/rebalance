"""Live paper-trading runner for Option B strategy."""

from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import schedule

from rebalance.alerts.notifier import Notifier
from rebalance.broker.alpaca_broker import AlpacaBroker
from rebalance.config import load_config
from rebalance.strategy.live_signal import get_current_signal

logger = logging.getLogger(__name__)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def _decisions_path(config: dict[str, Any]) -> Path:
    rel = str(config["live_trading"].get("decisions_log", "output/logs/decisions.csv"))
    path = Path(rel)
    if not path.is_absolute():
        path = Path.cwd() / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def append_decision_log(path: Path, row: dict[str, Any]) -> None:
    """Append one decision/trade row to CSV log."""
    df = pd.DataFrame([row])
    write_header = not path.exists()
    df.to_csv(path, mode="a", header=write_header, index=False)


def _previous_portfolio_value(path: Path) -> tuple[float | None, str | None]:
    """Return previous logged portfolio value and timestamp date."""
    if not path.exists():
        return None, None
    try:
        df = pd.read_csv(path)
    except Exception:
        return None, None
    if df.empty or "portfolio_value" not in df.columns:
        return None, None
    row = df.iloc[-1]
    ts = str(row.get("timestamp_utc", ""))
    ts_date = ts.split("T")[0] if ts else None
    return float(row["portfolio_value"]), ts_date


def run_rebalance_cycle(
    config: dict[str, Any],
    broker: AlpacaBroker | None = None,
    notifier: Notifier | None = None,
    previous_regime: str | None = None,
) -> str:
    """
    Execute one live rebalance cycle at scheduled time.

    Returns:
        Current regime label for subsequent change detection.
    """
    broker = broker or AlpacaBroker(config)
    notifier = notifier or Notifier(config)
    live_cfg = config["live_trading"]
    symbol = str(live_cfg.get("sleeve_ticker", config["data"].get("sso_ticker", "SSO")))
    min_delta = float(live_cfg.get("position_change_threshold", 0.08))

    signal = get_current_signal(config=config)
    target_pct = float(signal["target_qld_pct"]) * float(live_cfg.get("sleeve_weight", 0.25))
    current_pct = broker.get_position_pct(symbol)
    portfolio_value = broker.get_portfolio_value()
    delta_pct = target_pct - current_pct
    log_path = _decisions_path(config)
    prev_value, prev_date = _previous_portfolio_value(log_path)
    current_date = datetime.utcnow().date().isoformat()
    daily_return = (
        (portfolio_value / prev_value - 1.0)
        if prev_value and prev_value > 0 and prev_date != current_date
        else 0.0
    )

    action = "hold"
    order_resp: dict[str, Any] | None = None
    if abs(delta_pct) >= min_delta:
        rebalance = broker.rebalance_to_target(target_pct, symbol=symbol)
        action = str(rebalance.get("action", "hold"))
        order_resp = rebalance.get("order")
    else:
        logger.info(
            "Skipping trade; target %.2f%% current %.2f%% delta %.2f%% < threshold %.2f%%",
            target_pct * 100.0,
            current_pct * 100.0,
            delta_pct * 100.0,
            min_delta * 100.0,
        )

    decision_row = {
        "timestamp_utc": datetime.utcnow().isoformat(),
        "symbol": symbol,
        "regime": signal["regime"],
        "target_position_pct": target_pct,
        "current_position_pct": current_pct,
        "delta_pct": delta_pct,
        "portfolio_value": portfolio_value,
        "daily_return": daily_return,
        "action": action,
        "vix_zscore": signal["vix_zscore"],
        "qqq_price": signal["qqq_price"],
        "qqq_ma200": signal["qqq_ma200"],
        "qqq_vs_ma200": signal["qqq_vs_ma200"],
        "target_qld_pct": signal["target_qld_pct"],
        "current_qld_pct": signal.get("current_qld_pct"),
        "recommended_action": signal.get("recommended_action"),
        "amplifier_factor": signal["amplifier_factor"],
        "order_id": order_resp.get("id") if order_resp else "",
        "order_status": order_resp.get("status") if order_resp else "",
    }
    append_decision_log(log_path, decision_row)

    notifier.send_regime_change_alert(previous_regime, str(signal["regime"]), signal)
    notifier.send_drawdown_alert(float(daily_return))
    return str(signal["regime"])


def send_daily_summary(config: dict[str, Any], broker: AlpacaBroker | None = None) -> None:
    """Send EOD summary email using notifier."""
    broker = broker or AlpacaBroker(config)
    notifier = Notifier(config)
    symbol = str(config["live_trading"].get("sleeve_ticker", config["data"].get("sso_ticker", "SSO")))
    summary = {
        "date": datetime.utcnow().date().isoformat(),
        "portfolio_value": broker.get_portfolio_value(),
        "cash": broker.get_cash(),
        "symbol": symbol,
        "position_pct": broker.get_position_pct(symbol),
    }
    notifier.send_daily_summary(summary)


def _schedule_daily_jobs(config: dict[str, Any]) -> None:
    """Register scheduled live and summary jobs in Eastern time."""
    tz_name = str(config["live_trading"].get("timezone", "America/New_York"))
    ZoneInfo(tz_name)  # fail fast on invalid timezone
    rebalance_time = str(config["live_trading"].get("schedule_time", "09:31"))
    summary_time = str(config.get("alerts", {}).get("daily_summary_time", "16:30"))

    state: dict[str, str | None] = {"previous_regime": None}

    def _rebalance_job() -> None:
        state["previous_regime"] = run_rebalance_cycle(
            config,
            previous_regime=state["previous_regime"],
        )

    schedule.every().monday.at(rebalance_time, tz_name).do(_rebalance_job)
    schedule.every().tuesday.at(rebalance_time, tz_name).do(_rebalance_job)
    schedule.every().wednesday.at(rebalance_time, tz_name).do(_rebalance_job)
    schedule.every().thursday.at(rebalance_time, tz_name).do(_rebalance_job)
    schedule.every().friday.at(rebalance_time, tz_name).do(_rebalance_job)

    schedule.every().monday.at(summary_time, tz_name).do(send_daily_summary, config)
    schedule.every().tuesday.at(summary_time, tz_name).do(send_daily_summary, config)
    schedule.every().wednesday.at(summary_time, tz_name).do(send_daily_summary, config)
    schedule.every().thursday.at(summary_time, tz_name).do(send_daily_summary, config)
    schedule.every().friday.at(summary_time, tz_name).do(send_daily_summary, config)


def main() -> None:
    """Run the live scheduler loop."""
    config = load_config()
    _schedule_daily_jobs(config)
    logger.info("Live scheduler started.")
    while True:
        schedule.run_pending()
        time.sleep(5)


if __name__ == "__main__":
    main()
