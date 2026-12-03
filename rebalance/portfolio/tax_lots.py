"""Tax lot scaffolding and wash-sale hints (Tier 3)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def analyze_tax_lots(positions: dict[str, Any]) -> dict[str, Any]:
    """
    Basic tax-lot summary and wash-sale warnings.

    Full lot tracking requires manual or imported lot data under positions.tax_lots.
    """
    lots = positions.get("tax_lots") or []
    warnings: list[str] = []
    now = datetime.now(timezone.utc)

    for lot in lots:
        if not isinstance(lot, dict):
            continue
        ticker = str(lot.get("ticker", "")).upper()
        sold_at = lot.get("sold_at")
        loss = float(lot.get("realized_loss_usd") or 0)
        if sold_at and loss < -1:
            try:
                sold_dt = datetime.fromisoformat(str(sold_at).replace("Z", "+00:00"))
                if now - sold_dt < timedelta(days=30):
                    warnings.append(
                        f"Wash-sale watch: {ticker} sold at loss within 30 days — "
                        "avoid repurchasing before window ends."
                    )
            except ValueError:
                pass

    recent_trades = positions.get("recent_trades") or []
    for trade in recent_trades:
        if not isinstance(trade, dict):
            continue
        if trade.get("action") == "sell" and float(trade.get("gain_loss_usd") or 0) < 0:
            warnings.append(
                f"Recent loss sale: {trade.get('ticker')} — track wash-sale window if rebuying."
            )

    return {
        "lot_count": len(lots),
        "warnings": warnings[:5],
        "has_lot_data": bool(lots),
        "note": "Import lots via Data tab or my_positions.yaml tax_lots for deeper tracking.",
    }
