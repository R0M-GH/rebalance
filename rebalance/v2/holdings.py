"""Normalize Robinhood MCP responses into the payload's holdings block.

Shapes confirmed against the live server (2026-12-03): every tool returns
``{"data": {...}, "guide": "..."}``; accounts carry ``brokerage_account_type`` (individual,
ira_roth, ira_traditional) and ``agentic_allowed``; positions carry ``symbol`` and ``quantity``
(strings, no market value); cash comes from ``get_portfolio`` -> ``data.cash``.
Account numbers are dropped here and never leave the Lambda.
"""

from __future__ import annotations

from typing import Any

_ACCOUNT_KEYS = ("accounts", "results", "data", "items")
_POSITION_KEYS = ("positions", "results", "data", "items")


def _unwrap(obj: Any) -> Any:
    """Robinhood wraps every result as {"data": ..., "guide": ...}."""
    while isinstance(obj, dict) and isinstance(obj.get("data"), (dict, list)):
        obj = obj["data"]
    return obj


def _as_list(obj: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    obj = _unwrap(obj)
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


_KIND_NAMES = {"roth": "Roth IRA", "traditional_ira": "Traditional IRA", "agentic": "Agentic", "individual": "Individual"}


def account_label(acct: dict[str, Any]) -> tuple[str, str]:
    """(display name, kind) with kind in roth|traditional_ira|agentic|individual."""
    if acct.get("agentic_allowed") is True:
        return _KIND_NAMES["agentic"], "agentic"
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
    name = str(_first(acct, "nickname", "name", "display_name") or _KIND_NAMES[kind])
    return name, kind


def _cost_basis(p: dict[str, Any], shares: float) -> float | None:
    total = _num(p.get("cost_basis"), p.get("total_cost"))
    if total is not None:
        return total
    avg = _num(p.get("average_buy_price"))
    return avg * shares if avg is not None else None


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
                "cost_basis_usd": _cost_basis(p, shares),
            }
        )
    return out


def _cash(acct: dict[str, Any], raw_portfolio: Any) -> float | None:
    portfolio = _unwrap(raw_portfolio)
    if isinstance(portfolio, dict) and _num(portfolio.get("cash")) is not None:
        return _num(portfolio.get("cash"))
    return _num(acct.get("cash"), acct.get("cash_balance"))


def build_account(acct: dict[str, Any], raw_positions: Any, raw_portfolio: Any = None) -> dict[str, Any]:
    name, kind = account_label(acct)
    return {
        "name": name,
        "kind": kind,
        "cash_usd": _cash(acct, raw_portfolio),
        "positions": normalize_positions(raw_positions),
    }


def with_unique_names(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Second "Roth IRA" becomes "Roth IRA 2", so the app can tell them apart."""
    seen: dict[str, int] = {}
    out = []
    for a in accounts:
        seen[a["name"]] = seen.get(a["name"], 0) + 1
        n = seen[a["name"]]
        out.append(a if n == 1 else {**a, "name": f"{a['name']} {n}"})
    return out


def is_active(acct: dict[str, Any]) -> bool:
    return not acct.get("deactivated") and not acct.get("permanently_deactivated")


def account_ref(acct: dict[str, Any]) -> str | None:
    """Identifier used only inside the Lambda to ask for one account's positions."""
    ref = _first(acct, "account_number", "account_id", "id")
    return str(ref) if ref is not None else None


def list_accounts(raw_accounts: Any) -> list[dict[str, Any]]:
    return _as_list(raw_accounts, _ACCOUNT_KEYS)
