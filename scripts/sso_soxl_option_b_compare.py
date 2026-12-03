"""Compare Option B strategy drawdown on SSO vs SOXL."""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import yfinance as yf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rebalance.backtest.metrics import annualized_return, max_drawdown, sharpe_ratio, total_return
from rebalance.config import load_config
from rebalance.data.fetcher import DataFetcher
from scripts.inverted_logic_frontier_sweep import build_targets, run_custom_targets

PARAMS = dict(downtrend_weight=0.30, uptrend_normal=0.85, vix_amplifier_max=1.35)


def _run_for_asset(data_base: pd.DataFrame, prices: pd.Series, config: dict) -> dict:
    data = data_base.copy()
    data["sso"] = prices.reindex(data.index).ffill()
    data = data.dropna(subset=["sso"])

    adaptive = config["strategy_adaptive"]
    targets = build_targets(
        data=data,
        zscore_window=int(adaptive["zscore_window"]),
        z_buy=float(adaptive["zscore_buy_threshold"]),
        z_sell=float(adaptive["zscore_sell_threshold"]),
        **PARAMS,
        ma_window=200,
    )
    result = run_custom_targets(config, data, targets)
    eq = result.equity_curve
    dd_series = eq / eq.cummax() - 1.0
    dd, _ = max_drawdown(eq)
    bh = data["sso"] / data["sso"].iloc[0] * float(config["backtest"]["initial_capital"])
    bh_dd_series = bh / bh.cummax() - 1.0
    bh_dd, _ = max_drawdown(bh)
    rf = float(config["metrics"]["risk_free_rate"])
    return {
        "total_return": total_return(eq),
        "annualized_return": annualized_return(eq),
        "sharpe": sharpe_ratio(eq, rf),
        "max_drawdown": dd,
        "bh_total_return": total_return(bh),
        "bh_annualized_return": annualized_return(bh),
        "bh_max_drawdown": bh_dd,
        "trades": len(result.trades),
        "eq": eq,
        "bh_eq": bh,
        "dd_series": dd_series,
        "bh_dd_series": bh_dd_series,
        "start": str(eq.index.min().date()),
        "end": str(eq.index.max().date()),
    }


def _worst_years(eq: pd.Series, n: int = 5) -> list[tuple[int, float, float]]:
    yearly: list[tuple[int, float, float]] = []
    for yr in sorted(eq.index.year.unique()):
        seg = eq[eq.index.year == yr]
        if len(seg) < 2:
            continue
        dd_yr = (seg / seg.cummax() - 1).min()
        ret_yr = seg.iloc[-1] / seg.iloc[0] - 1
        yearly.append((yr, ret_yr, dd_yr))
    yearly.sort(key=lambda x: x[2])
    return yearly[:n]


def main() -> None:
    config = load_config()
    data = DataFetcher(config).fetch_all()

    soxl = yf.download("SOXL", start=str(data.index.min().date()), progress=False, auto_adjust=True)
    if isinstance(soxl.columns, pd.MultiIndex):
        soxl.columns = soxl.columns.get_level_values(0)
    soxl_close = soxl["Close"]
    soxl_close.index = pd.to_datetime(soxl_close.index).tz_localize(None)

    sso_stats = _run_for_asset(data, data["sso"], config)
    soxl_stats = _run_for_asset(data, soxl_close, config)

    print("\n=== Option B (0.30 / 0.85 / 1.35) — SSO vs SOXL ===")
    print(f"Date range: {sso_stats['start']} to {sso_stats['end']}\n")
    print(f"{'Strategy':<22} {'Total Ret':>12} {'Ann Ret':>10} {'Sharpe':>8} {'Max DD':>10} {'Trades':>8}")
    print("-" * 78)
    for label, stats in [("SSO Option B", sso_stats), ("SOXL Option B", soxl_stats)]:
        print(
            f"{label:<22} {stats['total_return']:>11.1%} {stats['annualized_return']:>9.1%} "
            f"{stats['sharpe']:>8.3f} {stats['max_drawdown']:>9.1%} {stats['trades']:>8d}"
        )
    for label, stats in [("SSO buy-hold", sso_stats), ("SOXL buy-hold", soxl_stats)]:
        print(
            f"{label:<22} {stats['bh_total_return']:>11.1%} {stats['bh_annualized_return']:>9.1%} "
            f"{'n/a':>8} {stats['bh_max_drawdown']:>9.1%} {0:>8d}"
        )

    print("\n=== Worst calendar-year drawdowns (Option B strategy) ===")
    for label, stats in [("SSO Option B", sso_stats), ("SOXL Option B", soxl_stats)]:
        print(f"\n{label}:")
        for yr, ret, dd in _worst_years(stats["eq"]):
            print(f"  {yr}: return {ret:+.1%}, max DD {dd:.1%}")

    out = Path(config["output"]["charts_dir"])
    out.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)

    for label, stats in [("SSO Option B", sso_stats), ("SOXL Option B", soxl_stats)]:
        eq = stats["eq"]
        axes[0].plot(eq.index, eq / eq.iloc[0], label=label)
        axes[1].plot(stats["dd_series"].index, stats["dd_series"] * 100, label=label)
    for label, stats in [("SSO buy-hold", sso_stats), ("SOXL buy-hold", soxl_stats)]:
        bh = stats["bh_eq"]
        axes[0].plot(bh.index, bh / bh.iloc[0], label=label, linestyle="--", alpha=0.75)
        axes[1].plot(stats["bh_dd_series"].index, stats["bh_dd_series"] * 100, label=label, linestyle="--", alpha=0.75)

    axes[0].set_ylabel("Growth of $1")
    axes[0].set_title("Option B vs Buy-and-Hold: SSO vs SOXL")
    axes[0].legend()
    axes[0].grid(alpha=0.25)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].set_title("Drawdown Comparison")
    axes[1].legend()
    axes[1].grid(alpha=0.25)
    plt.tight_layout()
    plot_path = out / "12_sso_soxl_option_b_drawdown.png"
    plt.savefig(plot_path, dpi=160)
    plt.close()
    print(f"\nSaved chart: {plot_path}")


if __name__ == "__main__":
    main()
