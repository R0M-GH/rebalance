"""Alpaca paper trading broker implementation for live rebalancing."""

from __future__ import annotations

import logging
import os
from typing import Any

from dotenv import load_dotenv

logger = logging.getLogger(__name__)


class AlpacaBroker:
    """Wrapper around Alpaca paper API for position-based rebalancing."""

    def __init__(
        self,
        config: dict[str, Any],
        api_client: Any | None = None,
    ) -> None:
        """
        Initialize broker and API client.

        Args:
            config: Full application config.
            api_client: Optional injected API client (for tests).
        """
        self._config = config
        live = config.get("live_trading", {})
        self._symbol = str(
            live.get("sleeve_ticker", config.get("data", {}).get("sso_ticker", "SSO"))
        )
        load_dotenv()

        if api_client is not None:
            self._api = api_client
            return

        key = os.getenv("ALPACA_API_KEY")
        secret = os.getenv("ALPACA_SECRET_KEY")
        base_url = os.getenv("ALPACA_BASE_URL", "https://paper-api.alpaca.markets")
        if not key or not secret:
            raise RuntimeError(
                "Missing Alpaca credentials. Set ALPACA_API_KEY and "
                "ALPACA_SECRET_KEY in .env."
            )

        try:
            import alpaca_trade_api as tradeapi
        except ImportError as exc:
            raise RuntimeError(
                "alpaca-trade-api is not installed. Install requirements first."
            ) from exc

        self._api = tradeapi.REST(key, secret, base_url, api_version="v2")

    def get_portfolio_value(self) -> float:
        """Return current total portfolio value in USD."""
        account = self._api.get_account()
        return float(getattr(account, "portfolio_value"))

    def get_cash(self) -> float:
        """Return current available cash in USD."""
        account = self._api.get_account()
        return float(getattr(account, "cash"))

    def get_current_position(self, symbol: str) -> float:
        """
        Return current symbol position market value in USD.

        Args:
            symbol: Ticker symbol, e.g. SSO.
        """
        try:
            position = self._api.get_position(symbol)
        except Exception as exc:  # API raises when no position exists.
            msg = str(exc).lower()
            if "position does not exist" in msg or "not found" in msg:
                return 0.0
            raise
        market_value = getattr(position, "market_value", None)
        if market_value is not None:
            return abs(float(market_value))
        qty = float(getattr(position, "qty"))
        current_price = float(getattr(position, "current_price"))
        return abs(qty * current_price)

    def get_position_pct(self, symbol: str) -> float:
        """
        Return position as a percentage of portfolio value.

        Args:
            symbol: Ticker symbol.
        """
        portfolio_value = self.get_portfolio_value()
        if portfolio_value <= 0:
            return 0.0
        return self.get_current_position(symbol) / portfolio_value

    def place_order(self, symbol: str, dollar_amount: float, side: str) -> dict[str, Any]:
        """
        Place market order by notional USD amount.

        Args:
            symbol: Ticker symbol.
            dollar_amount: Notional order value in USD.
            side: 'buy' or 'sell'.
        """
        if side not in {"buy", "sell"}:
            raise ValueError("side must be 'buy' or 'sell'")
        amount = float(dollar_amount)
        if amount <= 0:
            raise ValueError("dollar_amount must be > 0")

        order = self._api.submit_order(
            symbol=symbol,
            notional=round(amount, 2),
            side=side,
            type="market",
            time_in_force="day",
        )
        order_id = getattr(order, "id", "")
        logger.info("Placed %s order for %s $%.2f (id=%s)", side, symbol, amount, order_id)
        return {
            "id": order_id,
            "symbol": symbol,
            "side": side,
            "notional": amount,
            "status": getattr(order, "status", "submitted"),
        }

    def rebalance_to_target(self, target_position_pct: float, symbol: str | None = None) -> dict[str, Any]:
        """
        Rebalance symbol exposure to target percentage of portfolio.

        Args:
            target_position_pct: Target portfolio allocation in [0, 1].
            symbol: Optional override symbol.
        """
        sym = symbol or self._symbol
        target = max(0.0, min(1.0, float(target_position_pct)))
        portfolio = self.get_portfolio_value()
        current_value = self.get_current_position(sym)
        target_value = target * portfolio
        delta = target_value - current_value
        if abs(delta) < 1e-6:
            return {"action": "none", "symbol": sym, "delta": 0.0}

        side = "buy" if delta > 0 else "sell"
        order = self.place_order(sym, abs(delta), side)
        return {
            "action": side,
            "symbol": sym,
            "target_position_pct": target,
            "delta": delta,
            "order": order,
        }
