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
