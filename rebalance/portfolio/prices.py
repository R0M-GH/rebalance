"""Live price refresh for holdings (Yahoo Finance)."""

from __future__ import annotations

import logging
from typing import Any

import yfinance as yf

logger = logging.getLogger(__name__)

TRACKED = ("QQQM", "SMH", "FSPGX", "QLD", "CASH")


def fetch_latest_prices(tickers: list[str] | None = None) -> dict[str, float]:
    """Fetch latest close/spot for tickers. CASH = 1.0."""
    symbols = [t for t in (tickers or list(TRACKED)) if t != "CASH"]
    prices: dict[str, float] = {"CASH": 1.0}
    if not symbols:
        return prices
    try:
        data = yf.download(symbols, period="5d", progress=False, auto_adjust=True)
        if data.empty:
            raise RuntimeError("Empty price response")
        if len(symbols) == 1:
            prices[symbols[0]] = float(data["Close"].iloc[-1])
        else:
            closes = data["Close"]
            if hasattr(closes, "columns"):
                for sym in symbols:
                    if sym in closes.columns:
                        prices[sym] = float(closes[sym].iloc[-1])
            else:
                prices[symbols[0]] = float(closes.iloc[-1])
    except Exception as exc:
        logger.warning("Batch price fetch failed, trying per-ticker: %s", exc)
        for sym in symbols:
            try:
                prices[sym] = float(yf.Ticker(sym).history(period="5d")["Close"].iloc[-1])
            except Exception as inner:
                logger.warning("Price fetch failed for %s: %s", sym, inner)
    return prices


def refresh_positions_values(positions: dict[str, Any]) -> dict[str, Any]:
    """
    Recompute account/aggregate USD values from share counts x live prices.

    Fetches every held ticker once, falls back to cached ``last_prices`` for any
    symbol that fails, and records ``prices_as_of`` for the dashboard.
    """
    from rebalance.portfolio.model import all_tickers, value_positions

    tickers = sorted(all_tickers(positions))
    fresh = fetch_latest_prices(tickers) if tickers else {}

    prices: dict[str, float] = {
        str(k).upper(): float(v)
        for k, v in (positions.get("last_prices") or {}).items()
        if v
    }
    for ticker, price in fresh.items():
        if price and price > 0:
            prices[str(ticker).upper()] = float(price)

    updated = value_positions(positions, prices)
    updated["prices_as_of"] = {k: v for k, v in fresh.items() if v and v > 0}
    holdings = updated.get("holdings") or {}
    updated["qld_value_usd"] = holdings.get("QLD", positions.get("qld_value_usd", 0))
    return updated
