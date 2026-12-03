"""Parse Fidelity position exports into rebalance accounts (shares-based)."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

# Fidelity symbols → portfolio sleeve tickers
DEFAULT_ALIASES: dict[str, str] = {
    "FXAIX": "FSPGX",
    "FSKAX": "FSPGX",
    "FZROX": "FSPGX",
    "SPAXX": "CASH",
    "FDRXX": "CASH",
    "FCASH": "CASH",
}

SYMBOL_COLS = ("symbol", "ticker", "sym")
QTY_COLS = ("quantity", "qty", "shares")
VALUE_COLS = ("current value", "market value", "value", "amount")
PRICE_COLS = ("last price", "price", "last")
COST_TOTAL_COLS = ("cost basis total", "cost basis", "total cost basis")
ACCT_NUM_COLS = ("account number", "account #", "account num")
ACCT_NAME_COLS = ("account name",)


def _norm_header(h: str) -> str:
    return re.sub(r"\s+", " ", h.replace("\ufeff", "").strip().lower())


def _pick(row: dict[str, str], candidates: tuple[str, ...]) -> str | None:
    for c in candidates:
        if c in row and row[c]:
            return row[c]
    return None


def _parse_money(val: str) -> float:
    if not val:
        return 0.0
    cleaned = re.sub(r"[$,\s]", "", val.strip())
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _guess_type(name: str) -> str:
    low = (name or "").lower()
    if "roth" in low:
        return "roth"
    if "401" in low:
        return "401k"
    if "hsa" in low:
        return "hsa"
    if "ira" in low or "retirement" in low:
        return "traditional"
    if any(k in low for k in ("individual", "brokerage", "tod", "joint", "taxable")):
        return "taxable"
    return "other"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (name or "account").lower()).strip("_") or "account"


def parse_fidelity_csv(
    text: str,
    *,
    aliases: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Parse a Fidelity positions CSV export (single or multi-account).

    Returns combined ``holdings``/``shares``/``total_usd`` for back-compat plus an
    ``accounts`` list, each with ``name``, ``type``, ``shares``, ``cash_usd``,
    ``cost_basis`` and ``last_prices``. Account numbers are used only to group
    rows and are intentionally not retained (PII).
    """
    alias_map = {**DEFAULT_ALIASES, **(aliases or {})}
    notes: list[str] = []

    lines = text.strip().splitlines()
    if not lines:
        raise ValueError("Empty CSV")

    start = 0
    for i, line in enumerate(lines):
        if "symbol" in line.lower() and ("," in line or "\t" in line):
            start = i
            break

    reader = csv.DictReader(io.StringIO("\n".join(lines[start:])), skipinitialspace=True)
    if not reader.fieldnames:
        raise ValueError("Could not find CSV header row")

    def row_norm(raw: dict[str, str]) -> dict[str, str]:
        return {_norm_header(k): (v or "").strip() for k, v in raw.items() if k}

    groups: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for raw in reader:
        row = row_norm(raw)
        sym_raw = _pick(row, SYMBOL_COLS)
        if not sym_raw:
            continue
        sym = sym_raw.upper().replace(".", "").replace("*", "").strip()
        if sym in ("", "PENDING", "TOTAL") or sym.startswith("ACCOUNT") or sym.startswith("***"):
            continue

        acct_num = (_pick(row, ACCT_NUM_COLS) or "").strip()
        acct_name = (_pick(row, ACCT_NAME_COLS) or "").strip() or "Imported account"
        key = acct_num or acct_name
        grp = groups.get(key)
        if grp is None:
            grp = {
                "name": acct_name,
                "type": _guess_type(acct_name),
                "shares": {},
                "cash_usd": 0.0,
                "cost_basis": {},
                "last_prices": {},
            }
            groups[key] = grp
            order.append(key)

        ticker = alias_map.get(sym, sym)
        qty_s = _pick(row, QTY_COLS)
        val_s = _pick(row, VALUE_COLS)
        price_s = _pick(row, PRICE_COLS)
        cost_s = _pick(row, COST_TOTAL_COLS)

        value = _parse_money(val_s or "")
        qty = _parse_money(qty_s or "")
        price = _parse_money(price_s or "")
        if value <= 0 and qty and price:
            value = qty * price
        if value <= 0 and ticker != "CASH":
            continue

        if ticker == "CASH":
            grp["cash_usd"] += value
            continue

        grp["shares"][ticker] = grp["shares"].get(ticker, 0.0) + qty
        if price > 0:
            grp["last_prices"][ticker] = price
        cost = _parse_money(cost_s or "")
        if cost:
            grp["cost_basis"][ticker] = grp["cost_basis"].get(ticker, 0.0) + cost

    if not groups:
        raise ValueError("No recognized holdings in CSV. Check Symbol/Current Value columns.")

    accounts: list[dict[str, Any]] = []
    combined_shares: dict[str, float] = {}
    combined_holdings: dict[str, float] = {}
    combined_prices: dict[str, float] = {}
    combined_cash = 0.0

    for key in order:
        grp = groups[key]
        shares = {k: round(v, 4) for k, v in grp["shares"].items() if v}
        prices = {k: round(v, 4) for k, v in grp["last_prices"].items()}
        cost_basis = {k: round(v, 2) for k, v in grp["cost_basis"].items()}
        holdings = {k: round(shares[k] * prices.get(k, 0.0), 2) for k in shares}
        cash = round(grp["cash_usd"], 2)
        if cash:
            holdings["CASH"] = cash
        accounts.append(
            {
                "id": _slug(grp["name"]),
                "name": grp["name"],
                "type": grp["type"],
                "shares": shares,
                "cash_usd": cash,
                "cost_basis": cost_basis,
                "last_prices": prices,
                "total_usd": round(sum(holdings.values()), 2),
            }
        )
        combined_cash += cash
        for t, q in shares.items():
            combined_shares[t] = combined_shares.get(t, 0.0) + q
        for t, v in holdings.items():
            combined_holdings[t] = combined_holdings.get(t, 0.0) + v
        combined_prices.update(prices)

    if combined_cash:
        combined_holdings["CASH"] = round(combined_cash, 2)

    return {
        "accounts": accounts,
        "holdings": {k: round(v, 2) for k, v in combined_holdings.items()},
        "shares": {k: round(v, 4) for k, v in combined_shares.items()},
        "last_prices": combined_prices,
        "total_usd": round(sum(combined_holdings.values()), 2),
        "account_name": accounts[0]["name"] if accounts else "Imported account",
        "notes": notes[:10],
    }
