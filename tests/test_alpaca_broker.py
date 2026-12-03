"""Integration-style tests for AlpacaBroker with injected API client."""

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from rebalance.broker.alpaca_broker import AlpacaBroker
from rebalance.config import load_config


class _FakeAlpacaApi:
    def __init__(self) -> None:
        self.account = SimpleNamespace(portfolio_value="100000.0", cash="20000.0")
        self.positions = {
            "QLD": SimpleNamespace(market_value="30000.0", qty="100", current_price="300.0")
        }
        self.orders: list[dict] = []

    def get_account(self):  # type: ignore[no-untyped-def]
        return self.account

    def get_position(self, symbol: str):  # type: ignore[no-untyped-def]
        if symbol not in self.positions:
            raise Exception("position does not exist")
        return self.positions[symbol]

    def submit_order(self, **kwargs):  # type: ignore[no-untyped-def]
        self.orders.append(kwargs)
        return SimpleNamespace(id="order-1", status="accepted")


def _cfg() -> dict:
    cfg = copy.deepcopy(load_config())
    cfg["live_trading"]["sleeve_ticker"] = "QLD"
    cfg["data"]["sso_ticker"] = "SSO"
    return cfg


def test_get_position_pct_works_with_injected_api() -> None:
    broker = AlpacaBroker(_cfg(), api_client=_FakeAlpacaApi())
    pct = broker.get_position_pct("QLD")
    assert pct == pytest.approx(0.30)


def test_get_current_position_returns_zero_when_missing() -> None:
    broker = AlpacaBroker(_cfg(), api_client=_FakeAlpacaApi())
    assert broker.get_current_position("SPY") == 0.0


def test_rebalance_places_buy_order() -> None:
    api = _FakeAlpacaApi()
    broker = AlpacaBroker(_cfg(), api_client=api)
    result = broker.rebalance_to_target(0.60, symbol="QLD")
    assert result["action"] == "buy"
    assert api.orders, "expected at least one order"
    assert api.orders[-1]["side"] == "buy"


def test_place_order_validates_inputs() -> None:
    broker = AlpacaBroker(_cfg(), api_client=_FakeAlpacaApi())
    with pytest.raises(ValueError):
        broker.place_order("SSO", 10.0, "hold")
    with pytest.raises(ValueError):
        broker.place_order("SSO", 0.0, "buy")
