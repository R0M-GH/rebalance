"""Portfolio allocation summary vs target weights."""

from __future__ import annotations

from typing import Any

DEFAULT_TARGETS = {
    "QQQM": 0.30,
    "SMH": 0.20,
    "FSPGX": 0.15,
    "QLD": 0.25,
    "CASH": 0.10,
}

SLEEVE_LABELS = {
    "QQQM": "Nasdaq core",
    "SMH": "Semis",
    "FSPGX": "US growth",
    "QLD": "Leveraged sleeve",
    "CASH": "Cash",
    "OTHER": "Satellite / other",
}

CORE_TICKERS = frozenset({"QQQM", "SMH", "FSPGX", "QLD", "CASH"})


def sleeve_rollup_map(config: dict[str, Any]) -> dict[str, str]:
    """Map account tickers into sleeve buckets (e.g. SSO→QLD, FCASH→CASH)."""
    defaults = {"SSO": "QLD", "SPAXX": "CASH", "FCASH": "CASH"}
    custom = config.get("portfolio", {}).get("sleeve_rollup", {}) or {}
    return {**defaults, **{str(k).upper(): str(v).upper() for k, v in custom.items()}}


def roll_holdings(
    holdings: dict[str, float],
    rollup: dict[str, str],
) -> tuple[dict[str, float], dict[str, float]]:
    """Split raw holdings into sleeve buckets vs satellite positions."""
    rolled: dict[str, float] = {}
    satellite: dict[str, float] = {}
    for ticker, value in holdings.items():
        if not value or value <= 0:
            continue
        key = str(ticker).upper()
        bucket = rollup.get(key, key)
        if bucket in CORE_TICKERS:
            rolled[bucket] = rolled.get(bucket, 0.0) + float(value)
        elif key in CORE_TICKERS:
            rolled[key] = rolled.get(key, 0.0) + float(value)
        else:
            satellite[key] = satellite.get(key, 0.0) + float(value)
    if satellite:
        rolled["OTHER"] = sum(satellite.values())
    return rolled, satellite


def portfolio_targets(config: dict[str, Any]) -> dict[str, float]:
    """Target weights from config, falling back to research defaults."""
    raw = config.get("portfolio", {}).get("targets", {})
    targets = dict(DEFAULT_TARGETS)
    for key, val in raw.items():
        targets[str(key).upper()] = float(val)
    return targets


def aggregate_from_accounts(positions: dict[str, Any]) -> tuple[dict[str, float], float] | None:
    """Sum holdings and balances across accounts when present."""
    accounts_raw = positions.get("accounts") or []
    if not isinstance(accounts_raw, list) or not accounts_raw:
        return None
    holdings: dict[str, float] = {}
    total = 0.0
    for acct in accounts_raw:
        if not isinstance(acct, dict):
            continue
        total += float(acct.get("total_usd", 0) or 0)
        for ticker, val in (acct.get("holdings") or {}).items():
            if val is not None:
                key = str(ticker).upper()
                holdings[key] = holdings.get(key, 0.0) + float(val)
    return holdings, total


def normalize_holdings(positions: dict[str, Any]) -> dict[str, float]:
    """
    Resolve ticker → USD from positions.

    Supports accounts[], explicit ``holdings`` map, or legacy QLD + Roth-only fields.
    """
    aggregated = aggregate_from_accounts(positions)
    if aggregated:
        holdings, _ = aggregated
        return {k: v for k, v in holdings.items() if v and v > 0}

    holdings: dict[str, float] = {}
    raw = positions.get("holdings")
    if isinstance(raw, dict):
        for ticker, val in raw.items():
            if val is not None:
                holdings[str(ticker).upper()] = float(val)

    if not holdings:
        qld = positions.get("qld_value_usd")
        total = positions.get("total_roth_value_usd")
        if qld is not None:
            holdings["QLD"] = float(qld)
        if total is not None:
            total_f = float(total)
            qld_f = float(qld or 0)
            other = max(0.0, total_f - qld_f)
            if other > 0 and not any(k in holdings for k in ("QQQM", "SMH", "FSPGX", "CASH")):
                holdings["UNALLOCATED"] = other

    return {k: v for k, v in holdings.items() if v and v > 0}


