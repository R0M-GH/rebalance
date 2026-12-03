"""One-time Robinhood login + probe. Run on your own machine (needs a browser).

    python scripts/robinhood_login.py                 # log in, save tokens to ~/.config/rebalance/robinhood.json (0600)
    python scripts/robinhood_login.py --probe         # also list tools + show a redacted positions sample
    python scripts/robinhood_login.py --to-aws SECRET # copy the saved tokens into Secrets Manager

Before you run it, in the Robinhood app: Agent Settings -> Safety Controls -> turn ON trade approvals,
and keep the agentic account at $0.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from mcp.shared.auth import AuthorizationCodeResult  # noqa: E402

from rebalance.sync.robinhood_mcp import (  # noqa: E402
    READ_TOOLS,
    REDIRECT_PORT,
    FileTokenStore,
    build_oauth,
    with_session,
)

DEFAULT_STORE = Path.home() / ".config" / "rebalance" / "robinhood.json"
ACCOUNT_NUMBER = re.compile(r"\b\d{6,}\b|\b[0-9A-Z]{8,}\b")


class _Callback(BaseHTTPRequestHandler):
    result: dict[str, str] = {}
    done = threading.Event()

    def do_GET(self) -> None:  # noqa: N802
        q = parse_qs(urlparse(self.path).query)
        _Callback.result = {k: v[0] for k, v in q.items()}
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Robinhood connected. You can close this tab.")
        _Callback.done.set()

    def log_message(self, *_: object) -> None:
        return


async def _open(url: str) -> None:
    print(f"\nOpening Robinhood login. If no browser opens, visit:\n{url}\n")
    webbrowser.open(url)


def _bind(port: int) -> HTTPServer:
    try:
        return HTTPServer(("127.0.0.1", port), _Callback)
    except OSError as exc:
        raise SystemExit(f"Port {port} is in use ({exc.strerror}). Re-run with --port <free port>.") from exc


_server: HTTPServer | None = None


async def _wait() -> AuthorizationCodeResult:
    assert _server is not None
    server = _server
    threading.Thread(target=server.serve_forever, daemon=True).start()
    await asyncio.get_running_loop().run_in_executor(None, _Callback.done.wait, 600)
    server.shutdown()
    server.server_close()
    r = _Callback.result
    if "code" not in r:
        raise SystemExit(f"login failed: {r.get('error_description') or r.get('error') or r}")
    return AuthorizationCodeResult(code=r["code"], state=r.get("state"), iss=r.get("iss"))


def _redact(obj: object) -> object:
    if isinstance(obj, dict):
        return {k: ("<redacted>" if "number" in k.lower() or k.lower() in {"id", "account"} else _redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(x) for x in obj[:5]]
    if isinstance(obj, str):
        return ACCOUNT_NUMBER.sub("<redacted>", obj)
    return obj


async def _probe(session) -> None:  # type: ignore[no-untyped-def]
    tools = await session.list_tools()
    print(f"\n{len(tools)} tools on the server. Read tools we allow:")
    for t in tools:
        if t.name in READ_TOOLS:
            print(f"  {t.name}: {json.dumps(t.input_schema)[:300]}")
    accounts = await session.call("get_accounts")
    print("\nget_accounts (redacted):\n" + json.dumps(_redact(accounts), indent=1)[:3000])
    positions = await session.call("get_equity_positions")
    print("\nget_equity_positions (redacted, first 5):\n" + json.dumps(_redact(positions), indent=1)[:3000])


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", type=Path, default=DEFAULT_STORE)
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--to-aws", metavar="SECRET_ID")
    ap.add_argument("--port", type=int, default=REDIRECT_PORT, help="loopback port for the login callback")
    args = ap.parse_args()

    # Bind before opening the browser so a busy port fails fast, not after you log in.
    global _server
    _server = _bind(args.port)
    redirect_uri = f"http://127.0.0.1:{args.port}/callback"

    store = FileTokenStore(args.store)
    if store.forget_client_unless(redirect_uri):
        print("Saved Robinhood registration used another callback port; registering again.")
    oauth = build_oauth(store, redirect_handler=_open, callback_handler=_wait, redirect_uri=redirect_uri)

    async def run(session):  # type: ignore[no-untyped-def]
        if args.probe:
            await _probe(session)

    await with_session(oauth, run)
    print(f"\nTokens saved to {args.store} (0600).")

    if args.to_aws:
        import boto3

        boto3.client("secretsmanager").put_secret_value(
            SecretId=args.to_aws, SecretString=json.dumps(store.dump())
        )
        print(f"Copied into Secrets Manager secret {args.to_aws}.")


if __name__ == "__main__":
    asyncio.run(main())
