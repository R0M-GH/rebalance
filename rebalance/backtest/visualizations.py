"""Chart generation for backtest analysis and reporting."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import seaborn as sns

from rebalance.backtest.engine import BacktestResult
from rebalance.backtest.metrics import (
    annual_returns_by_year,
    assess_overfitting,
    find_best_sharpe_params,
    sharpe_ratio,
)

logger = logging.getLogger(__name__)

plt.style.use("seaborn-v0_8-whitegrid")


class ChartGenerator:
    """Generate all backtest visualization charts."""

    def __init__(self, output_dir: Path | str) -> None:
        """
        Initialize chart generator.

        Args:
            output_dir: Directory to save PNG files.
        """
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)

    def _save(self, fig: plt.Figure, filename: str) -> Path:
        """Save figure to output directory."""
        path = self._output_dir / filename
        fig.savefig(path, dpi=150, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        logger.info("Saved chart: %s", path)
        return path

    def plot_equity_curve(
        self,
        fixed_result: BacktestResult,
        adaptive_result: BacktestResult,
        filename: str = "01_equity_curve.png",
    ) -> Path:
        """
        Plot equity curves for both strategies vs SPY and SSO buy-and-hold (log scale).

        Args:
            fixed_result: Fixed-threshold backtest result.
            adaptive_result: Adaptive backtest result.
            filename: Output filename.

        Returns:
            Path to saved chart.
        """
        fig, ax = plt.subplots(figsize=(14, 7))

        ax.plot(
            fixed_result.equity_curve.index,
            fixed_result.equity_curve.values,
            label="Fixed Thresholds (V1)",
            linewidth=1.5,
        )
        ax.plot(
            adaptive_result.equity_curve.index,
            adaptive_result.equity_curve.values,
            label="Adaptive Z-Score (V2)",
            linewidth=1.5,
        )
        if fixed_result.spy_equity is not None:
            ax.plot(
                fixed_result.spy_equity.index,
                fixed_result.spy_equity.values,
                label="SPY Buy & Hold",
                linewidth=1.2,
                alpha=0.8,
                linestyle="--",
            )
        if fixed_result.sso_equity is not None:
            ax.plot(
                fixed_result.sso_equity.index,
                fixed_result.sso_equity.values,
                label="SSO Buy & Hold",
                linewidth=1.2,
                alpha=0.8,
                linestyle=":",
            )

        ax.set_yscale("log")
        ax.set_title("Equity Curve — Strategy vs Benchmarks (Log Scale)", fontsize=14)
        ax.set_xlabel("Date")
        ax.set_ylabel("Portfolio Value ($, log scale)")
        ax.legend(loc="upper left")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.xaxis.set_major_locator(mdates.YearLocator(2))
        fig.autofmt_xdate()

        return self._save(fig, filename)

    def plot_vix_regime_zones(
        self,
        result: BacktestResult,
        buy_threshold: float = 18.0,
        sell_threshold: float = 25.0,
        filename: str = "02_vix_regime_zones.png",
    ) -> Path:
        """
        Plot VIX over time with green (long SSO) and red (cash) regime zones.

        Args:
            result: Backtest result with VIX and positions.
            buy_threshold: VIX buy threshold for reference lines.
            sell_threshold: VIX sell threshold for reference lines.
            filename: Output filename.

        Returns:
            Path to saved chart.
        """
        fig, ax = plt.subplots(figsize=(14, 6))

        dates = result.vix.index if result.vix is not None else result.equity_curve.index
        vix = result.vix if result.vix is not None else pd.Series(index=dates)
        positions = result.positions

        for i in range(len(dates) - 1):
            color = "#2ecc71" if positions.iloc[i] >= 0.5 else "#e74c3c"
            ax.axvspan(dates[i], dates[i + 1], alpha=0.15, color=color, linewidth=0)

        ax.plot(dates, vix.values, color="black", linewidth=0.8, label="VIX")
        ax.axhline(buy_threshold, color="green", linestyle="--", alpha=0.7, label=f"Buy ({buy_threshold})")
        ax.axhline(sell_threshold, color="red", linestyle="--", alpha=0.7, label=f"Sell ({sell_threshold})")

        ax.set_title("VIX with Regime Zones (Green = Long SSO, Red = Cash)", fontsize=14)
        ax.set_xlabel("Date")
        ax.set_ylabel("VIX Level")
        ax.legend(loc="upper right")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))

        return self._save(fig, filename)

    def plot_rolling_zscore(
        self,
        result: BacktestResult,
        buy_z: float = -0.5,
        sell_z: float = 1.0,
        filename: str = "03_rolling_zscore.png",
    ) -> Path:
        """
        Plot rolling VIX z-score with threshold lines.

        Args:
            result: Backtest result with zscore series.
            buy_z: Buy z-score threshold.
            sell_z: Sell z-score threshold.
            filename: Output filename.

        Returns:
            Path to saved chart.
        """
        fig, ax = plt.subplots(figsize=(14, 6))

        zscore = result.zscore.dropna()
        ax.plot(zscore.index, zscore.values, color="#3498db", linewidth=0.8, label="VIX Z-Score")
        ax.axhline(buy_z, color="green", linestyle="--", label=f"Buy ({buy_z})")
        ax.axhline(sell_z, color="red", linestyle="--", label=f"Sell ({sell_z})")
        ax.axhline(0, color="gray", linestyle="-", alpha=0.3)

        ax.fill_between(
            zscore.index,
            buy_z,
            zscore.values,
            where=zscore.values < buy_z,
            alpha=0.2,
            color="green",
            interpolate=True,
        )
        ax.fill_between(
            zscore.index,
            sell_z,
            zscore.values,
            where=zscore.values > sell_z,
            alpha=0.2,
            color="red",
            interpolate=True,
        )

        ax.set_title("Rolling VIX Z-Score (252-day window)", fontsize=14)
        ax.set_xlabel("Date")
        ax.set_ylabel("Z-Score")
        ax.legend(loc="upper right")

        return self._save(fig, filename)

    def plot_drawdown(
        self,
        result: BacktestResult,
        label: str = "Strategy",
        filename: str = "04_drawdown.png",
    ) -> Path:
        """
        Plot underwater drawdown chart.

        Args:
            result: Backtest result with equity curve.
            label: Strategy label for title.
            filename: Output filename.

        Returns:
            Path to saved chart.
        """
        fig, ax = plt.subplots(figsize=(14, 5))

        equity = result.equity_curve
        rolling_max = equity.cummax()
        drawdown = (equity / rolling_max - 1.0) * 100

        ax.fill_between(drawdown.index, drawdown.values, 0, color="#e74c3c", alpha=0.5)
        ax.plot(drawdown.index, drawdown.values, color="#c0392b", linewidth=0.8)
        ax.set_title(f"Drawdown — {label}", fontsize=14)
        ax.set_xlabel("Date")
        ax.set_ylabel("Drawdown (%)")
        ax.set_ylim(top=0)

        return self._save(fig, filename)

    def plot_parameter_sweep_heatmap(
        self,
        sweep_results: dict[tuple[int, int], BacktestResult],
        risk_free_rate: float = 0.02,
        filename: str = "05_parameter_sweep_heatmap.png",
    ) -> Path:
        """
        Plot Sharpe ratio heatmap across buy/sell threshold combinations.

        Args:
            sweep_results: Parameter sweep results.
            risk_free_rate: Risk-free rate for Sharpe calc.
            filename: Output filename.

        Returns:
            Path to saved chart.
        """
        buy_vals = sorted({p[0] for p in sweep_results})
        sell_vals = sorted({p[1] for p in sweep_results})

        matrix = np.full((len(sell_vals), len(buy_vals)), np.nan)
        for (buy, sell), result in sweep_results.items():
            i = sell_vals.index(sell)
            j = buy_vals.index(buy)
            matrix[i, j] = sharpe_ratio(result.equity_curve, risk_free_rate)

        fig, ax = plt.subplots(figsize=(10, 8))
        sns.heatmap(
            matrix,
            xticklabels=buy_vals,
            yticklabels=sell_vals,
            annot=True,
            fmt=".2f",
            cmap="RdYlGn",
            center=0,
            ax=ax,
            cbar_kws={"label": "Sharpe Ratio"},
        )
        ax.set_xlabel("Buy Threshold")
        ax.set_ylabel("Sell Threshold")
        ax.set_title("Parameter Sweep — Sharpe Ratio Heatmap (Fixed Thresholds)", fontsize=14)

        return self._save(fig, filename)

    def plot_walk_forward(
        self,
        wf_results: list[dict[str, Any]],
        filename: str = "06_walk_forward_validation.png",
    ) -> Path:
        """
        Plot walk-forward out-of-sample performance by period.

        Args:
            wf_results: List of walk-forward period result dicts.
            filename: Output filename.

        Returns:
            Path to saved chart.
        """
        fig, axes = plt.subplots(len(wf_results), 1, figsize=(14, 5 * len(wf_results)))
        if len(wf_results) == 1:
            axes = [axes]

        for ax, wf in zip(axes, wf_results):
            test_result: BacktestResult = wf["test_result"]
            train_sharpe = wf["train_sharpe"]
            test_sharpe = wf["test_sharpe"]
            period_label = wf["period_label"]
            params = wf["train_params"]

            # Normalize OOS equity to 100
            equity = test_result.equity_curve
            normalized = equity / equity.iloc[0] * 100

            if test_result.spy_equity is not None:
                spy_norm = test_result.spy_equity / test_result.spy_equity.iloc[0] * 100
                ax.plot(spy_norm.index, spy_norm.values, label="SPY", linestyle="--", alpha=0.8)

            ax.plot(normalized.index, normalized.values, label="Strategy (OOS)", linewidth=1.5)
            ax.set_title(
                f"{period_label} — Train params: buy={params[0]}, sell={params[1]} | "
                f"IS Sharpe={train_sharpe:.2f}, OOS Sharpe={test_sharpe:.2f}",
                fontsize=12,
            )
            ax.set_ylabel("Normalized Value (start=100)")
            ax.legend(loc="upper left")

        axes[-1].set_xlabel("Date")
        fig.suptitle("Walk-Forward Validation — Out-of-Sample Performance", fontsize=14, y=1.01)
        fig.tight_layout()

        return self._save(fig, filename)

    def plot_term_structure_ratio(
        self,
        result: BacktestResult,
        backwardation: float = 1.1,
        contango: float = 0.9,
        filename: str = "07_term_structure_ratio.png",
    ) -> Path:
        """
        Plot VIX spot / VIX3M ratio over time.

        Args:
            result: Backtest result with vix and vix3m.
            backwardation: Backwardation threshold line.
            contango: Contango threshold line.
            filename: Output filename.

        Returns:
            Path to saved chart.
        """
        fig, ax = plt.subplots(figsize=(14, 5))

        ratio = result.vix / result.vix3m
        ax.plot(ratio.index, ratio.values, color="#8e44ad", linewidth=0.8, label="VIX / VIX3M")
        ax.axhline(backwardation, color="green", linestyle="--", label=f"Backwardation ({backwardation})")
        ax.axhline(1.0, color="gray", linestyle="-", alpha=0.5, label="Parity (1.0)")
        ax.axhline(contango, color="red", linestyle="--", label=f"Contango ({contango})")

        ax.fill_between(
            ratio.index,
            backwardation,
            ratio.values,
            where=ratio.values > backwardation,
            alpha=0.2,
            color="green",
            interpolate=True,
        )

        ax.set_title("VIX Term Structure Ratio (Spot / 3-Month)", fontsize=14)
        ax.set_xlabel("Date")
        ax.set_ylabel("Ratio")
        ax.legend(loc="upper right")

        return self._save(fig, filename)

    def plot_annual_returns(
        self,
        strategy_result: BacktestResult,
        adaptive_result: BacktestResult,
        filename: str = "08_annual_returns.png",
    ) -> Path:
        """
        Bar chart comparing annual returns: fixed strategy vs adaptive vs SPY.

        Args:
            strategy_result: Fixed-threshold backtest result.
            adaptive_result: Adaptive backtest result.
            filename: Output filename.

        Returns:
            Path to saved chart.
        """
        fixed_annual = annual_returns_by_year(strategy_result.equity_curve)
        adaptive_annual = annual_returns_by_year(adaptive_result.equity_curve)
        spy_annual = (
            annual_returns_by_year(strategy_result.spy_equity)
            if strategy_result.spy_equity is not None
            else pd.Series(dtype=float)
        )

        years = sorted(set(fixed_annual.index) | set(adaptive_annual.index) | set(spy_annual.index))
        x = np.arange(len(years))
        width = 0.25

        fig, ax = plt.subplots(figsize=(14, 6))
        ax.bar(
            x - width,
            [fixed_annual.get(y, 0) * 100 for y in years],
            width,
            label="Fixed (V1)",
            color="#3498db",
        )
        ax.bar(
            x,
            [adaptive_annual.get(y, 0) * 100 for y in years],
            width,
            label="Adaptive (V2)",
            color="#2ecc71",
        )
        ax.bar(
            x + width,
            [spy_annual.get(y, 0) * 100 for y in years],
            width,
            label="SPY",
            color="#95a5a6",
        )

        ax.axhline(0, color="black", linewidth=0.5)
        ax.set_xticks(x)
        ax.set_xticklabels(years, rotation=45)
        ax.set_title("Annual Returns by Year — Strategy vs SPY", fontsize=14)
        ax.set_xlabel("Year")
        ax.set_ylabel("Return (%)")
        ax.legend()

        return self._save(fig, filename)

    def plot_sso_vs_spy_yearly(
        self,
        comparison: pd.DataFrame,
        filename: str = "09_sso_vs_spy_yearly.png",
    ) -> Path:
        """
        Chart SSO vs SPY annual returns and year-by-year outperformance.

        Args:
            comparison: DataFrame from sso_vs_spy_annual_comparison().
            filename: Output filename.

        Returns:
            Path to saved chart.
        """
        from rebalance.backtest.metrics import summarize_sso_vs_spy

        valid = comparison.dropna(subset=["sso_minus_spy"])
        years = valid.index.tolist()
        x = np.arange(len(years))
        width = 0.36
        summary = summarize_sso_vs_spy(comparison)

        fig = plt.figure(figsize=(16, 11))
        gs = fig.add_gridspec(3, 1, height_ratios=[2.2, 1.2, 1.4], hspace=0.32)
        ax1 = fig.add_subplot(gs[0])
        ax2 = fig.add_subplot(gs[1])
        ax3 = fig.add_subplot(gs[2])

        # Panel 1: side-by-side annual returns
        ax1.bar(
            x - width / 2,
            valid["spy_return"] * 100,
            width,
            label="SPY",
            color="#7f8c8d",
            edgecolor="white",
            linewidth=0.5,
        )
        sso_colors = ["#27ae60" if b else "#c0392b" for b in valid["sso_beat_spy"]]
        ax1.bar(
            x + width / 2,
            valid["sso_return"] * 100,
            width,
            label="SSO",
            color=sso_colors,
            edgecolor="white",
            linewidth=0.5,
        )
        ax1.axhline(0, color="black", linewidth=0.6)
        ax1.set_xticks(x)
        ax1.set_xticklabels(years, rotation=45, ha="right")
        ax1.set_ylabel("Annual Return (%)")
        ax1.set_title(
            "SSO vs SPY — Year-by-Year Returns (2010–2026)\n"
            "Green SSO bars = SSO beat SPY that year  ·  Red = SSO lagged",
            fontsize=14,
            fontweight="bold",
        )
        ax1.legend(loc="upper left", framealpha=0.9)
        ax1.grid(axis="y", alpha=0.3)

        stats_text = (
            f"SSO beat SPY: {summary['sso_wins']}/{summary['years_compared']} years "
            f"({summary['win_rate']:.0%})\n"
            f"Avg win: {summary['avg_spread_when_win']:+.1%}  ·  "
            f"Avg loss: {summary['avg_spread_when_loss']:+.1%}"
        )
        ax1.text(
            0.99,
            0.97,
            stats_text,
            transform=ax1.transAxes,
            ha="right",
            va="top",
            fontsize=10,
            bbox=dict(boxstyle="round", facecolor="wheat", alpha=0.85),
        )

        # Panel 2: outperformance spread
        spread_pp = valid["sso_minus_spy"] * 100
        spread_colors = ["#27ae60" if s > 0 else "#c0392b" for s in spread_pp]
        bars = ax2.bar(x, spread_pp, color=spread_colors, width=0.62, edgecolor="white", linewidth=0.5)
        ax2.axhline(0, color="black", linewidth=0.8)
        ax2.set_xticks(x)
        ax2.set_xticklabels(years, rotation=45, ha="right")
        ax2.set_ylabel("SSO − SPY (pp)")
        ax2.set_title("SSO Outperformance vs SPY (percentage points)", fontsize=12)
        ax2.grid(axis="y", alpha=0.3)

        for bar, val in zip(bars, spread_pp):
            ypos = val + (1.5 if val >= 0 else -2.5)
            ax2.text(
                bar.get_x() + bar.get_width() / 2,
                ypos,
                f"{val:+.0f}",
                ha="center",
                va="bottom" if val >= 0 else "top",
                fontsize=7,
                fontweight="bold",
                color="#1a1a1a",
            )

        # Panel 3: cumulative $10k growth
        spy_growth = (1 + valid["spy_return"]).cumprod() * 10_000
        sso_growth = (1 + valid["sso_return"]).cumprod() * 10_000
        ax3.plot(years, spy_growth, "o-", color="#7f8c8d", linewidth=2, markersize=5, label="SPY ($10k start)")
        ax3.plot(years, sso_growth, "o-", color="#2980b9", linewidth=2, markersize=5, label="SSO ($10k start)")
        ax3.set_yscale("log")
        ax3.set_xticks(years)
        ax3.set_xticklabels(years, rotation=45, ha="right")
        ax3.set_xlabel("Year")
        ax3.set_ylabel("Portfolio Value ($, log scale)")
        ax3.set_title(
            f"Cumulative Growth — $10,000 invested at start of 2010  →  "
            f"SPY ${spy_growth.iloc[-1]:,.0f}  ·  SSO ${sso_growth.iloc[-1]:,.0f}",
            fontsize=12,
        )
        ax3.legend(loc="upper left")
        ax3.grid(axis="y", alpha=0.3, which="both")

        fig.suptitle("Should You Hold SSO? The Bull-Market Edge vs Crash Risk", fontsize=16, fontweight="bold", y=1.01)

        return self._save(fig, filename)

    def generate_all(
        self,
        fixed_result: BacktestResult,
        adaptive_result: BacktestResult,
        sweep_results: dict[tuple[int, int], BacktestResult],
        wf_results: list[dict[str, Any]],
        config: dict[str, Any],
    ) -> list[Path]:
        """
        Generate all eight visualization charts.

        Args:
            fixed_result: Full-period fixed-threshold result.
            adaptive_result: Full-period adaptive result.
            sweep_results: Parameter sweep results.
            wf_results: Walk-forward validation results.
            config: Application config.

        Returns:
            List of paths to saved chart files.
        """
        fixed_cfg = config["strategy_fixed"]
        adaptive_cfg = config["strategy_adaptive"]
        ts_cfg = config["term_structure"]
        rf = config["metrics"]["risk_free_rate"]

        paths: list[Path] = []
        paths.append(self.plot_equity_curve(fixed_result, adaptive_result))
        paths.append(
            self.plot_vix_regime_zones(
                fixed_result,
                buy_threshold=fixed_cfg["default_buy_threshold"],
                sell_threshold=fixed_cfg["default_sell_threshold"],
            )
        )
        paths.append(
            self.plot_rolling_zscore(
                adaptive_result,
                buy_z=adaptive_cfg["zscore_buy_threshold"],
                sell_z=adaptive_cfg["zscore_sell_threshold"],
            )
        )
        paths.append(self.plot_drawdown(fixed_result, label="Fixed Thresholds (V1)"))
        paths.append(self.plot_parameter_sweep_heatmap(sweep_results, rf))
        paths.append(self.plot_walk_forward(wf_results))
        paths.append(
            self.plot_term_structure_ratio(
                fixed_result,
                backwardation=ts_cfg["backwardation_ratio"],
                contango=ts_cfg["contango_ratio"],
            )
        )
        paths.append(self.plot_annual_returns(fixed_result, adaptive_result))
        if fixed_result.spy_equity is not None and fixed_result.sso_equity is not None:
            from rebalance.backtest.metrics import sso_vs_spy_annual_comparison

            comparison = sso_vs_spy_annual_comparison(
                fixed_result.spy_equity, fixed_result.sso_equity
            )
            paths.append(self.plot_sso_vs_spy_yearly(comparison))

        return paths
