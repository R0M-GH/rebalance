"""Sweep inverted-logic parameters and plot return/drawdown frontier."""

from __future__ import annotations

import logging
import sys
from itertools import product
from pathlib import Path
from types import MethodType
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rebalance.backtest.engine import BacktestEngine
from rebalance.backtest.metrics import annualized_return, max_drawdown, sharpe_ratio, total_return
from rebalance.config import load_config
from rebalance.data.fetcher import DataFetcher
from rebalance.strategy.regime import compute_rolling_zscore

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def build_targets(
    data: pd.DataFrame,
    zscore_window: int,
    z_buy: float,
    z_sell: float,
    downtrend_weight: float,
    uptrend_normal: float,
    vix_amplifier_max: float,
    ma_window: int = 200,
) -> pd.Series:
    """Create inverted-logic SSO targets with MA as primary regime filter."""
    spy = data["spy"]
    vix = data["vix"]
    ma200 = spy.rolling(window=ma_window, min_periods=ma_window).mean()
    zscore = compute_rolling_zscore(vix, window=zscore_window)

    denom = max(1e-9, z_sell - z_buy)
    fear = ((zscore - z_buy) / denom).clip(lower=0.0, upper=1.0)
    amp = 1.0 + fear * (vix_amplifier_max - 1.0)
    uptrend_target = (uptrend_normal * amp).clip(lower=0.0, upper=1.0)

    targets = pd.Series(
        np.where(spy < ma200, downtrend_weight, uptrend_target),
        index=data.index,
        dtype=float,
    )
    return targets.where(ma200.notna(), downtrend_weight).clip(lower=0.0, upper=1.0)


def run_custom_targets(
    config: dict[str, Any],
    data: pd.DataFrame,
    targets: pd.Series,
) -> Any:
    """Run engine backtest while injecting precomputed target weights."""
    engine = BacktestEngine(config)

    def _custom_targets(self, df, version, buy_threshold=None, sell_threshold=None):
        return targets.loc[df.index]

    engine._compute_targets = MethodType(_custom_targets, engine)
    return engine.run(data, version="fixed")


def pareto_frontier(df: pd.DataFrame) -> pd.DataFrame:
    """
    Keep non-dominated points.

    Objective:
      - maximize annualized_return
      - maximize max_drawdown (less negative is better)
    """
    points = df.reset_index(drop=True)
    keep: list[int] = []
    for i in range(len(points)):
        ai = points.iloc[i]
        dominated = False
        for j in range(len(points)):
            if i == j:
                continue
            bj = points.iloc[j]
            better_or_equal = (
                bj["annualized_return"] >= ai["annualized_return"]
                and bj["max_drawdown"] >= ai["max_drawdown"]
            )
            strictly_better = (
                bj["annualized_return"] > ai["annualized_return"]
                or bj["max_drawdown"] > ai["max_drawdown"]
            )
            if better_or_equal and strictly_better:
                dominated = True
                break
        if not dominated:
            keep.append(i)
    return points.iloc[keep].sort_values("max_drawdown")


