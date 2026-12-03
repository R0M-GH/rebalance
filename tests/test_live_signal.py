"""Tests for Option B live signal generation (QQQ gate, QLD sleeve)."""

from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from rebalance.config import load_config
from rebalance.strategy.live_signal import (
    build_recommended_action,
    compute_current_qld_pct,
    compute_option_b_signal,
    get_current_signal,
)


def _base_config() -> dict:
    cfg = copy.deepcopy(load_config())
    cfg["live_trading"]["downtrend_weight"] = 0.30
    cfg["live_trading"]["uptrend_normal"] = 0.85
    cfg["live_trading"]["vix_amplifier_max"] = 1.35
    cfg["live_trading"]["ma_window"] = 200
    cfg["live_trading"]["vix_zscore_window"] = 252
    cfg["live_trading"]["z_buy"] = -0.5
    cfg["live_trading"]["z_sell"] = 1.0
    cfg["live_trading"]["sleeve_ticker"] = "QLD"
    cfg["live_trading"]["gate_ticker"] = "QQQ"
    cfg["live_trading"]["sleeve_weight"] = 0.25
    return cfg


def _mock_data(n: int = 320) -> pd.DataFrame:
    idx = pd.bdate_range("2023-01-02", periods=n)
    gate = np.linspace(400.0, 500.0, n)
    vix = np.linspace(14.0, 22.0, n)
    return pd.DataFrame({"gate": gate, "vix": vix}, index=idx)


def test_downtrend_uses_defensive_weight() -> None:
    cfg = _base_config()
    data = _mock_data()
    data.iloc[-1, data.columns.get_loc("gate")] = 250.0
    signal = compute_option_b_signal(data, cfg)
    assert signal.regime == "downtrend"
    assert abs(signal.target_qld_pct - cfg["live_trading"]["downtrend_weight"]) < 1e-9
    assert signal.sleeve_ticker == "QLD"


def test_uptrend_high_zscore_amplifies_position() -> None:
    cfg = _base_config()
    data = _mock_data()
    data.iloc[-1, data.columns.get_loc("vix")] = 80.0
    signal = compute_option_b_signal(data, cfg)
    assert signal.regime == "uptrend"
    assert signal.vix_zscore > cfg["live_trading"]["z_sell"]
    expected = min(
        1.0,
        cfg["live_trading"]["uptrend_normal"] * cfg["live_trading"]["vix_amplifier_max"],
    )
    assert abs(signal.target_qld_pct - expected) < 1e-9


def test_build_recommended_action_hold_add_trim() -> None:
    assert build_recommended_action(0.85, 0.84, "QLD", 0.08) == "HOLD QLD"
    assert build_recommended_action(0.85, 0.50, "QLD", 0.08) == "ADD QLD to 85%"
    assert build_recommended_action(0.30, 0.85, "QLD", 0.08) == "TRIM QLD to 30%"


def test_compute_current_qld_pct_from_positions() -> None:
    cfg = _base_config()
    pct = compute_current_qld_pct(
        {"qld_value_usd": 2500, "total_roth_value_usd": 10000},
        cfg,
    )
    assert pct == pytest.approx(1.0)


def test_get_current_signal_uses_fetcher(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    cfg = _base_config()
    data = _mock_data()

    def _fake_fetch(self):  # type: ignore[no-untyped-def]
        return data

    monkeypatch.setattr(
        "rebalance.strategy.live_signal.DataFetcher.fetch_live_signal_data",
        _fake_fetch,
    )
    signal = get_current_signal(config=cfg)
    assert "target_qld_pct" in signal
    assert "target_position_pct" in signal
    assert signal["target_position_pct"] == signal["target_qld_pct"]
    assert "vix_zscore" in signal
    assert "recommended_action" in signal
    assert signal["regime"] in {"uptrend", "downtrend", "unknown"}
    assert signal["sleeve_ticker"] == "QLD"
