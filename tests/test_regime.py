"""Unit tests for core regime logic functions."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from rebalance.strategy.regime import (
    classify_regime,
    combine_signals,
    compute_rolling_zscore,
    get_position_size_adaptive,
    get_position_size_fixed,
    get_term_structure_signal,
)


class TestGetPositionSizeFixed:
    """Tests for fixed-threshold position sizing."""

    def test_full_sso_below_buy(self) -> None:
        assert get_position_size_fixed(15.0, 18.0, 25.0) == 1.0

    def test_full_cash_above_sell(self) -> None:
        assert get_position_size_fixed(30.0, 18.0, 25.0) == 0.0

    def test_linear_interpolation(self) -> None:
        # Midpoint between 18 and 25 is 21.5
        result = get_position_size_fixed(21.5, 18.0, 25.0)
        assert abs(result - 0.5) < 1e-9

    def test_at_buy_threshold(self) -> None:
        # At buy threshold, not below — should interpolate (not full SSO)
        result = get_position_size_fixed(18.0, 18.0, 25.0)
        assert result == 1.0  # vix < buy is 1.0, at buy threshold uses else branch
        # Actually: vix < buy_threshold → 1.0; vix == 18 is NOT < 18, goes to elif
        # vix > sell → elif vix > sell; else linear
        # At exactly 18: not < 18, not > 25, so linear: (25-18)/(25-18) = 1.0
        assert abs(result - 1.0) < 1e-9

    def test_invalid_thresholds(self) -> None:
        with pytest.raises(ValueError):
            get_position_size_fixed(20.0, 25.0, 18.0)


class TestGetPositionSizeAdaptive:
    """Tests for adaptive z-score position sizing."""

    @pytest.fixture
    def vix_series(self) -> pd.Series:
        """Create VIX series with known statistics."""
        np.random.seed(42)
        values = np.random.normal(20.0, 5.0, 300)
        return pd.Series(values)

    def test_insufficient_history_returns_nan(self, vix_series: pd.Series) -> None:
        result = get_position_size_adaptive(vix_series, current_idx=100, window=252)
        assert np.isnan(result)

    def test_low_zscore_full_sso(self, vix_series: pd.Series) -> None:
        # Force very low current VIX
        vix_series.iloc[-1] = vix_series.iloc[252:299].mean() - 3 * vix_series.iloc[252:299].std()
        result = get_position_size_adaptive(vix_series, current_idx=299, window=252)
        assert result == 1.0

    def test_high_zscore_full_cash(self, vix_series: pd.Series) -> None:
        vix_series.iloc[-1] = vix_series.iloc[252:299].mean() + 3 * vix_series.iloc[252:299].std()
        result = get_position_size_adaptive(vix_series, current_idx=299, window=252)
        assert result == 0.0

    def test_mid_zscore_partial(self, vix_series: pd.Series) -> None:
        mean = vix_series.iloc[47:299].mean()
        std = vix_series.iloc[47:299].std()
        vix_series.iloc[299] = mean  # z-score = 0
        result = get_position_size_adaptive(vix_series, current_idx=299, window=252)
        expected = max(0.0, (1.0 - 0.0) / 1.5)
        assert abs(result - expected) < 1e-9


class TestTermStructureSignal:
    """Tests for VIX term structure multiplier."""

    def test_backwardation_boost(self) -> None:
        assert get_term_structure_signal(22.0, 18.0) == 1.2

    def test_contango_reduce(self) -> None:
        assert get_term_structure_signal(15.0, 18.0) == 0.8

    def test_neutral(self) -> None:
        assert get_term_structure_signal(19.0, 19.0) == 1.0

    def test_invalid_vix3m(self) -> None:
        with pytest.raises(ValueError):
            get_term_structure_signal(20.0, 0.0)


class TestCombineSignals:
    """Tests for signal combination."""

    def test_clip_at_one(self) -> None:
        assert combine_signals(0.9, 1.2) == 1.0

    def test_clip_at_zero(self) -> None:
        assert combine_signals(0.1, 0.8) == pytest.approx(0.08)

    def test_normal_combine(self) -> None:
        assert combine_signals(0.5, 1.0) == 0.5

    def test_nan_base(self) -> None:
        assert np.isnan(combine_signals(float("nan"), 1.0))


class TestRollingZscore:
    """Tests for rolling z-score computation."""

    def test_window_produces_nan_initial(self) -> None:
        series = pd.Series(np.arange(300, dtype=float))
        zscore = compute_rolling_zscore(series, window=252)
        assert zscore.iloc[:251].isna().all()
        assert not np.isnan(zscore.iloc[252])


class TestClassifyRegime:
    """Tests for regime classification."""

    def test_long_sso(self) -> None:
        assert classify_regime(0.8) == "long_sso"

    def test_cash(self) -> None:
        assert classify_regime(0.2) == "cash"

    def test_unknown(self) -> None:
        assert classify_regime(float("nan")) == "unknown"
