"""Tests for Rule F's three tiers: trend (200-day) x swings (20-day volatility)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from rebalance.strategy.trend_switch import compute_trend_state, confirm_gate

MA = 20  # short window keeps fixtures readable; logic is window-agnostic


def _series(values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.bdate_range("2024-01-01", periods=len(values)), dtype=float)


def _flat_then(tail: list[float], base: float = 100.0) -> pd.Series:
    return _series([base] * MA + tail)


def test_starts_risk_on_in_steady_uptrend() -> None:
    closes = _series(list(np.linspace(100, 150, 60)))
    state = compute_trend_state(closes, ma_window=MA)
    assert state.risk_on is True
    assert state.hold_ticker == "UPRO"
    assert state.pending_days == 0
    assert state.spy_vs_ma_pct > 0


def test_four_closes_below_does_not_flip() -> None:
    closes = _flat_then([101] * 5 + [90] * 4)
    state = compute_trend_state(closes, ma_window=MA)
    assert state.risk_on is True
    assert state.pending_days == 4


def test_fifth_close_below_flips_to_unlevered() -> None:
    closes = _flat_then([101] * 5 + [90] * 5)
    state = compute_trend_state(closes, ma_window=MA)
    assert state.risk_on is False
    assert state.hold_ticker == "VOO"
    assert state.pending_days == 0
    assert state.last_flip_date == str(closes.index[-1].date())


def test_a_close_back_above_resets_the_count() -> None:
    closes = _flat_then([101] * 5 + [90] * 4 + [120] + [90] * 4)
    state = compute_trend_state(closes, ma_window=MA)
    assert state.risk_on is True
    assert state.pending_days == 4


def test_flips_back_on_after_five_closes_above() -> None:
    closes = _flat_then([101] * 5 + [80] * 8 + [130] * 5)
    state = compute_trend_state(closes, ma_window=MA)
    assert state.risk_on is True
    # A 60% jump is extreme turbulence: back in an uptrend, but without leverage.
    assert state.tier == "turbulent" and state.hold_ticker == "VOO" and state.calm is False


def test_steady_uptrend_is_calm_and_leveraged() -> None:
    state = compute_trend_state(_series(list(np.linspace(100, 150, 60))), ma_window=MA)
    assert state.tier == "up" and state.calm is True
    assert state.mix == {"UPRO": 0.75, "VOO": 0.25}
    assert state.vol20 < 5 and state.vol_limit == 25


def test_violent_uptrend_takes_leverage_off_after_five_turbulent_closes() -> None:
    rng = np.random.default_rng(1)
    calm_part = list(np.linspace(100, 150, 60))
    wild = [150 * float(np.prod(1 + np.where(np.arange(i + 1) % 2, 0.04, -0.03))) for i in range(30)]
    state = compute_trend_state(_series(calm_part + wild), ma_window=MA)
    assert state.risk_on is True
    assert state.vol20 > 25
    assert state.tier == "turbulent" and state.mix == {"VOO": 1.0}
    assert state.last_flip_date is not None  # the up -> turbulent change counts as a switch
    del rng


def test_downtrend_holds_half_t_bills_regardless_of_swings() -> None:
    closes = _flat_then([101] * 5 + [90] * 5)
    state = compute_trend_state(closes, ma_window=MA)
    assert state.tier == "down" and state.mix == {"VOO": 0.5, "SGOV": 0.5}


def test_close_equal_to_ma_counts_as_below() -> None:
    # Strictly-above is the uptrend condition, matching the backtest.
    closes = _series([100.0] * (MA + 10))
    gate = confirm_gate(closes, ma_window=MA)
    assert gate["risk_on"].iloc[-1] == 0.0


def test_matches_backtest_reference_on_random_walk() -> None:
    # Same state machine as scripts/aggressive_compare.py::confirm_gate.
    rng = np.random.default_rng(7)
    closes = _series(list(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 800)))))
    ours = confirm_gate(closes, ma_window=MA)["risk_on"]

    ma = closes.rolling(MA).mean()
    ref, on, run = [], True, 0
    for p, m in zip(closes, ma):
        if np.isnan(m):
            ref.append(np.nan)
            continue
        if (p > m) != on:
            run += 1
            if run >= 5:
                on, run = not on, 0
        else:
            run = 0
        ref.append(1.0 if on else 0.0)
    pd.testing.assert_series_equal(ours, pd.Series(ref, index=closes.index), check_names=False)


def test_too_little_history_is_an_error() -> None:
    with pytest.raises(ValueError, match="need at least"):
        compute_trend_state(_series([100.0] * 10), ma_window=MA)


def test_nan_closes_are_ignored() -> None:
    closes = _series(list(np.linspace(100, 150, 60)))
    closes.iloc[10] = np.nan
    assert compute_trend_state(closes, ma_window=MA).risk_on is True


def test_recent_flips_reports_moves_since_each_flip() -> None:
    from rebalance.strategy.trend_switch import recent_flips

    closes = _flat_then([101] * 5 + [80] * 8 + [130] * 8)
    prices = pd.DataFrame({"UPRO": np.linspace(10, 20, len(closes)), "VOO": 50.0, "SGOV": 100.0}, index=closes.index)
    flips = recent_flips(closes, prices, ma_window=MA)
    assert [f["to"] for f in flips] == ["UPRO", "VOO"]  # newest first
    assert flips[0]["until"] is None
    assert flips[1]["until"] == flips[0]["date"]
    assert flips[0]["lev_pct"] > 0
    assert flips[0]["voo_pct"] == 0


def test_mix_return_weights_each_fund_and_lets_it_drift() -> None:
    from rebalance.strategy.trend_switch import mix_return

    idx = pd.date_range("2026-01-01", periods=3, freq="B")
    prices = pd.DataFrame({"UPRO": [100.0, 150.0, 200.0], "VOO": [50.0, 50.0, 60.0]}, index=idx)
    # 75% doubles, 25% rises 20%: 0.75 * 2 + 0.25 * 1.2 = 1.8
    assert mix_return(prices, {"UPRO": 0.75, "VOO": 0.25}, idx[0], idx[2]) == pytest.approx(80.0)
    assert mix_return(prices, {"SSO": 1.0}, idx[0], idx[2]) is None


def test_tier_mixes_are_two_and_a_half_one_and_a_half_x() -> None:
    from rebalance.strategy.trend_switch import MIXES

    leverage = {"UPRO": 3.0, "VOO": 1.0, "SGOV": 0.0}
    expected = {"up": 2.5, "turbulent": 1.0, "down": 0.5}
    for tier, mix in MIXES.items():
        assert sum(mix.values()) == pytest.approx(1.0)
        assert sum(w * leverage[t] for t, w in mix.items()) == pytest.approx(expected[tier])
    state = compute_trend_state(_series(list(np.linspace(100, 150, 60))), ma_window=MA)
    assert (state.mix_on, state.mix_mid, state.mix_off) == (MIXES["up"], MIXES["turbulent"], MIXES["down"])


def test_line_next_is_the_exact_threshold_for_the_next_close() -> None:
    from rebalance.strategy.trend_switch import confirm_gate

    rng = np.random.default_rng(7)
    closes = _series(list(100 + np.cumsum(rng.normal(0, 1, 260))))
    line = compute_trend_state(closes, ma_window=MA).line_next
    for c in (line - 0.01, line + 0.01):
        nxt = pd.concat([closes, pd.Series([c], index=[closes.index[-1] + pd.Timedelta(days=1)])])
        ma = nxt.rolling(MA).mean().iloc[-1]
        assert (c > ma) == (c > line)


def test_trend_series_tail_aligns() -> None:
    from rebalance.strategy.trend_switch import trend_series

    closes = _series([100.0 + i * 0.1 for i in range(400)])
    t = trend_series(closes, sessions=50, ma_window=MA)
    assert len(t["dates"]) == len(t["spy"]) == len(t["ma"]) == len(t["on"]) == 50
    assert t["dates"][-1] == str(closes.index[-1].date())
    assert set(t["on"]) <= {0, 1}
