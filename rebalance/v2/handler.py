"""Scheduled Lambda (v2): trend signal + Robinhood read sync -> signed POST to the web app.

Env:
  INGEST_URL            https://rebalance.rohanmalla.com/api/ingest
  INGEST_SECRET_ARN     Secrets Manager secret holding the HMAC key (string)
  ROBINHOOD_SECRET_ARN  Secrets Manager secret holding the Robinhood OAuth blob (optional)
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any

from rebalance.strategy.trend_switch import (
    MIX_OFF,
    MIX_ON,
    compute_trend_state,
    recent_flips,
    trend_series,
)
from rebalance.v2.holdings import account_ref, build_account, is_active, list_accounts, with_unique_names
from rebalance.v2.ingest import post_payload
from rebalance.v2.market import completed_closes, fetch_closes

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

PAYLOAD_VERSION = 1
# The rule's funds, plus SSO (the 2x fund it held before 2026-12-06) so leftover shares still get a price.
PRICE_TICKERS = list(dict.fromkeys(["SPY", *MIX_ON, *MIX_OFF, "SSO"]))


def build_signal() -> tuple[dict[str, Any], dict[str, float], list[dict[str, Any]], dict[str, list[Any]]]:
    closes = fetch_closes(PRICE_TICKERS)
    spy = completed_closes(closes["SPY"])
    state = compute_trend_state(spy)
    prices = {t: float(closes[t].dropna().iloc[-1]) for t in PRICE_TICKERS}
    flips = recent_flips(spy, closes.loc[: spy.index[-1]])
    return state.to_dict(), prices, flips, trend_series(spy)


async def _read_robinhood(secret_id: str) -> dict[str, Any]:
    from rebalance.sync.robinhood_mcp import SecretsManagerTokenStore, build_oauth, with_session

    async def read(session):  # type: ignore[no-untyped-def]
        accounts = []
        for acct in filter(is_active, list_accounts(await session.call("get_accounts"))):
            ref = account_ref(acct)
            if not ref:
                continue
            positions = await session.call("get_equity_positions", {"account_number": ref})
            portfolio = await session.call("get_portfolio", {"account_number": ref})
            accounts.append(build_account(acct, positions, portfolio))
        return with_unique_names(accounts)

    accounts = await with_session(build_oauth(SecretsManagerTokenStore(secret_id)), read)
    return {"source": "robinhood", "synced_at": datetime.now(timezone.utc).isoformat(), "accounts": accounts}


def _contains(exc: BaseException, kind: type[BaseException]) -> bool:
    """True if `exc` is `kind` or an exception group (anyio TaskGroup) wrapping one, at any depth."""
    if isinstance(exc, kind):
        return True
    if isinstance(exc, BaseExceptionGroup):
        return any(_contains(e, kind) for e in exc.exceptions)
    return False


def _has_robinhood_tokens(secret_id: str) -> bool:
    import json

    import boto3

    raw = boto3.client("secretsmanager").get_secret_value(SecretId=secret_id)["SecretString"]
    blob = json.loads(raw) if raw else {}
    return isinstance(blob, dict) and bool(blob.get("tokens"))


def read_holdings() -> tuple[dict[str, Any] | None, str | None]:
    """(holdings, error code). Never raises: a sync failure must not block the signal."""
    secret_id = os.getenv("ROBINHOOD_SECRET_ARN")
    if not secret_id:
        return None, "not_configured"
    from rebalance.sync.robinhood_mcp import ReauthRequired

    try:
        if not _has_robinhood_tokens(secret_id):
            return None, "not_configured"
        return asyncio.run(_read_robinhood(secret_id)), None
    except Exception as exc:  # noqa: BLE001 - reported to the app as a sync error, details in logs
        if _contains(exc, ReauthRequired):
            logger.warning("Robinhood needs a fresh login")
            return None, "reauth_required"
        logger.exception("Robinhood sync failed")
        return None, "sync_failed"


def _secret(arn_env: str) -> str:
    import boto3

    return boto3.client("secretsmanager").get_secret_value(SecretId=os.environ[arn_env])["SecretString"]


def build_payload() -> dict[str, Any]:
    signal, prices, flips, trend = build_signal()
    holdings, sync_error = read_holdings()
    return {
        "version": PAYLOAD_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "signal": signal,
        "prices": prices,
        "flips": flips,
        "trend": trend,
        "holdings": holdings,
        "sync_error": sync_error,
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    payload = build_payload()
    result = post_payload(os.environ["INGEST_URL"], _secret("INGEST_SECRET_ARN"), payload)
    logger.info("ingested: %s", result)
    return {
        "as_of": payload["signal"]["as_of"],
        "risk_on": payload["signal"]["risk_on"],
        "sync_error": payload["sync_error"],
        "ingest": result,
    }
