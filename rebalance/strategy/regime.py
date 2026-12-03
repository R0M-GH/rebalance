"""Core regime logic and signal combination for VIX-SSO strategy."""

from __future__ import annotations

import logging
from typing import Literal

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

StrategyVersion = Literal["fixed", "adaptive"]


def get_position_size_fixed(
    vix: float,
    buy_threshold: float,
    sell_threshold: float,
) -> float:
    """
    Compute target SSO allocation using fixed VIX thresholds (Version 1).

    Linearly scales between full SSO (1.0) and full cash (0.0) when VIX
    falls between buy and sell thresholds.

    Args:
        vix: Current VIX level.
        buy_threshold: VIX below this → 100% SSO.
        sell_threshold: VIX above this → 100% cash.

    Returns:
        Target position size in [0.0, 1.0].

    Raises:
        ValueError: If sell_threshold <= buy_threshold.
    """
    if sell_threshold <= buy_threshold:
        raise ValueError(
            f"sell_threshold ({sell_threshold}) must exceed "
            f"buy_threshold ({buy_threshold})"
        )

    if vix < buy_threshold:
        return 1.0
    if vix > sell_threshold:
        return 0.0
    return (sell_threshold - vix) / (sell_threshold - buy_threshold)


def get_position_size_adaptive(
    vix_series: pd.Series,
    current_idx: int,
    window: int = 252,
    buy_zscore: float = -0.5,
    sell_zscore: float = 1.0,
    scale_divisor: float = 1.5,
) -> float:
    """
    Compute target SSO allocation using rolling z-score (Version 2).

    Compares current VIX to its rolling mean/std over `window` days.
    Low z-score (calm markets) → full SSO; high z-score (fear) → cash.

    Args:
        vix_series: Historical VIX close prices indexed by date.
        current_idx: Integer position in vix_series for current day.
        window: Rolling lookback in trading days (default 252).
        buy_zscore: Z-score below this → 100% SSO.
        sell_zscore: Z-score above this → 100% cash.
        scale_divisor: Divisor for linear interpolation between thresholds.

    Returns:
        Target position size in [0.0, 1.0], or NaN if insufficient history.
    """
    if current_idx < window:
        return float("nan")

    history = vix_series.iloc[current_idx - window : current_idx]
    rolling_mean = history.mean()
    rolling_std = history.std()

    if rolling_std == 0 or np.isnan(rolling_std):
        logger.warning("Zero or NaN rolling std at idx %d; returning 0.5", current_idx)
        return 0.5

    current_vix = vix_series.iloc[current_idx]
    zscore = (current_vix - rolling_mean) / rolling_std

    if zscore < buy_zscore:
        return 1.0
    if zscore > sell_zscore:
        return 0.0
    return max(0.0, (1.0 - zscore) / scale_divisor)


def compute_rolling_zscore(
    vix_series: pd.Series,
    window: int = 252,
) -> pd.Series:
    """
    Compute rolling z-score for entire VIX series.

    Args:
        vix_series: VIX close prices indexed by date.
        window: Rolling lookback in trading days.

    Returns:
        Series of z-scores aligned with vix_series index.
    """
    rolling_mean = vix_series.rolling(window=window, min_periods=window).mean()
    rolling_std = vix_series.rolling(window=window, min_periods=window).std()
    zscore = (vix_series - rolling_mean) / rolling_std
    return zscore


def get_term_structure_signal(
    vix_spot: float,
    vix_3month: float,
    backwardation_ratio: float = 1.1,
    contango_ratio: float = 0.9,
    backwardation_multiplier: float = 1.2,
    contango_multiplier: float = 0.8,
    neutral_multiplier: float = 1.0,
) -> float:
    """
    Compute position multiplier from VIX term structure.

    Backwardation (spot VIX > 3M VIX) suggests acute fear and mean reversion;
    steep contango suggests persistent, lower immediate fear.

    Args:
        vix_spot: Spot VIX level.
        vix_3month: 3-month VIX level.
        backwardation_ratio: Spot/3M above this → boost position.
        contango_ratio: Spot/3M below this → reduce position.
        backwardation_multiplier: Multiplier when backwardation detected.
        contango_multiplier: Multiplier when steep contango detected.
        neutral_multiplier: Multiplier when ratio is neutral.

    Returns:
        Position size multiplier (typically 0.8, 1.0, or 1.2).

    Raises:
        ValueError: If vix_3month is zero or negative.
    """
    if vix_3month <= 0:
        raise ValueError(f"vix_3month must be positive, got {vix_3month}")

    ratio = vix_spot / vix_3month
    if ratio > backwardation_ratio:
        return backwardation_multiplier
    if ratio < contango_ratio:
        return contango_multiplier
    return neutral_multiplier


