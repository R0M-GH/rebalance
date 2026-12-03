"""Normalize Robinhood MCP responses into the payload's holdings block.

Robinhood's response shapes are not documented; field names below are best guesses to be
confirmed with ``scripts/robinhood_login.py --probe``. Account numbers are dropped here and
never leave the Lambda.
"""

from __future__ import annotations

from typing import Any

_ACCOUNT_KEYS = ("accounts", "results", "data", "items")
_POSITION_KEYS = ("positions", "results", "data", "items")


def _as_list(obj: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        for k in keys:
            if isinstance(obj.get(k), list):
                return [x for x in obj[k] if isinstance(x, dict)]
    return []


def _num(*vals: Any) -> float | None:
    for v in vals:
        try:
            if v is not None and v != "":
                return float(v)
        except (TypeError, ValueError):
            continue
    return None


def _first(d: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def account_label(acct: dict[str, Any]) -> tuple[str, str]:
    """(display name, kind) with kind in roth|traditional_ira|agentic|individual."""
    raw = " ".join(
        str(acct.get(k, "")) for k in ("nickname", "name", "type", "account_type", "brokerage_account_type")
    ).lower()
    if "roth" in raw:
        kind = "roth"
    elif "ira" in raw or "traditional" in raw:
        kind = "traditional_ira"
    elif "agent" in raw or "mcp" in raw:
        kind = "agentic"
    else:
        kind = "individual"
    name = str(_first(acct, "nickname", "name", "display_name") or kind.replace("_", " ").title())
    return name, kind


def normalize_positions(raw_positions: Any) -> list[dict[str, Any]]:
    out = []
    for p in _as_list(raw_positions, _POSITION_KEYS):
        ticker = _first(p, "symbol", "ticker")
        shares = _num(p.get("quantity"), p.get("shares"))
        if not ticker or not shares:
            continue
        out.append(
            {
                "ticker": str(ticker).upper(),
                "shares": shares,
                "value_usd": _num(p.get("market_value"), p.get("equity"), p.get("value")),
                "cost_basis_usd": _num(p.get("cost_basis"), p.get("total_cost")),
            }
        )
    return out


def build_account(acct: dict[str, Any], raw_positions: Any) -> dict[str, Any]:
    name, kind = account_label(acct)
    return {
        "name": name,
        "kind": kind,
        "cash_usd": _num(acct.get("cash"), acct.get("buying_power"), acct.get("cash_balance")),
        "positions": normalize_positions(raw_positions),
    }


def account_ref(acct: dict[str, Any]) -> str | None:
    """Identifier used only inside the Lambda to ask for one account's positions."""
    ref = _first(acct, "account_number", "account_id", "id")
    return str(ref) if ref is not None else None


def list_accounts(raw_accounts: Any) -> list[dict[str, Any]]:
    return _as_list(raw_accounts, _ACCOUNT_KEYS)
