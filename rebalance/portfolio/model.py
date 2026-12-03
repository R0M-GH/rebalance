"""Shares-based portfolio position model and valuation helpers.

An account holds share counts per ticker plus a cash balance. Dollar values are
always derived as ``shares x price`` (cash is its own dollar amount), so the only
thing a user maintains is share counts that change when they actually trade.
"""

from __future__ import annotations

from typing import Any

CASH_TICKER = "CASH"


def account_positions(account: dict[str, Any]) -> dict[str, float]:
    """Return ``{TICKER: shares}`` for an account (handles legacy ``shares`` key)."""
    raw = account.get("positions")
    if not isinstance(raw, dict):
        raw = account.get("shares")
    out: dict[str, float] = {}
    if isinstance(raw, dict):
        for ticker, shares in raw.items():
            key = str(ticker).upper()
            if key == CASH_TICKER:
                continue
            try:
                out[key] = float(shares)
            except (TypeError, ValueError):
                continue
    return out


def account_cash(account: dict[str, Any]) -> float:
    """Resolve an account's cash balance (``cash_usd`` or legacy ``holdings.CASH``)."""
    val = account.get("cash_usd")
    if val is None:
        val = (account.get("holdings") or {}).get(CASH_TICKER, 0)
    try:
        return float(val or 0)
    except (TypeError, ValueError):
        return 0.0


def all_tickers(positions: dict[str, Any]) -> set[str]:
    """Every non-cash ticker held across all accounts (and legacy top-level shares)."""
    tickers: set[str] = set()
    for acct in positions.get("accounts") or []:
        if isinstance(acct, dict):
            tickers.update(account_positions(acct).keys())
    for ticker in positions.get("shares") or {}:
        key = str(ticker).upper()
        if key != CASH_TICKER:
            tickers.add(key)
    return tickers


def value_account(
    account: dict[str, Any], prices: dict[str, float]
) -> tuple[dict[str, float], float]:
    """Return ``(holdings_usd including CASH, total_usd)`` for one account."""
    holdings: dict[str, float] = {}
    for ticker, shares in account_positions(account).items():
        price = prices.get(ticker)
        if price is None or price <= 0:
            continue
        value = round(shares * price, 2)
        if value:
            holdings[ticker] = round(holdings.get(ticker, 0.0) + value, 2)
    cash = account_cash(account)
    if cash:
        holdings[CASH_TICKER] = round(holdings.get(CASH_TICKER, 0.0) + cash, 2)
    total = round(sum(holdings.values()), 2)
    return holdings, total


def value_positions(positions: dict[str, Any], prices: dict[str, float]) -> dict[str, Any]:
    """
    Return a positions copy with per-account and aggregate USD holdings derived
    from ``prices``. Caches the prices used under ``last_prices`` for offline view.
    """
    updated = dict(positions)
    accounts: list[dict[str, Any]] = []
    aggregate: dict[str, float] = {}
    grand_total = 0.0

    for acct in positions.get("accounts") or []:
        if not isinstance(acct, dict):
            continue
        acct = dict(acct)
        holdings, total = value_account(acct, prices)
        acct["holdings"] = holdings
        acct["total_usd"] = total
        accounts.append(acct)
        grand_total += total
        for ticker, value in holdings.items():
            aggregate[ticker] = round(aggregate.get(ticker, 0.0) + value, 2)

    if accounts:
        updated["accounts"] = accounts
        updated["holdings"] = aggregate
        updated["total_net_worth_usd"] = round(grand_total, 2)
        updated["total_roth_value_usd"] = round(grand_total, 2)

    merged_prices = {
        str(k).upper(): float(v)
        for k, v in (positions.get("last_prices") or {}).items()
        if v
    }
    for ticker, price in prices.items():
        if price and price > 0 and str(ticker).upper() != CASH_TICKER:
            merged_prices[str(ticker).upper()] = float(price)
    updated["last_prices"] = merged_prices
    return updated


def resolve_prices(positions: dict[str, Any], *, live: bool = True) -> dict[str, float]:
    """
    Build a price map for all held tickers.

    Starts from cached ``last_prices`` and, when ``live`` is set, overlays a fresh
    Yahoo fetch (falling back to the cache for any ticker that fails).
    """
    cached: dict[str, float] = {
        str(k).upper(): float(v)
        for k, v in (positions.get("last_prices") or {}).items()
        if v
    }
    if not live:
        return cached

    tickers = sorted(all_tickers(positions))
    if not tickers:
        return cached

    try:
        from rebalance.portfolio.prices import fetch_latest_prices

        fresh = fetch_latest_prices(tickers)
    except Exception:
        return cached

    merged = dict(cached)
    for ticker, price in fresh.items():
        if price and price > 0:
            merged[str(ticker).upper()] = float(price)
    return merged
