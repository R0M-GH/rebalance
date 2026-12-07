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


def test_login_store_forgets_client_registered_for_another_port(tmp_path):
    from rebalance.sync.robinhood_mcp import FileTokenStore

    store = FileTokenStore(tmp_path / "rh.json")
    store._save({"client_info": {"client_id": "x", "redirect_uris": ["http://127.0.0.1:8765/callback"]}, "tokens": {"a": 1}})
    assert store.forget_client_unless("http://127.0.0.1:8779/callback") is True
    assert store.dump() == {}


def test_login_store_keeps_matching_client(tmp_path):
    from rebalance.sync.robinhood_mcp import FileTokenStore

    blob = {"client_info": {"client_id": "x", "redirect_uris": ["http://127.0.0.1:8779/callback"]}, "tokens": {"a": 1}}
    store = FileTokenStore(tmp_path / "rh.json")
    store._save(blob)
    assert store.forget_client_unless("http://127.0.0.1:8779/callback") is False
    assert store.dump() == blob


def test_live_mode_posts_holdings_and_quote_to_the_live_endpoint(monkeypatch):
    sent = {}
    monkeypatch.setattr(handler, "build_live_payload", lambda: {"kind": "live", "live": {"spy": 731.2}, "holdings": None, "sync_error": None})
    monkeypatch.setattr(handler, "_secret", lambda _arn: "k" * 40)
    monkeypatch.setenv("INGEST_URL", "https://example.test/api/ingest")

    def post(url, secret, payload):
        sent.update(url=url, payload=payload)
        return {"ok": True}

    monkeypatch.setattr(handler, "post_payload", post)
    out = handler.handler({"mode": "live"}, None)
    assert sent["url"] == "https://example.test/api/ingest/live"
    assert out == {"mode": "live", "spy": 731.2, "sync_error": None, "ingest": {"ok": True}}
