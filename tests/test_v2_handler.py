"""read_holdings error mapping: the app's push wording depends on these codes."""

from __future__ import annotations

import pytest

from rebalance.sync.robinhood_mcp import ReauthRequired
from rebalance.v2 import handler


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setenv("ROBINHOOD_SECRET_ARN", "arn:test")
    monkeypatch.setattr(handler, "_has_robinhood_tokens", lambda _id: True)


def _raise(exc):
    async def run(_secret_id):
        raise exc

    return run


def test_no_secret_env_is_not_configured(monkeypatch):
    monkeypatch.delenv("ROBINHOOD_SECRET_ARN", raising=False)
    assert handler.read_holdings() == (None, "not_configured")


def test_empty_secret_is_not_configured(monkeypatch):
    monkeypatch.setenv("ROBINHOOD_SECRET_ARN", "arn:test")
    monkeypatch.setattr(handler, "_has_robinhood_tokens", lambda _id: False)
    assert handler.read_holdings() == (None, "not_configured")


def test_reauth_wrapped_in_task_group_is_reauth_required(monkeypatch, secret):
    nested = ExceptionGroup("outer", [ExceptionGroup("unhandled errors in a TaskGroup", [ReauthRequired("expired")])])
    monkeypatch.setattr(handler, "_read_robinhood", _raise(nested))
    assert handler.read_holdings() == (None, "reauth_required")


def test_bare_reauth_is_reauth_required(monkeypatch, secret):
    monkeypatch.setattr(handler, "_read_robinhood", _raise(ReauthRequired("expired")))
    assert handler.read_holdings() == (None, "reauth_required")


def test_other_failure_is_sync_failed(monkeypatch, secret):
    monkeypatch.setattr(handler, "_read_robinhood", _raise(ExceptionGroup("g", [RuntimeError("boom")])))
    assert handler.read_holdings() == (None, "sync_failed")


def test_secret_read_failure_is_sync_failed(monkeypatch):
    monkeypatch.setenv("ROBINHOOD_SECRET_ARN", "arn:test")

    def boom(_id):
        raise RuntimeError("AccessDenied")

    monkeypatch.setattr(handler, "_has_robinhood_tokens", boom)
    assert handler.read_holdings() == (None, "sync_failed")


def test_success_returns_holdings(monkeypatch, secret):
    async def ok(_secret_id):
        return {"source": "robinhood", "accounts": []}

    monkeypatch.setattr(handler, "_read_robinhood", ok)
    assert handler.read_holdings() == ({"source": "robinhood", "accounts": []}, None)
