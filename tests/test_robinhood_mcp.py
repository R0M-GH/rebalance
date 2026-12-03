"""Tests for the read-only Robinhood MCP wrapper and token stores."""

from __future__ import annotations

import asyncio
import json
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mcp.shared.auth import OAuthToken
from rebalance.sync.robinhood_mcp import (
    READ_TOOLS,
    FileTokenStore,
    ReadOnlySession,
    SecretsManagerTokenStore,
)


class _FakeClient:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.calls.append(name)
        return SimpleNamespace(is_error=False, structured_content={"ok": name}, content=[])


@pytest.mark.parametrize(
    "tool", ["place_equity_order", "cancel_equity_order", "place_crypto_order", "transfer_funds", "GET_ACCOUNTS"]
)
def test_non_read_tools_never_reach_the_server(tool: str) -> None:
    client = _FakeClient()
    with pytest.raises(PermissionError):
        asyncio.run(ReadOnlySession(client).call(tool))  # type: ignore[arg-type]
    assert client.calls == []


def test_allowlist_has_no_write_tools() -> None:
    for name in READ_TOOLS:
        assert name.startswith("get_"), name


def test_read_tool_passes_through() -> None:
    client = _FakeClient()
    out = asyncio.run(ReadOnlySession(client).call("get_accounts"))  # type: ignore[arg-type]
    assert out == {"ok": "get_accounts"}


def test_tool_error_raises() -> None:
    class _Err(_FakeClient):
        async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
            return SimpleNamespace(is_error=True, structured_content=None, content=[SimpleNamespace(text="nope")])

    with pytest.raises(RuntimeError, match="nope"):
        asyncio.run(ReadOnlySession(_Err()).call("get_portfolio"))  # type: ignore[arg-type]


def test_file_store_is_private_and_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "rh.json"
    store = FileTokenStore(path)
    asyncio.run(store.set_tokens(OAuthToken(access_token="a", refresh_token="r", token_type="Bearer")))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    got = asyncio.run(store.get_tokens())
    assert got is not None and got.refresh_token == "r"


def test_secrets_store_writes_rotated_tokens_back() -> None:
    class _SM:
        def __init__(self) -> None:
            self.value = json.dumps({"tokens": {"access_token": "old", "token_type": "Bearer"}})

        def get_secret_value(self, SecretId: str) -> dict[str, str]:  # noqa: N803
            return {"SecretString": self.value}

        def put_secret_value(self, SecretId: str, SecretString: str) -> None:  # noqa: N803
            self.value = SecretString

    sm = _SM()
    store = SecretsManagerTokenStore("rb", client=sm)
    asyncio.run(store.set_tokens(OAuthToken(access_token="new", refresh_token="r2", token_type="Bearer")))
    assert json.loads(sm.value)["tokens"]["access_token"] == "new"
