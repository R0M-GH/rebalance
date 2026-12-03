"""Multi-instrument leveraged ETF regime-switching logic (research only)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from rebalance.backtest.metrics import (
    TRADING_DAYS_PER_YEAR,
    annualized_return,
    max_drawdown,
    sharpe_ratio,
    total_return,
)
from rebalance.strategy.regime import compute_rolling_zscore

OPTION_B_DEFAULTS = dict(
    downtrend_weight=0.30,
    uptrend_normal=0.85,
    vix_amplifier_max=1.35,
    z_buy=-0.5,
    z_sell=1.0,
    ma_window=200,
    vix_zscore_window=252,
)

LAG_GRID = (0, 1, 2)
DEADBAND_GRID = (0.0, 0.05, 0.08, 0.10)
SIZING_GRID: tuple[float | None, ...] = (None, 0.25, 0.20)

REALISTIC_FRICTION = dict(
    execution_lag_days=1,
    action_deadband=0.08,
    sizing_step=0.25,
    extra_slippage_bps=10.0,
)


@dataclass(frozen=True)
class InstrumentSpec:
    """Configuration for a leveraged ETF regime strategy."""

    name: str
    etf_ticker: str
    gate_ticker: str
    expense_ratio: float
    inception: str
    leverage_label: str
    vol_source: str = "VIX"


INSTRUMENTS: dict[str, InstrumentSpec] = {
    "SSO": InstrumentSpec(
        name="SSO",
        etf_ticker="SSO",
        gate_ticker="SPY",
        expense_ratio=0.0089,
        inception="2006-11-21",
        leverage_label="2x S&P 500",
        vol_source="VIX",
    ),
    "QLD": InstrumentSpec(
        name="QLD",
        etf_ticker="QLD",
        gate_ticker="QQQ",
        expense_ratio=0.0095,
        inception="2007-06-19",
        leverage_label="2x Nasdaq-100",
        vol_source="VIX",
    ),
    "TQQQ": InstrumentSpec(
        name="TQQQ",
        etf_ticker="TQQQ",
        gate_ticker="QQQ",
        expense_ratio=0.0084,
        inception="2010-02-11",
        leverage_label="3x Nasdaq-100",
        vol_source="VIX",
    ),
    "SOXL": InstrumentSpec(
        name="SOXL",
        etf_ticker="SOXL",
        gate_ticker="SMH",
        expense_ratio=0.0075,
        inception="2010-03-11",
        leverage_label="3x Semiconductors",
        vol_source="SMH_REALIZED",
    ),
}


def round_target_weight(target: float, step: float | None) -> float:
    """Round target to nearest sizing increment in [0, 1]."""
    if pd.isna(target):
        return float("nan")
    if step is None or step <= 0:
        return float(np.clip(target, 0.0, 1.0))
    rounded = round(target / step) * step
    return float(np.clip(rounded, 0.0, 1.0))


def smh_realized_vol_proxy(smh: pd.Series, window: int = 21) -> pd.Series:
    """Annualized SMH realized vol (percent) as semiconductor fear proxy."""
    returns = smh.pct_change()
    return returns.rolling(window, min_periods=window).std() * np.sqrt(252) * 100.0


def fetch_yfinance_ohlc(
    ticker: str,
    start: str = "2010-01-01",
    end: str | None = None,
) -> pd.DataFrame:
    """Download adjusted OHLC for a single ticker."""
    end_str = end or pd.Timestamp.today().strftime("%Y-%m-%d")
    raw = yf.download(ticker, start=start, end=end_str, progress=False, auto_adjust=True)
    if raw.empty:
        raise RuntimeError(f"No data returned for {ticker}")
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    raw.index = pd.to_datetime(raw.index).tz_localize(None)
    return raw[["Open", "Close"]].copy()


def fetch_semiconductor_vol_proxy(
    smh: pd.Series,
    start: str,
    end: str | None = None,
) -> tuple[pd.Series, str]:
    """
    Return semiconductor volatility series and label describing the source.

    Tries ^SOX index first; falls back to SMH realized vol.
    """
    try:
        sox = fetch_yfinance_ohlc("^SOX", start=start, end=end)["Close"]
        if len(sox.dropna()) >= 252:
            return sox.rename("semivol"), "^SOX"
    except RuntimeError:
        pass
    return smh_realized_vol_proxy(smh).rename("semivol"), "SMH realized vol (21d)"


def build_regime_targets(
    gate: pd.Series,
    vol: pd.Series,
    *,
    downtrend_weight: float = OPTION_B_DEFAULTS["downtrend_weight"],
    uptrend_normal: float = OPTION_B_DEFAULTS["uptrend_normal"],
    vix_amplifier_max: float = OPTION_B_DEFAULTS["vix_amplifier_max"],
    z_buy: float = OPTION_B_DEFAULTS["z_buy"],
    z_sell: float = OPTION_B_DEFAULTS["z_sell"],
    ma_window: int = OPTION_B_DEFAULTS["ma_window"],
    zscore_window: int = OPTION_B_DEFAULTS["vix_zscore_window"],
) -> pd.Series:
    """
    Inverted Option B targets: gate asset MA200 regime + vol fear amplifier.

    Args:
        gate: Benchmark price series for MA200 regime gate.
        vol: Volatility/fear series for z-score amplifier (VIX or sector proxy).

    Returns:
        Daily target weights in [0, 1].
    """
    aligned = pd.concat([gate.rename("gate"), vol.rename("vol")], axis=1).dropna()
    ma200 = aligned["gate"].rolling(window=ma_window, min_periods=ma_window).mean()
    zscore = compute_rolling_zscore(aligned["vol"], window=zscore_window)

    denom = max(1e-9, z_sell - z_buy)
    fear = ((zscore - z_buy) / denom).clip(lower=0.0, upper=1.0)
    amp = 1.0 + fear * (vix_amplifier_max - 1.0)
    uptrend_target = (uptrend_normal * amp).clip(lower=0.0, upper=1.0)

    targets = pd.Series(
        np.where(aligned["gate"] < ma200, downtrend_weight, uptrend_target),
        index=aligned.index,
        dtype=float,
    )
    return targets.where(ma200.notna(), downtrend_weight).clip(lower=0.0, upper=1.0)


def count_regime_switches(gate: pd.Series, ma_window: int = 200) -> int:
    """Count MA200 regime flips (above/below)."""
    ma = gate.rolling(window=ma_window, min_periods=ma_window).mean()
    valid = gate.notna() & ma.notna()
    regime = (gate >= ma).astype(int)
    regime = regime.where(valid)
    return int(regime.diff().abs().dropna().sum())


def regime_switches_per_year(gate: pd.Series, ma_window: int = 200) -> float:
    """Annualized MA200 regime switches."""
    if gate.empty:
        return 0.0
    n_years = (gate.index[-1] - gate.index[0]).days / 365.25
    if n_years <= 0:
        return 0.0
    return count_regime_switches(gate, ma_window) / n_years


@dataclass
class SimResult:
    """Friction-aware backtest result."""

    instrument: str
    execution_lag_days: int
    action_deadband: float
    sizing_step: float | None
    total_return: float
    annualized_return: float
    sharpe: float
    max_drawdown: float
    max_drawdown_duration: int
    num_trades: int
    regime_switches_per_year: float
    allocation_changes_per_year: float
    equity: pd.Series
    drawdown_series: pd.Series
    trade_dates: list[pd.Timestamp]
    vol_proxy_label: str = "VIX"

    @property
    def label(self) -> str:
        step = "cont" if self.sizing_step is None else f"{self.sizing_step:.0%}"
        return (
            f"lag={self.execution_lag_days}d "
            f"db={self.action_deadband:.0%} "
            f"step={step}"
        )


def simulate_leveraged_execution(
    etf_open: pd.Series,
    etf_close: pd.Series,
    targets: pd.Series,
    gate: pd.Series,
    config: dict[str, Any],
    *,
    instrument: str = "SSO",
    execution_lag_days: int = 0,
    action_deadband: float = 0.0,
    sizing_step: float | None = None,
    extra_slippage_bps: float = 0.0,
    expense_ratio: float = 0.0,
    vol_proxy_label: str = "VIX",
) -> SimResult:
    """
    Simulate leveraged ETF/cash with realistic execution frictions.

    Trades execute at next-day open when execution_lag_days >= 1; same-day close
    when lag=0. Daily ETF expense ratio drag applied to invested portion.
    """
    bt = config["backtest"]
    initial_capital = float(bt["initial_capital"])
    tx_cost = float(bt["transaction_cost_pct"]) + extra_slippage_bps / 10_000.0
    min_hold = int(bt["min_holding_days"])
    daily_expense = expense_ratio / TRADING_DAYS_PER_YEAR

    idx = targets.index.intersection(etf_open.index).intersection(etf_close.index)
    aligned_targets = targets.reindex(idx)
    open_px = etf_open.reindex(idx).astype(float)
    close_px = etf_close.reindex(idx).astype(float)
    gate_aligned = gate.reindex(idx)

    rounded = aligned_targets.apply(lambda w: round_target_weight(float(w), sizing_step))
    signal = rounded.shift(execution_lag_days)

    cash = initial_capital
    shares = 0.0
    current_alloc = 0.0
    days_since_trade = min_hold

    equity: list[float] = []
    trade_count = 0
    trade_dates: list[pd.Timestamp] = []

    for i, dt in enumerate(idx):
        close_price = float(close_px.iloc[i])
        open_price = float(open_px.iloc[i])
        raw_signal = signal.iloc[i]
        signal_target = 0.0 if pd.isna(raw_signal) else float(raw_signal)

        portfolio_value = cash + shares * close_price
        can_trade = days_since_trade >= min_hold

        if can_trade and abs(signal_target - current_alloc) > action_deadband:
            exec_price = open_price if execution_lag_days > 0 else close_price
            target_value = portfolio_value * signal_target
            current_value = shares * exec_price
            trade_value = target_value - current_value

            if abs(trade_value) > 1e-6 and exec_price > 0:
                cost = abs(trade_value) * tx_cost
                if trade_value > 0:
                    affordable = trade_value - cost
                    if affordable > 0:
                        shares += affordable / exec_price
                        cash -= trade_value
                else:
                    sell_shares = min(shares, abs(trade_value) / exec_price)
                    shares -= sell_shares
                    cash += sell_shares * exec_price - cost

                trade_count += 1
                trade_dates.append(pd.Timestamp(dt))
                days_since_trade = 0
                current_alloc = signal_target

        portfolio_value = cash + shares * close_price
        if portfolio_value > 0 and shares > 0 and daily_expense > 0:
            etf_weight = (shares * close_price) / portfolio_value
            portfolio_value *= 1.0 - etf_weight * daily_expense
            scale = portfolio_value / (cash + shares * close_price)
            cash *= scale
            shares *= scale

        current_alloc = (shares * close_price) / portfolio_value if portfolio_value > 0 else 0.0
        equity.append(portfolio_value)
        days_since_trade += 1

    eq = pd.Series(equity, index=idx, name="equity")
    dd_series = eq / eq.cummax() - 1.0
    rf = float(config["metrics"]["risk_free_rate"])
    dd, dd_dur = max_drawdown(eq)
    n_years = (idx[-1] - idx[0]).days / 365.25 if len(idx) > 1 else 0.0
    alloc_per_year = trade_count / n_years if n_years > 0 else 0.0

    return SimResult(
        instrument=instrument,
        execution_lag_days=execution_lag_days,
        action_deadband=action_deadband,
        sizing_step=sizing_step,
        total_return=total_return(eq),
        annualized_return=annualized_return(eq),
        sharpe=sharpe_ratio(eq, rf),
        max_drawdown=dd,
        max_drawdown_duration=dd_dur,
        num_trades=trade_count,
        regime_switches_per_year=regime_switches_per_year(gate_aligned),
        allocation_changes_per_year=alloc_per_year,
        equity=eq,
        drawdown_series=dd_series,
        trade_dates=trade_dates,
        vol_proxy_label=vol_proxy_label,
    )


def build_instrument_panel(
    spec: InstrumentSpec,
    start: str = "2010-01-01",
    end: str | None = None,
) -> tuple[pd.DataFrame, str]:
    """
    Fetch aligned panel for one instrument: ETF OHLC, gate, vol.

    Returns:
        Panel DataFrame and vol-proxy description label.
    """
    effective_start = max(pd.Timestamp(start), pd.Timestamp(spec.inception)).strftime("%Y-%m-%d")
    etf = fetch_yfinance_ohlc(spec.etf_ticker, start=effective_start, end=end)
    gate = fetch_yfinance_ohlc(spec.gate_ticker, start=effective_start, end=end)["Close"]
    vix = fetch_yfinance_ohlc("^VIX", start=effective_start, end=end)["Close"]

    panel = pd.DataFrame(
        {
            "etf_open": etf["Open"],
            "etf_close": etf["Close"],
            "gate": gate,
            "vix": vix,
        }
    ).dropna()

    vol_label = "VIX"
    if spec.vol_source == "SMH_REALIZED":
        smh = fetch_yfinance_ohlc("SMH", start=effective_start, end=end)["Close"]
        semivol, vol_label = fetch_semiconductor_vol_proxy(smh, start=effective_start, end=end)
        panel = panel.join(semivol, how="inner")
        panel["vol"] = panel["semivol"]
    else:
        panel["vol"] = panel["vix"]

    panel = panel.dropna()
    panel.index.name = "date"
    return panel, vol_label


def assess_sharpe_degradation(
    is_sharpe: float,
    oos_sharpe: float,
    threshold: float = 0.30,
) -> dict[str, Any]:
    """Flag OOS Sharpe degradation beyond threshold."""
    if is_sharpe == 0:
        degradation_pct = 0.0 if oos_sharpe >= 0 else 1.0
    else:
        degradation_pct = (is_sharpe - oos_sharpe) / abs(is_sharpe)
    flagged = degradation_pct > threshold
    return {
        "is_sharpe": is_sharpe,
        "oos_sharpe": oos_sharpe,
        "sharpe_degradation_pct": degradation_pct,
        "degradation_flagged": flagged,
    }


def slice_equity_metrics(
    equity: pd.Series,
    start: str,
    end: str | None,
    risk_free_rate: float,
) -> dict[str, float]:
    """Compute metrics for an equity curve slice."""
    end_ts = pd.Timestamp(end) if end else equity.index.max()
    seg = equity.loc[pd.Timestamp(start) : end_ts]
    if seg.empty or len(seg) < 2:
        return {"sharpe": float("nan"), "total_return": float("nan"), "annualized_return": float("nan")}
    dd, _ = max_drawdown(seg)
    return {
        "sharpe": sharpe_ratio(seg, risk_free_rate),
        "total_return": total_return(seg),
        "annualized_return": annualized_return(seg),
        "max_drawdown": dd,
    }
