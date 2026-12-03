"""Load and save portfolio positions (S3, local YAML, or env)."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from rebalance.strategy.live_signal import load_my_positions

logger = logging.getLogger(__name__)

POSITIONS_KEY = "positions.json"
CONFIG_KEY = "config.json"


def load_positions_from_env() -> dict[str, Any]:
    """Load sleeve positions from Lambda environment variables."""
    positions: dict[str, Any] = {}
    qld = os.getenv("QLD_VALUE_USD")
    total = os.getenv("TOTAL_ROTH_VALUE_USD")
    if qld is not None:
        try:
            positions["qld_value_usd"] = float(qld)
        except ValueError:
            pass
    if total is not None:
        try:
            positions["total_roth_value_usd"] = float(total)
        except ValueError:
            pass
    if positions:
        positions.setdefault("sleeve_ticker", os.getenv("SLEEVE_TICKER", "QLD"))
    return positions


def _s3_client():
    import boto3

    return boto3.client("s3")


def _bucket_and_prefix() -> tuple[str, str] | None:
    bucket = os.getenv("NOTIFY_BUCKET")
    if not bucket:
        return None
    prefix = os.getenv("NOTIFY_PREFIX", "").strip("/")
    return bucket, prefix


def _positions_s3_key(prefix: str) -> str:
    return f"{prefix}/{POSITIONS_KEY}".lstrip("/") if prefix else POSITIONS_KEY


def _positions_valid(data: dict[str, Any]) -> bool:
    if data.get("accounts") or data.get("holdings"):
        return True
    return data.get("qld_value_usd") is not None and data.get("total_roth_value_usd") is not None


def load_positions_from_s3() -> dict[str, Any] | None:
    """Read positions.json from notify bucket if present."""
    loc = _bucket_and_prefix()
    if not loc:
        return None
    bucket, prefix = loc
    key = _positions_s3_key(prefix)
    try:
        obj = _s3_client().get_object(Bucket=bucket, Key=key)
        data = json.loads(obj["Body"].read().decode("utf-8"))
        if _positions_valid(data):
            return data
    except Exception as exc:
        logger.debug("No S3 positions at s3://%s/%s: %s", bucket, key, exc)
    return None


def save_positions_to_s3(positions: dict[str, Any]) -> str:
    """Write positions.json to notify bucket."""
    loc = _bucket_and_prefix()
    if not loc:
        raise RuntimeError("NOTIFY_BUCKET not configured")
    bucket, prefix = loc
    key = _positions_s3_key(prefix)
    payload = {
        **positions,
        "sleeve_ticker": positions.get("sleeve_ticker", "QLD"),
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    _s3_client().put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(payload, indent=2).encode("utf-8"),
        ContentType="application/json",
    )
    return f"s3://{bucket}/{key}"


def save_positions(positions: dict[str, Any], config: dict[str, Any] | None = None) -> list[str]:
    """Persist positions to DynamoDB, S3, and optionally local YAML."""
    saved: list[str] = []
    try:
        from rebalance.portfolio.db import save_positions_to_db

        loc = save_positions_to_db(positions)
        if loc:
            saved.append(loc)
    except Exception as exc:
        logger.warning("DynamoDB save skipped: %s", exc)
    try:
        saved.append(save_positions_to_s3(positions))
    except Exception as exc:
        if os.getenv("NOTIFY_BUCKET"):
            raise
        logger.debug("S3 save skipped: %s", exc)
    if config is not None:
        try:
            saved.append(str(save_positions_local(positions, config)))
        except Exception as exc:
            logger.debug("Local save skipped: %s", exc)
    return saved


def save_positions_local(positions: dict[str, Any], config: dict[str, Any]) -> Path:
    """Write my_positions.yaml for local CLI use."""
    rel = str(config.get("data", {}).get("positions_file", "my_positions.yaml"))
    path = Path(rel)
    if not path.is_absolute():
        path = Path.cwd() / path
    data: dict[str, Any] = {"sleeve_ticker": positions.get("sleeve_ticker", "QLD")}

    accounts = positions.get("accounts")
    if isinstance(accounts, list) and accounts:
        clean: list[dict[str, Any]] = []
        for acct in accounts:
            if not isinstance(acct, dict):
                continue
            shares = acct.get("positions")
            if not isinstance(shares, dict):
                shares = acct.get("shares") or {}
            cash = acct.get("cash_usd")
            if cash is None:
                cash = (acct.get("holdings") or {}).get("CASH", 0)
            entry: dict[str, Any] = {
                "id": acct.get("id", ""),
                "name": acct.get("name", "Account"),
                "type": acct.get("type", "other"),
            }
            entry["positions"] = {str(k).upper(): float(v) for k, v in shares.items()}
            entry["cash_usd"] = float(cash or 0)
            if acct.get("cost_basis"):
                entry["cost_basis"] = acct["cost_basis"]
            clean.append(entry)
        data["accounts"] = clean

    if positions.get("last_prices"):
        data["last_prices"] = positions["last_prices"]
    if positions.get("tax_lots"):
        data["tax_lots"] = positions["tax_lots"]
    path.write_text(yaml.safe_dump(data, default_flow_style=False, sort_keys=False), encoding="utf-8")
    return path


def merge_positions(config: dict[str, Any]) -> dict[str, Any]:
    """
    Resolve positions: DynamoDB → S3 → local YAML → env defaults.
    """
    try:
        from rebalance.portfolio.db import load_positions_from_db

        db_pos = load_positions_from_db()
        if db_pos and _positions_valid(db_pos):
            return db_pos
    except Exception as exc:
        logger.debug("DynamoDB load skipped: %s", exc)
    s3_pos = load_positions_from_s3()
    if s3_pos:
        return s3_pos
    local = load_my_positions(config)
    if (
        local.get("accounts")
        or local.get("holdings")
        or (local.get("qld_value_usd") is not None and local.get("total_roth_value_usd") is not None)
    ):
        return local
    env_pos = load_positions_from_env()
    if env_pos.get("qld_value_usd") is not None and env_pos.get("total_roth_value_usd") is not None:
        return env_pos
    return local


def resolve_update_url() -> str:
    """Discover Lambda Function URL at runtime (avoids deploy-time circular ref)."""
    url = os.getenv("NOTIFY_UPDATE_URL", "").strip()
    if url:
        return url
    fn = os.getenv("AWS_LAMBDA_FUNCTION_NAME")
    if not fn:
        return ""
    try:
        import boto3

        resp = boto3.client("lambda").get_function_url_config(FunctionName=fn)
        return str(resp.get("FunctionUrl", "")).rstrip("/") + "/"
    except Exception as exc:
        logger.debug("Could not resolve Lambda update URL: %s", exc)
        return ""


def publish_dashboard_config(update_url: str = "") -> None:
    """Write public config.json (update URL only, no secrets)."""
    loc = _bucket_and_prefix()
    if not loc:
        return
    bucket, prefix = loc
    key = f"{prefix}/{CONFIG_KEY}".lstrip("/") if prefix else CONFIG_KEY
    url = (update_url or resolve_update_url()).rstrip("/")
    if url:
        url = url + "/"
    body = json.dumps({"updateUrl": url}, indent=2)
    _s3_client().put_object(
        Bucket=bucket,
        Key=key,
        Body=body.encode("utf-8"),
        ContentType="application/json",
        CacheControl="max-age=300",
    )
