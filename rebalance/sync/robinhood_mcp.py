"""Read-only Robinhood positions via Robinhood's Agentic Trading MCP server.

Robinhood's OAuth offers a single all-powerful scope ("internal"), so read-only-ness is
enforced here: only tools in ``READ_TOOLS`` can be called. Defense in depth on the account
side: turn on Trade approvals and keep the agentic account at $0.

Tokens live in a ``TokenStore`` (AWS Secrets Manager in Lambda, a 0600 file locally).
The MCP SDK refreshes the access token itself and writes rotated tokens back through it.
"""

from __future__ import annotations

import json
import logging
import os
import stat
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from pydantic import AnyUrl

from mcp import Client
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthToken,
)

logger = logging.getLogger(__name__)

MCP_URL = "https://agent.robinhood.com/mcp/trading"
# Loopback callback for the one-time login. Not 8765: xeon-dashboard listens there.
REDIRECT_PORT = 8779
REDIRECT_URI = f"http://127.0.0.1:{REDIRECT_PORT}/callback"
CLIENT_NAME = "rebalance-reader"

# Everything else (orders, transfers, banking, watchlists) is refused before it leaves this process.
READ_TOOLS = frozenset(
    {
        "get_accounts",
        "get_portfolio",
        "get_equity_positions",
        "get_equity_quotes",
    }
)


class ReauthRequired(RuntimeError):
    """Stored tokens are missing or rejected; a human must run scripts/robinhood_login.py."""


class _BaseStore:
    """TokenStorage protocol on top of a JSON blob {tokens, client_info}."""

    def _load(self) -> dict[str, Any]:
        raise NotImplementedError

    def _save(self, blob: dict[str, Any]) -> None:
        raise NotImplementedError

    async def get_tokens(self) -> OAuthToken | None:
        raw = self._load().get("tokens")
        return OAuthToken.model_validate(raw) if raw else None

    async def set_tokens(self, tokens: OAuthToken) -> None:
        blob = self._load()
        self._save({**blob, "tokens": tokens.model_dump(mode="json", exclude_none=True)})

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        raw = self._load().get("client_info")
        return OAuthClientInformationFull.model_validate(raw) if raw else None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        blob = self._load()
        self._save({**blob, "client_info": client_info.model_dump(mode="json", exclude_none=True)})

    def forget_client_unless(self, redirect_uri: str) -> bool:
        """Drop a client registered for another redirect URI (and its tokens) so login re-registers.

        Returns True if something was dropped.
        """
        blob = self._load()
        registered = (blob.get("client_info") or {}).get("redirect_uris") or []
        if not blob.get("client_info") or redirect_uri in registered:
            return False
        self._save({k: v for k, v in blob.items() if k not in {"client_info", "tokens"}})
        return True


class FileTokenStore(_BaseStore):
    """Local store, created 0600."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _load(self) -> dict[str, Any]:
        if not self._path.exists():
            return {}
        return json.loads(self._path.read_text(encoding="utf-8"))

    def _save(self, blob: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(blob, fh)

    def dump(self) -> dict[str, Any]:
        return self._load()


class SecretsManagerTokenStore(_BaseStore):
    """Store backed by one Secrets Manager secret (JSON string)."""

    def __init__(self, secret_id: str, client: Any | None = None) -> None:
        import boto3

        self._secret_id = secret_id
        self._sm = client or boto3.client("secretsmanager")
        self._cache: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        if self._cache is None:
            raw = self._sm.get_secret_value(SecretId=self._secret_id)["SecretString"]
            self._cache = json.loads(raw) if raw else {}
        return dict(self._cache)

    def _save(self, blob: dict[str, Any]) -> None:
        self._sm.put_secret_value(SecretId=self._secret_id, SecretString=json.dumps(blob))
        self._cache = dict(blob)


async def _no_browser(_: str) -> None:
    raise ReauthRequired("Robinhood session expired; run scripts/robinhood_login.py")


async def _no_callback() -> AuthorizationCodeResult:
    raise ReauthRequired("Robinhood session expired; run scripts/robinhood_login.py")


def build_oauth(
    store: _BaseStore,
    *,
    redirect_handler: Callable[[str], Awaitable[None]] = _no_browser,
    callback_handler: Callable[[], Awaitable[AuthorizationCodeResult]] = _no_callback,
    redirect_uri: str = REDIRECT_URI,
) -> OAuthClientProvider:
    """OAuth provider; unattended by default (raises ReauthRequired instead of prompting)."""
    return OAuthClientProvider(
        server_url=MCP_URL,
        client_metadata=OAuthClientMetadata(
            client_name=CLIENT_NAME,
            redirect_uris=[AnyUrl(redirect_uri)],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method="none",
            scope="internal",
        ),
        storage=store,
        redirect_handler=redirect_handler,
        callback_handler=callback_handler,
    )


class ReadOnlySession:
    """Thin wrapper that refuses any tool outside READ_TOOLS."""

    def __init__(self, client: Client) -> None:
        self._client = client

    async def call(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        if name not in READ_TOOLS:
            raise PermissionError(f"tool {name!r} is not on the read-only allowlist")
        result = await self._client.call_tool(name, arguments or {})
        if result.is_error:
            raise RuntimeError(f"{name} failed: {_text(result)[:300]}")
        if result.structured_content is not None:
            return result.structured_content
        text = _text(result)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    async def list_tools(self) -> list[Any]:
        return (await self._client.list_tools()).tools


def _text(result: Any) -> str:
    return "".join(getattr(c, "text", "") for c in result.content)


async def with_session(oauth: OAuthClientProvider, fn: Callable[[ReadOnlySession], Awaitable[Any]]) -> Any:
    """Open an MCP session, run ``fn`` with the read-only wrapper, close."""
    import httpx2

    async with httpx2.AsyncClient(auth=oauth, timeout=httpx2.Timeout(30.0, read=60.0)) as http:
        async with Client(streamable_http_client(MCP_URL, http_client=http)) as client:
            return await fn(ReadOnlySession(client))
