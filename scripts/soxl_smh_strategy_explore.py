"""Explore SOXL tactics using SMH/SOXX sector signals and pairs-style rotation."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from types import MethodType
from typing import Any, Callable

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yfinance as yf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rebalance.backtest.engine import BacktestEngine
from rebalance.backtest.metrics import annualized_return, max_drawdown, sharpe_ratio, total_return
from rebalance.config import load_config
from rebalance.strategy.regime import compute_rolling_zscore
from scripts.inverted_logic_frontier_sweep import build_targets, run_custom_targets

OPTION_B = dict(downtrend_weight=0.30, uptrend_normal=0.85, vix_amplifier_max=1.35)


@dataclass
class StrategyResult:
    name: str
    equity: pd.Series
    total_return: float
    annualized_return: float
    sharpe: float
    max_drawdown: float
    trades: int


def fetch_panel(start: str = "2010-03-01") -> pd.DataFrame:
    tickers = {
        "soxl": "SOXL",
        "smh": "SMH",
        "soxx": "SOXX",
        "spy": "SPY",
        "vix": "^VIX",
        "vix3m": "^VIX3M",
    }
    frames: dict[str, pd.Series] = {}
    for name, sym in tickers.items():
        raw = yf.download(sym, start=start, progress=False, auto_adjust=True)
        if isinstance(raw.columns, pd.MultiIndex):
            raw.columns = raw.columns.get_level_values(0)
        s = raw["Close"].copy()
        s.index = pd.to_datetime(s.index).tz_localize(None)
        frames[name] = s.rename(name)
    df = pd.DataFrame(frames).dropna()
    df.index.name = "date"
    return df


def run_targets(
    config: dict[str, Any],
    panel: pd.DataFrame,
    targets: pd.Series,
    trade_col: str = "soxl",
) -> tuple[pd.Series, int]:
    data = panel.rename(columns={trade_col: "sso"}).copy()
    if "vix3m" not in data.columns:
        data["vix3m"] = data["vix"]
    data = data.loc[targets.index].dropna(subset=["sso"])
    aligned_targets = targets.reindex(data.index).ffill().fillna(0.0).clip(0.0, 1.0)
    engine = BacktestEngine(config)

    def _custom(self, df, version, buy_threshold=None, sell_threshold=None):
        return aligned_targets.loc[df.index]

    engine._compute_targets = MethodType(_custom, engine)
    result = engine.run(data, version="fixed")
    return result.equity_curve, len(result.trades)


def option_b_on_benchmark(
    config: dict[str, Any],
    panel: pd.DataFrame,
    benchmark_col: str,
    trade_col: str = "soxl",
) -> pd.Series:
    data = panel.copy()
    data["spy"] = data[benchmark_col]
    data["vix"] = panel["vix"]
    adaptive = config["strategy_adaptive"]
    targets = build_targets(
        data=data,
        zscore_window=int(adaptive["zscore_window"]),
        z_buy=float(adaptive["zscore_buy_threshold"]),
        z_sell=float(adaptive["zscore_sell_threshold"]),
        **OPTION_B,
        ma_window=200,
    )
    eq, _ = run_targets(config, panel, targets, trade_col=trade_col)
    return eq


def summarize(name: str, eq: pd.Series, rf: float, trades: int = 0) -> StrategyResult:
    dd, _ = max_drawdown(eq)
    return StrategyResult(
        name=name,
        equity=eq,
        total_return=total_return(eq),
        annualized_return=annualized_return(eq),
        sharpe=sharpe_ratio(eq, rf),
        max_drawdown=dd,
        trades=trades,
    )


def build_all_strategies(config: dict[str, Any], panel: pd.DataFrame) -> list[StrategyResult]:
    rf = float(config["metrics"]["risk_free_rate"])
    capital = float(config["backtest"]["initial_capital"])
    results: list[StrategyResult] = []

    # Buy-and-hold benchmarks
    for col, label in [
        ("soxl", "SOXL buy-hold"),
        ("smh", "SMH buy-hold"),
        ("soxx", "SOXX buy-hold"),
    ]:
        bh = panel[col] / panel[col].iloc[0] * capital
        results.append(summarize(label, bh, rf))

    # Option B on SPY (prior baseline)
    data = panel.copy()
    data["spy"] = panel["spy"]
    data["vix"] = panel["vix"]
    adaptive = config["strategy_adaptive"]
    spy_targets = build_targets(
        data=data,
        zscore_window=int(adaptive["zscore_window"]),
        z_buy=float(adaptive["zscore_buy_threshold"]),
        z_sell=float(adaptive["zscore_sell_threshold"]),
        **OPTION_B,
        ma_window=200,
    )
    eq, trades = run_targets(config, panel, spy_targets, trade_col="soxl")
    results.append(summarize("SOXL + Option B (SPY regime)", eq, rf, trades))

    # Option B but regime on SMH / SOXX instead of SPY
    for bench, label in [("smh", "SOXL + Option B (SMH regime)"), ("soxx", "SOXL + Option B (SOXX regime)")]:
        eq = option_b_on_benchmark(config, panel, bench, trade_col="soxl")
        results.append(summarize(label, eq, rf))

    # Dual gate: both SPY and SMH above MA200
    smh_ma = panel["smh"].rolling(200, min_periods=200).mean()
    spy_ma = panel["spy"].rolling(200, min_periods=200).mean()
    dual = pd.Series(
        np.where(
            (panel["smh"] >= smh_ma) & (panel["spy"] >= spy_ma),
            OPTION_B["uptrend_normal"],
            OPTION_B["downtrend_weight"],
        ),
        index=panel.index,
        dtype=float,
    )
    dual = dual.where(smh_ma.notna() & spy_ma.notna(), OPTION_B["downtrend_weight"])
    eq, trades = run_targets(config, panel, dual, trade_col="soxl")
    results.append(summarize("SOXL dual MA200 (SPY+SMH)", eq, rf, trades))

    # SMH trend + VIX fear amplifier (sector-native Option B)
    z = compute_rolling_zscore(panel["vix"], window=252)
    z_buy = float(adaptive["zscore_buy_threshold"])
    z_sell = float(adaptive["zscore_sell_threshold"])
    fear = ((z - z_buy) / max(1e-9, z_sell - z_buy)).clip(0.0, 1.0)
    amp = 1.0 + fear * (OPTION_B["vix_amplifier_max"] - 1.0)
    sector_uptrend = (panel["smh"] >= smh_ma).astype(float)
    sector_targets = np.where(
        panel["smh"] >= smh_ma,
        np.minimum(1.0, OPTION_B["uptrend_normal"] * amp),
        OPTION_B["downtrend_weight"],
    )
    sector_targets = pd.Series(sector_targets, index=panel.index).where(smh_ma.notna(), 0.0)
    eq, trades = run_targets(config, panel, sector_targets, trade_col="soxl")
    results.append(summarize("SOXL sector-native (SMH+VIX amp)", eq, rf, trades))

    # SOXL/SMH relative momentum: full SOXL when SMH ROC positive & above MA, else SMH
  # Simulated as blended returns: w_soxl * SOXL + (1-w) * SMH
    roc20 = panel["smh"].pct_change(20)
    w_soxl = pd.Series(
        np.where((panel["smh"] >= smh_ma) & (roc20 > 0), 0.85, 0.0),
        index=panel.index,
        dtype=float,
    ).where(smh_ma.notna(), 0.0)
    soxl_ret = panel["soxl"].pct_change().fillna(0.0)
    smh_ret = panel["smh"].pct_change().fillna(0.0)
    blend_ret = w_soxl.shift(1).fillna(0.0) * soxl_ret + (1.0 - w_soxl.shift(1).fillna(0.0)) * smh_ret
    blend_eq = (1.0 + blend_ret).cumprod() * capital
    results.append(summarize("Rotate: SOXL if SMH strong else SMH", blend_eq, rf))

    # Barbell: 40% SMH core + 60% tactical SOXL only in SMH uptrend
    w_tactical = pd.Series(
        np.where(panel["smh"] >= smh_ma, 0.60, 0.0),
        index=panel.index,
        dtype=float,
    ).where(smh_ma.notna(), 0.0)
    w_core = 0.40
    barbell_ret = (
        w_core * smh_ret
        + w_tactical.shift(1).fillna(0.0) * soxl_ret
        + (1.0 - w_core - w_tactical.shift(1).fillna(0.0)).clip(lower=0.0) * 0.0
    )
    barbell_eq = (1.0 + barbell_ret).cumprod() * capital
    results.append(summarize("Barbell 40% SMH + 60% SOXL tactical", barbell_eq, rf))

    # Capped leverage: max 50% SOXL, rest SMH when SMH uptrend, cash when downtrend
    w_cap = pd.Series(
        np.where(panel["smh"] >= smh_ma, 0.50, 0.0),
        index=panel.index,
        dtype=float,
    ).where(smh_ma.notna(), 0.0)
    cap_ret = w_cap.shift(1).fillna(0.0) * soxl_ret + (1.0 - w_cap.shift(1).fillna(0.0)) * smh_ret
    cap_eq = (1.0 + cap_ret).cumprod() * capital
    results.append(summarize("50% cap SOXL + SMH fill (SMH trend)", cap_eq, rf))

  # Pairs spread momentum: long SOXL when SOXL outperforming SMH over 60d
    ratio = panel["soxl"] / panel["smh"]
    ratio_ma = ratio.rolling(60, min_periods=60).mean()
    spread_mom = (ratio / ratio_ma - 1.0).clip(-0.5, 0.5)
    pair_w = pd.Series(
        np.where(
            (panel["smh"] >= smh_ma) & (ratio > ratio_ma),
            0.75,
            np.where(panel["smh"] >= smh_ma, 0.35, 0.0),
        ),
        index=panel.index,
        dtype=float,
    ).where(smh_ma.notna(), 0.0)
    pair_ret = pair_w.shift(1).fillna(0.0) * soxl_ret + (1.0 - pair_w.shift(1).fillna(0.0)) * smh_ret
    pair_eq = (1.0 + pair_ret).cumprod() * capital
    results.append(summarize("SOXL/SMH rel strength rotation", pair_eq, rf))

    return results


def main() -> None:
    config = load_config()
    panel = fetch_panel()
    results = build_all_strategies(config, panel)
    results.sort(key=lambda r: r.sharpe, reverse=True)

    print("\n=== SOXL / SMH Strategy Exploration ===")
    print(f"Period: {panel.index.min().date()} to {panel.index.max().date()} ({len(panel)} days)\n")
    print(f"{'Strategy':<42} {'Total':>10} {'Ann':>8} {'Sharpe':>8} {'MaxDD':>9}")
    print("-" * 82)
    for r in results:
        print(
            f"{r.name:<42} {r.total_return:>9.1%} {r.annualized_return:>7.1%} "
            f"{r.sharpe:>8.3f} {r.max_drawdown:>8.1%}"
        )

    best_sharpe = results[0]
    best_dd = min(results, key=lambda r: r.max_drawdown)
    pareto = [r for r in results if r.sharpe >= 0.85 and r.max_drawdown >= -0.45]
    print("\n--- Highlights ---")
    print(f"Best Sharpe: {best_sharpe.name} ({best_sharpe.sharpe:.3f}, DD {best_sharpe.max_drawdown:.1%})")
    print(f"Lowest DD:   {best_dd.name} ({best_dd.max_drawdown:.1%}, Sharpe {best_dd.sharpe:.3f})")
    if pareto:
        print("Sweet spot (Sharpe>=0.85, DD>=-45%):")
        for r in sorted(pareto, key=lambda x: x.annualized_return, reverse=True)[:5]:
            print(f"  {r.name}: ann {r.annualized_return:.1%}, Sharpe {r.sharpe:.3f}, DD {r.max_drawdown:.1%}")
    else:
        print("No strategy hit Sharpe>=0.85 with DD better than -45% in this grid.")

    out = Path(config["output"]["charts_dir"])
    out.mkdir(parents=True, exist_ok=True)

    top_names = {r.name for r in results[:6]}
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    for r in results:
        if r.name not in top_names and "buy-hold" not in r.name:
            continue
        norm = r.equity / r.equity.iloc[0]
        dd = r.equity / r.equity.cummax() - 1.0
        axes[0].plot(norm.index, norm, label=r.name if len(r.name) < 35 else r.name[:32] + "...")
        axes[1].plot(dd.index, dd * 100, label=r.name if len(r.name) < 35 else r.name[:32] + "...")
    axes[0].set_ylabel("Growth of $1")
    axes[0].set_title("Top SOXL/SMH Approaches vs Buy-Hold")
    axes[0].legend(fontsize=7)
    axes[0].grid(alpha=0.25)
    axes[1].set_ylabel("Drawdown %")
    axes[1].grid(alpha=0.25)
    axes[1].legend(fontsize=7)
    plt.tight_layout()
    path = out / "13_soxl_smh_strategy_explore.png"
    plt.savefig(path, dpi=160)
    plt.close()
    print(f"\nSaved: {path}")


if __name__ == "__main__":
    main()
