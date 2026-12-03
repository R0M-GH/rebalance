"""Unit tests for multi-instrument leveraged regime logic."""

from __future__ import annotations

import numpy as np
import pandas as pd

from rebalance.strategy.leveraged_regime import (
    INSTRUMENTS,
    OPTION_B_DEFAULTS,
    assess_sharpe_degradation,
    build_regime_targets,
    count_regime_switches,
    round_target_weight,
    simulate_leveraged_execution,
    smh_realized_vol_proxy,
)


def _mock_config() -> dict:
    return {
        "backtest": {
            "initial_capital": 10_000.0,
            "transaction_cost_pct": 0.001,
            "min_holding_days": 0,
        },
        "metrics": {"risk_free_rate": 0.02},
    }


def _synthetic_panel(n: int = 320) -> pd.DataFrame:
    idx = pd.bdate_range("2018-01-02", periods=n)
    gate = np.linspace(100.0, 150.0, n)
    # Force downtrend at start, uptrend later.
    gate[:160] = np.linspace(120.0, 90.0, 160)
    gate[160:] = np.linspace(90.0, 160.0, n - 160)
    vol = np.linspace(12.0, 35.0, n)
    etf = np.linspace(20.0, 40.0, n)
    return pd.DataFrame(
        {
            "gate": gate,
            "vol": vol,
            "etf_open": etf * 0.999,
            "etf_close": etf,
        },
        index=idx,
    )


def test_instruments_cover_required_etfs() -> None:
    assert set(INSTRUMENTS) == {"SSO", "QLD", "TQQQ", "SOXL"}
    assert INSTRUMENTS["SSO"].gate_ticker == "SPY"
    assert INSTRUMENTS["QLD"].gate_ticker == "QQQ"
    assert INSTRUMENTS["TQQQ"].gate_ticker == "QQQ"
    assert INSTRUMENTS["SOXL"].gate_ticker == "SMH"


def test_build_regime_targets_downtrend_uses_defensive_weight() -> None:
    idx = pd.bdate_range("2020-01-02", periods=250)
    gate = pd.Series(80.0, index=idx)
    vol = pd.Series(20.0, index=idx)
    targets = build_regime_targets(gate, vol, ma_window=200)
    valid = targets.dropna()
    assert (valid == OPTION_B_DEFAULTS["downtrend_weight"]).all()


def test_build_regime_targets_uptrend_amplifies_on_high_vol() -> None:
    idx = pd.bdate_range("2020-01-02", periods=320)
    gate = pd.Series(np.linspace(100, 200, 320), index=idx)
    vol = pd.Series(np.linspace(12.0, 22.0, 320), index=idx)
    vol.iloc[-1] = 80.0  # fear spike at end
    targets = build_regime_targets(gate, vol, ma_window=50, zscore_window=60)
    latest = targets.iloc[-1]
    expected = min(
        1.0,
        OPTION_B_DEFAULTS["uptrend_normal"] * OPTION_B_DEFAULTS["vix_amplifier_max"],
    )
    assert abs(latest - expected) < 1e-6


def test_build_regime_targets_uses_gate_not_spy() -> None:
    """QQQ gate should produce different targets than SPY gate on same vol."""
    idx = pd.bdate_range("2019-01-02", periods=260)
    spy_gate = pd.Series(np.linspace(300, 250, 260), index=idx)
    qqq_gate = pd.Series(np.linspace(200, 220, 260), index=idx)
    vol = pd.Series(18.0, index=idx)
    spy_targets = build_regime_targets(spy_gate, vol, ma_window=200)
    qqq_targets = build_regime_targets(qqq_gate, vol, ma_window=200)
    assert not spy_targets.dropna().equals(qqq_targets.dropna())


def test_round_target_weight_coarse_sizing() -> None:
    assert round_target_weight(0.37, 0.25) == 0.25
    assert round_target_weight(0.88, 0.25) == 1.0
    assert round_target_weight(0.42, None) == 0.42


def test_count_regime_switches() -> None:
    idx = pd.bdate_range("2020-01-02", periods=10)
    gate = pd.Series([100, 100, 100, 50, 50, 50, 120, 120, 120, 120], index=idx, dtype=float)
    assert count_regime_switches(gate, ma_window=2) == 2


def test_assess_sharpe_degradation_flags_above_threshold() -> None:
    result = assess_sharpe_degradation(1.0, 0.5, threshold=0.30)
    assert result["degradation_flagged"] is True
    assert abs(result["sharpe_degradation_pct"] - 0.5) < 1e-9

    ok = assess_sharpe_degradation(1.0, 0.8, threshold=0.30)
    assert ok["degradation_flagged"] is False


def test_simulate_leveraged_execution_applies_expense_drag() -> None:
    panel = _synthetic_panel()
    targets = pd.Series(1.0, index=panel.index)
    config = _mock_config()

    with_drag = simulate_leveraged_execution(
        panel["etf_open"],
        panel["etf_close"],
        targets,
        panel["gate"],
        config,
        expense_ratio=0.01,
    )
    # Re-run with zero expense via config path - use expense_ratio=0
    no_drag = simulate_leveraged_execution(
        panel["etf_open"],
        panel["etf_close"],
        targets,
        panel["gate"],
        config,
        expense_ratio=0.0,
    )
    assert with_drag.total_return < no_drag.total_return


def test_simulate_execution_lag_reduces_trades() -> None:
    panel = _synthetic_panel()
    targets = build_regime_targets(panel["gate"], panel["vol"], ma_window=50)
    config = _mock_config()
    config["backtest"]["min_holding_days"] = 0

    lag0 = simulate_leveraged_execution(
        panel["etf_open"],
        panel["etf_close"],
        targets,
        panel["gate"],
        config,
        execution_lag_days=0,
        action_deadband=0.0,
        sizing_step=None,
    )
    lag2 = simulate_leveraged_execution(
        panel["etf_open"],
        panel["etf_close"],
        targets,
        panel["gate"],
        config,
        execution_lag_days=2,
        action_deadband=0.0,
        sizing_step=None,
    )
    assert lag2.num_trades <= lag0.num_trades


def test_smh_realized_vol_proxy_positive() -> None:
    idx = pd.bdate_range("2020-01-02", periods=60)
    smh = pd.Series(np.linspace(100, 120, 60) + np.random.default_rng(0).normal(0, 1, 60), index=idx)
    proxy = smh_realized_vol_proxy(smh, window=21)
    assert proxy.dropna().gt(0).all()


def test_soxl_uses_smh_gate_not_spy() -> None:
    assert INSTRUMENTS["SOXL"].gate_ticker == "SMH"
    assert INSTRUMENTS["SOXL"].vol_source == "SMH_REALIZED"
