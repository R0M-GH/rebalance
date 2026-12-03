"""Combined VIX + defensive signal target allocations."""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
import pandas as pd

from rebalance.strategy.defensive import apply_defensive_allocation, compute_defensive_signals
from rebalance.strategy.regime import (
    combine_signals,
    compute_target_positions_adaptive,
    compute_target_positions_fixed,
    get_term_structure_signal,
)

StrategyMode = Literal["vix_only", "combined"]


def compute_vix_sso_targets(
    data: pd.DataFrame,
    config: dict[str, Any],
    version: Literal["fixed", "adaptive"],
    buy_threshold: float | None = None,
    sell_threshold: float | None = None,
    buy_zscore: float | None = None,
    sell_zscore: float | None = None,
) -> pd.Series:
    """
    Compute VIX-only SSO target weights (0-1) with term structure.

    Args:
        data: Market data with vix, vix3m columns.
        config: Full application config.
        version: 'fixed' or 'adaptive'.
        buy_threshold: Fixed VIX buy threshold.
        sell_threshold: Fixed VIX sell threshold.
        buy_zscore: Adaptive buy z-score threshold.
        sell_zscore: Adaptive sell z-score threshold.

    Returns:
        Series of SSO target weights.
    """
    ts_cfg = config["term_structure"]

    if version == "fixed":
        fixed = config["strategy_fixed"]
        buy = buy_threshold if buy_threshold is not None else fixed["default_buy_threshold"]
        sell = sell_threshold if sell_threshold is not None else fixed["default_sell_threshold"]
        return compute_target_positions_fixed(
            data["vix"], data["vix3m"], buy, sell, ts_cfg
        )

    adaptive = config["strategy_adaptive"].copy()
    if buy_zscore is not None:
        adaptive["zscore_buy_threshold"] = buy_zscore
    if sell_zscore is not None:
        adaptive["zscore_sell_threshold"] = sell_zscore

    return compute_target_positions_adaptive(
        data["vix"],
        data["vix3m"],
        window=adaptive["zscore_window"],
        adaptive_config=adaptive,
        ts_config=ts_cfg,
    )


def compute_combined_targets(
    data: pd.DataFrame,
    config: dict[str, Any],
    version: Literal["fixed", "adaptive"],
    buy_threshold: float | None = None,
    sell_threshold: float | None = None,
    buy_zscore: float | None = None,
    sell_zscore: float | None = None,
) -> pd.DataFrame:
    """
    Compute daily 3-asset target weights (SSO, SPY, cash).

    Args:
        data: Market data with vix, vix3m, spy columns.
        config: Full application config.
        version: VIX signal version ('fixed' or 'adaptive').
        buy_threshold: Fixed VIX buy threshold.
        sell_threshold: Fixed VIX sell threshold.
        buy_zscore: Adaptive buy z-score.
        sell_zscore: Adaptive sell z-score.

    Returns:
        DataFrame with columns sso, spy, cash, signal_count, vix_sso_weight.
    """
    def_cfg = config["defensive_signals"].copy()
    def_cfg["zscore_window"] = config["strategy_adaptive"]["zscore_window"]

    vix_sso = compute_vix_sso_targets(
        data, config, version, buy_threshold, sell_threshold, buy_zscore, sell_zscore
    )
    signals = compute_defensive_signals(data["spy"], data["vix"], def_cfg)

    rows: list[dict[str, float]] = []
    for i in range(len(data)):
        vix_w = vix_sso.iloc[i]
        count = int(signals["signal_count"].iloc[i])
        if np.isnan(vix_w):
            weights = {"sso": 0.0, "spy": 0.0, "cash": 1.0}
        else:
            weights = apply_defensive_allocation(vix_w, count, config["defensive_signals"])
        rows.append(
            {
                "sso": weights["sso"],
                "spy": weights["spy"],
                "cash": weights["cash"],
                "signal_count": count,
                "vix_sso_weight": float(vix_w) if not np.isnan(vix_w) else np.nan,
            }
        )

    return pd.DataFrame(rows, index=data.index)
