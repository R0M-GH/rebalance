"""Notification helpers for live trading alerts and summaries."""

from __future__ import annotations

import json
import logging
import os
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

logger = logging.getLogger(__name__)


class Notifier:
    """Dispatches email/SMS notifications based on live trading state."""

    def __init__(self, config: dict[str, Any]) -> None:
        self._config = config
        self._alerts = config.get("alerts", {})
        load_dotenv()

    def _smtp_enabled(self) -> bool:
        return bool(self._alerts.get("email_enabled", False))

    def _twilio_enabled(self) -> bool:
        return bool(self._alerts.get("twilio_enabled", False))

    def send_email(self, subject: str, body: str) -> None:
        """Send plain-text email via SMTP settings in .env."""
        self.send_email_multipart(subject, body, None)

    def send_email_multipart(
        self,
        subject: str,
        plain_body: str,
        html_body: str | None = None,
    ) -> None:
        """Send email with optional HTML alternative."""
        if not self._smtp_enabled():
            return

        host = os.getenv("SMTP_HOST")
        port = int(os.getenv("SMTP_PORT", "587"))
        user = os.getenv("SMTP_USER")
        password = os.getenv("SMTP_PASSWORD")
        recipient = os.getenv("EMAIL_TO")
        if not all([host, user, password, recipient]):
            logger.warning("SMTP/email env vars missing; skipping email")
            return

        msg = EmailMessage()
        msg["From"] = user
        msg["To"] = recipient
        msg["Subject"] = subject
        msg.set_content(plain_body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")

        with smtplib.SMTP(host, port, timeout=30) as smtp:
            smtp.starttls()
            smtp.login(user, password)
            smtp.send_message(msg)

    def send_sms(self, message: str) -> None:
        """Send SMS using Twilio if enabled and configured."""
        if not self._twilio_enabled():
            return
        sid = os.getenv("TWILIO_ACCOUNT_SID")
        token = os.getenv("TWILIO_AUTH_TOKEN")
        from_num = os.getenv("TWILIO_FROM_NUMBER")
        to_num = os.getenv("TWILIO_TO_NUMBER")
        if not all([sid, token, from_num, to_num]):
            logger.warning("Twilio env vars missing; skipping SMS")
            return

        try:
            from twilio.rest import Client
        except ImportError:
            logger.warning("Twilio package unavailable; skipping SMS")
            return

        client = Client(sid, token)
        client.messages.create(from_=from_num, to=to_num, body=message)

    def send_daily_summary(self, summary: dict[str, Any]) -> None:
        """Send end-of-day summary email."""
        subject = f"Rebalance Daily Summary - {summary.get('date', 'unknown')}"
        body = json.dumps(summary, indent=2, default=str)
        self.send_email(subject, body)

    def send_regime_change_alert(
        self,
        previous_regime: str | None,
        current_regime: str,
        signal: dict[str, Any],
    ) -> None:
        """Notify when regime label changes."""
        if previous_regime == current_regime:
            return
        msg = (
            f"Regime change: {previous_regime or 'unknown'} -> {current_regime}. "
            f"Target={signal.get('target_position_pct', 0):.1%}, "
            f"z={signal.get('vix_zscore')}, spy_vs_ma={signal.get('spy_vs_ma200')}"
        )
        self.send_email("Rebalance Regime Change", msg)
        self.send_sms(msg)

    def send_drawdown_alert(self, daily_return: float) -> None:
        """Alert when daily loss exceeds configured threshold."""
        threshold = float(self._alerts.get("portfolio_drop_alert_pct", 0.05))
        if daily_return <= -abs(threshold):
            msg = f"Drawdown alert: portfolio day return {daily_return:.2%}."
            self.send_email("Rebalance Drawdown Alert", msg)
            self.send_sms(msg)

    def append_alert_log(self, payload: dict[str, Any], log_path: Path) -> None:
        """Persist alert payload for audit trail."""
        log_path.parent.mkdir(parents=True, exist_ok=True)
        row = dict(payload)
        row["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, default=str) + "\n")
