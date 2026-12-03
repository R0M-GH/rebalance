"""Sweep fixed VIX thresholds and rank by return under drawdown cap."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rebalance.backtest.engine import BacktestEngine
from rebalance.backtest.metrics import annualized_return, max_drawdown, sharpe_ratio, total_return
from rebalance.config import load_config
from rebalance.data.fetcher import DataFetcher

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def _format_pct(v: float) -> str:
    return f"{v:.2%}"


def _build_rows(
    engine: BacktestEngine,
    data: pd.DataFrame,
    risk_free_rate: float,
    buy_min: int,
    buy_max: int,
    sell_min: int,
    sell_max: int,
    min_gap: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for buy in range(buy_min, buy_max + 1):
        for sell in range(sell_min, sell_max + 1):
            if sell <= buy + min_gap:
                continue
            result = engine.run(
                data,
                version="fixed",
                buy_threshold=float(buy),
                sell_threshold=float(sell),
            )
            eq = result.equity_curve
            dd, dd_days = max_drawdown(eq)
            rows.append(
                {
                    "buy_threshold": buy,
                    "sell_threshold": sell,
                    "total_return": total_return(eq),
                    "annualized_return": annualized_return(eq),
                    "sharpe": sharpe_ratio(eq, risk_free_rate),
                    "max_drawdown": dd,
                    "max_drawdown_duration_days": dd_days,
                    "num_trades": len(result.trades),
                }
            )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Find fixed thresholds maximizing return under drawdown cap."
    )
    parser.add_argument("--buy-min", type=int, default=10)
    parser.add_argument("--buy-max", type=int, default=30)
    parser.add_argument("--sell-min", type=int, default=20)
    parser.add_argument("--sell-max", type=int, default=45)
    parser.add_argument("--drawdown-cap", type=float, default=0.35)
    parser.add_argument("--near-sso-ratio", type=float, default=0.80)
    args = parser.parse_args()

    config = load_config()
    risk_free_rate = float(config["metrics"]["risk_free_rate"])
    min_gap = int(config["strategy_fixed"]["min_threshold_gap"])
    output_dir = Path(config["output"]["results_dir"])
    output_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Fetching aligned data")
    data = DataFetcher(config).fetch_all()
    engine = BacktestEngine(config)

    logger.info(
        "Running expanded sweep buy=%d..%d sell=%d..%d (min gap=%d)",
        args.buy_min,
        args.buy_max,
        args.sell_min,
        args.sell_max,
        min_gap,
    )
    rows = _build_rows(
        engine,
        data,
        risk_free_rate,
        args.buy_min,
        args.buy_max,
        args.sell_min,
        args.sell_max,
        min_gap,
    )
    if not rows:
        raise RuntimeError("No valid threshold combinations produced results.")

    sweep_df = pd.DataFrame(rows).sort_values("total_return", ascending=False)

    sso_equity = data["sso"] / data["sso"].iloc[0] * float(config["backtest"]["initial_capital"])
    sso_total_return = total_return(sso_equity)
    sso_max_dd, _ = max_drawdown(sso_equity)

    sweep_df["pct_of_sso_total_return"] = sweep_df["total_return"] / sso_total_return
    sweep_df["meets_drawdown_cap"] = sweep_df["max_drawdown"] >= -abs(args.drawdown_cap)

    capped_df = sweep_df[sweep_df["meets_drawdown_cap"]].sort_values(
        "total_return", ascending=False
    )

    all_path = output_dir / "threshold_sweep_risk_capped.csv"
    capped_path = output_dir / "threshold_sweep_dd35_candidates.csv"
    sweep_df.to_csv(all_path, index=False)
    capped_df.to_csv(capped_path, index=False)

    best_all = sweep_df.iloc[0]
    best_capped = capped_df.iloc[0] if not capped_df.empty else None
    near_sso_exists = (
        (capped_df["pct_of_sso_total_return"] >= args.near_sso_ratio).any()
        if not capped_df.empty
        else False
    )

    print("\n" + "=" * 100)
    print("RISK-CAPPED THRESHOLD SWEEP SUMMARY")
    print("=" * 100)
    print(
        f"SSO buy-and-hold: total return {_format_pct(sso_total_return)}, "
        f"max drawdown {_format_pct(sso_max_dd)}"
    )
    print(
        f"Best unconstrained: buy={int(best_all['buy_threshold'])}, "
        f"sell={int(best_all['sell_threshold'])}, "
        f"return {_format_pct(float(best_all['total_return']))}, "
        f"max DD {_format_pct(float(best_all['max_drawdown']))}, "
        f"Sharpe {float(best_all['sharpe']):.3f}"
    )

    if best_capped is None:
        print(
            f"No candidates satisfy max drawdown <= {_format_pct(abs(args.drawdown_cap))}."
        )
    else:
        print(
            f"Best under DD cap ({_format_pct(abs(args.drawdown_cap))}): "
            f"buy={int(best_capped['buy_threshold'])}, "
            f"sell={int(best_capped['sell_threshold'])}, "
            f"return {_format_pct(float(best_capped['total_return']))}, "
            f"max DD {_format_pct(float(best_capped['max_drawdown']))}, "
            f"Sharpe {float(best_capped['sharpe']):.3f}"
        )
        print(
            "Capped best as % of SSO total return: "
            f"{_format_pct(float(best_capped['pct_of_sso_total_return']))}"
        )
        print(
            "Any capped candidate reaches near-SSO threshold "
            f"({_format_pct(args.near_sso_ratio)} of SSO return): "
            f"{'yes' if near_sso_exists else 'no'}"
        )
        print("\nTop 5 capped candidates by total return:")
        show_cols = [
            "buy_threshold",
            "sell_threshold",
            "total_return",
            "annualized_return",
            "max_drawdown",
            "sharpe",
            "pct_of_sso_total_return",
        ]
        top5 = capped_df.loc[:, show_cols].head(5).copy()
        for col in [
            "total_return",
            "annualized_return",
            "max_drawdown",
            "pct_of_sso_total_return",
        ]:
            top5[col] = top5[col].map(_format_pct)
        top5["sharpe"] = top5["sharpe"].map(lambda x: f"{x:.3f}")
        print(top5.to_string(index=False))

    print("=" * 100)
    print(f"Saved: {all_path}")
    print(f"Saved: {capped_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        logger.exception("Risk-capped sweep failed: %s", exc)
        sys.exit(1)
