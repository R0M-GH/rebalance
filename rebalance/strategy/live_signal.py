"""Live Option B signal generation (QQQ MA gate + VIX z-score amplifier, QLD sleeve)."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from rebalance.config import load_config
from rebalance.data.fetcher import DataFetcher
from rebalance.strategy.regime import compute_rolling_zscore


@dataclass
class LiveSignal:
    """Container for computed live signal diagnostics."""

    as_of: str
    regime: str
    sleeve_ticker: str
    target_qld_pct: float
    current_qld_pct: float | None
    recommended_action: str
    vix: float
    vix_zscore: float
    qqq_price: float
    qqq_ma200: float
    qqq_vs_ma200: float
    qqq_vs_ma200_pct: float
    downtrend_weight: float
    uptrend_normal: float
    vix_amplifier_max: float
    amplifier_factor: float
    z_buy: float
    z_sell: float
    reasoning: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize signal container to dictionary."""
        return asdict(self)


def compute_option_b_signal(
    data: pd.DataFrame,
    config: dict[str, Any],
    *,
    current_qld_pct: float | None = None,
) -> LiveSignal:
    """
    Compute current Option B target for the active sleeve from gate + VIX series.

    Args:
        data: DataFrame with columns ``gate`` (QQQ) and ``vix``.
        config: Full application configuration.
        current_qld_pct: Optional current sleeve allocation in [0, 1].
    """
    live_cfg = config["live_trading"]
    ma_window = int(live_cfg.get("ma_window", 200))
    z_window = int(live_cfg.get("vix_zscore_window", 252))
    downtrend_weight = float(live_cfg["downtrend_weight"])
    uptrend_normal = float(live_cfg["uptrend_normal"])
    vix_amp_max = float(live_cfg["vix_amplifier_max"])
    z_buy = float(live_cfg.get("z_buy", config["strategy_adaptive"]["zscore_buy_threshold"]))
    z_sell = float(
        live_cfg.get("z_sell", config["strategy_adaptive"]["zscore_sell_threshold"])
    )
    sleeve_ticker = str(live_cfg.get("sleeve_ticker", "QLD"))
    deadband = float(live_cfg.get("position_change_threshold", 0.08))

    gate_col = "gate" if "gate" in data.columns else "spy"
    gate = data[gate_col].astype(float)
    vix = data["vix"].astype(float)

    ma = gate.rolling(window=ma_window, min_periods=ma_window).mean()
    zscore = compute_rolling_zscore(vix, window=z_window)

    latest_idx = data.index[-1]
    latest_gate = float(gate.iloc[-1])
    latest_vix = float(vix.iloc[-1])
    latest_ma = float(ma.iloc[-1]) if not np.isnan(ma.iloc[-1]) else float("nan")
    latest_z = float(zscore.iloc[-1]) if not np.isnan(zscore.iloc[-1]) else float("nan")

    if np.isnan(latest_ma):
        regime = "unknown"
        target = downtrend_weight
        amp_factor = 1.0
        gate_vs_ma = float("nan")
        reasoning = "Insufficient MA200 history; using defensive sleeve weight."
    else:
        gate_vs_ma = latest_gate / latest_ma - 1.0
        if latest_gate < latest_ma:
            regime = "downtrend"
            target = downtrend_weight
            amp_factor = 1.0
            reasoning = (
                f"QQQ below MA200 ({gate_vs_ma:+.1%}); defensive {sleeve_ticker} "
                f"weight {downtrend_weight:.0%}."
            )
        else:
            regime = "uptrend"
            if np.isnan(latest_z):
                fear = 0.0
            else:
                denom = max(1e-9, z_sell - z_buy)
                fear = float(min(1.0, max(0.0, (latest_z - z_buy) / denom)))
            amp_factor = 1.0 + fear * (vix_amp_max - 1.0)
            target = min(1.0, max(0.0, uptrend_normal * amp_factor))
            reasoning = (
                f"QQQ above MA200 ({gate_vs_ma:+.1%}); VIX z={latest_z:.2f} "
                f"→ fear amp {amp_factor:.2f}x → target {target:.0%} {sleeve_ticker}."
            )

    recommended_action = build_recommended_action(
        target,
        current_qld_pct,
        sleeve_ticker,
        deadband,
    )

    return LiveSignal(
        as_of=str(pd.Timestamp(latest_idx).date()),
        regime=regime,
        sleeve_ticker=sleeve_ticker,
        target_qld_pct=float(target),
        current_qld_pct=current_qld_pct,
        recommended_action=recommended_action,
        vix=latest_vix,
        vix_zscore=latest_z,
        qqq_price=latest_gate,
        qqq_ma200=latest_ma,
        qqq_vs_ma200=float(gate_vs_ma),
        qqq_vs_ma200_pct=float(gate_vs_ma * 100.0) if not np.isnan(gate_vs_ma) else float("nan"),
        downtrend_weight=downtrend_weight,
        uptrend_normal=uptrend_normal,
        vix_amplifier_max=vix_amp_max,
        amplifier_factor=float(amp_factor),
        z_buy=z_buy,
        z_sell=z_sell,
        reasoning=reasoning,
    )


