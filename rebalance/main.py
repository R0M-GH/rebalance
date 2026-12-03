"""Main entry point for Rebalance backtesting."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

import pandas as pd

from rebalance.backtest.engine import BacktestEngine, BacktestResult
from rebalance.backtest.metrics import (
    assess_overfitting,
    compute_all_metrics,
    find_best_sharpe_params,
    metrics_to_dataframe,
    print_sso_vs_spy_report,
    sharpe_ratio,
    sso_vs_spy_annual_comparison,
)
from rebalance.backtest.visualizations import ChartGenerator
from rebalance.config import load_config
from rebalance.data.fetcher import DataFetcher

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)


def setup_output_dirs(config: dict[str, Any]) -> dict[str, Path]:
    """
    Create output directories from config.

    Args:
        config: Application configuration.

    Returns:
        Dict of output directory paths.
    """
    dirs = {
        "charts": Path(config["output"]["charts_dir"]),
        "results": Path(config["output"]["results_dir"]),
        "logs": Path(config["output"]["log_dir"]),
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def run_walk_forward(
    engine: BacktestEngine,
    data: pd.DataFrame,
    config: dict[str, Any],
    risk_free_rate: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Run walk-forward validation for both configured periods.

    Args:
        engine: Backtest engine instance.
        data: Full aligned market data.
        config: Application config.
        risk_free_rate: Annual risk-free rate.

    Returns:
        Tuple of (walk-forward result dicts, overfitting assessments).
    """
    wf_cfg = config["walk_forward"]
    wf_results: list[dict[str, Any]] = []
    overfit_assessments: list[dict[str, Any]] = []

    for period_name, period in wf_cfg.items():
        train_start = period["train_start"]
        train_end = period["train_end"]
        test_start = period["test_start"]
        test_end = period.get("test_end")

        logger.info(
            "Walk-forward %s: train %s–%s, test %s–%s",
            period_name,
            train_start,
            train_end,
            test_start,
            test_end or "present",
        )

        sweep = engine.parameter_sweep(data, start=train_start, end=train_end)
        if not sweep:
            logger.warning("No sweep results for %s", period_name)
            continue

        best_params, best_train_sharpe = find_best_sharpe_params(sweep, risk_free_rate)
        all_train_sharpes = [
            sharpe_ratio(r.equity_curve, risk_free_rate) for r in sweep.values()
        ]

        test_result = engine.run(
            data,
            version="fixed",
            buy_threshold=float(best_params[0]),
            sell_threshold=float(best_params[1]),
            start=test_start,
            end=test_end,
        )
        test_sharpe = sharpe_ratio(test_result.equity_curve, risk_free_rate)

        overfit = assess_overfitting(
            best_params, test_sharpe, best_train_sharpe, all_train_sharpes
        )

        wf_results.append(
            {
                "period_label": f"{period_name}: Test {test_start}–{test_end or 'present'}",
                "period_name": period_name,
                "train_params": best_params,
                "train_sharpe": best_train_sharpe,
                "test_sharpe": test_sharpe,
                "test_result": test_result,
                "overfit_assessment": overfit,
            }
        )
        overfit_assessments.append(overfit)

    return wf_results, overfit_assessments


def print_metrics_table(metrics_df: pd.DataFrame) -> None:
    """Print formatted metrics table to stdout."""
    pd.set_option("display.max_columns", None)
    pd.set_option("display.width", 200)
    print("\n" + "=" * 100)
    print("PERFORMANCE METRICS COMPARISON")
    print("=" * 100)
    print(metrics_df.to_string(index=False))
    print("=" * 100 + "\n")


def print_walk_forward_report(
    wf_results: list[dict[str, Any]],
    overfit_assessments: list[dict[str, Any]],
) -> None:
    """Print walk-forward validation and overfitting report."""
    print("\n" + "=" * 100)
    print("WALK-FORWARD VALIDATION REPORT")
    print("=" * 100)

    params_list = [wf["train_params"] for wf in wf_results]
    if len(params_list) == 2 and params_list[0] == params_list[1]:
        print("✓ Optimal thresholds STABLE across both walk-forward periods")
        print(f"  Stable params: buy={params_list[0][0]}, sell={params_list[0][1]}")
    elif len(params_list) >= 2:
        print("⚠ Optimal thresholds DIFFER across walk-forward periods:")
        for wf in wf_results:
            p = wf["train_params"]
            print(f"  {wf['period_name']}: buy={p[0]}, sell={p[1]} (IS Sharpe={wf['train_sharpe']:.3f})")

    print()
    for wf, overfit in zip(wf_results, overfit_assessments):
        print(f"--- {wf['period_label']} ---")
        print(f"  Train params: buy={wf['train_params'][0]}, sell={wf['train_params'][1]}")
        print(f"  In-sample Sharpe:  {wf['train_sharpe']:.3f}")
        print(f"  Out-of-sample Sharpe: {wf['test_sharpe']:.3f}")
        print(f"  Sharpe degradation: {overfit['sharpe_degradation']:.3f} ({overfit['sharpe_degradation_pct']:.1%})")
        if overfit["overfit_flags"]:
            print("  Overfit flags:")
            for flag in overfit["overfit_flags"]:
                print(f"    • {flag}")
        if overfit["likely_overfit"]:
            print("  ⚠ LIKELY OVERFIT — exercise caution with fixed thresholds")
        else:
            print("  ✓ No strong overfitting signals detected")
        print()

    print("=" * 100 + "\n")


