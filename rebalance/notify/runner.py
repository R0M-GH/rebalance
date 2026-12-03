"""Orchestrate notify cycle: compute, publish, email."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from rebalance.alerts.notifier import Notifier
from rebalance.config import load_config
from rebalance.notify.email_templates import (
    format_email_html,
    format_email_plain,
    format_email_subject,
)
from rebalance.notify.publish import publish_report, should_send_email

logger = logging.getLogger(__name__)


def run_notify_cycle(
    *,
    config: dict[str, Any] | None = None,
    positions: dict[str, Any] | None = None,
    send_email: bool = True,
    force_email: bool = False,
    source: str = "local",
) -> dict[str, Any]:
    """
    Full notify pipeline used by CLI and Lambda.

    Returns:
        Enriched report dict with publish/email metadata.
    """
    from rebalance.notify.report import build_notify_report

    cfg = config or load_config()
    report = build_notify_report(cfg, positions=positions)
    report["source"] = source

    # Safety guard: never overwrite a published dashboard with empty/default data.
    # If positions could not be resolved (no accounts, no holdings), the resulting
    # report would wipe real holdings on S3, so skip publishing instead.
    pf = report.get("portfolio") or {}
    has_data = bool(pf.get("accounts") or pf.get("all_holdings"))
    if not has_data and positions is None:
        logger.warning(
            "Skipping publish: resolved positions are empty/default (source=%s). "
            "Existing dashboard data preserved.",
            source,
        )
        report["published"] = False
        report["publish_skipped_reason"] = "empty_positions"
        report["email_sent"] = False
        return report

    dashboard_url = os.getenv("DASHBOARD_URL", "")
    publish_meta = publish_report(report, cfg)
    report.update(publish_meta)

    if dashboard_url:
        report["dashboard_url"] = dashboard_url
    elif publish_meta.get("dashboard_url"):
        report["dashboard_url"] = publish_meta["dashboard_url"]

    notify_cfg = cfg.get("notify", {})
    email_enabled = bool(cfg.get("alerts", {}).get("email_enabled", False))
    send_on_change_only = bool(notify_cfg.get("email_on_change_only", True))

    prior = publish_meta.get("previous_report")
    do_send = send_email and email_enabled and (
        force_email or should_send_email(report, prior, send_on_change_only)
    )

    if do_send:
        notifier = Notifier(cfg)
        subject = format_email_subject(report)
        plain = format_email_plain(report, report.get("dashboard_url", ""))
        html = format_email_html(report, report.get("dashboard_url", ""))
        try:
            notifier.send_email_multipart(subject, plain, html)
            report["email_sent"] = True
            logger.info("Email sent: %s", subject)
        except Exception as exc:
            report["email_sent"] = False
            report["email_error"] = str(exc)
            logger.error("Email failed: %s", exc)
    else:
        report["email_sent"] = False
        if send_email and not email_enabled:
            logger.info("Email disabled in config.")
        elif send_email:
            logger.info("Email skipped (no material change).")

    return report


def print_report_summary(report: dict[str, Any]) -> None:
    """Print human-readable summary to stdout."""
    plain = format_email_plain(report, report.get("dashboard_url", ""))
    print("\n" + "=" * 72)
    print(format_email_subject(report))
    print("=" * 72)
    print(plain)
    if report.get("dashboard_url"):
        print(f"\nDashboard: {report['dashboard_url']}")
    print("=" * 72 + "\n")
