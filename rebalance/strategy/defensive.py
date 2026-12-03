"""Defensive market signals: 200MA, drawdown, VIX z-score."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from rebalance.strategy.regime import compute_rolling_zscore


def compute_spy_drawdown(spy: pd.Series) -> pd.Series:
    """
    Compute SPY drawdown from rolling peak.

    Args:
        spy: SPY close price series.

    Returns:
        Drawdown series (negative values when underwater).
    """
    return spy / spy.cummax() - 1.0


def compute_defensive_signals(
    spy: pd.Series,
    vix: pd.Series,
    config: dict[str, Any],
) -> pd.DataFrame:
    """
    Compute individual and combined defensive signals.

    Signals:
        - SPY below N-day moving average (downtrend)
        - SPY drawdown exceeds threshold (already in correction)
        - VIX z-score above threshold (elevated fear)

    Args:
        spy: SPY close prices.
        vix: VIX close prices.
        config: defensive_signals section from config.yaml.

    Returns:
        DataFrame with boolean columns and signal_count (0-3).
    """
    ma_window = config["ma_window"]
    dd_threshold = config["drawdown_threshold"]
    z_threshold = config["vix_zscore_threshold"]
    zscore_window = config.get("zscore_window", 252)

    ma = spy.rolling(window=ma_window, min_periods=ma_window).mean()
    zscore = compute_rolling_zscore(vix, window=zscore_window)
    drawdown = compute_spy_drawdown(spy)

    below_ma = spy < ma
    deep_drawdown = drawdown < dd_threshold
    vix_elevated = zscore > z_threshold

    signal_count = (
        below_ma.astype(int) + deep_drawdown.astype(int) + vix_elevated.astype(int)
    )

    return pd.DataFrame(
        {
            "spy_ma": ma,
            "spy_drawdown": drawdown,
            "vix_zscore": zscore,
            "below_ma200": below_ma,
            "drawdown_trigger": deep_drawdown,
            "vix_zscore_trigger": vix_elevated,
            "signal_count": signal_count,
        },
        index=spy.index,
    )


def apply_defensive_allocation(
    vix_sso_weight: float,
    signal_count: int,
    config: dict[str, Any],
) -> dict[str, float]:
    """
    Map VIX SSO weight + defensive signal count to 3-asset weights.

    Ladder:
        0 signals: SSO + cash per VIX (no SPY)
        1 signal (caution): cut SSO in half, fill with SPY
        2+ signals (defensive): exit SSO, split between SPY and cash

    Args:
        vix_sso_weight: Target SSO weight from VIX logic [0, 1].
        signal_count: Number of active defensive signals (0-3).
        config: defensive_signals config dict.

    Returns:
        Dict with keys sso, spy, cash summing to 1.0.
    """
    if np.isnan(vix_sso_weight):
        vix_sso_weight = 0.0

    caution = config["caution_signals"]
    defensive = config["defensive_signals"]
    caution_mult = config["caution_sso_multiplier"]
    def_spy = config["defensive_spy_weight"]
    def_cash = config["defensive_cash_weight"]

    if signal_count >= defensive:
        return {"sso": 0.0, "spy": def_spy, "cash": def_cash}

    if signal_count >= caution:
        sso = vix_sso_weight * caution_mult
        spy = 1.0 - sso
        return {"sso": float(sso), "spy": float(spy), "cash": 0.0}

    cash = 1.0 - vix_sso_weight
    return {"sso": float(vix_sso_weight), "spy": 0.0, "cash": float(cash)}
