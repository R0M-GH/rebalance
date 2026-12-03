"""Print current VIX regime signal vs buy-and-hold."""

from __future__ import annotations

import yfinance as yf
import pandas as pd

from rebalance.config import load_config
from rebalance.strategy.regime import (
    combine_signals,
    compute_rolling_zscore,
    get_position_size_adaptive,
    get_position_size_fixed,
    get_term_structure_signal,
)


def _label(p: float) -> str:
    if pd.isna(p):
        return "unknown"
    if p >= 0.75:
        return "mostly SSO"
    if p <= 0.25:
        return "mostly CASH"
    return f"partial ({p:.0%} SSO)"


def main() -> None:
    cfg = load_config()
    vix_t = cfg["data"]["vix_ticker"]
    vix3m_t = cfg["data"]["vix3m_ticker"]

    vix_df = yf.download(vix_t, period="2y", progress=False)
    vix3m_df = yf.download(vix3m_t, period="5d", progress=False)
    if isinstance(vix_df.columns, pd.MultiIndex):
        vix_df.columns = vix_df.columns.get_level_values(0)
    if isinstance(vix3m_df.columns, pd.MultiIndex):
        vix3m_df.columns = vix3m_df.columns.get_level_values(0)

    vix_series = vix_df["Close"]
    vix_spot = float(vix_series.iloc[-1])
    vix_3m = float(vix3m_df["Close"].iloc[-1])
    date = vix_series.index[-1].strftime("%Y-%m-%d")

    fixed = cfg["strategy_fixed"]
    buy = fixed["default_buy_threshold"]
    sell = fixed["default_sell_threshold"]
    base_fixed = get_position_size_fixed(vix_spot, buy, sell)

    adaptive = cfg["strategy_adaptive"]
    base_adaptive = get_position_size_adaptive(
        vix_series,
        len(vix_series) - 1,
        window=adaptive["zscore_window"],
        buy_zscore=adaptive["zscore_buy_threshold"],
        sell_zscore=adaptive["zscore_sell_threshold"],
    )

    ts = cfg["term_structure"]
    ts_mult = get_term_structure_signal(
        vix_spot,
        vix_3m,
        backwardation_ratio=ts["backwardation_ratio"],
        contango_ratio=ts["contango_ratio"],
        backwardation_multiplier=ts["backwardation_multiplier"],
        contango_multiplier=ts["contango_multiplier"],
        neutral_multiplier=ts["neutral_multiplier"],
    )
    pos_fixed = combine_signals(base_fixed, ts_mult)
    pos_adaptive = (
        combine_signals(base_adaptive, ts_mult)
        if not pd.isna(base_adaptive)
        else float("nan")
    )

    zscore = float(compute_rolling_zscore(vix_series, adaptive["zscore_window"]).iloc[-1])
    ratio = vix_spot / vix_3m
    if ratio > 1.1:
        ts_label = "backwardation"
    elif ratio < 0.9:
        ts_label = "contango"
    else:
        ts_label = "neutral"

    print(f"As of {date}:")
    print(f"  VIX spot:     {vix_spot:.2f}")
    print(f"  VIX 3M:       {vix_3m:.2f}")
    print(f"  Term ratio:   {ratio:.3f}  ({ts_label})")
    print(f"  Z-score:      {zscore:.2f}")
    print()
    print(f"  V1 fixed signal:    {pos_fixed:.0%} SSO  -> {_label(pos_fixed)}")
    print(f"  V2 adaptive signal: {pos_adaptive:.0%} SSO  -> {_label(pos_adaptive)}")
    print()
    print("  Buy-and-hold SSO:   100% SSO (always)")


if __name__ == "__main__":
    main()
