"""Tests for portfolio phase-2 modules."""

from __future__ import annotations

from rebalance.config import load_config
from rebalance.portfolio.fidelity_csv import parse_fidelity_csv
from rebalance.portfolio.paycheck import plan_paycheck
from rebalance.portfolio.summary import build_portfolio_summary, portfolio_targets


FIDELITY_SAMPLE = """Account Type,Symbol,Description,Quantity,Last Price,Current Value
Roth IRA,QQQM,Invesco QQQ,100,72.60,7260.00
Roth IRA,SMH,VanEck Semiconductor,20,242.00,4840.00
Roth IRA,SPAXX,Fidelity Government MM,1,8470.00,8470.00
"""


MULTI_ACCOUNT_SAMPLE = """Account Number,Account Name,Symbol,Description,Quantity,Last Price,Current Value,Cost Basis Total,Type
Z111,Individual - TOD,SPAXX**,HELD IN MONEY MARKET,,,$400.00,,Cash
Z111,Individual - TOD,NVDA,NVIDIA,2,$200.00,$400.00,$350.00,Cash
241,ROTH IRA,SSO,PROSHARES ULTRA,100,$66.00,$6600.00,$6000.00,Cash
241,ROTH IRA,SPAXX**,HELD IN MONEY MARKET,,,$1000.00,,Cash
"""


def test_parse_fidelity_csv() -> None:
    parsed = parse_fidelity_csv(FIDELITY_SAMPLE)
    assert parsed["holdings"]["QQQM"] == 7260.0
    assert parsed["holdings"]["SMH"] == 4840.0
    assert parsed["holdings"]["CASH"] == 8470.0
    assert parsed["total_usd"] == 20570.0
    assert parsed["shares"]["QQQM"] == 100
    assert parsed["shares"]["SMH"] == 20


def test_parse_fidelity_multi_account() -> None:
    parsed = parse_fidelity_csv(MULTI_ACCOUNT_SAMPLE)
    accounts = {a["name"]: a for a in parsed["accounts"]}
    assert set(accounts) == {"Individual - TOD", "ROTH IRA"}
    tod = accounts["Individual - TOD"]
    assert "account_number" not in tod  # PII not retained
    assert tod["type"] == "taxable"
    assert tod["shares"]["NVDA"] == 2
    assert tod["cash_usd"] == 400.0
    assert tod["cost_basis"]["NVDA"] == 350.0
    roth = accounts["ROTH IRA"]
    assert roth["type"] == "roth"
    assert roth["shares"]["SSO"] == 100
    assert roth["cash_usd"] == 1000.0
    assert parsed["last_prices"]["SSO"] == 66.0
    assert parsed["total_usd"] == 8400.0


def test_paycheck_plan_allocates() -> None:
    cfg = load_config()
    summary = build_portfolio_summary(
        {
            "total_net_worth_usd": 20000,
            "holdings": {"QQQM": 4000, "SMH": 2000, "FSPGX": 1500, "QLD": 0, "CASH": 12500},
        },
        cfg,
    )
    plan = plan_paycheck(2400, summary, portfolio_targets(cfg))
    assert plan["deposit_usd"] == 2400
    assert plan["allocations"]
    assert sum(a["buy_usd"] for a in plan["allocations"]) <= 2400 + 1
