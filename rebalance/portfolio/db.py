"""DynamoDB persistence for positions and snapshots (optional; falls back to S3/YAML)."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

PK = "portfolio"
SK_POSITIONS = "positions"
SK_SNAPSHOT_PREFIX = "snapshot#"


def _table_name() -> str | None:
    return os.getenv("PORTFOLIO_TABLE") or None


def _ddb():
    import boto3

    return boto3.resource("dynamodb")


def load_positions_from_db() -> dict[str, Any] | None:
    """Load positions document from DynamoDB."""
    table = _table_name()
    if not table:
        return None
    try:
        resp = _ddb().Table(table).get_item(Key={"pk": PK, "sk": SK_POSITIONS})
        item = resp.get("Item")
        if item and item.get("data"):
            return json.loads(item["data"]) if isinstance(item["data"], str) else item["data"]
    except Exception as exc:
        logger.warning("DynamoDB load positions failed: %s", exc)
    return None


def save_positions_to_db(positions: dict[str, Any]) -> str | None:
    """Upsert positions to DynamoDB."""
    table = _table_name()
    if not table:
        return None
    payload = {
        **positions,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    _ddb().Table(table).put_item(
        Item={
            "pk": PK,
            "sk": SK_POSITIONS,
            "data": json.dumps(payload, default=str),
            "updated_at": payload["updated_at_utc"],
        }
    )
    return f"dynamodb://{table}/{PK}/{SK_POSITIONS}"


def save_snapshot_to_db(snapshot: dict[str, Any]) -> None:
    """Store daily snapshot row."""
    table = _table_name()
    if not table:
        return
    day = (snapshot.get("as_of") or snapshot.get("ts") or "")[:10]
    if not day:
        return
    _ddb().Table(table).put_item(
        Item={
            "pk": PK,
            "sk": f"{SK_SNAPSHOT_PREFIX}{day}",
            "data": json.dumps(snapshot, default=str),
            "as_of": day,
        }
    )


def load_snapshots_from_db(limit: int = 365) -> list[dict[str, Any]]:
    """Query snapshot rows from DynamoDB."""
    table = _table_name()
    if not table:
        return []
    try:
        resp = _ddb().Table(table).query(
            KeyConditionExpression="pk = :pk AND begins_with(sk, :pfx)",
            ExpressionAttributeValues={":pk": PK, ":pfx": SK_SNAPSHOT_PREFIX},
            ScanIndexForward=True,
            Limit=limit,
        )
        out: list[dict[str, Any]] = []
        for item in resp.get("Items", []):
            raw = item.get("data")
            if raw:
                out.append(json.loads(raw) if isinstance(raw, str) else raw)
        return out
    except Exception as exc:
        logger.warning("DynamoDB load snapshots failed: %s", exc)
        return []
