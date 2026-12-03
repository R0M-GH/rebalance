"""Performance metrics calculation for backtest results."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd

from rebalance.backtest.engine import BacktestResult

logger = logging.getLogger(__name__)

TRADING_DAYS_PER_YEAR = 252


def _daily_returns(equity: pd.Series) -> pd.Series:
    """Compute daily percentage returns from equity curve."""
    return equity.pct_change().dropna()


def total_return(equity: pd.Series) -> float:
    """
    Calculate total return over the full period.

    Args:
        equity: Daily equity curve.

    Returns:
        Total return as a decimal (e.g. 0.5 = 50%).
    """
    if len(equity) < 2:
        return 0.0
    return float(equity.iloc[-1] / equity.iloc[0] - 1.0)


def annualized_return(equity: pd.Series) -> float:
    """
    Calculate CAGR from daily equity curve.

    Args:
        equity: Daily equity curve.

    Returns:
        Annualized return as a decimal.
    """
    if len(equity) < 2:
        return 0.0
    n_days = len(equity)
    total = equity.iloc[-1] / equity.iloc[0]
    return float(total ** (TRADING_DAYS_PER_YEAR / n_days) - 1.0)


def sharpe_ratio(
    equity: pd.Series,
    risk_free_rate: float = 0.02,
) -> float:
    """
    Calculate annualized Sharpe ratio.

    Args:
        equity: Daily equity curve.
        risk_free_rate: Annual risk-free rate for excess return calc.

    Returns:
        Sharpe ratio (annualized).
    """
    returns = _daily_returns(equity)
    if returns.empty or returns.std() == 0:
        return 0.0
    daily_rf = (1 + risk_free_rate) ** (1 / TRADING_DAYS_PER_YEAR) - 1
    excess = returns - daily_rf
    return float(excess.mean() / excess.std() * np.sqrt(TRADING_DAYS_PER_YEAR))


def sortino_ratio(
    equity: pd.Series,
    risk_free_rate: float = 0.02,
) -> float:
    """
    Calculate annualized Sortino ratio (downside deviation only).

    Args:
        equity: Daily equity curve.
        risk_free_rate: Annual risk-free rate.

    Returns:
        Sortino ratio (annualized).
    """
    returns = _daily_returns(equity)
    if returns.empty:
        return 0.0
    daily_rf = (1 + risk_free_rate) ** (1 / TRADING_DAYS_PER_YEAR) - 1
    excess = returns - daily_rf
    downside = excess[excess < 0]
    if downside.empty or downside.std() == 0:
        return 0.0
    return float(excess.mean() / downside.std() * np.sqrt(TRADING_DAYS_PER_YEAR))


def max_drawdown(equity: pd.Series) -> tuple[float, int]:
    """
    Calculate maximum drawdown and duration in days.

    Args:
        equity: Daily equity curve.

    Returns:
        Tuple of (max drawdown as negative decimal, max duration in days).
    """
    if equity.empty:
        return 0.0, 0

    rolling_max = equity.cummax()
    drawdown = equity / rolling_max - 1.0
    max_dd = float(drawdown.min())

    # Duration: longest consecutive underwater period
    underwater = drawdown < 0
    max_duration = 0
    current_duration = 0
    for is_under in underwater:
        if is_under:
            current_duration += 1
            max_duration = max(max_duration, current_duration)
        else:
            current_duration = 0

    return max_dd, max_duration


def win_rate(result: BacktestResult) -> float:
    """
    Calculate win rate from daily returns.

    Args:
        result: Backtest result with equity curve.

    Returns:
        Fraction of positive return days.
    """
    returns = _daily_returns(result.equity_curve)
    if returns.empty:
        return 0.0
    return float((returns > 0).mean())


def average_holding_period(result: BacktestResult) -> float:
    """
    Calculate average regime holding period in days.

    Args:
        result: Backtest result with holding_periods list.

    Returns:
        Mean holding period in trading days.
    """
    if not result.holding_periods:
        return 0.0
    return float(np.mean(result.holding_periods))


def regime_switches_per_year(result: BacktestResult) -> float:
    """
    Calculate average regime switches per calendar year.

    Args:
        result: Backtest result with regime_switches DataFrame.

    Returns:
        Annualized count of regime switches.
    """
    if result.regime_switches.empty or result.equity_curve.empty:
        return 0.0
    n_years = (
        result.equity_curve.index[-1] - result.equity_curve.index[0]
    ).days / 365.25
    if n_years <= 0:
        return 0.0
    return float(len(result.regime_switches) / n_years)


def calmar_ratio(equity: pd.Series) -> float:
    """
    Calculate Calmar ratio (annualized return / abs max drawdown).

    Args:
        equity: Daily equity curve.

    Returns:
        Calmar ratio.
    """
    ann_ret = annualized_return(equity)
    max_dd, _ = max_drawdown(equity)
    if max_dd == 0:
        return 0.0
    return float(ann_ret / abs(max_dd))


def beta_to_spy(equity: pd.Series, spy_equity: pd.Series) -> float:
    """
    Calculate portfolio beta relative to SPY buy-and-hold.

    Args:
        equity: Strategy equity curve.
        spy_equity: SPY buy-and-hold equity curve.

    Returns:
        Beta coefficient.
    """
    strat_ret = _daily_returns(equity)
    spy_ret = _daily_returns(spy_equity)
    aligned = pd.concat([strat_ret, spy_ret], axis=1).dropna()
    if len(aligned) < 2:
        return 0.0
    cov = np.cov(aligned.iloc[:, 0], aligned.iloc[:, 1])
    if cov[1, 1] == 0:
        return 0.0
    return float(cov[0, 1] / cov[1, 1])


def annual_returns_by_year(equity: pd.Series) -> pd.Series:
    """
    Compute calendar-year returns from equity curve.

    Args:
        equity: Daily equity curve.

    Returns:
        Series indexed by year with annual returns.
    """
    yearly: dict[int, float] = {}
    for year, group in equity.groupby(equity.index.year):
        if len(group) >= 2:
            yearly[year] = float(group.iloc[-1] / group.iloc[0] - 1.0)
    return pd.Series(yearly)


def sso_vs_spy_annual_comparison(
    spy_equity: pd.Series,
    sso_equity: pd.Series,
) -> pd.DataFrame:
    """
    Compare SSO vs SPY calendar-year returns.

    Args:
        spy_equity: SPY buy-and-hold equity curve.
        sso_equity: SSO buy-and-hold equity curve.

    Returns:
        DataFrame with yearly returns, spread, and beat/lag flag.
    """
    spy_annual = annual_returns_by_year(spy_equity)
    sso_annual = annual_returns_by_year(sso_equity)
    years = sorted(set(spy_annual.index) | set(sso_annual.index))

    rows: list[dict[str, Any]] = []
    for year in years:
        spy_ret = spy_annual.get(year, float("nan"))
        sso_ret = sso_annual.get(year, float("nan"))
        spread = sso_ret - spy_ret if pd.notna(spy_ret) and pd.notna(sso_ret) else float("nan")
        rows.append(
            {
                "year": year,
                "spy_return": spy_ret,
                "sso_return": sso_ret,
                "sso_minus_spy": spread,
                "sso_beat_spy": spread > 0 if pd.notna(spread) else False,
                "sso_vs_spy_ratio": (1 + sso_ret) / (1 + spy_ret)
                if pd.notna(spy_ret) and pd.notna(sso_ret) and (1 + spy_ret) != 0
                else float("nan"),
            }
        )

    return pd.DataFrame(rows).set_index("year")


def summarize_sso_vs_spy(comparison: pd.DataFrame) -> dict[str, Any]:
    """
    Summarize how often SSO beat SPY and by how much.

    Args:
        comparison: Output from sso_vs_spy_annual_comparison().

    Returns:
        Summary statistics dict.
    """
    valid = comparison.dropna(subset=["sso_minus_spy"])
    wins = valid[valid["sso_beat_spy"]]
    losses = valid[~valid["sso_beat_spy"]]

    return {
        "years_compared": len(valid),
        "sso_wins": len(wins),
        "sso_losses": len(losses),
        "win_rate": len(wins) / len(valid) if len(valid) else 0.0,
        "avg_spread_when_win": float(wins["sso_minus_spy"].mean()) if len(wins) else 0.0,
        "avg_spread_when_loss": float(losses["sso_minus_spy"].mean()) if len(losses) else 0.0,
        "best_sso_year_vs_spy": valid["sso_minus_spy"].max() if len(valid) else 0.0,
        "worst_sso_year_vs_spy": valid["sso_minus_spy"].min() if len(valid) else 0.0,
        "best_year": int(valid["sso_minus_spy"].idxmax()) if len(valid) else None,
        "worst_year": int(valid["sso_minus_spy"].idxmin()) if len(valid) else None,
    }


def print_sso_vs_spy_report(comparison: pd.DataFrame) -> None:
    """Print formatted SSO vs SPY year-by-year comparison."""
    summary = summarize_sso_vs_spy(comparison)

    print("\n" + "=" * 90)
    print("SSO vs SPY — YEAR-BY-YEAR COMPARISON")
    print("=" * 90)
    print(f"{'Year':>6}  {'SPY':>8}  {'SSO':>8}  {'SSO-SP Y':>9}  {'Result':>10}  {'~2x SPY?':>8}")
    print("-" * 90)

    for year, row in comparison.iterrows():
        spy_r = row["spy_return"]
        sso_r = row["sso_return"]
        spread = row["sso_minus_spy"]
        if pd.isna(spread):
            continue
        result = "SSO wins" if row["sso_beat_spy"] else "SPY wins"
        naive_2x = "yes" if abs(sso_r - 2 * spy_r) < abs(sso_r - spy_r) else "no"
        print(
            f"{year:>6}  {spy_r:>7.1%}  {sso_r:>7.1%}  {spread:>+8.1%}  {result:>10}  {naive_2x:>8}"
        )

    print("-" * 90)
    print(
        f"SSO beat SPY in {summary['sso_wins']}/{summary['years_compared']} years "
        f"({summary['win_rate']:.0%})"
    )
    print(f"Avg spread when SSO wins:  {summary['avg_spread_when_win']:+.1%}")
    print(f"Avg spread when SSO loses: {summary['avg_spread_when_loss']:+.1%}")
    print(
        f"Best SSO year vs SPY:  {summary['best_year']} ({summary['best_sso_year_vs_spy']:+.1%})"
    )
    print(
        f"Worst SSO year vs SPY: {summary['worst_year']} ({summary['worst_sso_year_vs_spy']:+.1%})"
    )
    print("=" * 90 + "\n")


def compute_all_metrics(
    result: BacktestResult,
    label: str,
    risk_free_rate: float = 0.02,
) -> dict[str, Any]:
    """
    Compute full performance metrics table row for a backtest result.

    Args:
        result: Backtest result object.
        label: Human-readable strategy label.
        risk_free_rate: Annual risk-free rate.

    Returns:
        Dictionary of all performance metrics.
    """
    equity = result.equity_curve
    max_dd, max_dd_duration = max_drawdown(equity)

    metrics: dict[str, Any] = {
        "strategy": label,
        "total_return": total_return(equity),
        "annualized_return": annualized_return(equity),
        "sharpe_ratio": sharpe_ratio(equity, risk_free_rate),
        "sortino_ratio": sortino_ratio(equity, risk_free_rate),
        "max_drawdown": max_dd,
        "max_drawdown_duration_days": max_dd_duration,
        "win_rate": win_rate(result),
        "avg_holding_period_days": average_holding_period(result),
        "regime_switches_per_year": regime_switches_per_year(result),
        "calmar_ratio": calmar_ratio(equity),
        "num_trades": len(result.trades),
    }

    if result.spy_equity is not None:
        metrics["beta_to_spy"] = beta_to_spy(equity, result.spy_equity)
        metrics["total_return_vs_spy"] = (
            total_return(equity) - total_return(result.spy_equity)
        )

    if result.sso_equity is not None:
        metrics["total_return_vs_sso"] = (
            total_return(equity) - total_return(result.sso_equity)
        )

    return metrics


def metrics_to_dataframe(metrics_list: list[dict[str, Any]]) -> pd.DataFrame:
    """
    Convert list of metric dicts to formatted DataFrame.

    Args:
        metrics_list: List of metric dictionaries from compute_all_metrics.

    Returns:
        DataFrame with one row per strategy/benchmark.
    """
    df = pd.DataFrame(metrics_list)
    pct_cols = [
        "total_return",
        "annualized_return",
        "max_drawdown",
        "win_rate",
        "total_return_vs_spy",
        "total_return_vs_sso",
    ]
    for col in pct_cols:
        if col in df.columns:
            df[col] = df[col].apply(lambda x: f"{x:.2%}" if pd.notna(x) else "N/A")

    float_cols = [
        "sharpe_ratio",
        "sortino_ratio",
        "calmar_ratio",
        "beta_to_spy",
        "avg_holding_period_days",
        "regime_switches_per_year",
    ]
    for col in float_cols:
        if col in df.columns:
            df[col] = df[col].apply(lambda x: f"{x:.3f}" if pd.notna(x) else "N/A")

    if "max_drawdown_duration_days" in df.columns:
        df["max_drawdown_duration_days"] = df["max_drawdown_duration_days"].astype(int)

    return df


def find_best_sharpe_params(
    sweep_results: dict[tuple[int, int], BacktestResult],
    risk_free_rate: float = 0.02,
) -> tuple[tuple[int, int], float]:
    """
    Find parameter pair with highest Sharpe ratio from sweep.

    Args:
        sweep_results: Parameter sweep results dict.
        risk_free_rate: Annual risk-free rate.

    Returns:
        Tuple of ((buy, sell) thresholds, sharpe ratio).
    """
    best_params = (0, 0)
    best_sharpe = float("-inf")

    for params, result in sweep_results.items():
        sr = sharpe_ratio(result.equity_curve, risk_free_rate)
        if sr > best_sharpe:
            best_sharpe = sr
            best_params = params

    return best_params, best_sharpe


def assess_overfitting(
    train_params: tuple[int, int],
    test_sharpe: float,
    train_sharpe: float,
    all_train_sharpes: list[float],
) -> dict[str, Any]:
    """
    Flag potential overfitting from walk-forward validation.

    Args:
        train_params: Optimal (buy, sell) from training period.
        test_sharpe: Out-of-sample Sharpe ratio.
        train_sharpe: In-sample Sharpe at optimal params.
        all_train_sharpes: All Sharpe ratios from training sweep.

    Returns:
        Dict with overfitting assessment flags and statistics.
    """
    sharpe_median = float(np.median(all_train_sharpes))
    sharpe_std = float(np.std(all_train_sharpes))
    degradation = train_sharpe - test_sharpe
    degradation_pct = degradation / abs(train_sharpe) if train_sharpe != 0 else 0.0

    flags: list[str] = []
    if test_sharpe < 0 and train_sharpe > 0.5:
        flags.append("OOS Sharpe negative while IS Sharpe strong")
    if degradation_pct > 0.5:
        flags.append("Sharpe degraded >50% out-of-sample")
    if train_sharpe > sharpe_median + 2 * sharpe_std:
        flags.append("Optimal IS Sharpe is >2 std above sweep median")
    if test_sharpe < sharpe_median:
        flags.append("OOS Sharpe below training sweep median")

    return {
        "train_params": train_params,
        "train_sharpe": train_sharpe,
        "test_sharpe": test_sharpe,
        "sharpe_degradation": degradation,
        "sharpe_degradation_pct": degradation_pct,
        "train_sharpe_median": sharpe_median,
        "overfit_flags": flags,
        "likely_overfit": len(flags) >= 2,
    }
