"""Unit tests for trend filter behavior in BacktestEngine."""

from __future__ import annotations

import numpy as np
import pandas as pd

from rebalance.backtest.engine import BacktestEngine
from rebalance.config import load_config


def _make_engine(enabled: bool = True) -> BacktestEngine:
    config = load_config()
    config["trend_filter"]["enabled"] = enabled
    config["trend_filter"]["ma_window"] = 5
    config["trend_filter"]["below_ma_multiplier"] = 0.5
    return BacktestEngine(config)


def test_trend_filter_cuts_targets_below_ma() -> None:
    engine = _make_engine(enabled=True)
    idx = pd.date_range("2024-01-01", periods=10, freq="D")
    targets = pd.Series(1.0, index=idx)
    # First half rises, second half falls enough to break below 5-day MA.
    spy = pd.Series([100, 101, 102, 103, 104, 103, 101, 99, 98, 97], index=idx)

    filtered = engine._apply_trend_filter(targets, spy)
    ma = spy.rolling(window=5, min_periods=5).mean()
    below_ma = spy < ma

    assert np.allclose(filtered.loc[~below_ma], 1.0)
    assert np.allclose(filtered.loc[below_ma], 0.5)


def test_trend_filter_can_be_disabled() -> None:
    engine = _make_engine(enabled=False)
    idx = pd.date_range("2024-01-01", periods=10, freq="D")
    targets = pd.Series(np.linspace(0.0, 1.0, 10), index=idx)
    spy = pd.Series(np.linspace(100.0, 90.0, 10), index=idx)

    filtered = engine._apply_trend_filter(targets, spy)
    assert filtered.equals(targets)
