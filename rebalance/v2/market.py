"""Market data for the trend switch: completed SPY daily closes + latest prices."""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

import pandas as pd

ET = ZoneInfo("America/New_York")
CLOSE_SETTLED = time(16, 15)  # Yahoo's daily bar is final a few minutes after 16:00 ET
# 15y so the 200-day average and the rule's state settle long before any flip we report
# (5y started the rule mid-2022 and invented a flip).
HISTORY_PERIOD = "15y"


def completed_closes(closes: pd.Series, now: datetime | None = None) -> pd.Series:
    """Drop today's bar while the session is still open (it is a live price, not a close)."""
    now_et = (now or datetime.now(ET)).astimezone(ET)
    closes = closes.dropna()
    if closes.empty:
        return closes
    last_day = pd.Timestamp(closes.index[-1]).date()
    if last_day == now_et.date() and now_et.time() < CLOSE_SETTLED:
        return closes.iloc[:-1]
    return closes


def fetch_closes(tickers: list[str]) -> pd.DataFrame:
    """Daily adjusted closes for ``tickers`` over ``HISTORY_PERIOD``."""
    import yfinance as yf

    data = yf.download(tickers, period=HISTORY_PERIOD, auto_adjust=True, progress=False)["Close"]
    if isinstance(data, pd.Series):
        data = data.to_frame(tickers[0])
    missing = [t for t in tickers if t not in data.columns or data[t].dropna().empty]
    if missing:
        raise RuntimeError(f"no price data for {missing}")
    return data
