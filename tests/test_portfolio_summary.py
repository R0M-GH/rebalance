"""Tests for portfolio allocation summary."""

from __future__ import annotations

from rebalance.config import load_config
from rebalance.portfolio.model import resolve_prices, value_account, value_positions
from rebalance.portfolio.summary import build_portfolio_summary, normalize_holdings


def test_normalize_holdings_from_map() -> None:
    pos = {"holdings": {"QQQM": 3000, "QLD": 500}}
    h = normalize_holdings(pos)
    assert h["QQQM"] == 3000
    assert h["QLD"] == 500


def test_portfolio_summary_drift() -> None:
    cfg = load_config()
    pos = {
        "total_net_worth_usd": 10000,
        "holdings": {"QQQM": 4000, "SMH": 2000, "FSPGX": 1500, "QLD": 0, "CASH": 2500},
    }
    summary = build_portfolio_summary(pos, cfg, dynamic_qld_target_pct=0.20)
    qqqm = next(s for s in summary["sleeves"] if s["ticker"] == "QQQM")
    assert qqqm["actual_pct"] == 0.4
    assert qqqm["target_pct"] == 0.3
    assert qqqm["drift_pct"] > 0
    assert summary["total_net_worth_usd"] == 10000


def test_aggregate_from_accounts() -> None:
    pos = {
        "accounts": [
            {"name": "Roth", "total_usd": 20000, "holdings": {"QQQM": 6000, "QLD": 0}},
            {"name": "401k", "total_usd": 30000, "holdings": {"QQQM": 9000, "CASH": 3000}},
        ]
    }
    h = normalize_holdings(pos)
    assert h["QQQM"] == 15000
    assert h["CASH"] == 3000
    summary = build_portfolio_summary(pos, load_config())
    assert summary["total_net_worth_usd"] == 50000


def test_sso_rolls_into_qld_sleeve() -> None:
    cfg = load_config()
    pos = {
        "accounts": [
            {
                "name": "Roth",
                "total_usd": 24000,
                "holdings": {"SSO": 8000, "FSPGX": 6000, "SMH": 7000, "FCASH": 3000},
            }
        ]
    }
    summary = build_portfolio_summary(pos, cfg)
    qld = next(s for s in summary["sleeves"] if s["ticker"] == "QLD")
    assert qld["value_usd"] == 8000
    assert summary["leveraged_sleeve_usd"] == 8000


def test_legacy_positions_unallocated() -> None:
    pos = {"qld_value_usd": 0, "total_roth_value_usd": 24200}
    h = normalize_holdings(pos)
    assert "UNALLOCATED" in h


def test_value_account_shares_plus_cash() -> None:
    acct = {"positions": {"QQQM": 10, "SMH": 5}, "cash_usd": 250}
    prices = {"QQQM": 200.0, "SMH": 350.0}
    holdings, total = value_account(acct, prices)
    assert holdings["QQQM"] == 2000.0
    assert holdings["SMH"] == 1750.0
    assert holdings["CASH"] == 250.0
    assert total == 4000.0


def test_value_positions_aggregates_accounts() -> None:
    pos = {
        "accounts": [
            {"name": "Roth", "positions": {"QQQM": 10}, "cash_usd": 100},
            {"name": "Taxable", "positions": {"SMH": 4, "NVDA": 2}, "cash_usd": 0},
        ]
    }
    prices = {"QQQM": 200.0, "SMH": 350.0, "NVDA": 150.0}
    valued = value_positions(pos, prices)
    assert valued["holdings"]["QQQM"] == 2000.0
    assert valued["holdings"]["SMH"] == 1400.0
    assert valued["holdings"]["NVDA"] == 300.0
    assert valued["holdings"]["CASH"] == 100.0
    assert valued["total_net_worth_usd"] == 3800.0
    assert valued["accounts"][0]["total_usd"] == 2100.0


def test_shares_model_satellite_rollup() -> None:
    cfg = load_config()
    pos = {
        "accounts": [
            {"name": "Roth", "positions": {"SSO": 50, "FSPGX": 100, "NVDA": 10}, "cash_usd": 1000}
        ]
    }
    prices = {"SSO": 100.0, "FSPGX": 30.0, "NVDA": 200.0}
    valued = value_positions(pos, prices)
    summary = build_portfolio_summary(valued, cfg)
    qld = next(s for s in summary["sleeves"] if s["ticker"] == "QLD")
    assert qld["value_usd"] == 5000.0  # SSO rolls into QLD sleeve
    assert summary["leveraged_sleeve_usd"] == 5000.0
    other = next(s for s in summary["sleeves"] if s["ticker"] == "OTHER")
    assert other["value_usd"] == 2000.0  # NVDA is satellite
    sats = {s["ticker"] for s in summary["satellite_holdings"]}
    assert "NVDA" in sats


def test_resolve_prices_offline_uses_cache() -> None:
    pos = {
        "accounts": [{"name": "Roth", "positions": {"QQQM": 10}, "cash_usd": 0}],
        "last_prices": {"QQQM": 195.0},
    }
    prices = resolve_prices(pos, live=False)
    assert prices["QQQM"] == 195.0