def run_backtest_pipeline(config_path: Path | str | None = None) -> dict[str, Any]:
    """
    Execute full Phase 1 backtesting pipeline.

    Args:
        config_path: Optional path to config YAML.

    Returns:
        Dict containing all results, metrics, and output paths.
    """
    config = load_config(config_path)
    output_dirs = setup_output_dirs(config)
    risk_free_rate = config["metrics"]["risk_free_rate"]

    # Fetch data
    fetcher = DataFetcher(config)
    data = fetcher.fetch_all()
    logger.info("Loaded %d trading days of data", len(data))

    engine = BacktestEngine(config)
    fixed_cfg = config["strategy_fixed"]

    # Full-period backtests — both versions
    logger.info("Running full-period backtest — Fixed thresholds (V1)")
    fixed_result = engine.run(
        data,
        version="fixed",
        buy_threshold=float(fixed_cfg["default_buy_threshold"]),
        sell_threshold=float(fixed_cfg["default_sell_threshold"]),
    )

    logger.info("Running full-period backtest — Adaptive z-score (V2)")
    adaptive_result = engine.run(data, version="adaptive")

    # SPY and SSO benchmarks as pseudo-results for metrics table
    spy_result = BacktestResult(
        equity_curve=fixed_result.spy_equity,
        positions=pd.Series(1.0, index=fixed_result.spy_equity.index),
        target_positions=pd.Series(1.0, index=fixed_result.spy_equity.index),
        trades=pd.DataFrame(),
        regime_switches=pd.DataFrame(),
        spy_equity=fixed_result.spy_equity,
        sso_equity=fixed_result.sso_equity,
        params={"version": "benchmark"},
        version="fixed",
    )
    sso_result = BacktestResult(
        equity_curve=fixed_result.sso_equity,
        positions=pd.Series(1.0, index=fixed_result.sso_equity.index),
        target_positions=pd.Series(1.0, index=fixed_result.sso_equity.index),
        trades=pd.DataFrame(),
        regime_switches=pd.DataFrame(),
        spy_equity=fixed_result.spy_equity,
        sso_equity=fixed_result.sso_equity,
        params={"version": "benchmark"},
        version="fixed",
    )

    # Performance metrics
    metrics_list = [
        compute_all_metrics(fixed_result, "Fixed Thresholds (V1)", risk_free_rate),
        compute_all_metrics(adaptive_result, "Adaptive Z-Score (V2)", risk_free_rate),
        compute_all_metrics(spy_result, "SPY Buy & Hold", risk_free_rate),
        compute_all_metrics(sso_result, "SSO Buy & Hold", risk_free_rate),
    ]
    metrics_df = metrics_to_dataframe(metrics_list)
    print_metrics_table(metrics_df)

    # SSO vs SPY year-by-year
    sso_spy_comparison = sso_vs_spy_annual_comparison(
        fixed_result.spy_equity, fixed_result.sso_equity
    )
    print_sso_vs_spy_report(sso_spy_comparison)

    # Parameter sweep (full history for heatmap)
    logger.info("Running parameter sweep on fixed thresholds")
    sweep_results = engine.parameter_sweep(data)
    best_params, best_sharpe = find_best_sharpe_params(sweep_results, risk_free_rate)
    logger.info(
        "Best sweep params: buy=%d, sell=%d (Sharpe=%.3f)",
        best_params[0],
        best_params[1],
        best_sharpe,
    )

    # Walk-forward validation
    wf_results, overfit_assessments = run_walk_forward(
        engine, data, config, risk_free_rate
    )
    print_walk_forward_report(wf_results, overfit_assessments)

    # Generate charts
    logger.info("Generating visualizations")
    chart_gen = ChartGenerator(output_dirs["charts"])
    chart_paths = chart_gen.generate_all(
        fixed_result, adaptive_result, sweep_results, wf_results, config
    )

    # Save results
    metrics_df.to_csv(output_dirs["results"] / "performance_metrics.csv", index=False)

    sweep_summary = []
    for (buy, sell), result in sweep_results.items():
        sweep_summary.append(
            {
                "buy_threshold": buy,
                "sell_threshold": sell,
                "sharpe": sharpe_ratio(result.equity_curve, risk_free_rate),
                "total_return": result.equity_curve.iloc[-1] / result.equity_curve.iloc[0] - 1,
            }
        )
    pd.DataFrame(sweep_summary).to_csv(
        output_dirs["results"] / "parameter_sweep.csv", index=False
    )

    fixed_result.equity_curve.to_csv(output_dirs["results"] / "equity_fixed.csv")
    adaptive_result.equity_curve.to_csv(output_dirs["results"] / "equity_adaptive.csv")
    sso_spy_comparison.to_csv(output_dirs["results"] / "sso_vs_spy_yearly.csv")

    logger.info("Backtest complete. Charts saved to %s", output_dirs["charts"])

    return {
        "fixed_result": fixed_result,
        "adaptive_result": adaptive_result,
        "metrics_df": metrics_df,
        "sso_spy_comparison": sso_spy_comparison,
        "sweep_results": sweep_results,
        "wf_results": wf_results,
        "overfit_assessments": overfit_assessments,
        "chart_paths": chart_paths,
        "best_sweep_params": best_params,
    }


def main() -> None:
    """CLI entry point."""
    try:
        run_backtest_pipeline()
    except Exception as exc:
        logger.exception("Backtest pipeline failed: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
