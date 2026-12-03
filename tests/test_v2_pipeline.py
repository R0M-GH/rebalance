"""Tests for the v2 pipeline helpers: close settling, signing, holdings normalizing."""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime

import pandas as pd
import pytest

from rebalance.v2.holdings import account_label, build_account, normalize_positions
from rebalance.v2.ingest import post_payload, sign
from rebalance.v2.market import ET, completed_closes


def _closes(last_day: str) -> pd.Series:
    idx = pd.bdate_range(end=last_day, periods=3)
    return pd.Series([1.0, 2.0, 3.0], index=idx)


def test_partial_bar_dropped_during_session() -> None:
    now = datetime(2026, 12, 2, 11, 0, tzinfo=ET)
    assert len(completed_closes(_closes("2026-12-02"), now)) == 2


def test_bar_kept_after_close_settles() -> None:
    now = datetime(2026, 12, 2, 16, 30, tzinfo=ET)
    assert len(completed_closes(_closes("2026-12-02"), now)) == 3


def test_yesterdays_bar_kept_in_the_morning() -> None:
    now = datetime(2026, 12, 2, 9, 0, tzinfo=ET)
    assert len(completed_closes(_closes("2026-12-01"), now)) == 3


def test_signature_matches_web_contract() -> None:
    body = b'{"a":1}'
    expected = hmac.new(b"k" * 32, b"1700000000." + body, hashlib.sha256).hexdigest()
    assert sign("k" * 32, 1700000000, body) == expected


@pytest.mark.parametrize("url", ["http://example.com/api/ingest", "ftp://x"])
def test_refuses_plain_http(url: str) -> None:
    with pytest.raises(ValueError, match="https"):
        post_payload(url, "k" * 32, {})


def test_refuses_short_secret() -> None:
    with pytest.raises(ValueError, match="32"):
        post_payload("https://x.test/api/ingest", "short", {})


@pytest.mark.parametrize(
    ("acct", "kind"),
    [
        ({"type": "ira_roth"}, "roth"),
        ({"nickname": "Roth IRA"}, "roth"),
        ({"type": "ira_traditional"}, "traditional_ira"),
        ({"name": "Agentic account"}, "agentic"),
        ({"type": "cash"}, "individual"),
    ],
)
def test_account_kinds(acct: dict, kind: str) -> None:
    assert account_label(acct)[1] == kind


def test_account_numbers_never_in_output() -> None:
    acct = {"account_number": "5QR12345", "nickname": "Roth IRA", "cash": "100.5"}
    out = build_account(acct, {"results": [{"symbol": "sso", "quantity": "10", "market_value": "640"}]})
    assert "5QR12345" not in repr(out)
    assert out["cash_usd"] == 100.5
    assert out["positions"] == [{"ticker": "SSO", "shares": 10.0, "value_usd": 640.0, "cost_basis_usd": None}]


def test_positions_skip_empty_and_zero() -> None:
    assert normalize_positions([{"symbol": "X", "quantity": "0"}, {"quantity": "3"}, "junk"]) == []


# Shapes as returned by Robinhood's MCP server (2026-12-03), with made-up numbers.
LIVE_ACCOUNTS = {
    "data": {
        "accounts": [
            {"account_number": "5QR11111", "type": "margin", "brokerage_account_type": "individual", "agentic_allowed": False},
            {"account_number": "5QR22222", "type": "limited_margin", "brokerage_account_type": "ira_roth", "agentic_allowed": False},
            {"account_number": "5QR33333", "type": "limited_margin", "brokerage_account_type": "ira_roth", "agentic_allowed": False},
            {"account_number": "5QR44444", "type": "limited_margin", "brokerage_account_type": "individual", "agentic_allowed": True},
            {"account_number": "5QR55555", "brokerage_account_type": "ira_traditional", "deactivated": True},
        ]
    },
    "guide": "...",
}


def test_live_account_shape_is_unwrapped_and_labelled() -> None:
    from rebalance.v2.holdings import is_active, list_accounts

    accounts = [a for a in list_accounts(LIVE_ACCOUNTS) if is_active(a)]
    assert [account_label(a) for a in accounts] == [
        ("Individual", "individual"),
        ("Roth IRA", "roth"),
        ("Roth IRA", "roth"),
        ("Agentic", "agentic"),
    ]


def test_live_positions_and_portfolio_cash() -> None:
    positions = {"data": {"positions": [{"symbol": "SSO", "quantity": "12.5", "type": "long"}, {"symbol": "QLD", "quantity": "3"}]}}
    portfolio = {"data": {"total_value": "999", "cash": "42.10", "buying_power": {"buying_power": "42.10"}}}
    out = build_account(LIVE_ACCOUNTS["data"]["accounts"][1], positions, portfolio)
    assert out["name"] == "Roth IRA" and out["kind"] == "roth"
    assert out["cash_usd"] == 42.10
    assert [(p["ticker"], p["shares"]) for p in out["positions"]] == [("SSO", 12.5), ("QLD", 3.0)]
    assert "5QR22222" not in repr(out)


def test_duplicate_account_names_get_numbered() -> None:
    from rebalance.v2.holdings import with_unique_names

    accounts = [{"name": "Roth IRA"}, {"name": "Individual"}, {"name": "Roth IRA"}]
    assert [a["name"] for a in with_unique_names(accounts)] == ["Roth IRA", "Individual", "Roth IRA 2"]


def test_cost_basis_from_average_buy_price() -> None:
    out = normalize_positions({"data": {"positions": [{"symbol": "SSO", "quantity": "10", "average_buy_price": "50.5"}]}})
    assert out[0]["cost_basis_usd"] == 505.0