def knee_point(frontier: pd.DataFrame) -> pd.Series:
    """Pick knee as max distance from endpoint line."""
    f = frontier.reset_index(drop=True)
    if len(f) <= 2:
        return f.iloc[len(f) // 2]

    p1 = np.array([f["max_drawdown"].iloc[0], f["annualized_return"].iloc[0]])
    p2 = np.array([f["max_drawdown"].iloc[-1], f["annualized_return"].iloc[-1]])
    line = p2 - p1
    line_norm = np.linalg.norm(line)
    if line_norm == 0:
        return f.iloc[len(f) // 2]

    distances = []
    for _, row in f.iterrows():
        p = np.array([row["max_drawdown"], row["annualized_return"]])
        v = p - p1
        # 2D cross-product magnitude (avoids NumPy 2.0 deprecation on np.cross with 2D vectors)
        cross_mag = abs(line[0] * v[1] - line[1] * v[0])
        dist = cross_mag / line_norm
        distances.append(float(dist))
    return f.iloc[int(np.argmax(distances))]


def main() -> None:
    config = load_config()
    data = DataFetcher(config).fetch_all()
    rf = float(config["metrics"]["risk_free_rate"])
    adaptive_cfg = config["strategy_adaptive"]
    zscore_window = int(adaptive_cfg["zscore_window"])
    z_buy = float(adaptive_cfg["zscore_buy_threshold"])
    z_sell = float(adaptive_cfg["zscore_sell_threshold"])

    downtrend_grid = [0.20, 0.25, 0.30, 0.35, 0.40]
    uptrend_grid = [0.60, 0.70, 0.75, 0.80, 0.85]
    amplifier_grid = [1.0, 1.15, 1.25, 1.35, 1.50]

    rows: list[dict[str, Any]] = []
    result_map: dict[tuple[float, float, float], Any] = {}
    logger.info("Running inverted-logic sweep (%d combos)", len(downtrend_grid) * len(uptrend_grid) * len(amplifier_grid))

    for downtrend_weight, uptrend_normal, vix_amp in product(
        downtrend_grid, uptrend_grid, amplifier_grid
    ):
        targets = build_targets(
            data=data,
            zscore_window=zscore_window,
            z_buy=z_buy,
            z_sell=z_sell,
            downtrend_weight=downtrend_weight,
            uptrend_normal=uptrend_normal,
            vix_amplifier_max=vix_amp,
            ma_window=200,
        )
        result = run_custom_targets(config, data, targets)
        key = (downtrend_weight, uptrend_normal, vix_amp)
        result_map[key] = result
        eq = result.equity_curve
        dd, _ = max_drawdown(eq)
        rows.append(
            {
                "downtrend_weight": downtrend_weight,
                "uptrend_normal": uptrend_normal,
                "vix_amplifier_max": vix_amp,
                "total_return": total_return(eq),
                "annualized_return": annualized_return(eq),
                "sharpe": sharpe_ratio(eq, rf),
                "max_drawdown": dd,
                "num_trades": len(result.trades),
            }
        )

    df = pd.DataFrame(rows).sort_values("annualized_return", ascending=False)
    frontier = pareto_frontier(df)
    knee = knee_point(frontier)

    out_results = Path(config["output"]["results_dir"])
    out_charts = Path(config["output"]["charts_dir"])
    out_results.mkdir(parents=True, exist_ok=True)
    out_charts.mkdir(parents=True, exist_ok=True)

    df.to_csv(out_results / "inverted_logic_frontier_sweep.csv", index=False)
    frontier.to_csv(out_results / "inverted_logic_frontier_pareto.csv", index=False)
    pd.DataFrame([knee]).to_csv(out_results / "inverted_logic_frontier_knee.csv", index=False)

    # Frontier scatter plot.
    plt.figure(figsize=(10, 6))
    sc = plt.scatter(
        df["max_drawdown"] * 100.0,
        df["annualized_return"] * 100.0,
        c=df["sharpe"],
        cmap="viridis",
        alpha=0.85,
        edgecolors="none",
    )
    plt.plot(
        frontier["max_drawdown"] * 100.0,
        frontier["annualized_return"] * 100.0,
        linewidth=2.0,
        label="Pareto frontier",
    )
    plt.scatter(
        [knee["max_drawdown"] * 100.0],
        [knee["annualized_return"] * 100.0],
        marker="X",
        s=180,
        label="Knee point",
    )
    plt.xlabel("Max Drawdown (%)")
    plt.ylabel("Annualized Return (%)")
    plt.title("Inverted Logic: Return vs Drawdown (Sharpe as color)")
    plt.colorbar(sc, label="Sharpe")
    plt.grid(alpha=0.25)
    plt.legend()
    plt.tight_layout()
    frontier_plot = out_charts / "10_inverted_logic_frontier_scatter.png"
    plt.savefig(frontier_plot, dpi=160)
    plt.close()

    # 2022 equity curve for knee config.
    knee_key = (
        float(knee["downtrend_weight"]),
        float(knee["uptrend_normal"]),
        float(knee["vix_amplifier_max"]),
    )
    knee_result = result_map[knee_key]
    eq = knee_result.equity_curve
    eq_2022 = eq[eq.index.year == 2022]
    if len(eq_2022) >= 2:
        idx = eq_2022.index
        rel = eq_2022 / eq_2022.iloc[0] - 1.0
        peak = eq_2022.cummax()
        dd_2022 = eq_2022 / peak - 1.0

        plt.figure(figsize=(10, 5))
        plt.plot(idx, rel * 100.0, label="Knee config cumulative return")
        plt.plot(idx, dd_2022 * 100.0, label="Knee config drawdown")
        plt.axhline(0, linewidth=1, alpha=0.5)
        plt.title("Inverted Logic Knee Config - 2022 Equity and Drawdown")
        plt.ylabel("Percent (%)")
        plt.grid(alpha=0.25)
        plt.legend()
        plt.tight_layout()
        curve_plot = out_charts / "11_inverted_logic_knee_2022_curve.png"
        plt.savefig(curve_plot, dpi=160)
        plt.close()
    else:
        curve_plot = out_charts / "11_inverted_logic_knee_2022_curve.png"

    print("\n=== Inverted Logic Frontier Sweep ===")
    print(f"Combos tested: {len(df)}")
    print("Knee point params:")
    print(
        f"  downtrend_weight={knee['downtrend_weight']:.2f}, "
        f"uptrend_normal={knee['uptrend_normal']:.2f}, "
        f"vix_amplifier_max={knee['vix_amplifier_max']:.2f}"
    )
    print(
        f"  total_return={knee['total_return']:.2%}, "
        f"annualized_return={knee['annualized_return']:.2%}, "
        f"max_drawdown={knee['max_drawdown']:.2%}, "
        f"sharpe={knee['sharpe']:.3f}"
    )

    if len(eq_2022) >= 2:
        ret_2022 = eq_2022.iloc[-1] / eq_2022.iloc[0] - 1.0
        dd_2022 = (eq_2022 / eq_2022.cummax() - 1.0).min()
        print(
            f"2022 (knee config): return={ret_2022:.2%}, "
            f"in-year max drawdown={dd_2022:.2%}"
        )

    print(f"Saved: {out_results / 'inverted_logic_frontier_sweep.csv'}")
    print(f"Saved: {out_results / 'inverted_logic_frontier_pareto.csv'}")
    print(f"Saved: {out_results / 'inverted_logic_frontier_knee.csv'}")
    print(f"Saved: {frontier_plot}")
    print(f"Saved: {curve_plot}")


if __name__ == "__main__":
    main()
