"""Load portfolio snapshot time series from DynamoDB or local/S3 JSON."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

SNAPSHOTS_KEY = "snapshots.json"


def load_snapshots(config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Load snapshots: DynamoDB → notify dir / S3 file."""
    try:
        from rebalance.portfolio.db import load_snapshots_from_db

        db_snaps = load_snapshots_from_db()
        if db_snaps:
            return db_snaps
    except Exception:
        pass

    cfg = config or {}
    notify_dir = Path(cfg.get("notify", {}).get("local_publish_dir", "output/notify"))
    path = notify_dir / SNAPSHOTS_KEY
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass

    bucket = os.getenv("NOTIFY_BUCKET")
    if bucket:
        try:
            import boto3

            prefix = os.getenv("NOTIFY_PREFIX", "").strip("/")
            key = f"{prefix}/{SNAPSHOTS_KEY}".lstrip("/") if prefix else SNAPSHOTS_KEY
            obj = boto3.client("s3").get_object(Bucket=bucket, Key=key)
            return json.loads(obj["Body"].read().decode("utf-8"))
        except Exception:
            pass
    return []
