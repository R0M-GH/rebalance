"""Leveraged ETF regime-switching comparison (backtest-only research)."""

from __future__ import annotations

import logging
import sys
from itertools import product
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rebalance.backtest.metrics import annualized_return, max_drawdown, sharpe_ratio, total_return
from rebalance.config import load_config
from rebalance.strategy.leveraged_regime import (
    DEADBAND_GRID,
    INSTRUMENTS,
    LAG_GRID,
    OPTION_B_DEFAULTS,
    REALISTIC_FRICTION,
    SIZING_GRID,
    SimResult,
    assess_sharpe_degradation,
    build_instrument_panel,
    build_regime_targets,
    fetch_yfinance_ohlc,
    simulate_leveraged_execution,
    slice_equity_metrics,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def run_instrument_backtest(
    spec_name: str,
    config: dict[str, Any],
    friction: dict[str, Any],
) -> SimResult:
    """Run friction-aware backtest for one instrument."""
    spec = INSTRUMENTS[spec_name]
    panel, vol_label = build_instrument_panel(spec)
    targets = build_regime_targets(panel["gate"], panel["vol"], **{
        "downtrend_weight": OPTION_B_DEFAULTS["downtrend_weight"],
        "uptrend_normal": OPTION_B_DEFAULTS["uptrend_normal"],
        "vix_amplifier_max": OPTION_B_DEFAULTS["vix_amplifier_max"],
        "z_buy": OPTION_B_DEFAULTS["z_buy"],
        "z_sell": OPTION_B_DEFAULTS["z_sell"],
        "ma_window": OPTION_B_DEFAULTS["ma_window"],
        "zscore_window": OPTION_B_DEFAULTS["vix_zscore_window"],
    })
    return simulate_leveraged_execution(
        panel["etf_open"],
        panel["etf_close"],
        targets,
        panel["gate"],
        config,
        instrument=spec_name,
        execution_lag_days=int(friction["execution_lag_days"]),
        action_deadband=float(friction["action_deadband"]),
        sizing_step=friction.get("sizing_step"),
        extra_slippage_bps=float(friction.get("extra_slippage_bps", 0.0)),
        expense_ratio=spec.expense_ratio,
        vol_proxy_label=vol_label,
    )


def run_friction_grid(
    spec_name: str,
    config: dict[str, Any],
) -> pd.DataFrame:
    """Sweep execution frictions for one instrument."""
    rows: list[dict[str, Any]] = []
    for lag, deadband, step in product(LAG_GRID, DEADBAND_GRID, SIZING_GRID):
        res = run_instrument_backtest(
            spec_name,
            config,
            dict(
                execution_lag_days=lag,
                action_deadband=deadband,
                sizing_step=step,
            ),
        )
        rows.append(
            {
                "instrument": spec_name,
                "execution_lag_days": lag,
                "action_deadband": deadband,
                "sizing_step": step if step is not None else 0.0,
                "sizing_label": "continuous" if step is None else f"{step:.0%}",
                "total_return": res.total_return,
                "annualized_return": res.annualized_return,
                "sharpe": res.sharpe,
                "max_drawdown": res.max_drawdown,
                "num_trades": res.num_trades,
                "label": res.label,
            }
        )
    return pd.DataFrame(rows)


def run_walk_forward_for_instrument(
    spec_name: str,
    config: dict[str, Any],
    friction: dict[str, Any],
) -> pd.DataFrame:
    """Compute IS/OOS Sharpe for both walk-forward periods."""
    res = run_instrument_backtest(spec_name, config, friction)
    wf = config["walk_forward"]
    rf = float(config["metrics"]["risk_free_rate"])
    spec = INSTRUMENTS[spec_name]
    rows: list[dict[str, Any]] = []

    for period_name, period in wf.items():
        train_start = max(
            pd.Timestamp(period["train_start"]),
            pd.Timestamp(spec.inception),
        ).strftime("%Y-%m-%d")
        train_end = period["train_end"]
        test_start = period["test_start"]
        test_end = period.get("test_end")

        is_metrics = slice_equity_metrics(res.equity, train_start, train_end, rf)
        oos_metrics = slice_equity_metrics(res.equity, test_start, test_end, rf)
        assessment = assess_sharpe_degradation(
            is_metrics["sharpe"],
            oos_metrics["sharpe"],
            threshold=0.30,
        )

        rows.append(
            {
                "instrument": spec_name,
                "period": period_name,
                "train_start": train_start,
                "train_end": train_end,
                "test_start": test_start,
                "test_end": test_end or str(res.equity.index.max().date()),
                "is_sharpe": is_metrics["sharpe"],
                "oos_sharpe": oos_metrics["sharpe"],
                "is_annualized_return": is_metrics["annualized_return"],
                "oos_annualized_return": oos_metrics["annualized_return"],
                "oos_max_drawdown": oos_metrics.get("max_drawdown", float("nan")),
                "sharpe_degradation_pct": assessment["sharpe_degradation_pct"],
                "degradation_flagged": assessment["degradation_flagged"],
            }
        )
    return pd.DataFrame(rows)


def buy_hold_equity(close: pd.Series, capital: float) -> pd.Series:
    """Simple buy-and-hold equity curve."""
    aligned = close.dropna()
    return aligned / aligned.iloc[0] * capital


def print_decision_table(results: dict[str, SimResult], wf_df: pd.DataFrame) -> None:
    """Print per-instrument decision metrics under realistic friction."""
    print("\n=== Decision Table (1-day lag, 8% deadband, 25% sizing) ===")
    header = (
        f"{'Instrument':<8} {'Total':>9} {'Ann':>8} {'Sharpe':>8} "
        f"{'MaxDD':>9} {'DD Dur':>7} {'RegSw/Y':>8} {'AllocCh/Y':>10} "
        f"{'OOS P1':>8} {'OOS P2':>8} {'Flag':>6}"
    )
    print(header)
    print("-" * len(header))

    for name, res in results.items():
        wf_inst = wf_df[wf_df["instrument"] == name]
        p1 = wf_inst[wf_inst["period"] == "period_1"]["oos_sharpe"]
        p2 = wf_inst[wf_inst["period"] == "period_2"]["oos_sharpe"]
        oos_p1 = float(p1.iloc[0]) if not p1.empty else float("nan")
        oos_p2 = float(p2.iloc[0]) if not p2.empty else float("nan")
        flagged = wf_inst["degradation_flagged"].any()
        print(
            f"{name:<8} {res.total_return:>8.1%} {res.annualized_return:>7.1%} "
            f"{res.sharpe:>8.3f} {res.max_drawdown:>8.1%} {res.max_drawdown_duration:>7d} "
            f"{res.regime_switches_per_year:>8.2f} {res.allocation_changes_per_year:>10.2f} "
            f"{oos_p1:>8.3f} {oos_p2:>8.3f} {'YES' if flagged else 'no':>6}"
        )


def print_summary_ranking(
    results: dict[str, SimResult],
    wf_df: pd.DataFrame,
) -> None:
    """Answer whether any instrument beats SSO on friction-adjusted OOS Sharpe."""
    sso = results["SSO"]
    ranking_rows: list[dict[str, Any]] = []

    for name, res in results.items():
        wf_inst = wf_df[wf_df["instrument"] == name]
        oos_sharpes = wf_inst["oos_sharpe"].dropna()
        avg_oos = float(oos_sharpes.mean()) if not oos_sharpes.empty else float("nan")
        ranking_rows.append(
            {
                "instrument": name,
                "leverage": INSTRUMENTS[name].leverage_label,
                "friction_sharpe": res.sharpe,
                "avg_oos_sharpe": avg_oos,
                "max_drawdown": res.max_drawdown,
                "annualized_return": res.annualized_return,
            }
        )

    ranking = pd.DataFrame(ranking_rows).sort_values("avg_oos_sharpe", ascending=False)
    sso_avg_oos = ranking.loc[ranking["instrument"] == "SSO", "avg_oos_sharpe"].iloc[0]
    beaters = ranking[
        (ranking["instrument"] != "SSO") & (ranking["avg_oos_sharpe"] > sso_avg_oos)
    ]

    print("\n" + "=" * 84)
    print("SUMMARY — Regime-Switched Leveraged ETF Comparison")
    print("=" * 84)
    print(f"\nBaseline: SSO (2x S&P 500) — friction-adjusted Sharpe {sso.sharpe:.3f}, "
          f"avg OOS Sharpe {sso_avg_oos:.3f}, max DD {sso.max_drawdown:.1%}")

    if beaters.empty:
        print(
            "\nNo regime-switched leveraged ETF beats SSO on friction-adjusted "
            "out-of-sample Sharpe (avg of walk-forward periods 1 & 2)."
        )
    else:
        print(
            "\nInstruments beating SSO on friction-adjusted OOS Sharpe:"
        )
        for _, row in beaters.iterrows():
            dd_cost = abs(row["max_drawdown"]) - abs(sso.max_drawdown)
            print(
                f"  • {row['instrument']} ({row['leverage']}): "
                f"avg OOS Sharpe {row['avg_oos_sharpe']:.3f} vs SSO {sso_avg_oos:.3f} "
                f"(+{row['avg_oos_sharpe'] - sso_avg_oos:.3f}), "
                f"max DD {row['max_drawdown']:.1%} "
                f"({'+' if dd_cost > 0 else ''}{dd_cost:.1%} vs SSO)"
            )

    print("\nRank by friction-adjusted OOS Sharpe (avg walk-forward):")
    for rank, (_, row) in enumerate(ranking.iterrows(), start=1):
        print(
            f"  {rank}. {row['instrument']:<6} ({row['leverage']:<20}) "
            f"OOS Sharpe {row['avg_oos_sharpe']:.3f}  "
            f"full-sample Sharpe {row['friction_sharpe']:.3f}  "
            f"max DD {row['max_drawdown']:.1%}"
        )
    print("=" * 84)


def plot_efficient_frontier(results: dict[str, SimResult], out_path: Path) -> None:
    """Scatter: annualized return vs max drawdown, colored by Sharpe."""
    fig, ax = plt.subplots(figsize=(9, 6))
    sharpes = [r.sharpe for r in results.values()]
    norm = plt.Normalize(min(sharpes), max(sharpes))
    cmap = plt.cm.RdYlGn

    for name, res in results.items():
        spec = INSTRUMENTS[name]
        color = cmap(norm(res.sharpe))
        ax.scatter(
            res.annualized_return * 100,
            abs(res.max_drawdown) * 100,
            s=180,
            c=[color],
            edgecolors="black",
            linewidths=0.8,
            zorder=3,
        )
        ax.annotate(
            f"{name}\n({spec.leverage_label})",
            (res.annualized_return * 100, abs(res.max_drawdown) * 100),
            textcoords="offset points",
            xytext=(8, 6),
            fontsize=9,
        )

    sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
    sm.set_array([])
    cbar = fig.colorbar(sm, ax=ax)
    cbar.set_label("Friction-adjusted Sharpe")

    ax.set_xlabel("Annualized Return (%)")
    ax.set_ylabel("Max Drawdown (%)")
    ax.set_title("Leveraged Regime Strategies — Efficient Frontier\n"
                 "(1-day lag, 8% deadband, 25% sizing)")
    ax.grid(alpha=0.25)
    plt.tight_layout()
    plt.savefig(out_path, dpi=160)
    plt.close()


def plot_equity_curves(
    results: dict[str, SimResult],
    config: dict[str, Any],
    out_path: Path,
) -> None:
    """Log-scale equity curves vs SPY and QQQM buy-hold."""
    capital = float(config["backtest"]["initial_capital"])
    start = min(r.equity.index.min() for r in results.values()).strftime("%Y-%m-%d")

    spy = fetch_yfinance_ohlc("SPY", start=start)["Close"]
    qqqm = fetch_yfinance_ohlc("QQQM", start=start)["Close"]
    spy_eq = buy_hold_equity(spy, capital)
    qqqm_eq = buy_hold_equity(qqqm, capital)

    fig, ax = plt.subplots(figsize=(12, 6))
    for name, res in results.items():
        ax.plot(res.equity.index, res.equity, label=f"{name} regime", linewidth=1.8)

    common_idx = results["SSO"].equity.index
    ax.plot(common_idx, spy_eq.reindex(common_idx), label="SPY buy-hold", linestyle="--", alpha=0.8)
    ax.plot(common_idx, qqqm_eq.reindex(common_idx), label="QQQM buy-hold", linestyle="--", alpha=0.8)

    ax.set_yscale("log")
    ax.set_ylabel("Portfolio Value ($)")
    ax.set_title("Regime-Switched Leveraged ETFs vs Benchmarks (log scale)")
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(alpha=0.25, which="both")
    plt.tight_layout()
    plt.savefig(out_path, dpi=160)
    plt.close()


def plot_sharpe_lag_sensitivity(
    lag_results: dict[str, dict[int, float]],
    out_path: Path,
) -> None:
    """Bar chart: Sharpe under ideal (lag=0) vs 1-day vs 2-day lag."""
    instruments = list(lag_results.keys())
    lags = [0, 1, 2]
    x = np.arange(len(instruments))
    width = 0.25

    fig, ax = plt.subplots(figsize=(10, 5))
    colors = ["#2ecc71", "#f39c12", "#e74c3c"]
    for i, lag in enumerate(lags):
        vals = [lag_results[inst].get(lag, 0.0) for inst in instruments]
        ax.bar(x + i * width, vals, width, label=f"lag={lag}d", color=colors[i], alpha=0.85)

    ax.set_xticks(x + width)
    ax.set_xticklabels(instruments)
    ax.set_ylabel("Friction-adjusted Sharpe")
    ax.set_title("Sharpe Sensitivity to Execution Lag\n(8% deadband, 25% sizing)")
    ax.legend()
    ax.grid(alpha=0.25, axis="y")
    plt.tight_layout()
    plt.savefig(out_path, dpi=160)
    plt.close()


def plot_drawdown_2019_2022(
    results: dict[str, SimResult],
    out_path: Path,
) -> None:
    """Drawdown comparison across instruments for 2019–2022 OOS period."""
    fig, ax = plt.subplots(figsize=(12, 5))
    period_start = "2019-01-01"
    period_end = "2022-12-31"

    for name, res in results.items():
        dd = res.drawdown_series.loc[period_start:period_end]
        if not dd.empty:
            ax.plot(dd.index, dd * 100, label=name, linewidth=1.5)

    ax.set_ylabel("Drawdown (%)")
    ax.set_title("2019–2022 Drawdown Comparison (Walk-Forward Period 1 OOS)")
    ax.legend()
    ax.grid(alpha=0.25)
    plt.tight_layout()
    plt.savefig(out_path, dpi=160)
    plt.close()


def main() -> None:
    config = load_config()
    out_results = Path(config["output"]["results_dir"])
    out_charts = Path(config["output"]["charts_dir"])
    out_results.mkdir(parents=True, exist_ok=True)
    out_charts.mkdir(parents=True, exist_ok=True)

    print("\n=== Leveraged ETF Regime-Switching Research (backtest only) ===")
    print("Validated Option B params:", OPTION_B_DEFAULTS)
    print("Realistic friction profile:", REALISTIC_FRICTION)
    print("\nInstrument inception dates:")
    for name, spec in INSTRUMENTS.items():
        print(f"  {name}: {spec.inception} ({spec.leverage_label}, gate={spec.gate_ticker})")

    realistic_results: dict[str, SimResult] = {}
    wf_frames: list[pd.DataFrame] = []
    grid_frames: list[pd.DataFrame] = []
    lag_sharpes: dict[str, dict[int, float]] = {}

    for name in INSTRUMENTS:
        logger.info("Running backtests for %s", name)
        realistic_results[name] = run_instrument_backtest(name, config, REALISTIC_FRICTION)
        wf_frames.append(run_walk_forward_for_instrument(name, config, REALISTIC_FRICTION))
        grid_frames.append(run_friction_grid(name, config))

        lag_sharpes[name] = {}
        for lag in LAG_GRID:
            res = run_instrument_backtest(
                name,
                config,
                dict(
                    execution_lag_days=lag,
                    action_deadband=REALISTIC_FRICTION["action_deadband"],
                    sizing_step=REALISTIC_FRICTION["sizing_step"],
                    extra_slippage_bps=REALISTIC_FRICTION["extra_slippage_bps"],
                ),
            )
            lag_sharpes[name][lag] = res.sharpe

    wf_df = pd.concat(wf_frames, ignore_index=True)
    grid_df = pd.concat(grid_frames, ignore_index=True)

    decision_rows: list[dict[str, Any]] = []
    for name, res in realistic_results.items():
        wf_inst = wf_df[wf_df["instrument"] == name]
        row = {
            "instrument": name,
            "leverage": INSTRUMENTS[name].leverage_label,
            "inception": INSTRUMENTS[name].inception,
            "vol_proxy": res.vol_proxy_label,
            "data_start": str(res.equity.index.min().date()),
            "data_end": str(res.equity.index.max().date()),
            "total_return": res.total_return,
            "annualized_return": res.annualized_return,
            "friction_adjusted_sharpe": res.sharpe,
            "max_drawdown": res.max_drawdown,
            "max_drawdown_duration_days": res.max_drawdown_duration,
            "regime_switches_per_year": res.regime_switches_per_year,
            "allocation_changes_per_year": res.allocation_changes_per_year,
            "num_trades": res.num_trades,
        }
        for period in ("period_1", "period_2"):
            p = wf_inst[wf_inst["period"] == period]
            if not p.empty:
                row[f"oos_sharpe_{period}"] = p["oos_sharpe"].iloc[0]
                row[f"is_sharpe_{period}"] = p["is_sharpe"].iloc[0]
                row[f"degradation_flagged_{period}"] = p["degradation_flagged"].iloc[0]
        decision_rows.append(row)

    decision_df = pd.DataFrame(decision_rows)
    decision_path = out_results / "leveraged_regime_decision_table.csv"
    wf_path = out_results / "leveraged_regime_walk_forward.csv"
    grid_path = out_results / "leveraged_regime_friction_grid.csv"
    decision_df.to_csv(decision_path, index=False)
    wf_df.to_csv(wf_path, index=False)
    grid_df.to_csv(grid_path, index=False)

    print_decision_table(realistic_results, wf_df)

    print("\n--- Walk-forward IS vs OOS Sharpe ---")
    for _, row in wf_df.iterrows():
        flag = " *** DEGRADATION >30%" if row["degradation_flagged"] else ""
        print(
            f"{row['instrument']} {row['period']}: "
            f"IS {row['is_sharpe']:.3f} → OOS {row['oos_sharpe']:.3f} "
            f"(degradation {row['sharpe_degradation_pct']:.0%}){flag}"
        )

    print_summary_ranking(realistic_results, wf_df)

    plot_efficient_frontier(realistic_results, out_charts / "15_leveraged_regime_efficient_frontier.png")
    plot_equity_curves(realistic_results, config, out_charts / "16_leveraged_regime_equity_curves.png")
    plot_sharpe_lag_sensitivity(lag_sharpes, out_charts / "17_leveraged_regime_sharpe_lag_sensitivity.png")
    plot_drawdown_2019_2022(realistic_results, out_charts / "18_leveraged_regime_drawdown_2019_2022.png")

    print(f"\nSaved: {decision_path}")
    print(f"Saved: {wf_path}")
    print(f"Saved: {grid_path}")
    print(f"Saved charts to {out_charts}/15-18_leveraged_regime_*.png")


if __name__ == "__main__":
    main()
