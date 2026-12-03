"""HTTP API actions for dashboard (save, import, refresh prices)."""

from __future__ import annotations

import json
import logging
from typing import Any

from rebalance.config import load_config
from rebalance.notify.positions_store import merge_positions, save_positions
from rebalance.notify.runner import run_notify_cycle
from rebalance.portfolio.fidelity_csv import parse_fidelity_csv
from rebalance.portfolio.model import resolve_prices, value_positions
from rebalance.portfolio.paycheck import plan_paycheck
from rebalance.portfolio.prices import refresh_positions_values
from rebalance.portfolio.summary import build_portfolio_summary, portfolio_targets

logger = logging.getLogger(__name__)


def _slugify(name: str) -> str:
    return (name or "account").strip().lower().replace(" ", "_") or "account"


def _normalize_account(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize one account into the shares + cash model."""
    shares_src = raw.get("positions")
    if not isinstance(shares_src, dict):
        shares_src = raw.get("shares") or {}
    positions: dict[str, float] = {}
    for ticker, qty in shares_src.items():
        key = str(ticker).upper()
        if key == "CASH":
            continue
        try:
            val = float(qty)
        except (TypeError, ValueError):
            continue
        if val:
            positions[key] = val

    cash = raw.get("cash_usd")
    if cash is None:
        cash = (raw.get("holdings") or {}).get("CASH", 0)

    account: dict[str, Any] = {
        "id": raw.get("id") or _slugify(raw.get("name", "account")),
        "name": raw.get("name", "Account"),
        "type": raw.get("type", "other"),
        "positions": positions,
        "cash_usd": float(cash or 0),
    }
    if isinstance(raw.get("cost_basis"), dict):
        account["cost_basis"] = raw["cost_basis"]
    return account


def _normalize_positions(body: dict[str, Any]) -> dict[str, Any]:
    """Build a shares-based positions doc from an API/save payload."""
    positions: dict[str, Any] = {"sleeve_ticker": body.get("sleeve_ticker", "QLD")}

    accounts = body.get("accounts")
    if isinstance(accounts, list):
        positions["accounts"] = [
            _normalize_account(a) for a in accounts if isinstance(a, dict)
        ]
    if body.get("last_prices"):
        positions["last_prices"] = {
            str(k).upper(): float(v) for k, v in body["last_prices"].items() if v
        }
    if body.get("tax_lots"):
        positions["tax_lots"] = body["tax_lots"]
    return positions


def handle_api_action(body: dict[str, Any]) -> dict[str, Any]:
    """Execute dashboard API action; returns JSON response body."""
    cfg = load_config()
    action = str(body.get("action", "save")).lower()

    if action == "plan_paycheck":
        deposit = float(body.get("deposit_usd", cfg.get("portfolio", {}).get("default_paycheck_usd", 2400)))
        pos = merge_positions(cfg)
        pos = value_positions(pos, resolve_prices(pos, live=True))
        summary = build_portfolio_summary(pos, cfg)
        plan = plan_paycheck(deposit, summary, portfolio_targets(cfg))
        return {"ok": True, "paycheck_plan": plan}

    if action == "import_csv":
        parsed = parse_fidelity_csv(
            str(body.get("csv", "")),
            aliases=cfg.get("portfolio", {}).get("ticker_aliases"),
        )
        existing = merge_positions(cfg)
        parsed_accounts = parsed.get("accounts") or []
        if not parsed_accounts:
            parsed_accounts = [
                {
                    "name": parsed.get("account_name") or "Imported",
                    "type": body.get("account_type", "taxable"),
                    "shares": parsed.get("shares", {}),
                    "cash_usd": float((parsed.get("holdings") or {}).get("CASH", 0)),
                }
            ]

        accounts = list(existing.get("accounts") or [])
        imported_names: list[str] = []
        for pa in parsed_accounts:
            name = pa.get("name") or "Imported"
            imported_names.append(name)
            shares = {
                str(t).upper(): float(q)
                for t, q in (pa.get("shares") or {}).items()
                if str(t).upper() != "CASH" and q
            }
            acct = {
                "id": pa.get("id") or _slugify(name),
                "name": name,
                "type": pa.get("type") or body.get("account_type", "taxable"),
                "positions": shares,
                "cash_usd": float(pa.get("cash_usd") or 0),
            }
            if pa.get("cost_basis"):
                acct["cost_basis"] = pa["cost_basis"]
            accounts = [a for a in accounts if a.get("name") != name]
            accounts.append(acct)

        last_prices = {**(existing.get("last_prices") or {}), **(parsed.get("last_prices") or {})}
        positions = _normalize_positions(
            {**existing, "accounts": accounts, "last_prices": last_prices}
        )
        positions = value_positions(positions, resolve_prices(positions, live=True))
        saved = save_positions(positions, cfg)
        report = run_notify_cycle(config=cfg, positions=positions, send_email=False, source="csv_import")
        notes = list(parsed.get("notes", []))
        notes.insert(0, f"Imported {len(imported_names)} account(s): {', '.join(imported_names)}")
        return {
            "ok": True,
            "saved_to": saved,
            "import_notes": notes,
            "recommended_action": report.get("recommended_action"),
            "portfolio": report.get("portfolio"),
        }

    if action == "refresh_prices":
        positions = refresh_positions_values(merge_positions(cfg))
        saved = save_positions(positions, cfg)
        report = run_notify_cycle(config=cfg, positions=positions, send_email=False, source="price_refresh")
        return {
            "ok": True,
            "saved_to": saved,
            "prices_as_of": positions.get("prices_as_of"),
            "portfolio": report.get("portfolio"),
        }

    # default: save positions
    positions = _normalize_positions(body)
    if not positions.get("accounts"):
        raise ValueError("at least one account with positions is required")
    positions = value_positions(positions, resolve_prices(positions, live=True))
    saved = save_positions(positions, cfg)
    report = run_notify_cycle(
        config=cfg,
        positions=positions,
        send_email=True,
        force_email=bool(body.get("force_email", False)),
        source="dashboard_update",
    )
    return {
        "ok": True,
        "saved_to": saved,
        "recommended_action": report.get("recommended_action"),
        "current_qld_pct": report.get("current_qld_pct"),
        "target_qld_pct": report.get("target_qld_pct"),
        "email_sent": report.get("email_sent"),
        "paycheck_plan": report.get("paycheck_plan"),
        "portfolio": report.get("portfolio"),
    }
