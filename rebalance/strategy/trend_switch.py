"""Rule F, three tiers. Two daily signals decide what the Roth's S&P money holds:

  trend  - SPY closes above its 200-day average (5 closes in a row to change)
  calm   - SPY's daily swings over the last 20 sessions, annualized, below 25% (5 closes to change)

  uptrend + calm        75% UPRO + 25% VOO   2.5x the S&P
  uptrend + turbulent   100% VOO             1x
  downtrend             50% VOO + 50% SGOV   0.5x (SGOV = 0-3 month T-bills)

Leverage only pays while markets are calm: its cost grows with the square of the swings. The trend
signal keeps leverage out of long declines; the swing signal takes it off within days when an
uptrend turns violent (COVID's swings spiked two weeks before its 200-day break).
Research: scripts/trend_evidence.py (1928-1998 out of sample, 36 exposure combinations, 12 swing
settings). History: 2x SSO / VOO from 2026-12-01; 2.5x / VOO 2026-12-06; three tiers 2026-12-07.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd

MA_WINDOW = 200
CONFIRM_DAYS = 5
VOL_WINDOW = 20
VOL_LIMIT = 0.25
TRADING_DAYS = 252

Tier = Literal["up", "turbulent", "down"]
# What the sleeve holds in each tier (weights sum to 1). Bought at each change, left to drift between.
MIX_UP: dict[str, float] = {"UPRO": 0.75, "VOO": 0.25}
MIX_TURBULENT: dict[str, float] = {"VOO": 1.0}
MIX_DOWN: dict[str, float] = {"VOO": 0.5, "SGOV": 0.5}
MIXES: dict[str, dict[str, float]] = {"up": MIX_UP, "turbulent": MIX_TURBULENT, "down": MIX_DOWN}
# Kept for callers that think in two sides: the trend's "on" and "off" targets.
MIX_ON, MIX_OFF = MIX_UP, MIX_DOWN


@dataclass(frozen=True)
class TrendState:
    """Where the rule stands after the latest close."""

    as_of: str
    risk_on: bool  # the trend signal (SPY vs its 200-day average)
    hold_ticker: str  # largest fund in the current mix
    spy_close: float
    spy_ma200: float
    spy_vs_ma_pct: float
    pending_days: int  # closes counted toward a trend change
    confirm_days: int
    last_flip_date: str | None  # last tier change (trend or swings)
    ma_window: int
    # The next close decides the count against this exact price: a close of c is above the
    # new 200-day average (S199 + c) / 200 exactly when c > S199 / 199, the mean of the last 199 closes.
    line_next: float | None = None
    mix_on: dict[str, float] | None = None  # uptrend + calm
    mix_off: dict[str, float] | None = None  # downtrend
    mix_mid: dict[str, float] | None = None  # uptrend + turbulent
    mix: dict[str, float] | None = None  # what the rule holds now
    tier: Tier | None = None
    calm: bool | None = None  # the swing signal (confirmed)
    vol20: float | None = None  # % a year, last 20 sessions
    vol_limit: float | None = None  # % a year
    vol_pending: int | None = None  # closes counted toward a swing-signal change

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _confirm(flags: np.ndarray, valid: np.ndarray, confirm_days: int) -> tuple[np.ndarray, np.ndarray]:
    """Debounced state: it changes only after ``confirm_days`` flags in a row disagree with it. Starts True."""
    if confirm_days < 1:
        raise ValueError("confirm_days must be >= 1")
    state = np.full(len(flags), np.nan)
    pending = np.zeros(len(flags), dtype=int)
    on, run = True, 0
    for i in range(len(flags)):
        if not valid[i]:
            continue
        if bool(flags[i]) != on:
            run += 1
            if run >= confirm_days:
                on, run = not on, 0
        else:
            run = 0
        state[i] = 1.0 if on else 0.0
        pending[i] = run
    return state, pending


def confirm_gate(
    closes: pd.Series,
    *,
    ma_window: int = MA_WINDOW,
    confirm_days: int = CONFIRM_DAYS,
) -> pd.DataFrame:
    """Trend signal over a close series: ``ma``, ``risk_on`` (1.0/0.0, NaN until the MA exists), ``pending``."""
    ma = closes.rolling(ma_window, min_periods=ma_window).mean()
    state, pending = _confirm((closes > ma).to_numpy(), ma.notna().to_numpy(), confirm_days)
    return pd.DataFrame({"ma": ma, "risk_on": state, "pending": pending}, index=closes.index)


def realized_vol(closes: pd.Series, window: int = VOL_WINDOW) -> pd.Series:
    """Annualized standard deviation of daily returns over the last ``window`` sessions (0.25 = 25%)."""
    return closes.pct_change().rolling(window, min_periods=window).std() * np.sqrt(TRADING_DAYS)


def calm_gate(
    closes: pd.Series,
    *,
    limit: float = VOL_LIMIT,
    window: int = VOL_WINDOW,
    confirm_days: int = CONFIRM_DAYS,
) -> pd.DataFrame:
    """Swing signal: ``vol``, ``calm`` (1.0/0.0, NaN until enough history), ``pending``."""
    vol = realized_vol(closes, window)
    state, pending = _confirm((vol < limit).to_numpy(), vol.notna().to_numpy(), confirm_days)
    return pd.DataFrame({"vol": vol, "calm": state, "pending": pending}, index=closes.index)


def tiers(risk_on: pd.Series, calm: pd.Series) -> pd.Series:
    """'up' / 'turbulent' / 'down' per day (None while either signal is still warming up)."""
    out = np.where(risk_on == 1.0, np.where(calm == 1.0, "up", "turbulent"), "down")
    return pd.Series(out, index=risk_on.index, dtype=object).where(risk_on.notna() & calm.notna())


def compute_trend_state(
    closes: pd.Series,
    *,
    ma_window: int = MA_WINDOW,
    confirm_days: int = CONFIRM_DAYS,
) -> TrendState:
    """Latest state of the rule. ``closes`` must be completed daily closes only."""
    closes = closes.dropna().astype(float)
    if len(closes) < ma_window + confirm_days:
        raise ValueError(f"need at least {ma_window + confirm_days} closes, got {len(closes)}")
    gate = confirm_gate(closes, ma_window=ma_window, confirm_days=confirm_days)
    swings = calm_gate(closes, confirm_days=confirm_days)
    tier_by_day = tiers(gate["risk_on"], swings["calm"]).dropna()
    changes = tier_by_day.index[tier_by_day.ne(tier_by_day.shift()) & tier_by_day.shift().notna()]
    last, last_swing = gate.iloc[-1], swings.iloc[-1]
    tier: Tier = tier_by_day.iloc[-1]
    mix = MIXES[tier]
    close, ma = float(closes.iloc[-1]), float(last["ma"])
    return TrendState(
        as_of=str(pd.Timestamp(closes.index[-1]).date()),
        risk_on=bool(last["risk_on"] == 1.0),
        hold_ticker=max(mix, key=mix.get),
        spy_close=close,
        spy_ma200=ma,
        spy_vs_ma_pct=(close / ma - 1.0) * 100.0,
        pending_days=int(last["pending"]),
        confirm_days=confirm_days,
        last_flip_date=str(pd.Timestamp(changes[-1]).date()) if len(changes) else None,
        ma_window=ma_window,
        line_next=float(closes.iloc[-(ma_window - 1) :].mean()),
        mix_on=dict(MIX_UP),
        mix_off=dict(MIX_DOWN),
        mix_mid=dict(MIX_TURBULENT),
        mix=dict(mix),
        tier=tier,
        calm=bool(last_swing["calm"] == 1.0),
        vol20=float(last_swing["vol"]) * 100.0,
        vol_limit=VOL_LIMIT * 100.0,
        vol_pending=int(last_swing["pending"]),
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
