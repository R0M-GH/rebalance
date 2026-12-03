"""Backtest Option B under realistic notify-and-manual-execute frictions."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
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
from rebalance.data.fetcher import DataFetcher
from scripts.inverted_logic_frontier_sweep import build_targets

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

OPTION_B = dict(
    downtrend_weight=0.30,
    uptrend_normal=0.85,
    vix_amplifier_max=1.35,
    z_buy=-0.5,
    z_sell=1.0,
    ma_window=200,
    zscore_window=252,
)

# Daily bars: same-hour execution (email ~9:35am, trade by ~10:30am) ≈ lag=0.
# 1-day lag models "see it tomorrow" — not the intended manual workflow.
LAG_GRID = (0, 1, 2)
DEADBAND_GRID = (0.0, 0.05, 0.08, 0.10)
SIZING_GRID: tuple[float | None, ...] = (None, 0.25, 0.20, 0.10)
REALISTIC_STRICT = dict(
    execution_lag_days=0,
    action_deadband=0.08,
    sizing_step=0.25,
    extra_slippage_bps=10.0,
)
REALISTIC = dict(
    execution_lag_days=0,
    action_deadband=0.05,
    sizing_step=0.10,
    extra_slippage_bps=10.0,
)


@dataclass
class SimResult:
    execution_lag_days: int
    action_deadband: float
    sizing_step: float | None
    total_return: float
    annualized_return: float
    sharpe: float
    max_drawdown: float
    num_trades: int
    equity: pd.Series
    trade_dates: list[pd.Timestamp]

    @property
    def friction_count(self) -> int:
        n = 0
        if self.execution_lag_days > 0:
            n += 1
        if self.action_deadband > 0:
            n += 1
        if self.sizing_step is not None:
            n += 1
        return n

    @property
    def label(self) -> str:
        step = "cont" if self.sizing_step is None else f"{self.sizing_step:.0%}"
        return (
            f"lag={self.execution_lag_days}d "
            f"db={self.action_deadband:.0%} "
            f"step={step}"
        )


def round_target_weight(target: float, step: float | None) -> float:
    """Round target to nearest sizing increment in [0, 1]."""
    if pd.isna(target):
        return float("nan")
    if step is None or step <= 0:
        return float(np.clip(target, 0.0, 1.0))
    rounded = round(target / step) * step
    return float(np.clip(rounded, 0.0, 1.0))


def build_option_b_targets(data: pd.DataFrame) -> pd.Series:
    """Validated Option B target weights."""
    return build_targets(
        data=data,
        zscore_window=OPTION_B["zscore_window"],
        z_buy=OPTION_B["z_buy"],
        z_sell=OPTION_B["z_sell"],
        downtrend_weight=OPTION_B["downtrend_weight"],
        uptrend_normal=OPTION_B["uptrend_normal"],
        vix_amplifier_max=OPTION_B["vix_amplifier_max"],
        ma_window=OPTION_B["ma_window"],
    )


def simulate_realistic_execution(
    data: pd.DataFrame,
    targets: pd.Series,
    config: dict[str, Any],
    execution_lag_days: int = 0,
    action_deadband: float = 0.0,
    sizing_step: float | None = None,
    extra_slippage_bps: float = 0.0,
) -> SimResult:
    """
    Simulate SSO/cash with realistic execution frictions.

    On daily bars, execution_lag_days=0 matches same-day manual execution
    (e.g. signal email at 9:35am, trade within ~1 hour). Use lag>=1 only
    to model next-day-or-later discipline. extra_slippage_bps adds a manual
    fill penalty on top of configured transaction_cost_pct.
    """
    bt = config["backtest"]
    initial_capital = float(bt["initial_capital"])
    tx_cost = float(bt["transaction_cost_pct"]) + extra_slippage_bps / 10_000.0
    min_hold = int(bt["min_holding_days"])

    df = data.loc[targets.index].copy()
    aligned = targets.reindex(df.index)

    rounded = aligned.apply(lambda w: round_target_weight(float(w), sizing_step))
    signal = rounded.shift(execution_lag_days)

    prices = df["sso"].astype(float).values
    dates = df.index
    n = len(df)

    cash = initial_capital
    shares = 0.0
    current_alloc = 0.0
    days_since_trade = min_hold

    equity: list[float] = []
    trade_count = 0
    trade_dates: list[pd.Timestamp] = []

    for i in range(n):
        price = prices[i]
        raw_signal = signal.iloc[i]
        signal_target = 0.0 if pd.isna(raw_signal) else float(raw_signal)

        portfolio_value = cash + shares * price
        can_trade = days_since_trade >= min_hold

        if can_trade and abs(signal_target - current_alloc) > action_deadband:
            target_value = portfolio_value * signal_target
            current_value = shares * price
            trade_value = target_value - current_value

            if abs(trade_value) > 1e-6:
                cost = abs(trade_value) * tx_cost
                if trade_value > 0:
                    affordable = trade_value - cost
                    if affordable > 0:
                        shares += affordable / price
                        cash -= trade_value
                else:
                    sell_shares = min(shares, abs(trade_value) / price)
                    shares -= sell_shares
                    cash += sell_shares * price - cost

                trade_count += 1
                trade_dates.append(pd.Timestamp(dates[i]))
                days_since_trade = 0
                current_alloc = signal_target

        portfolio_value = cash + shares * price
        current_alloc = (shares * price) / portfolio_value if portfolio_value > 0 else 0.0
        equity.append(portfolio_value)
        days_since_trade += 1

    eq = pd.Series(equity, index=dates, name="equity")
    rf = float(config["metrics"]["risk_free_rate"])
    dd, _ = max_drawdown(eq)
    return SimResult(
        execution_lag_days=execution_lag_days,
        action_deadband=action_deadband,
        sizing_step=sizing_step,
        total_return=total_return(eq),
        annualized_return=annualized_return(eq),
        sharpe=sharpe_ratio(eq, rf),
        max_drawdown=dd,
        num_trades=trade_count,
        equity=eq,
        trade_dates=trade_dates,
    )


def buy_hold_equity(prices: pd.Series, capital: float) -> pd.Series:
    shares = capital / prices.iloc[0]
    return prices * shares


def run_grid(data: pd.DataFrame, targets: pd.Series, config: dict[str, Any]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for lag, deadband, step in product(LAG_GRID, DEADBAND_GRID, SIZING_GRID):
        res = simulate_realistic_execution(
            data,
            targets,
            config,
            execution_lag_days=lag,
            action_deadband=deadband,
            sizing_step=step,
        )
        rows.append(
            {
                "execution_lag_days": lag,
                "action_deadband": deadband,
                "sizing_step": step if step is not None else 0.0,
                "sizing_label": "continuous" if step is None else f"{step:.0%}",
                "friction_count": res.friction_count,
                "total_return": res.total_return,
                "annualized_return": res.annualized_return,
                "sharpe": res.sharpe,
                "max_drawdown": res.max_drawdown,
                "num_trades": res.num_trades,
                "label": res.label,
            }
        )
    return pd.DataFrame(rows)


def run_walk_forward(
    data: pd.DataFrame,
    targets: pd.Series,
    config: dict[str, Any],
    params: dict[str, Any],
) -> pd.DataFrame:
    wf = config["walk_forward"]
    res = simulate_realistic_execution(
        data,
        targets,
        config,
        execution_lag_days=int(params["execution_lag_days"]),
        action_deadband=float(params["action_deadband"]),
        sizing_step=params.get("sizing_step"),
        extra_slippage_bps=float(params.get("extra_slippage_bps", 0.0)),
    )
    rows: list[dict[str, Any]] = []
    for period_name, period in wf.items():
        test_end = period.get("test_end")
        eq = res.equity.loc[period["test_start"] : test_end]
        if eq.empty or len(eq) < 2:
            continue
        rf = float(config["metrics"]["risk_free_rate"])
        dd, _ = max_drawdown(eq)
        test_start = pd.Timestamp(period["test_start"])
        test_end_ts = pd.Timestamp(test_end) if test_end else eq.index.max()
        period_trades = sum(1 for d in res.trade_dates if test_start <= d <= test_end_ts)
        rows.append(
            {
                "period": period_name,
                "test_start": period["test_start"],
                "test_end": str(test_end_ts.date()),
                "total_return": total_return(eq),
                "annualized_return": annualized_return(eq),
                "sharpe": sharpe_ratio(eq, rf),
                "max_drawdown": dd,
                "num_trades": period_trades,
            }
        )
    return pd.DataFrame(rows)


def single_friction_slices(
    grid: pd.DataFrame,
    ideal: pd.Series,
    realistic: SimResult,
) -> pd.DataFrame:
    """Isolate each friction holding others at ideal defaults."""
    base = dict(execution_lag_days=0, action_deadband=0.0, sizing_step=0.0)
    slices: list[dict[str, Any]] = [{"friction": "none (idealized)", **ideal.to_dict()}]

    for lag in LAG_GRID:
        if lag == 0:
            continue
        row = grid[
            (grid["execution_lag_days"] == lag)
            & (grid["action_deadband"] == 0.0)
            & (grid["sizing_step"] == 0.0)
        ].iloc[0]
        slices.append({"friction": f"lag only ({lag}d)", **row.to_dict()})

    for db in DEADBAND_GRID:
        if db == 0.0:
            continue
        row = grid[
            (grid["execution_lag_days"] == 0)
            & (grid["action_deadband"] == db)
            & (grid["sizing_step"] == 0.0)
        ].iloc[0]
        slices.append({"friction": f"deadband only ({db:.0%})", **row.to_dict()})

    for step in SIZING_GRID:
        if step is None:
            continue
        row = grid[
            (grid["execution_lag_days"] == 0)
            & (grid["action_deadband"] == 0.0)
            & (grid["sizing_step"] == step)
        ].iloc[0]
        slices.append({"friction": f"sizing only ({step:.0%})", **row.to_dict()})

    slices.append(
        {
            "friction": "all combined (realistic)",
            "total_return": realistic.total_return,
            "annualized_return": realistic.annualized_return,
            "sharpe": realistic.sharpe,
            "max_drawdown": realistic.max_drawdown,
            "num_trades": realistic.num_trades,
            "execution_lag_days": realistic.execution_lag_days,
            "action_deadband": realistic.action_deadband,
            "sizing_step": realistic.sizing_step or 0.0,
            "label": realistic.label,
        }
    )
    return pd.DataFrame(slices)


def assess_survival(realistic: SimResult, ideal: SimResult, spy: SimResult, threshold: float = 0.65) -> str:
    beats_spy = realistic.annualized_return > spy.annualized_return
    sharpe_ok = realistic.sharpe >= threshold
    if beats_spy and sharpe_ok:
        return (
            "VALIDATED for notify-and-manual-execute: realistic frictions still beat SPY "
            f"with Sharpe {realistic.sharpe:.3f} (>= {threshold:.2f}). "
            "Daily email + manual Fidelity trades are viable."
        )
    if sharpe_ok and not beats_spy:
        return (
            "MARGINAL: Sharpe holds but realistic returns no longer beat SPY. "
            "Notify-only may work for risk management, not alpha vs SPY."
        )
    return (
        "NOT VALIDATED for manual execution: realistic frictions collapse edge "
        f"(Sharpe {realistic.sharpe:.3f} vs ideal {ideal.sharpe:.3f}). "
        "Prefer Alpaca automation or tighter same-day discipline."
    )


def main() -> None:
    config = load_config()
    data = DataFetcher(config).fetch_all()
    targets = build_option_b_targets(data)
    capital = float(config["backtest"]["initial_capital"])
    rf = float(config["metrics"]["risk_free_rate"])

    ideal = simulate_realistic_execution(
        data, targets, config, execution_lag_days=0, action_deadband=0.0, sizing_step=None
    )
    realistic = simulate_realistic_execution(
        data,
        targets,
        config,
        execution_lag_days=REALISTIC["execution_lag_days"],
        action_deadband=REALISTIC["action_deadband"],
        sizing_step=REALISTIC["sizing_step"],
        extra_slippage_bps=float(REALISTIC.get("extra_slippage_bps", 0.0)),
    )
    realistic_strict = simulate_realistic_execution(
        data,
        targets,
        config,
        execution_lag_days=REALISTIC_STRICT["execution_lag_days"],
        action_deadband=REALISTIC_STRICT["action_deadband"],
        sizing_step=REALISTIC_STRICT["sizing_step"],
        extra_slippage_bps=float(REALISTIC_STRICT.get("extra_slippage_bps", 0.0)),
    )

    spy_eq = buy_hold_equity(data["spy"], capital)
    sso_eq = buy_hold_equity(data["sso"], capital)
    spy_bh = SimResult(
        0, 0.0, None,
        total_return(spy_eq), annualized_return(spy_eq), sharpe_ratio(spy_eq, rf),
        max_drawdown(spy_eq)[0], 0, spy_eq, [],
    )
    sso_bh = SimResult(
        0, 0.0, None,
        total_return(sso_eq), annualized_return(sso_eq), sharpe_ratio(sso_eq, rf),
        max_drawdown(sso_eq)[0], 0, sso_eq, [],
    )

    grid = run_grid(data, targets, config)
    grid = grid.sort_values("sharpe", ascending=False)

    out_results = Path(config["output"]["results_dir"])
    out_charts = Path(config["output"]["charts_dir"])
    out_results.mkdir(parents=True, exist_ok=True)
    out_charts.mkdir(parents=True, exist_ok=True)

    grid_path = out_results / "realistic_execution_grid.csv"
    grid.to_csv(grid_path, index=False)

    ideal_row = {
        "total_return": ideal.total_return,
        "annualized_return": ideal.annualized_return,
        "sharpe": ideal.sharpe,
        "max_drawdown": ideal.max_drawdown,
        "num_trades": ideal.num_trades,
    }
    friction_slices = single_friction_slices(grid, pd.Series(ideal_row), realistic)
    slices_path = out_results / "realistic_execution_friction_slices.csv"
    friction_slices.to_csv(slices_path, index=False)

    wf_ideal = run_walk_forward(data, targets, config, dict(execution_lag_days=0, action_deadband=0.0, sizing_step=None))
    wf_real = run_walk_forward(data, targets, config, REALISTIC)
    wf = wf_ideal.merge(wf_real, on="period", suffixes=("_ideal", "_realistic"))
    wf_path = out_results / "realistic_execution_walk_forward.csv"
    wf.to_csv(wf_path, index=False)

    verdict = assess_survival(realistic, ideal, spy_bh)

    print("\n=== Realistic Execution Backtest — Option B ===")
    print(f"Period: {ideal.equity.index.min().date()} to {ideal.equity.index.max().date()}")
    print(
        "Realistic profile: same-day execution (lag=0, ~1hr manual), "
        f"{REALISTIC['action_deadband']:.0%} deadband, "
        f"{REALISTIC['sizing_step']:.0%} sizing steps, "
        f"+{REALISTIC.get('extra_slippage_bps', 0):.0f}bps manual slippage\n"
    )

    print("Benchmarks & baselines:")
    print(f"{'Config':<36} {'Total':>10} {'Ann':>8} {'Sharpe':>8} {'MaxDD':>9} {'Trades':>8}")
    print("-" * 84)
    for name, res in [
        ("Idealized Option B", ideal),
        ("Manual Fidelity (5%/10%/10bps)", realistic),
        ("Strict manual (8%/25%/10bps)", realistic_strict),
        ("SPY buy-hold", spy_bh),
        ("SSO buy-hold", sso_bh),
    ]:
        print(
            f"{name:<36} {res.total_return:>9.1%} {res.annualized_return:>7.1%} "
            f"{res.sharpe:>8.3f} {res.max_drawdown:>8.1%} {res.num_trades:>8d}"
        )

    print("\n--- Individual friction impact (others at ideal) ---")
    cols = ["friction", "annualized_return", "sharpe", "max_drawdown", "num_trades"]
    print(friction_slices[cols].to_string(index=False, formatters={
        "annualized_return": lambda x: f"{x:.2%}",
        "sharpe": lambda x: f"{x:.3f}",
        "max_drawdown": lambda x: f"{x:.2%}",
        "num_trades": lambda x: f"{int(x)}",
    }))

    print("\n--- Top 10 configurations by Sharpe ---")
    top = grid.head(10)
    print(top[["label", "annualized_return", "sharpe", "max_drawdown", "num_trades"]].to_string(index=False))

    wf_strict = run_walk_forward(data, targets, config, REALISTIC_STRICT)
    print("\n--- Walk-forward OOS ---")
    if not wf.empty:
        for period in wf["period"]:
            row_i = wf_ideal[wf_ideal["period"] == period].iloc[0]
            row_m = wf_real[wf_real["period"] == period].iloc[0]
            row_s = wf_strict[wf_strict["period"] == period].iloc[0]
            print(f"{period}:")
            print(
                f"  ideal:          Sharpe {row_i['sharpe']:.3f}  "
                f"ann {row_i['annualized_return']:.1%}  DD {row_i['max_drawdown']:.1%}"
            )
            print(
                f"  manual 5%/10%:  Sharpe {row_m['sharpe']:.3f}  "
                f"ann {row_m['annualized_return']:.1%}  DD {row_m['max_drawdown']:.1%}"
            )
            print(
                f"  strict 8%/25%: Sharpe {row_s['sharpe']:.3f}  "
                f"ann {row_s['annualized_return']:.1%}  DD {row_s['max_drawdown']:.1%}"
            )

    degradation = (
        grid.groupby("friction_count")[["sharpe", "annualized_return", "max_drawdown"]]
        .mean()
        .reset_index()
    )
    print("\n--- Mean metrics by friction count ---")
    print(degradation.to_string(index=False, formatters={
        "sharpe": lambda x: f"{x:.3f}",
        "annualized_return": lambda x: f"{x:.2%}",
        "max_drawdown": lambda x: f"{x:.2%}",
    }))

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))

    by_count = grid.groupby("friction_count")["sharpe"].agg(["mean", "min", "max"]).reset_index()
    axes[0].plot(by_count["friction_count"], by_count["mean"], marker="o", linewidth=2, label="Mean Sharpe")
    axes[0].fill_between(by_count["friction_count"], by_count["min"], by_count["max"], alpha=0.2, label="Min–max range")
    axes[0].axhline(ideal.sharpe, color="green", linestyle="--", label=f"Ideal ({ideal.sharpe:.3f})")
    axes[0].axhline(realistic.sharpe, color="red", linestyle="--", label=f"Realistic ({realistic.sharpe:.3f})")
    axes[0].axhline(spy_bh.sharpe, color="gray", linestyle=":", label=f"SPY ({spy_bh.sharpe:.3f})")
    axes[0].axhline(0.65, color="orange", linestyle="-.", alpha=0.7, label="Manual threshold (0.65)")
    axes[0].set_xlabel("Number of frictions active")
    axes[0].set_ylabel("Sharpe ratio")
    axes[0].set_title("Sharpe vs friction count")
    axes[0].set_xticks([0, 1, 2, 3])
    axes[0].legend(fontsize=8)
    axes[0].grid(alpha=0.25)

    slice_plot = friction_slices.copy()
    axes[1].barh(slice_plot["friction"], slice_plot["sharpe"], color="steelblue")
    axes[1].axvline(ideal.sharpe, color="green", linestyle="--", label="Ideal")
    axes[1].axvline(spy_bh.sharpe, color="gray", linestyle=":", label="SPY")
    axes[1].set_xlabel("Sharpe ratio")
    axes[1].set_title("Sharpe by friction scenario")
    axes[1].legend(fontsize=8)
    axes[1].grid(alpha=0.25, axis="x")
    plt.tight_layout()
    chart_path = out_charts / "14_realistic_execution_friction.png"
    plt.savefig(chart_path, dpi=160)
    plt.close()

    print(f"\n{'=' * 84}")
    print("VERDICT")
    print(verdict)
    print(f"{'=' * 84}")
    print(f"\nSaved: {grid_path}")
    print(f"Saved: {slices_path}")
    print(f"Saved: {wf_path}")
    print(f"Saved: {chart_path}")


if __name__ == "__main__":
    main()
