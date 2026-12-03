"""Generate SSO vs SPY year-by-year chart only."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from rebalance.backtest.metrics import sso_vs_spy_annual_comparison
from rebalance.backtest.visualizations import ChartGenerator
from rebalance.config import load_config


def main() -> None:
    """Build chart from cached equity data or CSV."""
    config = load_config()
    charts_dir = Path(config["output"]["charts_dir"])
    results_csv = Path(config["output"]["results_dir"]) / "sso_vs_spy_yearly.csv"

    if results_csv.exists():
        comparison = pd.read_csv(results_csv, index_col="year")
    else:
        spy = pd.read_csv("output/results/equity_fixed.csv", index_col=0, parse_dates=True).squeeze()
        # Re-run minimal if needed
        raise FileNotFoundError("Run python -m rebalance.main first, or ensure CSV exists.")

    gen = ChartGenerator(charts_dir)
    path = gen.plot_sso_vs_spy_yearly(comparison)
    print(f"Chart saved: {path}")


if __name__ == "__main__":
    main()
