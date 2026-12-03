"""Optional TradingView webhook receiver scaffold."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def create_webhook_app(log_file: str = "output/logs/tradingview_webhooks.jsonl") -> Any:
    """
    Create Flask app that stores incoming TradingView payloads.

    Raises:
        RuntimeError: If Flask is not installed.
    """
    try:
        from flask import Flask, jsonify, request
    except ImportError as exc:
        raise RuntimeError("Flask is required for webhook receiver.") from exc

    app = Flask(__name__)
    out = Path(log_file)
    out.parent.mkdir(parents=True, exist_ok=True)

    @app.post("/webhook/tradingview")
    def tradingview_webhook():  # type: ignore[no-untyped-def]
        payload = request.get_json(silent=True) or {}
        payload["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
        with out.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, default=str) + "\n")
        return jsonify({"status": "ok"}), 200

    return app


def run_webhook_server(host: str = "0.0.0.0", port: int = 5000) -> None:
    """Run webhook Flask server."""
    app = create_webhook_app()
    app.run(host=host, port=port)
