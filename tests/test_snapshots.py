"""Tests for snapshot append logic."""

from __future__ import annotations

from rebalance.notify.publish import _append_snapshot, _snapshot_from_report


def test_snapshot_dedupes_same_day() -> None:
    report = {
        "generated_at_utc": "2026-06-15T10:00:00+00:00",
        "as_of": "2026-06-15",
        "regime": "uptrend",
        "target_qld_pct": 0.8,
        "recommended_action": "HOLD",
        "portfolio": {"total_net_worth_usd": 25000, "sleeves": [{"ticker": "QQQM", "value_usd": 7500}]},
    }
    snaps = [{"as_of": "2026-06-15", "total_net_worth_usd": 24000}]
    out = _append_snapshot(snaps, report)
    assert len(out) == 1
    assert out[0]["total_net_worth_usd"] == 25000


def test_snapshot_from_report() -> None:
    snap = _snapshot_from_report(
        {
            "as_of": "2026-06-12",
            "generated_at_utc": "2026-06-12T12:00:00+00:00",
            "regime": "uptrend",
            "target_qld_pct": 0.9,
            "portfolio": {
                "total_net_worth_usd": 24200,
                "sleeves": [{"ticker": "QLD", "value_usd": 1000}, {"ticker": "UNALLOCATED", "value_usd": 500}],
            },
        }
    )
    assert snap["holdings"]["QLD"] == 1000
    assert "UNALLOCATED" not in snap["holdings"]
