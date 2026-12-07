"""Trend switch: hold 2.5x the S&P (75% UPRO + 25% VOO) in uptrends, 1x S&P (VOO) otherwise. Never cash.

The S&P (SPY closes) must close on the other side of its 200-day average for
``confirm_days`` sessions in a row before the rule flips. Researched in
``scripts/aggressive_compare.py`` (strategy "F") and ``scripts/high_risk_compare.py``;
the 2.5x mix replaced 2x SSO on 2026-12-06.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

MA_WINDOW = 200
CONFIRM_DAYS = 5
LEVERAGED_TICKER = "UPRO"
UNLEVERED_TICKER = "VOO"
# What the sleeve holds on each side of the switch (weights sum to 1). Bought at each switch and
# left to drift until the next one. 0.75 x 3 + 0.25 x 1 = 2.5x the S&P.
MIX_ON: dict[str, float] = {LEVERAGED_TICKER: 0.75, UNLEVERED_TICKER: 0.25}
MIX_OFF: dict[str, float] = {UNLEVERED_TICKER: 1.0}


@dataclass(frozen=True)
class TrendState:
    """Where the rule stands after the latest close."""

    as_of: str
    risk_on: bool
    hold_ticker: str
    spy_close: float
    spy_ma200: float
    spy_vs_ma_pct: float
    pending_days: int
    confirm_days: int
    last_flip_date: str | None
    ma_window: int
    # The next close decides the count against this exact price: a close of c is above the
    # new 200-day average (S199 + c) / 200 exactly when c > S199 / 199, the mean of the last 199 closes.
    line_next: float | None = None
    # Target weights in uptrends and downtrends; the current one is ``mix_on if risk_on else mix_off``.
    mix_on: dict[str, float] | None = None
    mix_off: dict[str, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def confirm_gate(
    closes: pd.Series,
    *,
    ma_window: int = MA_WINDOW,
    confirm_days: int = CONFIRM_DAYS,
) -> pd.DataFrame:
    """Run the state machine over a close series.

    Returns a frame with ``ma``, ``risk_on`` (1.0/0.0, NaN until the MA exists) and
    ``pending`` (consecutive closes against the current state).
    """
    if confirm_days < 1:
        raise ValueError("confirm_days must be >= 1")
    ma = closes.rolling(ma_window, min_periods=ma_window).mean()
    above = (closes > ma).to_numpy()
    valid = ma.notna().to_numpy()
    state = np.full(len(closes), np.nan)
    pending = np.zeros(len(closes), dtype=int)
    on, run = True, 0
    for i in range(len(closes)):
        if not valid[i]:
            continue
        if bool(above[i]) != on:
            run += 1
            if run >= confirm_days:
                on, run = not on, 0
        else:
            run = 0
        state[i] = 1.0 if on else 0.0
        pending[i] = run
    return pd.DataFrame({"ma": ma, "risk_on": state, "pending": pending}, index=closes.index)


def compute_trend_state(
    closes: pd.Series,
    *,
    ma_window: int = MA_WINDOW,
    confirm_days: int = CONFIRM_DAYS,
    leveraged: str = LEVERAGED_TICKER,
    unlevered: str = UNLEVERED_TICKER,
) -> TrendState:
    """Latest state of the rule. ``closes`` must be completed daily closes only."""
    closes = closes.dropna().astype(float)
    if len(closes) < ma_window + confirm_days:
        raise ValueError(f"need at least {ma_window + confirm_days} closes, got {len(closes)}")
    gate = confirm_gate(closes, ma_window=ma_window, confirm_days=confirm_days)
    last = gate.iloc[-1]
    risk_on = bool(last["risk_on"] == 1.0)
    flips = gate["risk_on"].dropna().diff().fillna(0) != 0
    flip_dates = gate.index[flips.reindex(gate.index, fill_value=False)]
    close = float(closes.iloc[-1])
    ma = float(last["ma"])
    return TrendState(
        as_of=str(pd.Timestamp(closes.index[-1]).date()),
        risk_on=risk_on,
        hold_ticker=leveraged if risk_on else unlevered,
        spy_close=close,
        spy_ma200=ma,
        spy_vs_ma_pct=(close / ma - 1.0) * 100.0,
        pending_days=int(last["pending"]),
        confirm_days=confirm_days,
        last_flip_date=str(pd.Timestamp(flip_dates[-1]).date()) if len(flip_dates) else None,
        ma_window=ma_window,
        line_next=float(closes.iloc[-(ma_window - 1) :].mean()),
        mix_on=dict(MIX_ON),
        mix_off=dict(MIX_OFF),
    )


def trend_series(
    closes: pd.Series,
    *,
    sessions: int = 260,
    ma_window: int = MA_WINDOW,
    confirm_days: int = CONFIRM_DAYS,
) -> dict[str, list[Any]]:
    """Last ``sessions`` days of SPY close, its 200-day average and the rule's side, for charting."""
    closes = closes.dropna().astype(float)
    gate = confirm_gate(closes, ma_window=ma_window, confirm_days=confirm_days).dropna(subset=["ma", "risk_on"])
    tail = gate.iloc[-sessions:]
    return {
        "dates": [str(pd.Timestamp(d).date()) for d in tail.index],
        "spy": [round(float(closes.loc[d]), 2) for d in tail.index],
        "ma": [round(float(v), 2) for v in tail["ma"]],
        "on": [int(v) for v in tail["risk_on"]],
    }


def mix_return(prices: pd.DataFrame, mix: dict[str, float], start: Any, end: Any) -> float | None:
    """% change of ``mix`` bought at ``start`` and left to drift until ``end`` (None if a price is missing)."""
    total = 0.0
    for ticker, weight in mix.items():
        if ticker not in prices.columns:
            return None
        series = prices[ticker].dropna()
        start_px, end_px = series.asof(start), series.asof(end)
        if pd.isna(start_px) or pd.isna(end_px):
            return None
        total += weight * float(end_px / start_px)
    return (total - 1.0) * 100.0


def recent_flips(
    closes: pd.Series,
    prices: pd.DataFrame,
    *,
    limit: int = 12,
    ma_window: int = MA_WINDOW,
    confirm_days: int = CONFIRM_DAYS,
    mix_on: dict[str, float] = MIX_ON,
    mix_off: dict[str, float] = MIX_OFF,
) -> list[dict[str, Any]]:
    """Latest flips, newest first: how the uptrend mix and plain VOO each did from that close to the next flip."""
    gate = confirm_gate(closes.dropna().astype(float), ma_window=ma_window, confirm_days=confirm_days)
    state = gate["risk_on"].dropna()
    flip_dates = state.index[state.diff().fillna(0) != 0][-limit:]
    out = []
    for i, date in enumerate(flip_dates):
        end = flip_dates[i + 1] if i + 1 < len(flip_dates) else prices.index[-1]
        on = state.loc[date] == 1.0
        out.append(
            {
                "date": str(pd.Timestamp(date).date()),
                "to": max(mix_on, key=mix_on.get) if on else max(mix_off, key=mix_off.get),
                "until": str(pd.Timestamp(end).date()) if i + 1 < len(flip_dates) else None,
                "lev_pct": mix_return(prices, mix_on, date, end),
                "voo_pct": mix_return(prices, mix_off, date, end),
            }
        )
    return list(reversed(out))
