#!/usr/bin/env python3
"""Update QLD / Roth positions without redeploying AWS."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

from dotenv import load_dotenv

from rebalance.config import load_config
from rebalance.notify.positions_store import save_positions_local, save_positions_to_s3
from rebalance.notify.runner import print_report_summary, run_notify_cycle


def _post_remote(url: str, token: str, qld: float, roth: float) -> dict:
    payload = json.dumps(
        {
            "token": token,
            "qld_value_usd": qld,
            "total_roth_value_usd": roth,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Update portfolio positions for QLD sleeve signals.")
    parser.add_argument("--qld", type=float, required=True, help="Current QLD market value in USD")
    parser.add_argument("--roth", type=float, required=True, help="Total Roth IRA balance in USD")
    parser.add_argument(
        "--remote",
        action="store_true",
        help="POST to Lambda update URL (NOTIFY_UPDATE_URL + UPDATE_TOKEN)",
    )
    parser.add_argument("--notify", action="store_true", help="Run local notify after saving")
    args = parser.parse_args()

    cfg = load_config()
    positions = {
        "qld_value_usd": args.qld,
        "total_roth_value_usd": args.roth,
        "sleeve_ticker": "QLD",
    }

    if args.remote:
        url = os.getenv("NOTIFY_UPDATE_URL", "").strip()
        token = os.getenv("UPDATE_TOKEN", "").strip()
        if not url or not token:
            print("Set NOTIFY_UPDATE_URL and UPDATE_TOKEN in .env for --remote", file=sys.stderr)
            return 1
        try:
            result = _post_remote(url, token, args.qld, args.roth)
            print(json.dumps(result, indent=2))
            return 0
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            print(f"Remote update failed ({exc.code}): {body}", file=sys.stderr)
            return 1

    path = save_positions_local(positions, cfg)
    print(f"Wrote {path}")

    bucket = os.getenv("NOTIFY_BUCKET")
    if bucket:
        saved = save_positions_to_s3(positions)
        print(f"Also saved to {saved}")

    if args.notify:
        report = run_notify_cycle(config=cfg, send_email=False)
        print_report_summary(report)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