def total_portfolio_value(holdings: dict[str, float], positions: dict[str, Any]) -> float:
    """Net worth from accounts, explicit total, or sum of holdings."""
    aggregated = aggregate_from_accounts(positions)
    if aggregated:
        _, acct_total = aggregated
        if acct_total > 0:
            return acct_total
    explicit = positions.get("total_net_worth_usd") or positions.get("total_roth_value_usd")
    if explicit is not None:
        return float(explicit)
    return float(sum(holdings.values()))


def build_portfolio_summary(
    positions: dict[str, Any],
    config: dict[str, Any],
    *,
    dynamic_qld_target_pct: float | None = None,
) -> dict[str, Any]:
    """
    Build allocation breakdown for dashboard.

    ``dynamic_qld_target_pct`` is portfolio-level QLD target (sleeve target × sleeve weight).
    """
    targets = portfolio_targets(config)
    raw_holdings = normalize_holdings(positions)
    total = total_portfolio_value(raw_holdings, positions)
    rollup = sleeve_rollup_map(config)
    holdings, satellite = roll_holdings(raw_holdings, rollup)

    if dynamic_qld_target_pct is not None:
        targets = dict(targets)
        targets["QLD"] = float(dynamic_qld_target_pct)

    sleeve_tickers = ("QQQM", "SMH", "FSPGX", "QLD", "CASH", "OTHER", "UNALLOCATED")
    sleeves: list[dict[str, Any]] = []
    for ticker in sleeve_tickers:
        value = holdings.get(ticker, 0.0)
        if ticker == "UNALLOCATED" and value <= 0:
            continue
        if ticker == "OTHER" and value <= 0:
            continue
        actual_pct = (value / total) if total > 0 else 0.0
        target_pct = targets.get(ticker, 0.0) if ticker not in ("UNALLOCATED", "OTHER") else 0.0
        target_usd = total * target_pct if total > 0 else 0.0
        drift_pct = actual_pct - target_pct
        drift_usd = value - target_usd
        sleeves.append(
            {
                "ticker": ticker,
                "label": SLEEVE_LABELS.get(ticker, ticker),
                "value_usd": round(value, 2),
                "actual_pct": round(actual_pct, 4),
                "target_pct": round(target_pct, 4),
                "target_usd": round(target_usd, 2),
                "drift_pct": round(drift_pct, 4),
                "drift_usd": round(drift_usd, 2),
            }
        )

    accounts_raw = positions.get("accounts") or []
    accounts: list[dict[str, Any]] = []
    if isinstance(accounts_raw, list):
        for acct in accounts_raw:
            if not isinstance(acct, dict):
                continue
            positions_map = acct.get("positions")
            if not isinstance(positions_map, dict):
                positions_map = acct.get("shares", {})
            accounts.append(
                {
                    "id": acct.get("id", acct.get("name", "account")),
                    "name": acct.get("name", "Account"),
                    "type": acct.get("type", ""),
                    "total_usd": float(acct.get("total_usd", 0)),
                    "holdings": acct.get("holdings", {}),
                    "positions": positions_map,
                    "cash_usd": float(acct.get("cash_usd", 0) or 0),
                    "cost_basis": acct.get("cost_basis", {}),
                }
            )

    all_holdings = [
        {"ticker": t, "value_usd": round(v, 2), "pct": round(v / total, 4) if total else 0}
        for t, v in sorted(raw_holdings.items(), key=lambda x: -x[1])
    ]
    satellite_holdings = [
        {"ticker": t, "value_usd": round(v, 2)} for t, v in sorted(satellite.items(), key=lambda x: -x[1])
    ]

    overweight = [s for s in sleeves if s["drift_pct"] > 0.02 and s["ticker"] != "UNALLOCATED"]
    underweight = [s for s in sleeves if s["drift_pct"] < -0.02 and s["ticker"] != "UNALLOCATED"]
    overweight.sort(key=lambda s: s["drift_pct"], reverse=True)
    underweight.sort(key=lambda s: s["drift_pct"])

    return {
        "total_net_worth_usd": round(total, 2),
        "sleeves": sleeves,
        "accounts": accounts,
        "all_holdings": all_holdings,
        "satellite_holdings": satellite_holdings,
        "targets": targets,
        "sleeve_rollup": rollup,
        "leveraged_sleeve_usd": round(holdings.get("QLD", 0), 2),
        "overweight": [s["ticker"] for s in overweight[:2]],
        "underweight": [s["ticker"] for s in underweight[:2]],
        "max_drift_pct": round(max((abs(s["drift_pct"]) for s in sleeves), default=0.0), 4),
    }
