"""Tests for notify report and email templates."""

from __future__ import annotations

import copy

from rebalance.config import load_config
from rebalance.notify.email_templates import format_email_html, format_email_plain, format_email_subject
from rebalance.notify.publish import should_send_email
from rebalance.notify.report import build_notify_report


def _sample_report() -> dict:
    return {
        "as_of": "2026-06-12",
        "generated_at_utc": "2026-06-12T14:00:00+00:00",
        "regime": "uptrend",
        "recommended_action": "HOLD QLD",
        "reasoning": "QQQ above MA200",
        "target_qld_pct": 0.85,
        "current_qld_pct": 0.84,
        "qqq_price": 721.34,
        "qqq_ma200": 624.46,
        "qqq_vs_ma200": 0.155,
        "vix": 17.68,
        "vix_zscore": -0.14,
        "fear_factor": 0.24,
        "amplifier_factor": 1.08,
        "target_portfolio_pct": 0.2125,
        "position_delta_sleeve_pct": 0.01,
        "qld_value_usd": 5000,
        "estimated_trade_usd": 100,
        "params_summary": {"downtrend_weight": 0.3, "uptrend_normal": 0.85},
    }


def test_email_subject_includes_action() -> None:
    report = _sample_report()
    assert "[Rebalance]" in format_email_subject(report)
    assert "HOLD QLD" in format_email_subject(report)


def test_email_html_contains_key_fields() -> None:
    html = format_email_html(_sample_report(), "https://example.com")
    assert "HOLD QLD" in html
    assert "721" in html
    assert "Open dashboard" in html


def test_email_plain_contains_portfolio_fields() -> None:
    plain = format_email_plain(_sample_report())
    assert "Est. trade" in plain
    assert "Portfolio target" in plain


def test_should_send_email_on_action_change() -> None:
    prev = _sample_report()
    new = {**prev, "recommended_action": "TRIM QLD to 30%"}
    assert should_send_email(new, prev, on_change_only=True) is True
    assert should_send_email(prev, prev, on_change_only=True) is False


def test_should_send_email_first_run() -> None:
    assert should_send_email(_sample_report(), None, on_change_only=True) is True
