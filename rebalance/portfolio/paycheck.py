"""Paycheck deposit planner — split contributions toward target allocation."""

from __future__ import annotations

from typing import Any

CORE_TICKERS = ("QQQM", "SMH", "FSPGX", "QLD", "CASH")


def plan_paycheck(
    deposit_usd: float,
    portfolio_summary: dict[str, Any],
    targets: dict[str, float],
) -> dict[str, Any]:
    """
    Plan how to deploy a paycheck/deposit across sleeves.

    Allocates the deposit to close underweight gaps first, then by target weights.
    """
    deposit = max(0.0, float(deposit_usd))
    current_total = float(portfolio_summary.get("total_net_worth_usd") or 0)
    total_after = current_total + deposit

    sleeve_map = {s["ticker"]: s for s in portfolio_summary.get("sleeves", [])}
    gaps: list[tuple[str, float]] = []
    for ticker in CORE_TICKERS:
        s = sleeve_map.get(ticker, {})
        current = float(s.get("value_usd") or 0)
        target_pct = float(targets.get(ticker, s.get("target_pct") or 0))
        target_usd = total_after * target_pct
        gap = target_usd - current
        gaps.append((ticker, gap))

    underweight = [(t, g) for t, g in gaps if g > 1.0]
    total_gap = sum(g for _, g in underweight) or 1.0

    allocations: list[dict[str, Any]] = []
    remaining = deposit
    for ticker, gap in sorted(underweight, key=lambda x: -x[1]):
        if remaining <= 0:
            break
        share = min(remaining, deposit * (gap / total_gap) if total_gap > 0 else 0)
        share = min(share, gap)
        if share >= 1.0:
            allocations.append(
                {
                    "ticker": ticker,
                    "buy_usd": round(share, 2),
                    "label": sleeve_map.get(ticker, {}).get("label", ticker),
                }
            )
            remaining -= share

    if remaining > 1.0:
        weight_sum = sum(float(targets.get(t, 0)) for t in CORE_TICKERS) or 1.0
        for ticker in CORE_TICKERS:
            w = float(targets.get(ticker, 0)) / weight_sum
            extra = remaining * w
            if extra < 1.0:
                continue
            existing = next((a for a in allocations if a["ticker"] == ticker), None)
            if existing:
                existing["buy_usd"] = round(existing["buy_usd"] + extra, 2)
            else:
                allocations.append(
                    {
                        "ticker": ticker,
                        "buy_usd": round(extra, 2),
                        "label": sleeve_map.get(ticker, {}).get("label", ticker),
                    }
                )
        remaining = 0.0

    allocations.sort(key=lambda a: -a["buy_usd"])
    return {
        "deposit_usd": round(deposit, 2),
        "total_after_usd": round(total_after, 2),
        "allocations": allocations,
        "cash_leftover_usd": round(max(0.0, deposit - sum(a["buy_usd"] for a in allocations)), 2),
        "summary": _plan_summary(allocations),
    }


def _plan_summary(allocations: list[dict[str, Any]]) -> str:
    if not allocations:
        return "Hold as cash — allocation is on target."
    parts = [f"${a['buy_usd']:,.0f} {a['ticker']}" for a in allocations[:4]]
    return "Buy: " + ", ".join(parts)