def build_recommended_action(
    target_pct: float,
    current_pct: float | None,
    sleeve_ticker: str,
    deadband: float,
) -> str:
    """Map target vs current sleeve allocation to a human-readable action."""
    target_label = f"{target_pct:.0%}"
    if current_pct is None:
        return f"SET {sleeve_ticker} to {target_label} (current position unknown)"
    if abs(target_pct - current_pct) <= deadband:
        return f"HOLD {sleeve_ticker}"
    if current_pct < target_pct:
        return f"ADD {sleeve_ticker} to {target_label}"
    return f"TRIM {sleeve_ticker} to {target_label}"


def load_my_positions(config: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    """Load manual position tracking YAML."""
    rel = str(config.get("data", {}).get("positions_file", "my_positions.yaml"))
    pos_path = path or Path(rel)
    if not pos_path.is_absolute():
        pos_path = Path.cwd() / pos_path
    if not pos_path.exists():
        return {"sleeve_ticker": config["live_trading"].get("sleeve_ticker", "QLD")}
    with pos_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return data


def compute_current_qld_pct(
    positions: dict[str, Any],
    config: dict[str, Any],
) -> float | None:
    """
    Compute current leveraged-sleeve allocation as fraction of the sleeve bucket.

    Counts QLD + rolled tickers (e.g. SSO) vs total portfolio × sleeve_weight.
    """
    from rebalance.portfolio.summary import (
        normalize_holdings,
        roll_holdings,
        sleeve_rollup_map,
        total_portfolio_value,
    )

    raw = normalize_holdings(positions)
    total = total_portfolio_value(raw, positions)
    if total <= 0:
        return None
    rolled, _ = roll_holdings(raw, sleeve_rollup_map(config))
    leveraged = float(rolled.get("QLD", 0))
    if leveraged <= 0:
        qld_value = positions.get("qld_value_usd")
        if qld_value is not None:
            leveraged = float(qld_value)
        if leveraged <= 0:
            return None
    sleeve_weight = float(config["live_trading"].get("sleeve_weight", 0.25))
    sleeve_bucket = total * sleeve_weight
    if sleeve_bucket <= 0:
        return None
    return float(np.clip(leveraged / sleeve_bucket, 0.0, 1.0))


def get_current_signal(
    config: dict[str, Any] | None = None,
    config_path: str | None = None,
    positions_path: Path | None = None,
) -> dict[str, Any]:
    """
    Compute and return current live signal dictionary.

    Returns:
        Dict with regime, QLD target/current %, QQQ/VIX diagnostics, and action.
    """
    cfg = config or load_config(config_path)
    positions = load_my_positions(cfg, positions_path)
    current_qld_pct = compute_current_qld_pct(positions, cfg)
    data = DataFetcher(cfg).fetch_live_signal_data()
    signal = compute_option_b_signal(data, cfg, current_qld_pct=current_qld_pct)
    result = signal.to_dict()
    # Backward-compatible aliases for callers expecting old field names.
    result["target_position_pct"] = result["target_qld_pct"]
    return result
