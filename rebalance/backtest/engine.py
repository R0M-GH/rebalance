"""Backtesting engine with transaction costs and minimum holding period."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd

from rebalance.strategy.regime import (
    StrategyVersion,
    compute_target_positions_adaptive,
    compute_target_positions_fixed,
)

logger = logging.getLogger(__name__)


@dataclass
class BacktestResult:
    """
    Container for backtest outputs.

    Attributes:
        equity_curve: Daily portfolio values.
        positions: Daily actual SSO allocation (0-1).
        target_positions: Daily target allocation before holding-period filter.
        trades: DataFrame of executed trades.
        regime_switches: DataFrame of regime change events.
        holding_periods: List of holding period lengths in days.
        spy_equity: SPY buy-and-hold equity curve.
        sso_equity: SSO buy-and-hold equity curve.
        params: Strategy parameters used.
        version: Strategy version ('fixed' or 'adaptive').
    """

    equity_curve: pd.Series
    positions: pd.Series
    target_positions: pd.Series
    trades: pd.DataFrame
    regime_switches: pd.DataFrame
    holding_periods: list[int] = field(default_factory=list)
    spy_equity: pd.Series | None = None
    sso_equity: pd.Series | None = None
    params: dict[str, Any] = field(default_factory=dict)
    version: StrategyVersion = "fixed"
    vix: pd.Series | None = None
    vix3m: pd.Series | None = None
    zscore: pd.Series | None = None


class BacktestEngine:
    """
    Simulate daily rebalancing of SSO/cash based on VIX regime signals.

    Enforces minimum holding period and proportional transaction costs.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        """
        Initialize engine with configuration.

        Args:
            config: Full application config from load_config().
        """
        self._config = config
        self._bt = config["backtest"]
        self._initial_capital = float(self._bt["initial_capital"])
        self._tx_cost = float(self._bt["transaction_cost_pct"])
        self._min_hold = int(self._bt["min_holding_days"])
        self._trend = config.get("trend_filter", {})

    def _apply_trend_filter(
        self,
        targets: pd.Series,
        spy: pd.Series,
    ) -> pd.Series:
        """
        Reduce SSO targets when SPY is below its moving average trend line.

        Args:
            targets: Raw VIX-based SSO targets in [0, 1].
            spy: SPY close price series aligned to targets.

        Returns:
            Trend-filtered target series.
        """
        if not self._trend.get("enabled", True):
            return targets

        window = int(self._trend.get("ma_window", 200))
        below_ma_multiplier = float(self._trend.get("below_ma_multiplier", 0.5))

        if window <= 0:
            logger.warning("trend_filter.ma_window must be positive; skipping trend filter")
            return targets

        ma = spy.rolling(window=window, min_periods=window).mean()
        below_ma = spy < ma

        filtered = targets.copy()
        apply_mask = below_ma & filtered.notna()
        filtered.loc[apply_mask] = filtered.loc[apply_mask] * below_ma_multiplier
        return filtered.clip(lower=0.0, upper=1.0)

    def _compute_targets(
        self,
        data: pd.DataFrame,
        version: StrategyVersion,
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
    ) -> pd.Series:
        """
        Compute daily target positions for the chosen strategy version.

        Args:
            data: Aligned market data with vix, vix3m, sso, spy columns.
            version: 'fixed' or 'adaptive'.
            buy_threshold: Required for fixed version.
            sell_threshold: Required for fixed version.

        Returns:
            Series of target position sizes indexed by date.
        """
        ts_cfg = self._config["term_structure"]

        if version == "fixed":
            if buy_threshold is None or sell_threshold is None:
                fixed = self._config["strategy_fixed"]
                buy_threshold = buy_threshold or fixed["default_buy_threshold"]
                sell_threshold = sell_threshold or fixed["default_sell_threshold"]
            raw_targets = compute_target_positions_fixed(
                data["vix"],
                data["vix3m"],
                buy_threshold,
                sell_threshold,
                ts_cfg,
            )
            return self._apply_trend_filter(raw_targets, data["spy"])

        adaptive_cfg = self._config["strategy_adaptive"]
        raw_targets = compute_target_positions_adaptive(
            data["vix"],
            data["vix3m"],
            window=adaptive_cfg["zscore_window"],
            adaptive_config=adaptive_cfg,
            ts_config=ts_cfg,
        )
        return self._apply_trend_filter(raw_targets, data["spy"])

    def run(
        self,
        data: pd.DataFrame,
        version: StrategyVersion = "fixed",
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
        start: str | None = None,
        end: str | None = None,
    ) -> BacktestResult:
        """
        Run daily-rebalance backtest on aligned market data.

        Args:
            data: DataFrame with columns vix, vix3m, sso, spy.
            version: Strategy version ('fixed' or 'adaptive').
            buy_threshold: VIX buy threshold for fixed version.
            sell_threshold: VIX sell threshold for fixed version.
            start: Optional slice start date.
            end: Optional slice end date.

        Returns:
            BacktestResult with equity curve, trades, and diagnostics.

        Raises:
            ValueError: If sliced data is empty.
        """
        df = data.copy()
        if start:
            df = df.loc[start:]
        if end:
            df = df.loc[:end]
        if df.empty:
            raise ValueError(f"No data in range {start} to {end}")

        targets = self._compute_targets(
            df, version, buy_threshold, sell_threshold
        )

        n = len(df)
        cash = self._initial_capital
        shares = 0.0
        current_alloc = 0.0
        days_since_trade = self._min_hold

        equity: list[float] = []
        positions: list[float] = []
        actual_targets: list[float] = []
        trade_records: list[dict[str, Any]] = []
        regime_records: list[dict[str, Any]] = []
        holding_periods: list[int] = []
        days_in_regime = 0
        prev_regime: Literal["long", "cash", "partial"] | None = None

        sso_prices = df["sso"].values
        spy_prices = df["spy"].values
        dates = df.index

        spy_shares = self._initial_capital / spy_prices[0]
        sso_shares = self._initial_capital / sso_prices[0]
        spy_equity: list[float] = []
        sso_equity: list[float] = []

        for i in range(n):
            price = sso_prices[i]
            target = targets.iloc[i]

            if np.isnan(target):
                # Warm-up period: stay in cash
                target = 0.0

            portfolio_value = cash + shares * price
            actual_targets.append(target)

            # Minimum holding period gate
            can_trade = days_since_trade >= self._min_hold
            effective_target = target if can_trade else current_alloc

            # Rebalance if allocation changed meaningfully
            if abs(effective_target - current_alloc) > 1e-6 and can_trade:
                target_value = portfolio_value * effective_target
                current_value = shares * price
                trade_value = target_value - current_value

                if abs(trade_value) > 0:
                    cost = abs(trade_value) * self._tx_cost
                    if trade_value > 0:
                        # Buy SSO
                        affordable = trade_value - cost
                        if affordable > 0:
                            new_shares = affordable / price
                            shares += new_shares
                            cash -= trade_value
                    else:
                        # Sell SSO
                        sell_shares = min(shares, abs(trade_value) / price)
                        proceeds = sell_shares * price - cost
                        shares -= sell_shares
                        cash += proceeds

                    if days_in_regime > 0:
                        holding_periods.append(days_in_regime)

                    trade_records.append(
                        {
                            "date": dates[i],
                            "action": "buy" if trade_value > 0 else "sell",
                            "trade_value": trade_value,
                            "cost": cost,
                            "target_alloc": effective_target,
                            "vix": df["vix"].iloc[i],
                            "portfolio_value": cash + shares * price,
                        }
                    )
                    days_since_trade = 0
                    current_alloc = effective_target

            portfolio_value = cash + shares * price
            current_alloc = (
                (shares * price) / portfolio_value if portfolio_value > 0 else 0.0
            )
            equity.append(portfolio_value)
            positions.append(current_alloc)
            days_since_trade += 1

            # Regime tracking
            if current_alloc >= 0.5:
                regime: Literal["long", "cash", "partial"] = "long"
            elif current_alloc <= 0.05:
                regime = "cash"
            else:
                regime = "partial"

            if prev_regime is not None and regime != prev_regime:
                regime_records.append(
                    {
                        "date": dates[i],
                        "from_regime": prev_regime,
                        "to_regime": regime,
                        "vix": df["vix"].iloc[i],
                        "position": current_alloc,
                    }
                )
                days_in_regime = 1
            else:
                days_in_regime += 1

            prev_regime = regime
            spy_equity.append(spy_shares * spy_prices[i])
            sso_equity.append(sso_shares * sso_prices[i])

        if days_in_regime > 0:
            holding_periods.append(days_in_regime)

        equity_series = pd.Series(equity, index=dates, name="equity")
        position_series = pd.Series(positions, index=dates, name="position")
        target_series = pd.Series(actual_targets, index=dates, name="target")

        from rebalance.strategy.regime import compute_rolling_zscore

        zscore = compute_rolling_zscore(
            df["vix"],
            window=self._config["strategy_adaptive"]["zscore_window"],
        )

        params: dict[str, Any] = {"version": version}
        if version == "fixed":
            params["buy_threshold"] = buy_threshold
            params["sell_threshold"] = sell_threshold

        return BacktestResult(
            equity_curve=equity_series,
            positions=position_series,
            target_positions=target_series,
            trades=pd.DataFrame(trade_records),
            regime_switches=pd.DataFrame(regime_records),
            holding_periods=holding_periods,
            spy_equity=pd.Series(spy_equity, index=dates, name="spy_equity"),
            sso_equity=pd.Series(sso_equity, index=dates, name="sso_equity"),
            params=params,
            version=version,
            vix=df["vix"],
            vix3m=df["vix3m"],
            zscore=zscore,
        )

    def parameter_sweep(
        self,
        data: pd.DataFrame,
        start: str | None = None,
        end: str | None = None,
    ) -> dict[tuple[int, int], BacktestResult]:
        """
        Sweep buy/sell thresholds for fixed-threshold strategy.

        Args:
            data: Aligned market data.
            start: Optional train period start.
            end: Optional train period end.

        Returns:
            Dict mapping (buy, sell) threshold pairs to BacktestResult.
        """
        fixed_cfg = self._config["strategy_fixed"]
        min_gap = fixed_cfg["min_threshold_gap"]
        results: dict[tuple[int, int], BacktestResult] = {}

        for buy in fixed_cfg["sweep_buy_range"]:
            for sell in fixed_cfg["sweep_sell_range"]:
                if sell > buy + min_gap:
                    try:
                        results[(buy, sell)] = self.run(
                            data,
                            version="fixed",
                            buy_threshold=float(buy),
                            sell_threshold=float(sell),
                            start=start,
                            end=end,
                        )
                    except Exception as exc:
                        logger.warning(
                            "Sweep failed for (%d, %d): %s", buy, sell, exc
                        )

        logger.info("Parameter sweep completed: %d combinations", len(results))
        return results
