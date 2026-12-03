"""Tests for positions merge priority."""

from __future__ import annotations

from unittest.mock import patch

from rebalance.notify.positions_store import merge_positions


def test_merge_prefers_s3_over_local() -> None:
    cfg = {"data": {"positions_file": "my_positions.yaml"}}
    with patch(
        "rebalance.notify.positions_store.load_positions_from_s3",
        return_value={"qld_value_usd": 9000.0, "total_roth_value_usd": 25000.0},
    ):
        with patch(
            "rebalance.notify.positions_store.load_my_positions",
            return_value={"qld_value_usd": 100.0, "total_roth_value_usd": 200.0},
        ):
            pos = merge_positions(cfg)
    assert pos["qld_value_usd"] == 9000.0
    assert pos["total_roth_value_usd"] == 25000.0


def test_merge_falls_back_to_local() -> None:
    cfg = {"data": {"positions_file": "my_positions.yaml"}}
    with patch("rebalance.notify.positions_store.load_positions_from_s3", return_value=None):
        with patch(
            "rebalance.notify.positions_store.load_my_positions",
            return_value={"qld_value_usd": 5000.0, "total_roth_value_usd": 24200.0},
        ):
            pos = merge_positions(cfg)
    assert pos["qld_value_usd"] == 5000.0


def test_merge_falls_back_to_env() -> None:
    cfg = {"data": {"positions_file": "my_positions.yaml"}}
    with patch("rebalance.notify.positions_store.load_positions_from_s3", return_value=None):
        with patch(
            "rebalance.notify.positions_store.load_my_positions",
            return_value={"qld_value_usd": None, "total_roth_value_usd": None},
        ):
            with patch(
                "rebalance.notify.positions_store.load_positions_from_env",
                return_value={"qld_value_usd": 3000.0, "total_roth_value_usd": 20000.0},
            ):
                pos = merge_positions(cfg)
    assert pos["total_roth_value_usd"] == 20000.0
