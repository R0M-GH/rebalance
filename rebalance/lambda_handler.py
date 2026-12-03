"""AWS Lambda entry point for scheduled notify + dashboard API."""

from __future__ import annotations

import base64
import json
import logging
import os
from typing import Any

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,X-Update-Token",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
}


def _http_response(status: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {**CORS_HEADERS, "Content-Type": "application/json"},
        "body": json.dumps(body, default=str),
    }


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    return json.loads(raw)


def _is_http_event(event: dict[str, Any]) -> bool:
    return "requestContext" in event and "http" in event.get("requestContext", {})


def _handle_http(event: dict[str, Any]) -> dict[str, Any]:
    if event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
        return _http_response(200, {"ok": True})

    expected = os.getenv("UPDATE_TOKEN", "")
    if not expected:
        return _http_response(503, {"error": "UPDATE_TOKEN not configured on Lambda"})

    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    try:
        body = _parse_body(event)
    except json.JSONDecodeError:
        return _http_response(400, {"error": "Invalid JSON body"})

    token = body.get("token") or headers.get("x-update-token")
    if token != expected:
        return _http_response(401, {"error": "Invalid update token"})

    from rebalance.config import load_config
    from rebalance.notify.api import handle_api_action

    cfg = load_config()
    if os.getenv("SMTP_HOST") and os.getenv("EMAIL_TO"):
        cfg.setdefault("alerts", {})["email_enabled"] = True

    try:
        result = handle_api_action(body)
        return _http_response(200, result)
    except ValueError as exc:
        return _http_response(400, {"error": str(exc)})
    except Exception as exc:
        logger.exception("API action failed")
        return _http_response(500, {"error": str(exc)})


def _handle_scheduled(event: dict[str, Any]) -> dict[str, Any]:
    from rebalance.config import load_config
    from rebalance.notify.runner import run_notify_cycle

    cfg = load_config()
    if os.getenv("SMTP_HOST") and os.getenv("EMAIL_TO"):
        cfg.setdefault("alerts", {})["email_enabled"] = True

    force = bool(event.get("force_email", False))
    report = run_notify_cycle(config=cfg, send_email=True, force_email=force, source="lambda")
    return {
        "statusCode": 200,
        "body": {
            "as_of": report.get("as_of"),
            "recommended_action": report.get("recommended_action"),
            "regime": report.get("regime"),
            "target_qld_pct": report.get("target_qld_pct"),
            "current_qld_pct": report.get("current_qld_pct"),
            "email_sent": report.get("email_sent"),
            "email_error": report.get("email_error"),
            "published_to": report.get("published_to"),
            "dashboard_url": report.get("dashboard_url"),
        },
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """
    Lambda handler: EventBridge schedule OR Function URL dashboard API.

    POST actions: save (default), import_csv, refresh_prices, plan_paycheck
    """
    if _is_http_event(event):
        return _handle_http(event)
    return _handle_scheduled(event)