def combine_signals(
    base_position: float,
    term_structure_multiplier: float,
) -> float:
    """
    Combine base regime signal with term structure multiplier.

    Args:
        base_position: Base allocation from fixed or adaptive logic [0, 1].
        term_structure_multiplier: Multiplier from term structure signal.

    Returns:
        Final clipped position size in [0.0, 1.0].
    """
    if np.isnan(base_position):
        return float("nan")

    final_position = base_position * term_structure_multiplier
    return float(min(1.0, max(0.0, final_position)))


def compute_target_positions_fixed(
    vix: pd.Series,
    vix3m: pd.Series,
    buy_threshold: float,
    sell_threshold: float,
    ts_config: dict,
) -> pd.Series:
    """
    Compute target positions for fixed-threshold strategy with term structure.

    Args:
        vix: VIX close series.
        vix3m: VIX3M close series.
        buy_threshold: Fixed buy threshold.
        sell_threshold: Fixed sell threshold.
        ts_config: Term structure config dict from config.yaml.

    Returns:
        Series of target position sizes.
    """
    base = vix.apply(
        lambda x: get_position_size_fixed(x, buy_threshold, sell_threshold)
    )
    multipliers = pd.Series(
        [
            get_term_structure_signal(
                vix_spot=v,
                vix_3month=m,
                backwardation_ratio=ts_config["backwardation_ratio"],
                contango_ratio=ts_config["contango_ratio"],
                backwardation_multiplier=ts_config["backwardation_multiplier"],
                contango_multiplier=ts_config["contango_multiplier"],
                neutral_multiplier=ts_config["neutral_multiplier"],
            )
            for v, m in zip(vix.values, vix3m.values)
        ],
        index=vix.index,
    )
    return pd.Series(
        [combine_signals(b, m) for b, m in zip(base.values, multipliers.values)],
        index=vix.index,
    )


def compute_target_positions_adaptive(
    vix: pd.Series,
    vix3m: pd.Series,
    window: int,
    adaptive_config: dict,
    ts_config: dict,
) -> pd.Series:
    """
    Compute target positions for adaptive z-score strategy with term structure.

    Args:
        vix: VIX close series.
        vix3m: VIX3M close series.
        window: Rolling z-score window.
        adaptive_config: Adaptive strategy config dict.
        ts_config: Term structure config dict.

    Returns:
        Series of target position sizes.
    """
    positions: list[float] = []
    for idx in range(len(vix)):
        base = get_position_size_adaptive(
            vix,
            idx,
            window=window,
            buy_zscore=adaptive_config["zscore_buy_threshold"],
            sell_zscore=adaptive_config["zscore_sell_threshold"],
            scale_divisor=adaptive_config["zscore_scale_divisor"],
        )
        if np.isnan(base):
            positions.append(float("nan"))
            continue
        ts_mult = get_term_structure_signal(
            vix_spot=vix.iloc[idx],
            vix_3month=vix3m.iloc[idx],
            backwardation_ratio=ts_config["backwardation_ratio"],
            contango_ratio=ts_config["contango_ratio"],
            backwardation_multiplier=ts_config["backwardation_multiplier"],
            contango_multiplier=ts_config["contango_multiplier"],
            neutral_multiplier=ts_config["neutral_multiplier"],
        )
        positions.append(combine_signals(base, ts_mult))

    return pd.Series(positions, index=vix.index)


def classify_regime(position: float, threshold: float = 0.5) -> str:
    """
    Classify regime as 'long_sso' or 'cash' based on position size.

    Args:
        position: Current target or actual position size.
        threshold: Position above this is classified as long SSO.

    Returns:
        'long_sso' or 'cash'.
    """
    if np.isnan(position):
        return "unknown"
    return "long_sso" if position >= threshold else "cash"
