"""Daily notify runner for manual QLD sleeve rebalancing (backtest signal, no auto-trade)."""

from __future__ import annotations

import argparse
import logging
import time
from typing import Any
from zoneinfo import ZoneInfo

from rebalance.config import load_config
from rebalance.notify.runner import print_report_summary, run_notify_cycle

logger = logging.getLogger(__name__)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def _schedule_daily_notify(config: dict[str, Any]) -> None:
    """Register weekday notify job at live_trading schedule time."""
    import schedule

    tz_name = str(config["live_trading"].get("timezone", "America/New_York"))
    ZoneInfo(tz_name)
    notify_time = str(config["live_trading"].get("schedule_time", "09:31"))

    def _job() -> None:
        run_notify_cycle(config=config)

    for day in ("monday", "tuesday", "wednesday", "thursday", "friday"):
        getattr(schedule.every(), day).at(notify_time, tz_name).do(_job)


def main(argv: list[str] | None = None) -> None:
    """CLI entry: ``python -m rebalance.main_notify [--once]``."""
    parser = argparse.ArgumentParser(description="Daily QLD sleeve notify (manual execution).")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single immediate signal check (no scheduler loop).",
    )
    parser.add_argument(
        "--no-email",
        action="store_true",
        help="Skip email even if alerts.email_enabled is true.",
    )
    parser.add_argument(
        "--force-email",
        action="store_true",
        help="Send email even if action unchanged (overrides email_on_change_only).",
    )
    args = parser.parse_args(argv)

    config = load_config()

    if args.once:
        report = run_notify_cycle(
            config=config,
            send_email=not args.no_email,
            force_email=args.force_email,
            source="cli",
        )
        print_report_summary(report)
        return

    import schedule

    _schedule_daily_notify(config)
    logger.info(
        "Notify scheduler started (%s ET weekdays).",
        config["live_trading"].get("schedule_time", "09:31"),
    )
    while True:
        schedule.run_pending()
        time.sleep(5)


if __name__ == "__main__":
    main()
