"""Build enriched notify payload from live signal + portfolio context."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from rebalance.config import load_config
from rebalance.notify.positions_store import merge_positions
from rebalance.notify.snapshots import load_snapshots
from rebalance.portfolio.benchmark import build_benchmark_series
from rebalance.portfolio.model import resolve_prices, value_positions
from rebalance.portfolio.paycheck import plan_paycheck
from rebalance.portfolio.summary import build_portfolio_summary, portfolio_targets
from rebalance.portfolio.tax_lots import analyze_tax_lots
from rebalance.strategy.live_signal import compute_current_qld_pct


def load_positions_from_env() -> dict[str, Any]:
    """Backward-compatible alias."""
    from rebalance.notify.positions_store import load_positions_from_env as _load

    return _load()


def merge_positions(config: dict[str, Any]) -> dict[str, Any]:
    """Backward-compatible alias."""
    from rebalance.notify.positions_store import merge_positions as _merge

    return _merge(config)


def build_notify_report(
    config: dict[str, Any] | None = None,
    *,
    positions: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Compute live signal and attach portfolio / action context for UI + email.

    Returns:
        JSON-serializable report dict.
    """
    cfg = config or load_config()
    pos = positions if positions is not None else merge_positions(cfg)

    prices = resolve_prices(pos, live=True)
    pos = value_positions(pos, prices)

    live_cfg = cfg["live_trading"]

    from rebalance.data.fetcher import DataFetcher
    from rebalance.strategy.live_signal import compute_option_b_signal

    current_qld_pct = compute_current_qld_pct(pos, cfg)
    data = DataFetcher(cfg).fetch_live_signal_data()
    live = compute_option_b_signal(data, cfg, current_qld_pct=current_qld_pct)
    signal = live.to_dict()
    signal["target_position_pct"] = signal["target_qld_pct"]

    sleeve_weight = float(live_cfg.get("sleeve_weight", 0.25))
    deadband = float(live_cfg.get("position_change_threshold", 0.08))
    target_sleeve = float(signal["target_qld_pct"])
    current_sleeve = signal.get("current_qld_pct")

    target_portfolio_pct = target_sleeve * sleeve_weight
    current_portfolio_pct = (
        current_sleeve * sleeve_weight if current_sleeve is not None else None
    )
    position_delta_sleeve = (
        target_sleeve - current_sleeve if current_sleeve is not None else None
    )
    position_delta_portfolio = (
        target_portfolio_pct - current_portfolio_pct
        if current_portfolio_pct is not None
        else None
    )

    qld_value = pos.get("qld_value_usd")
    portfolio_summary = build_portfolio_summary(
        pos,
        cfg,
        dynamic_qld_target_pct=target_portfolio_pct,
    )
    total_roth = portfolio_summary.get("total_net_worth_usd") or pos.get("total_net_worth_usd")
    qld_sleeve = next((s for s in portfolio_summary["sleeves"] if s["ticker"] == "QLD"), None)
    if qld_sleeve:
        qld_value = qld_sleeve.get("value_usd", qld_value)
    sleeve_bucket_usd = float(total_roth) * sleeve_weight if total_roth else None
    target_qld_usd = (
        sleeve_bucket_usd * target_sleeve if sleeve_bucket_usd is not None else None
    )
    trade_usd = (
        (target_qld_usd - float(qld_value))
        if target_qld_usd is not None and qld_value is not None
        else None
    )

    z_buy = float(signal.get("z_buy", live_cfg["z_buy"]))
    z_sell = float(signal.get("z_sell", live_cfg["z_sell"]))
    z = signal.get("vix_zscore")
    if z is None or z != z:
        fear_factor = 0.0
    else:
        denom = max(1e-9, z_sell - z_buy)
        fear_factor = float(min(1.0, max(0.0, (float(z) - z_buy) / denom)))

    within_deadband = (
        position_delta_sleeve is not None
        and abs(position_delta_sleeve) <= deadband
    )

    port_cfg = cfg.get("portfolio", {})
    targets = portfolio_targets(cfg)
    snapshots = load_snapshots(cfg)
    default_deposit = float(port_cfg.get("default_paycheck_usd", 2400))

    report: dict[str, Any] = {
        **signal,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "gate_ticker": str(live_cfg.get("gate_ticker", "QQQ")),
        "sleeve_weight": sleeve_weight,
        "deadband_pct": deadband,
        "target_portfolio_pct": target_portfolio_pct,
        "current_portfolio_pct": current_portfolio_pct,
        "position_delta_sleeve_pct": position_delta_sleeve,
        "position_delta_portfolio_pct": position_delta_portfolio,
        "within_deadband": within_deadband,
        "fear_factor": fear_factor,
        "qld_value_usd": qld_value,
        "total_roth_value_usd": total_roth,
        "sleeve_bucket_usd": sleeve_bucket_usd,
        "target_qld_usd": target_qld_usd,
        "estimated_trade_usd": trade_usd,
        "portfolio": portfolio_summary,
        "prices": pos.get("last_prices", {}),
        "paycheck_plan": plan_paycheck(default_deposit, portfolio_summary, targets),
        "tax_lots": analyze_tax_lots(pos),
        "benchmark": build_benchmark_series(
            snapshots,
            str(port_cfg.get("benchmark_ticker", "QQQM")),
        ),
        "params_summary": {
            "downtrend_weight": live_cfg["downtrend_weight"],
            "uptrend_normal": live_cfg["uptrend_normal"],
            "vix_amplifier_max": live_cfg["vix_amplifier_max"],
            "ma_window": live_cfg["ma_window"],
            "vix_zscore_window": live_cfg["vix_zscore_window"],
            "z_buy": z_buy,
            "z_sell": z_sell,
        },
    }
    return report
