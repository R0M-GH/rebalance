"""Backward-compatible notification shim."""

from rebalance.alerts.notifier import Notifier as AlertManager

__all__ = ["AlertManager"]
