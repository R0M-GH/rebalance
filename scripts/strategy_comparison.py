"""Compare VIX-only vs combined strategies with threshold sweeps."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

import pandas as pd

from rebalance.backtest.metrics import (
    annualized_return,
    compute_all_metrics,
    max_drawdown,
    sharpe_ratio,
    total_return,
)
from rebalance.backtest.multi_asset_engine import MultiAssetEngine
from rebalance.config import load_config
from rebalance.data.fetcher import DataFetcher

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def _row(label: str, result, rf: float) -> dict[str, Any]:
    """Build summary row from MultiAssetResult."""
    eq = result.equity_curve
    max_dd, _ = max_drawdown(eq)
    return {
        "strategy": label,
        "total_return": total_return(eq),
        "annualized_return": annualized_return(eq),
        "sharpe": sharpe_ratio(eq, rf),
        "max_drawdown": max_dd,
        "trades": len(result.trades),
        "params": str(result.params),
    }


def _best_fixed(sweep, rf: float) -> tuple[tuple[int, int], MultiAssetResult, float]:
    best_p, best_r, best_s = (0, 0), None, float("-inf")
    for p, r in sweep.items():
        s = sharpe_ratio(r.equity_curve, rf)
        if s > best_s:
            best_s, best_p, best_r = s, p, r
    assert best_r is not None
    return best_p, best_r, best_s


def _best_adaptive(sweep, rf: float) -> tuple[tuple[float, float], MultiAssetResult, float]:
    best_p, best_r, best_s = (0.0, 0.0), None, float("-inf")
    for p, r in sweep.items():
        s = sharpe_ratio(r.equity_curve, rf)
        if s > best_s:
            best_s, best_p, best_r = s, p, r
    assert best_r is not None
    return best_p, best_r, best_s


def print_table(rows: list[dict[str, Any]]) -> None:
    """Print formatted comparison table."""
    print("\n" + "=" * 110)
    print("STRATEGY COMPARISON — VIX THRESHOLDS + DEFENSIVE SIGNALS")
    print("=" * 110)
    print(
        f"{'Strategy':<42} {'Total Ret':>10} {'Ann Ret':>9} {'Sharpe':>8} "
        f"{'Max DD':>9} {'Trades':>7}"
    )
    print("-" * 110)
    for r in rows:
        print(
            f"{r['strategy']:<42} "
            f"{r['total_return']:>9.1%} "
            f"{r['annualized_return']:>8.1%} "
            f"{r['sharpe']:>8.3f} "
            f"{r['max_drawdown']:>8.1%} "
            f"{r['trades']:>7d}"
        )
        if "params" in r and r["params"]:
            print(f"  └─ {r['params']}")
    print("=" * 110)


def print_bad_years(label: str, result, comparison_csv: Path) -> None:
    """Print performance in SSO bad years."""
    eq = result.equity_curve
    comp = pd.read_csv(comparison_csv, index_col="year")
    bad = comp[~comp["sso_beat_spy"]].index.tolist()
    print(f"\n  {label} in SSO-losing years:")
    for y in bad:
        yr = eq[eq.index.year == y]
        if len(yr) >= 2:
            ret = yr.iloc[-1] / yr.iloc[0] - 1
            spy = comp.loc[y, "spy_return"]
            sso = comp.loc[y, "sso_return"]
            print(f"    {y}: Strategy {ret:+.1%}  |  SPY {spy:+.1%}  |  SSO {sso:+.1%}")


def main() -> None:
    """Run full strategy comparison with sweeps."""
    config = load_config()
    rf = config["metrics"]["risk_free_rate"]
    data = DataFetcher(config).fetch_all()
    engine = MultiAssetEngine(config)
    rows: list[dict[str, Any]] = []

    fixed = config["strategy_fixed"]
    adaptive = config["strategy_adaptive"]
    capital = config["backtest"]["initial_capital"]

    spy_eq = data["spy"] / data["spy"].iloc[0] * capital
    sso_eq = data["sso"] / data["sso"].iloc[0] * capital

    rows.append({
        "strategy": "SPY Buy & Hold",
        "total_return": total_return(spy_eq),
        "annualized_return": annualized_return(spy_eq),
        "sharpe": sharpe_ratio(spy_eq, rf),
        "max_drawdown": max_drawdown(spy_eq)[0],
        "trades": 0,
        "params": "",
    })
    rows.append({
        "strategy": "SSO Buy & Hold",
        "total_return": total_return(sso_eq),
        "annualized_return": annualized_return(sso_eq),
        "sharpe": sharpe_ratio(sso_eq, rf),
        "max_drawdown": max_drawdown(sso_eq)[0],
        "trades": 0,
        "params": "",
    })

    # 1. VIX-only default thresholds
    vix_default = engine.run(
        data, mode="vix_only", version="fixed",
        buy_threshold=fixed["default_buy_threshold"],
        sell_threshold=fixed["default_sell_threshold"],
    )
    rows.append(_row(
        f"VIX-only fixed (default {fixed['default_buy_threshold']}/{fixed['default_sell_threshold']})",
        vix_default, rf,
    ))

    # 2. VIX-only best fixed sweep
    logger.info("Sweeping fixed VIX thresholds (vix_only)...")
    fixed_sweep = engine.sweep_fixed(data, mode="vix_only")
    best_fp, best_fr, best_fs = _best_fixed(fixed_sweep, rf)
    rows.append(_row(
        f"VIX-only fixed (best sweep buy={best_fp[0]}/sell={best_fp[1]}, Sharpe={best_fs:.3f})",
        best_fr, rf,
    ))

    # 3. VIX-only default adaptive
    vix_adapt = engine.run(data, mode="vix_only", version="adaptive")
    rows.append(_row(
        f"VIX-only adaptive (default z {adaptive['zscore_buy_threshold']}/{adaptive['zscore_sell_threshold']})",
        vix_adapt, rf,
    ))

    # 4. VIX-only best adaptive sweep
    logger.info("Sweeping adaptive z-score thresholds (vix_only)...")
    adapt_sweep = engine.sweep_adaptive(data, mode="vix_only")
    best_ap, best_ar, best_as = _best_adaptive(adapt_sweep, rf)
    rows.append(_row(
        f"VIX-only adaptive (best z {best_ap[0]}/{best_ap[1]}, Sharpe={best_as:.3f})",
        best_ar, rf,
    ))

    # 5. Combined default fixed
    comb_default = engine.run(
        data, mode="combined", version="fixed",
        buy_threshold=fixed["default_buy_threshold"],
        sell_threshold=fixed["default_sell_threshold"],
    )
    rows.append(_row(
        f"Combined+defensive fixed (default {fixed['default_buy_threshold']}/{fixed['default_sell_threshold']})",
        comb_default, rf,
    ))

    # 6. Combined best fixed sweep
    logger.info("Sweeping fixed thresholds (combined)...")
    comb_fixed_sweep = engine.sweep_fixed(data, mode="combined")
    cb_fp, cb_fr, cb_fs = _best_fixed(comb_fixed_sweep, rf)
    rows.append(_row(
        f"Combined+defensive fixed (best buy={cb_fp[0]}/sell={cb_fp[1]}, Sharpe={cb_fs:.3f})",
        cb_fr, rf,
    ))

    # 7. Combined best adaptive sweep
    logger.info("Sweeping adaptive thresholds (combined)...")
    comb_adapt_sweep = engine.sweep_adaptive(data, mode="combined")
    cb_ap, cb_ar, cb_as = _best_adaptive(comb_adapt_sweep, rf)
    rows.append(_row(
        f"Combined+defensive adaptive (best z {cb_ap[0]}/{cb_ap[1]}, Sharpe={cb_as:.3f})",
        cb_ar, rf,
    ))

    print_table(rows)

    comp_csv = Path(config["output"]["results_dir"]) / "sso_vs_spy_yearly.csv"
    print("\n" + "─" * 60)
    print("PERFORMANCE IN SSO BAD YEARS (2011, 2015, 2018, 2022)")
    print("─" * 60)
    for label, res in [
        ("VIX default", vix_default),
        (f"VIX best fixed {best_fp}", best_fr),
        (f"VIX best adaptive {best_ap}", best_ar),
        (f"Combined best fixed {cb_fp}", cb_fr),
        (f"Combined best adaptive {cb_ap}", cb_ar),
    ]:
        print_bad_years(label, res, comp_csv)

    # Save sweep top 10
    out = Path(config["output"]["results_dir"])
    out.mkdir(parents=True, exist_ok=True)

    fixed_rows = [
        {"buy": p[0], "sell": p[1], "sharpe": sharpe_ratio(r.equity_curve, rf),
         "total_return": total_return(r.equity_curve), "mode": "vix_only"}
        for p, r in fixed_sweep.items()
    ]
    pd.DataFrame(fixed_rows).sort_values("sharpe", ascending=False).head(15).to_csv(
        out / "fixed_threshold_sweep_vix_only.csv", index=False
    )

    adapt_rows = [
        {"buy_z": p[0], "sell_z": p[1], "sharpe": sharpe_ratio(r.equity_curve, rf),
         "total_return": total_return(r.equity_curve), "mode": "vix_only"}
        for p, r in adapt_sweep.items()
    ]
    pd.DataFrame(adapt_rows).sort_values("sharpe", ascending=False).head(15).to_csv(
        out / "adaptive_threshold_sweep_vix_only.csv", index=False
    )

    print(f"\nTop sweep results saved to {out}/")
    logger.info("Comparison complete")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        logger.exception("Comparison failed: %s", exc)
        sys.exit(1)
