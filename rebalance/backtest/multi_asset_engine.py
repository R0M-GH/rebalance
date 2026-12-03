"""Multi-asset backtest engine: SSO, SPY, and cash."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd

from rebalance.backtest.engine import BacktestResult
from rebalance.strategy.combined import compute_combined_targets, compute_vix_sso_targets
from rebalance.strategy.regime import compute_rolling_zscore

logger = logging.getLogger(__name__)

VixVersion = Literal["fixed", "adaptive"]
StrategyMode = Literal["vix_only", "combined"]


@dataclass
class MultiAssetResult:
    """Backtest result with SSO/SPY/cash allocation breakdown."""

    equity_curve: pd.Series
    weights: pd.DataFrame
    trades: pd.DataFrame
    spy_equity: pd.Series
    sso_equity: pd.Series
    params: dict[str, Any] = field(default_factory=dict)
    holding_periods: list[int] = field(default_factory=list)
    regime_switches: pd.DataFrame = field(default_factory=pd.DataFrame)


class MultiAssetEngine:
    """
    Backtest engine supporting VIX-only (SSO/cash) and combined (SSO/SPY/cash).

    Supports expanded parameter sweeps for fixed and adaptive VIX thresholds.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        """Initialize with application config."""
        self._config = config
        bt = config["backtest"]
        self._capital = float(bt["initial_capital"])
        self._tx_cost = float(bt["transaction_cost_pct"])
        self._min_hold = int(bt["min_holding_days"])

    def _target_weights(
        self,
        data: pd.DataFrame,
        mode: StrategyMode,
        version: VixVersion,
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
        buy_zscore: float | None = None,
        sell_zscore: float | None = None,
    ) -> pd.DataFrame:
        """Build daily target weight DataFrame (sso, spy, cash)."""
        if mode == "combined":
            return compute_combined_targets(
                data, self._config, version,
                buy_threshold, sell_threshold, buy_zscore, sell_zscore,
            )

        vix_sso = compute_vix_sso_targets(
            data, self._config, version,
            buy_threshold, sell_threshold, buy_zscore, sell_zscore,
        )
        return pd.DataFrame(
            {
                "sso": vix_sso.fillna(0.0),
                "spy": 0.0,
                "cash": 1.0 - vix_sso.fillna(0.0),
                "signal_count": 0,
                "vix_sso_weight": vix_sso,
            },
            index=data.index,
        )

    def run(
        self,
        data: pd.DataFrame,
        mode: StrategyMode = "vix_only",
        version: VixVersion = "fixed",
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
        buy_zscore: float | None = None,
        sell_zscore: float | None = None,
        start: str | None = None,
        end: str | None = None,
    ) -> MultiAssetResult:
        """
        Run multi-asset daily rebalance backtest.

        Args:
            data: Aligned OHLCV data.
            mode: 'vix_only' or 'combined' (with defensive signals).
            version: 'fixed' or 'adaptive' VIX logic.
            buy_threshold: Fixed VIX buy threshold.
            sell_threshold: Fixed VIX sell threshold.
            buy_zscore: Adaptive buy z-score.
            sell_zscore: Adaptive sell z-score.
            start: Optional start date.
            end: Optional end date.

        Returns:
            MultiAssetResult with equity curve and weight history.
        """
        df = data.copy()
        if start:
            df = df.loc[start:]
        if end:
            df = df.loc[:end]
        if df.empty:
            raise ValueError("Empty data slice")

        targets = self._target_weights(
            df, mode, version,
            buy_threshold, sell_threshold, buy_zscore, sell_zscore,
        )

        cash = self._capital
        sso_shares = 0.0
        spy_shares = 0.0
        days_since_trade = self._min_hold
        current_w = {"sso": 0.0, "spy": 0.0, "cash": 1.0}

        equity: list[float] = []
        weight_rows: list[dict[str, float]] = []
        trades: list[dict[str, Any]] = []
        dates = df.index

        sso_p = df["sso"].values
        spy_p = df["spy"].values

        spy_bh = self._capital / spy_p[0]
        sso_bh = self._capital / sso_p[0]
        spy_equity: list[float] = []
        sso_equity: list[float] = []

        for i in range(len(df)):
            port = cash + sso_shares * sso_p[i] + spy_shares * spy_p[i]
            tgt = {
                "sso": targets["sso"].iloc[i],
                "spy": targets["spy"].iloc[i],
                "cash": targets["cash"].iloc[i],
            }

            can_trade = days_since_trade >= self._min_hold
            eff = tgt if can_trade else current_w

            # Rebalance if any weight shifted meaningfully
            needs = can_trade and any(
                abs(eff[k] - current_w[k]) > 0.01 for k in ("sso", "spy", "cash")
            )

            if needs:
                port = cash + sso_shares * sso_p[i] + spy_shares * spy_p[i]
                tgt_sso_val = port * eff["sso"]
                tgt_spy_val = port * eff["spy"]
                cur_sso = sso_shares * sso_p[i]
                cur_spy = spy_shares * spy_p[i]

                for asset, price, cur_val, tgt_val in [
                    ("sso", sso_p[i], cur_sso, tgt_sso_val),
                    ("spy", spy_p[i], cur_spy, tgt_spy_val),
                ]:
                    delta = tgt_val - cur_val
                    if abs(delta) < 1:
                        continue
                    cost = abs(delta) * self._tx_cost
                    if delta > 0:
                        buy_amt = delta - cost
                        if buy_amt > 0:
                            if asset == "sso":
                                sso_shares += buy_amt / price
                            else:
                                spy_shares += buy_amt / price
                            cash -= delta
                    else:
                        if asset == "sso":
                            sell = min(sso_shares, abs(delta) / price)
                            sso_shares -= sell
                        else:
                            sell = min(spy_shares, abs(delta) / price)
                            spy_shares -= sell
                        cash += abs(delta) - cost
                    trades.append(
                        {"date": dates[i], "asset": asset,
                         "action": "buy" if delta > 0 else "sell",
                         "value": delta, "cost": cost}
                    )

                days_since_trade = 0
                current_w = eff.copy()

            port = cash + sso_shares * sso_p[i] + spy_shares * spy_p[i]
            if port > 0:
                current_w = {
                    "sso": sso_shares * sso_p[i] / port,
                    "spy": spy_shares * spy_p[i] / port,
                    "cash": cash / port,
                }

            equity.append(port)
            weight_rows.append({**current_w, "signal_count": targets["signal_count"].iloc[i]})
            days_since_trade += 1
            spy_equity.append(spy_bh * spy_p[i])
            sso_equity.append(sso_bh * sso_p[i])

        params: dict[str, Any] = {
            "mode": mode,
            "version": version,
            "buy_threshold": buy_threshold,
            "sell_threshold": sell_threshold,
            "buy_zscore": buy_zscore,
            "sell_zscore": sell_zscore,
        }

        return MultiAssetResult(
            equity_curve=pd.Series(equity, index=dates, name="equity"),
            weights=pd.DataFrame(weight_rows, index=dates),
            trades=pd.DataFrame(trades),
            spy_equity=pd.Series(spy_equity, index=dates),
            sso_equity=pd.Series(sso_equity, index=dates),
            params=params,
        )

    def to_backtest_result(self, result: MultiAssetResult) -> BacktestResult:
        """Convert MultiAssetResult to BacktestResult for metrics compatibility."""
        return BacktestResult(
            equity_curve=result.equity_curve,
            positions=result.weights["sso"],
            target_positions=result.weights["sso"],
            trades=result.trades,
            regime_switches=pd.DataFrame(),
            spy_equity=result.spy_equity,
            sso_equity=result.sso_equity,
            params=result.params,
            version=result.params.get("version", "fixed"),
        )

    def sweep_fixed(
        self,
        data: pd.DataFrame,
        mode: StrategyMode = "vix_only",
        start: str | None = None,
        end: str | None = None,
    ) -> dict[tuple[int, int], MultiAssetResult]:
        """Sweep fixed VIX buy/sell thresholds."""
        cfg = self._config["strategy_fixed"]
        min_gap = cfg["min_threshold_gap"]
        results: dict[tuple[int, int], MultiAssetResult] = {}

        for buy in cfg["sweep_buy_range"]:
            for sell in cfg["sweep_sell_range"]:
                if sell > buy + min_gap:
                    results[(buy, sell)] = self.run(
                        data, mode=mode, version="fixed",
                        buy_threshold=float(buy), sell_threshold=float(sell),
                        start=start, end=end,
                    )
        logger.info("Fixed sweep (%s): %d combos", mode, len(results))
        return results

    def sweep_adaptive(
        self,
        data: pd.DataFrame,
        mode: StrategyMode = "vix_only",
        start: str | None = None,
        end: str | None = None,
    ) -> dict[tuple[float, float], MultiAssetResult]:
        """Sweep adaptive z-score buy/sell thresholds."""
        cfg = self._config["strategy_adaptive"]
        results: dict[tuple[float, float], MultiAssetResult] = {}

        for buy_z in cfg["sweep_buy_zscore"]:
            for sell_z in cfg["sweep_sell_zscore"]:
                if sell_z > buy_z + 0.25:
                    results[(buy_z, sell_z)] = self.run(
                        data, mode=mode, version="adaptive",
                        buy_zscore=buy_z, sell_zscore=sell_z,
                        start=start, end=end,
                    )
        logger.info("Adaptive sweep (%s): %d combos", mode, len(results))
        return results
