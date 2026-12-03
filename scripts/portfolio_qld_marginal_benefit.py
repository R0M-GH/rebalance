"""Portfolio-level marginal benefit of regime-traded QLD vs SSO sleeve (backtest only)."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from rebalance.backtest.metrics import (
    TRADING_DAYS_PER_YEAR,
    annualized_return,
    max_drawdown,
    sharpe_ratio,
    total_return,
)
from rebalance.config import load_config
from rebalance.strategy.leveraged_regime import (
    INSTRUMENTS,
    OPTION_B_DEFAULTS,
    REALISTIC_FRICTION,
    build_instrument_panel,
    build_regime_targets,
    fetch_yfinance_ohlc,
    simulate_leveraged_execution,
    slice_equity_metrics,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

CORE_WEIGHTS = {"qqqm": 0.30, "smh": 0.20, "fspgx": 0.15}
SLEEVE_WEIGHT = 0.25
CASH_WEIGHT = 0.10
CASH_YIELD = 0.04
CORRELATION_FLAG_THRESHOLD = 0.90
ROLLING_CORR_WINDOW = 126

WALK_FORWARD_PERIODS = {
    "full": ("2010-01-01", None),
    "2019_2022": ("2019-01-01", "2022-12-31"),
    "2023_present": ("2023-01-01", None),
}


@dataclass
class PortfolioResult:
    """Combined portfolio backtest result."""

    name: str
    sleeve: str
    equity: pd.Series
    drawdown_series: pd.Series
    total_return: float
    annualized_return: float
    sharpe: float
    max_drawdown: float
    tech_variance_explained_pct: float
    nasdaq_variance_explained_pct: float


def stitch_series(
    early: pd.Series,
    late: pd.Series,
    *,
    early_label: str,
    late_label: str,
) -> tuple[pd.Series, str]:
    """Scale early history to late at handoff, then append late series."""
    overlap = late.index.min()
    if overlap not in early.index:
        idx = early.index[early.index <= overlap]
        if idx.empty:
            return late.copy(), late_label
        overlap = idx[-1]
    scale = float(late.loc[overlap] / early.loc[overlap])
    early_scaled = early.loc[:overlap] * scale
    combined = pd.concat([early_scaled.iloc[:-1], late])
    combined = combined[~combined.index.duplicated(keep="last")]
    note = f"{late_label} (pre-{late.index.min().date()} proxy: {early_label})"
    return combined.sort_index(), note


def fetch_core_close(
    ticker: str,
    proxy_ticker: str | None,
    start: str = "2010-01-01",
    end: str | None = None,
) -> tuple[pd.Series, str]:
    """Fetch close series, stitching proxy for pre-inception history."""
    primary = fetch_yfinance_ohlc(ticker, start=start, end=end)["Close"]
    if proxy_ticker is None:
        return primary, ticker
    proxy = fetch_yfinance_ohlc(proxy_ticker, start=start, end=end)["Close"]
    if primary.index.min() <= pd.Timestamp(start):
        return primary, ticker
    return stitch_series(proxy, primary, early_label=proxy_ticker, late_label=ticker)


def cash_equity_curve(index: pd.DatetimeIndex, capital: float, annual_yield: float) -> pd.Series:
    """Compound cash leg at constant annual yield."""
    daily = (1 + annual_yield) ** (1 / TRADING_DAYS_PER_YEAR) - 1
    values = capital * (1 + daily) ** np.arange(len(index))
    return pd.Series(values, index=index, name="cash")


def buy_hold_leg(close: pd.Series, capital: float) -> pd.Series:
    """Buy-and-hold equity for one leg."""
    aligned = close.dropna()
    return aligned / aligned.iloc[0] * capital


def run_regime_sleeve(
    spec_name: str,
    config: dict[str, Any],
    capital: float,
) -> pd.Series:
    """Run friction-aware regime sleeve simulation."""
    spec = INSTRUMENTS[spec_name]
    panel, _ = build_instrument_panel(spec)
    targets = build_regime_targets(
        panel["gate"],
        panel["vol"],
        downtrend_weight=OPTION_B_DEFAULTS["downtrend_weight"],
        uptrend_normal=OPTION_B_DEFAULTS["uptrend_normal"],
        vix_amplifier_max=OPTION_B_DEFAULTS["vix_amplifier_max"],
        z_buy=OPTION_B_DEFAULTS["z_buy"],
        z_sell=OPTION_B_DEFAULTS["z_sell"],
        ma_window=OPTION_B_DEFAULTS["ma_window"],
        zscore_window=OPTION_B_DEFAULTS["vix_zscore_window"],
    )
    sleeve_config = {
        **config,
        "backtest": {**config["backtest"], "initial_capital": capital},
    }
    result = simulate_leveraged_execution(
        panel["etf_open"],
        panel["etf_close"],
        targets,
        panel["gate"],
        sleeve_config,
        instrument=spec_name,
        execution_lag_days=int(REALISTIC_FRICTION["execution_lag_days"]),
        action_deadband=float(REALISTIC_FRICTION["action_deadband"]),
        sizing_step=REALISTIC_FRICTION["sizing_step"],
        extra_slippage_bps=float(REALISTIC_FRICTION["extra_slippage_bps"]),
        expense_ratio=spec.expense_ratio,
    )
    return result.equity


def build_portfolio_equity(
    qqqm_close: pd.Series,
    smh_close: pd.Series,
    fspgx_close: pd.Series,
    sleeve_equity: pd.Series,
    initial_capital: float,
) -> pd.Series:
    """Combine weighted core, regime sleeve, and cash legs."""
    idx = (
        qqqm_close.index.intersection(smh_close.index)
        .intersection(fspgx_close.index)
        .intersection(sleeve_equity.index)
    )
    qqqm = qqqm_close.reindex(idx).ffill()
    smh = smh_close.reindex(idx).ffill()
    fspgx = fspgx_close.reindex(idx).ffill()
    sleeve = sleeve_equity.reindex(idx).ffill()

    eq_qqqm = buy_hold_leg(qqqm, initial_capital * CORE_WEIGHTS["qqqm"])
    eq_smh = buy_hold_leg(smh, initial_capital * CORE_WEIGHTS["smh"])
    eq_fspgx = buy_hold_leg(fspgx, initial_capital * CORE_WEIGHTS["fspgx"])
    eq_cash = cash_equity_curve(idx, initial_capital * CASH_WEIGHT, CASH_YIELD)

    portfolio = eq_qqqm.reindex(idx) + eq_smh.reindex(idx) + eq_fspgx.reindex(idx)
    portfolio = portfolio + sleeve.reindex(idx) + eq_cash.reindex(idx)
    portfolio.name = "portfolio_equity"
    return portfolio.dropna()


def variance_explained(
    portfolio_returns: pd.Series,
    factor_returns: pd.DataFrame,
) -> float:
    """R-squared of portfolio returns regressed on factor columns."""
    aligned = pd.concat([portfolio_returns.rename("y"), factor_returns], axis=1).dropna()
    if len(aligned) < 30:
        return float("nan")
    y = aligned["y"].values
    x = aligned.drop(columns=["y"]).values
    x = np.column_stack([np.ones(len(x)), x])
    beta, _, _, _ = np.linalg.lstsq(x, y, rcond=None)
    y_hat = x @ beta
    ss_res = float(np.sum((y - y_hat) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    if ss_tot == 0:
        return 0.0
    return max(0.0, min(1.0, 1.0 - ss_res / ss_tot))


def compute_portfolio_result(
    name: str,
    sleeve_name: str,
    equity: pd.Series,
    qqqm_returns: pd.Series,
    smh_returns: pd.Series,
    risk_free_rate: float,
) -> PortfolioResult:
    """Package portfolio metrics including tech concentration."""
    dd, _ = max_drawdown(equity)
    port_ret = equity.pct_change().dropna()
    tech_factors = pd.DataFrame({"qqqm": qqqm_returns, "smh": smh_returns}).dropna()
    tech_r2 = variance_explained(port_ret, tech_factors)
    nasdaq_r2 = variance_explained(port_ret, tech_factors[["qqqm"]])

    return PortfolioResult(
        name=name,
        sleeve=sleeve_name,
        equity=equity,
        drawdown_series=equity / equity.cummax() - 1.0,
        total_return=total_return(equity),
        annualized_return=annualized_return(equity),
        sharpe=sharpe_ratio(equity, risk_free_rate),
        max_drawdown=dd,
        tech_variance_explained_pct=tech_r2 * 100,
        nasdaq_variance_explained_pct=nasdaq_r2 * 100,
    )


def correlation_matrix(
    sso_sleeve_eq: pd.Series,
    qld_sleeve_eq: pd.Series,
    qqqm_close: pd.Series,
) -> pd.DataFrame:
    """Correlation of daily returns: regime sleeves vs QQQM core."""
    qqqm_core = buy_hold_leg(qqqm_close, 1.0)
    returns = pd.DataFrame(
        {
            "regime_SSO_sleeve": sso_sleeve_eq.pct_change(),
            "regime_QLD_sleeve": qld_sleeve_eq.pct_change(),
            "QQQM_core": qqqm_core.pct_change(),
        }
    ).dropna()
    return returns.corr()


def rolling_correlation_to_qqqm(
    sleeve_eq: pd.Series,
    qqqm_close: pd.Series,
    window: int = ROLLING_CORR_WINDOW,
) -> pd.Series:
    """Rolling correlation of sleeve returns to QQQM buy-hold."""
    sleeve_ret = sleeve_eq.pct_change()
    qqqm_ret = qqqm_close.pct_change()
    aligned = pd.concat([sleeve_ret, qqqm_ret], axis=1).dropna()
    return aligned.iloc[:, 0].rolling(window, min_periods=window // 2).corr(aligned.iloc[:, 1])


def period_metrics_table(
    equity: pd.Series,
    risk_free_rate: float,
) -> list[dict[str, Any]]:
    """Metrics for full sample and walk-forward OOS slices."""
    rows: list[dict[str, Any]] = []
    for label, (start, end) in WALK_FORWARD_PERIODS.items():
        m = slice_equity_metrics(equity, start, end, risk_free_rate)
        rows.append(
            {
                "period": label,
                "start": start,
                "end": end or str(equity.index.max().date()),
                "total_return": m["total_return"],
                "annualized_return": m["annualized_return"],
                "sharpe": m["sharpe"],
                "max_drawdown": m.get("max_drawdown", float("nan")),
            }
        )
    return rows


def print_metrics_report(portfolio_a: PortfolioResult, portfolio_b: PortfolioResult) -> None:
    """Print side-by-side portfolio metrics."""
    print("\n=== Portfolio Metrics ===")
    header = f"{'Metric':<28} {'Portfolio A (SSO)':>20} {'Portfolio B (QLD)':>20}"
    print(header)
    print("-" * len(header))
    for label, attr, fmt in [
        ("Total return", "total_return", ".1%"),
        ("Annualized return", "annualized_return", ".1%"),
        ("Sharpe", "sharpe", ".3f"),
        ("Max drawdown", "max_drawdown", ".1%"),
        ("Tech variance explained", "tech_variance_explained_pct", ".1f}%"),
        ("Nasdaq variance explained", "nasdaq_variance_explained_pct", ".1f}%"),
    ]:
        a_val = getattr(portfolio_a, attr)
        b_val = getattr(portfolio_b, attr)
        if "%" in fmt and attr.endswith("_pct"):
            print(f"{label:<28} {a_val:>19.1f}% {b_val:>19.1f}%")
        elif fmt == ".1%":
            print(f"{label:<28} {a_val:>19.1%} {b_val:>19.1%}")
        else:
            print(f"{label:<28} {a_val:>20{fmt}} {b_val:>20{fmt}}")

    print("\n--- By period ---")
    rf = float(load_config()["metrics"]["risk_free_rate"])
    for port, label in [(portfolio_a, "A (SSO)"), (portfolio_b, "B (QLD)")]:
        print(f"\nPortfolio {label}:")
        for row in period_metrics_table(port.equity, rf):
            print(
                f"  {row['period']:<14} total {row['total_return']:>7.1%}  "
                f"ann {row['annualized_return']:>6.1%}  "
                f"Sharpe {row['sharpe']:>6.3f}  DD {row['max_drawdown']:>7.1%}"
            )


def print_correlation_report(corr: pd.DataFrame) -> None:
    """Print correlation matrix with high-overlap flags."""
    print("\n=== Correlation Matrix (daily returns) ===")
    print(corr.round(3).to_string())
    qld_qqqm = corr.loc["regime_QLD_sleeve", "QQQM_core"]
    sso_qqqm = corr.loc["regime_SSO_sleeve", "QQQM_core"]
    qld_sso = corr.loc["regime_QLD_sleeve", "regime_SSO_sleeve"]
    print(f"\nRegime-QLD vs QQQM core: {qld_qqqm:.3f}")
    print(f"Regime-SSO vs QQQM core: {sso_qqqm:.3f}")
    print(f"Regime-QLD vs Regime-SSO: {qld_sso:.3f}")
    if qld_qqqm >= CORRELATION_FLAG_THRESHOLD:
        print(
            f"\n*** FLAG: Regime-QLD sleeve correlation to QQQM core is "
            f"{qld_qqqm:.3f} (>= {CORRELATION_FLAG_THRESHOLD:.2f}) — "
            "QLD sleeve largely duplicates existing Nasdaq exposure."
        )
    if sso_qqqm >= CORRELATION_FLAG_THRESHOLD:
        print(
            f"\n*** FLAG: Regime-SSO sleeve correlation to QQQM core is "
            f"{sso_qqqm:.3f} (>= {CORRELATION_FLAG_THRESHOLD:.2f})."
        )


def print_marginal_benefit(portfolio_a: PortfolioResult, portfolio_b: PortfolioResult) -> None:
    """Summarize incremental value of swapping SSO → QLD sleeve."""
    d_sharpe = portfolio_b.sharpe - portfolio_a.sharpe
    d_ann = portfolio_b.annualized_return - portfolio_a.annualized_return
    d_dd = portfolio_b.max_drawdown - portfolio_a.max_drawdown
    d_tech = portfolio_b.tech_variance_explained_pct - portfolio_a.tech_variance_explained_pct

    print("\n=== Marginal Benefit (B − A) ===")
    print(f"  Sharpe delta:           {d_sharpe:+.3f}")
    print(f"  Annualized return delta:{d_ann:+.2%}")
    print(f"  Max drawdown delta:     {d_dd:+.2%}")
    print(f"  Tech concentration Δ:   {d_tech:+.1f} pp variance explained")

    marginal = abs(d_sharpe) < 0.05 and abs(d_ann) < 0.01
    if marginal:
        print("  → Benefit is MARGINAL: swap does not materially change portfolio risk/return.")
    elif d_sharpe > 0.05:
        print("  → Portfolio B improves Sharpe meaningfully.")
    else:
        print("  → Portfolio B does not justify swap on risk-adjusted basis.")


def print_recommendation(
    portfolio_a: PortfolioResult,
    portfolio_b: PortfolioResult,
    corr: pd.DataFrame,
) -> None:
    """Direct answer: SSO or QLD sleeve given QQQM+SMH core."""
    qld_qqqm = corr.loc["regime_QLD_sleeve", "QQQM_core"]
    d_sharpe = portfolio_b.sharpe - portfolio_a.sharpe
    d_tech = portfolio_b.tech_variance_explained_pct - portfolio_a.tech_variance_explained_pct

    print("\n" + "=" * 84)
    print("RECOMMENDATION — Active Sleeve: SSO vs QLD")
    print("=" * 84)
    print(
        f"\nCore already holds {CORE_WEIGHTS['qqqm']:.0%} QQQM + {CORE_WEIGHTS['smh']:.0%} SMH "
        f"({CORE_WEIGHTS['qqqm'] + CORE_WEIGHTS['smh']:.0%} tech/growth)."
    )
    print(f"Regime-QLD sleeve ↔ QQQM correlation: {qld_qqqm:.3f}")
    print(
        f"Portfolio A tech concentration: {portfolio_a.tech_variance_explained_pct:.1f}%  |  "
        f"Portfolio B: {portfolio_b.tech_variance_explained_pct:.1f}% "
        f"(+{d_tech:.1f} pp)"
    )

    if qld_qqqm >= CORRELATION_FLAG_THRESHOLD and d_sharpe < 0.10:
        verdict = (
            "KEEP SSO SLEEVE. Regime-QLD is highly correlated with QQQM and adds "
            "leverage on exposure you already own via the core. The marginal Sharpe "
            f"gain ({d_sharpe:+.3f}) does not justify increased Nasdaq concentration."
        )
    elif d_sharpe > 0.10 and qld_qqqm < CORRELATION_FLAG_THRESHOLD:
        verdict = (
            "QLD SLEEVE MAY ADD DIFFERENTIATED RETURN. Lower overlap with QQQM "
            f"({qld_qqqm:.3f}) and meaningful Sharpe uplift ({d_sharpe:+.3f})."
        )
    elif d_sharpe > 0.05:
        verdict = (
            f"QLD improves returns/Sharpe ({d_sharpe:+.3f}) but with "
            f"{d_tech:+.1f} pp more tech variance explained — "
            "mostly amplified Nasdaq, not differentiated alpha."
        )
    else:
        verdict = (
            "KEEP SSO SLEEVE. QLD does not improve portfolio-level Sharpe enough "
            "to offset redundant Nasdaq exposure from QQQM/SMH core."
        )
    print(f"\n{verdict}")
    print("=" * 84)


def plot_rolling_correlations(
    sso_eq: pd.Series,
    qld_eq: pd.Series,
    qqqm_close: pd.Series,
    out_path: Path,
) -> None:
    """Rolling correlation of each sleeve to QQQM."""
    fig, ax = plt.subplots(figsize=(12, 5))
    sso_roll = rolling_correlation_to_qqqm(sso_eq, qqqm_close)
    qld_roll = rolling_correlation_to_qqqm(qld_eq, qqqm_close)
    ax.plot(sso_roll.index, sso_roll, label="Regime-SSO sleeve vs QQQM", linewidth=1.5)
    ax.plot(qld_roll.index, qld_roll, label="Regime-QLD sleeve vs QQQM", linewidth=1.5)
    ax.axhline(CORRELATION_FLAG_THRESHOLD, color="red", linestyle="--", alpha=0.7,
               label=f"Overlap flag ({CORRELATION_FLAG_THRESHOLD:.0%})")
    ax.axhline(0, color="gray", linestyle=":", alpha=0.5)
    ax.set_ylabel("Rolling correlation")
    ax.set_title(f"Rolling {ROLLING_CORR_WINDOW}d Correlation: Sleeves vs QQQM Core")
    ax.legend()
    ax.grid(alpha=0.25)
    plt.tight_layout()
    plt.savefig(out_path, dpi=160)
    plt.close()


def plot_equity_curves(portfolio_a: PortfolioResult, portfolio_b: PortfolioResult, out_path: Path) -> None:
    """Portfolio A vs B equity curves."""
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(portfolio_a.equity.index, portfolio_a.equity, label=portfolio_a.name, linewidth=2)
    ax.plot(portfolio_b.equity.index, portfolio_b.equity, label=portfolio_b.name, linewidth=2)
    ax.set_yscale("log")
    ax.set_ylabel("Portfolio Value ($)")
    ax.set_title("Portfolio Equity: Regime-SSO Sleeve (A) vs Regime-QLD Sleeve (B)")
    ax.legend()
    ax.grid(alpha=0.25, which="both")
    plt.tight_layout()
    plt.savefig(out_path, dpi=160)
    plt.close()


def plot_drawdown_comparison(
    portfolio_a: PortfolioResult,
    portfolio_b: PortfolioResult,
    out_path: Path,
) -> None:
    """Drawdown comparison A vs B."""
    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(portfolio_a.drawdown_series.index, portfolio_a.drawdown_series * 100,
            label=portfolio_a.name, linewidth=1.5)
    ax.plot(portfolio_b.drawdown_series.index, portfolio_b.drawdown_series * 100,
            label=portfolio_b.name, linewidth=1.5)
    ax.set_ylabel("Drawdown (%)")
    ax.set_title("Portfolio Drawdown: A (SSO sleeve) vs B (QLD sleeve)")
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

    initial_capital = float(config["backtest"]["initial_capital"])
    rf = float(config["metrics"]["risk_free_rate"])
    start = config["backtest"]["start_date"]

    print("\n=== Portfolio QLD Marginal Benefit Analysis (backtest only) ===")
    print("Portfolio A: 65% core (QQQM 30%, SMH 20%, FSPGX 15%) + 25% regime-SSO + 10% cash")
    print("Portfolio B: Same core + 25% regime-QLD + 10% cash")
    print(f"Sleeve frictions: {REALISTIC_FRICTION}")
    print(f"Cash yield: {CASH_YIELD:.1%}")

    qqqm_close, qqqm_note = fetch_core_close("QQQM", "QQQ", start=start)
    smh_close, smh_note = fetch_core_close("SMH", None, start=start)
    fspgx_close, fspgx_note = fetch_core_close("FSPGX", "IWF", start=start)
    print(f"\nData notes:")
    print(f"  QQQM: {qqqm_note}")
    print(f"  SMH:  {smh_note}")
    print(f"  FSPGX: {fspgx_note}")

    sleeve_capital = initial_capital * SLEEVE_WEIGHT
    logger.info("Simulating regime-SSO sleeve")
    sso_sleeve_eq = run_regime_sleeve("SSO", config, sleeve_capital)
    logger.info("Simulating regime-QLD sleeve")
    qld_sleeve_eq = run_regime_sleeve("QLD", config, sleeve_capital)

    eq_a = build_portfolio_equity(qqqm_close, smh_close, fspgx_close, sso_sleeve_eq, initial_capital)
    eq_b = build_portfolio_equity(qqqm_close, smh_close, fspgx_close, qld_sleeve_eq, initial_capital)

    common_idx = eq_a.index.intersection(eq_b.index)
    eq_a = eq_a.reindex(common_idx).dropna()
    eq_b = eq_b.reindex(common_idx).dropna()
    qqqm_aligned = qqqm_close.reindex(common_idx).ffill()
    smh_aligned = smh_close.reindex(common_idx).ffill()

    qqqm_ret = qqqm_aligned.pct_change()
    smh_ret = smh_aligned.pct_change()

    portfolio_a = compute_portfolio_result(
        "Portfolio A (regime-SSO)", "SSO", eq_a, qqqm_ret, smh_ret, rf,
    )
    portfolio_b = compute_portfolio_result(
        "Portfolio B (regime-QLD)", "QLD", eq_b, qqqm_ret, smh_ret, rf,
    )

    corr = correlation_matrix(
        sso_sleeve_eq.reindex(common_idx),
        qld_sleeve_eq.reindex(common_idx),
        qqqm_aligned,
    )

    print_metrics_report(portfolio_a, portfolio_b)
    print_correlation_report(corr)
    print_marginal_benefit(portfolio_a, portfolio_b)
    print_recommendation(portfolio_a, portfolio_b, corr)

    # Save CSVs
    metrics_rows = []
    for port in (portfolio_a, portfolio_b):
        for row in period_metrics_table(port.equity, rf):
            metrics_rows.append({"portfolio": port.name, "sleeve": port.sleeve, **row})
    metrics_df = pd.DataFrame(metrics_rows)
    metrics_path = out_results / "portfolio_qld_marginal_benefit_metrics.csv"
    metrics_df.to_csv(metrics_path, index=False)

    corr_path = out_results / "portfolio_qld_sleeve_correlation_matrix.csv"
    corr.to_csv(corr_path)

    summary = pd.DataFrame(
        [
            {
                "portfolio": portfolio_a.name,
                "sleeve": "SSO",
                "total_return": portfolio_a.total_return,
                "annualized_return": portfolio_a.annualized_return,
                "sharpe": portfolio_a.sharpe,
                "max_drawdown": portfolio_a.max_drawdown,
                "tech_variance_explained_pct": portfolio_a.tech_variance_explained_pct,
                "nasdaq_variance_explained_pct": portfolio_a.nasdaq_variance_explained_pct,
            },
            {
                "portfolio": portfolio_b.name,
                "sleeve": "QLD",
                "total_return": portfolio_b.total_return,
                "annualized_return": portfolio_b.annualized_return,
                "sharpe": portfolio_b.sharpe,
                "max_drawdown": portfolio_b.max_drawdown,
                "tech_variance_explained_pct": portfolio_b.tech_variance_explained_pct,
                "nasdaq_variance_explained_pct": portfolio_b.nasdaq_variance_explained_pct,
            },
        ]
    )
    summary_path = out_results / "portfolio_qld_marginal_benefit_summary.csv"
    summary.to_csv(summary_path, index=False)

    plot_rolling_correlations(
        sso_sleeve_eq.reindex(common_idx),
        qld_sleeve_eq.reindex(common_idx),
        qqqm_aligned,
        out_charts / "19_portfolio_sleeve_rolling_corr_qqqm.png",
    )
    plot_equity_curves(portfolio_a, portfolio_b, out_charts / "20_portfolio_equity_a_vs_b.png")
    plot_drawdown_comparison(portfolio_a, portfolio_b, out_charts / "21_portfolio_drawdown_a_vs_b.png")

    print(f"\nSaved: {metrics_path}")
    print(f"Saved: {corr_path}")
    print(f"Saved: {summary_path}")
    print(f"Saved charts: 19–21_portfolio_*.png")


if __name__ == "__main__":
    main()
