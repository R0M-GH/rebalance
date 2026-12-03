"""Sign and send the v2 payload to the web app's /api/ingest."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any

import httpx2

SIGNATURE_HEADER = "x-rebalance-signature"
TIMESTAMP_HEADER = "x-rebalance-timestamp"


def sign(secret: str, timestamp: int, body: bytes) -> str:
    """Hex HMAC-SHA256 over ``"<timestamp>.<body>"``."""
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return mac.hexdigest()


def post_payload(url: str, secret: str, payload: dict[str, Any], *, timeout: float = 20.0) -> dict[str, Any]:
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
        raise ValueError("ingest URL must be https")
    if len(secret) < 32:
        raise ValueError("ingest secret must be at least 32 characters")
    body = json.dumps(payload, separators=(",", ":"), default=str).encode()
    ts = int(time.time())
    headers = {
        "content-type": "application/json",
        TIMESTAMP_HEADER: str(ts),
        SIGNATURE_HEADER: sign(secret, ts, body),
    }
    resp = httpx2.post(url, content=body, headers=headers, timeout=timeout)
    if resp.status_code >= 300:
        raise RuntimeError(f"ingest rejected payload: HTTP {resp.status_code} {resp.text[:200]}")
    return resp.json()
