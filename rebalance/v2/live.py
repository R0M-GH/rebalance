"""Intraday ("live") checks: a fresh Robinhood sync plus what the rule would say if the market closed now.

The rule itself only ever uses completed daily closes (the after-close run). A live check never
changes the signal; it previews it, and keeps holdings fresh after trades.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from rebalance.strategy.trend_switch import MA_WINDOW, compute_trend_state

logger = logging.getLogger(__name__)


def if_closed_now(closes: pd.Series, price: float) -> dict[str, Any]:
    """The rule's state if today's session closed at ``price``. ``closes`` are completed closes only."""
    closes = closes.dropna().astype(float)
    now = compute_trend_state(closes)
    hypothetical = pd.concat([closes, pd.Series([float(price)], index=[closes.index[-1] + pd.Timedelta(days=1)])])
    then = compute_trend_state(hypothetical)
    return {
        "risk_on": then.risk_on,
        "pending_days": then.pending_days,
        "flips": then.tier != now.tier,
        "spy_vs_ma_pct": then.spy_vs_ma_pct,
        "tier": then.tier,
        "calm": then.calm,
        "vol_pending": then.vol_pending,
        "vol20": then.vol20,
    }


def latest_quotes(bars: pd.DataFrame) -> tuple[dict[str, float], datetime] | None:
    """Last price per ticker from intraday bars, and the time of the newest SPY bar (UTC)."""
    if bars.empty or "SPY" not in bars.columns or bars["SPY"].dropna().empty:
        return None
    prices = {t: float(bars[t].dropna().iloc[-1]) for t in bars.columns if not bars[t].dropna().empty}
    at = pd.Timestamp(bars["SPY"].dropna().index[-1])
    at = at.tz_localize("UTC") if at.tzinfo is None else at.tz_convert("UTC")
    return prices, at.to_pydatetime()


def fetch_intraday(tickers: list[str]) -> pd.DataFrame:
    """1-minute closes for the last few sessions (Yahoo; roughly real time for US listings)."""
    import yfinance as yf

    data = yf.download(tickers, period="5d", interval="1m", auto_adjust=True, progress=False, prepost=False)["Close"]
    if isinstance(data, pd.Series):
        data = data.to_frame(tickers[0])
    return data


def build_live(completed_spy: pd.Series, bars: pd.DataFrame) -> dict[str, Any] | None:
    """Quote + preview. The preview is only there while a session is under way (its close not yet counted)."""
    quotes = latest_quotes(bars)
    if quotes is None:
        return None
    prices, at = quotes
    last_close_day = pd.Timestamp(completed_spy.dropna().index[-1]).date()
    quote_day = pd.Timestamp(at).tz_convert("America/New_York").date()
    preview = if_closed_now(completed_spy, prices["SPY"]) if quote_day > last_close_day else None
    return {
        "at": at.astimezone(timezone.utc).isoformat(),
        "spy": prices["SPY"],
        "prices": prices,
        # The price today's close must beat: same as TrendState.line_next.
        "line": float(completed_spy.dropna().iloc[-(MA_WINDOW - 1) :].mean()),
        "preview": preview,
    }
