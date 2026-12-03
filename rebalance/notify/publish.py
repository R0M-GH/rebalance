"""Publish notify reports to S3 for dashboard + change detection."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

HISTORY_MAX = 60
SNAPSHOTS_MAX = 365
SNAPSHOTS_KEY = "snapshots.json"


def should_send_email(
    report: dict[str, Any],
    previous: dict[str, Any] | None,
    on_change_only: bool,
) -> bool:
    """Send email when action/regime/target changes, or always if not change-only."""
    if not on_change_only:
        return True
    if previous is None:
        return True
    keys = ("recommended_action", "regime", "target_qld_pct")
    for key in keys:
        if report.get(key) != previous.get(key):
            return True
    cur = report.get("current_qld_pct")
    prev_cur = previous.get("current_qld_pct")
    if cur is not None and prev_cur is not None and abs(cur - prev_cur) > 0.01:
        return True
    return False


def _snapshot_from_report(report: dict[str, Any]) -> dict[str, Any]:
    """Point-in-time portfolio record for growth / return charts."""
    portfolio = report.get("portfolio") or {}
    holdings = {
        s["ticker"]: s["value_usd"]
        for s in portfolio.get("sleeves", [])
        if s.get("ticker") not in (None, "UNALLOCATED") and (s.get("value_usd") or 0) > 0
    }
    return {
        "ts": report.get("generated_at_utc"),
        "as_of": report.get("as_of"),
        "total_net_worth_usd": portfolio.get("total_net_worth_usd"),
        "holdings": holdings,
        "accounts": portfolio.get("accounts", []),
        "regime": report.get("regime"),
        "target_qld_pct": report.get("target_qld_pct"),
        "recommended_action": report.get("recommended_action"),
    }


def _append_snapshot(snapshots: list[dict[str, Any]], report: dict[str, Any]) -> list[dict[str, Any]]:
    """Append snapshot; replace prior entry on same calendar day."""
    snap = _snapshot_from_report(report)
    day = (snap.get("as_of") or snap.get("ts") or "")[:10]
    if day:
        snapshots = [s for s in snapshots if (s.get("as_of") or s.get("ts") or "")[:10] != day]
    snapshots.append(snap)
    return snapshots[-SNAPSHOTS_MAX:]


def _persist_snapshot(snapshot: dict[str, Any]) -> None:
    try:
        from rebalance.portfolio.db import save_snapshot_to_db

        save_snapshot_to_db(snapshot)
    except Exception as exc:
        logger.debug("DynamoDB snapshot skipped: %s", exc)


def _publish_static_assets_s3(s3: Any, bucket: str, prefix: str) -> None:
    static = Path(__file__).resolve().parents[1] / "static"
    for name, ctype in (
        ("manifest.json", "application/json"),
        ("sw.js", "application/javascript"),
        ("favicon.svg", "image/svg+xml"),
    ):
        src = static / name
        if src.exists():
            key = f"{prefix}/{name}".lstrip("/")
            s3.put_object(Bucket=bucket, Key=key, Body=src.read_bytes(), ContentType=ctype)


def _publish_static_assets_local(out_dir: Path) -> None:
    static = Path(__file__).resolve().parents[1] / "static"
    for name in ("manifest.json", "sw.js", "favicon.svg"):
        src = static / name
        if src.exists():
            (out_dir / name).write_bytes(src.read_bytes())


def _inject_bootstrap(html: str, bootstrap: dict[str, Any]) -> str:
    """Embed JSON for file:// preview (browsers block fetch on local files)."""
    payload = json.dumps(bootstrap, default=str).replace("</", "<\\/")
    tag = f'<script id="rebalance-bootstrap" type="application/json">{payload}</script>\n'
    if "</head>" in html:
        return html.replace("</head>", tag + "</head>", 1)
    return tag + html


def _write_dashboard_html(
    dest: Path,
    *,
    bootstrap: dict[str, Any] | None = None,
) -> None:
    """Copy dashboard template; optionally embed data for offline file:// open."""
    dashboard_src = Path(__file__).resolve().parents[1] / "static" / "dashboard.html"
    if not dashboard_src.exists():
        return
    html = dashboard_src.read_text(encoding="utf-8")
    if bootstrap is not None:
        html = _inject_bootstrap(html, bootstrap)
    dest.write_text(html, encoding="utf-8")


def _local_publish(report: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """Write latest.json locally when S3 bucket not configured."""
    out_dir = Path(cfg.get("notify", {}).get("local_publish_dir", "output/notify"))
    out_dir.mkdir(parents=True, exist_ok=True)
    latest_path = out_dir / "latest.json"
    history_path = out_dir / "history.json"

    previous = None
    if latest_path.exists():
        try:
            previous = json.loads(latest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = None

    latest_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    history: list[dict[str, Any]] = []
    if history_path.exists():
        try:
            history = json.loads(history_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            history = []
    history.append(
        {
            "generated_at_utc": report.get("generated_at_utc"),
            "as_of": report.get("as_of"),
            "regime": report.get("regime"),
            "recommended_action": report.get("recommended_action"),
            "target_qld_pct": report.get("target_qld_pct"),
            "current_qld_pct": report.get("current_qld_pct"),
            "vix_zscore": report.get("vix_zscore"),
            "total_net_worth_usd": (report.get("portfolio") or {}).get("total_net_worth_usd"),
        }
    )
    history = history[-HISTORY_MAX:]
    history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")

    snapshots_path = out_dir / SNAPSHOTS_KEY
    snapshots: list[dict[str, Any]] = []
    if snapshots_path.exists():
        try:
            snapshots = json.loads(snapshots_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            snapshots = []
    snapshots = _append_snapshot(snapshots, report)
    _persist_snapshot(_snapshot_from_report(report))
    snapshots_path.write_text(json.dumps(snapshots, indent=2), encoding="utf-8")

    config_path = out_dir / "config.json"
    config_data: dict[str, Any] = {}
    if config_path.exists():
        try:
            config_data = json.loads(config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            config_data = {}
    update_url = os.getenv("NOTIFY_UPDATE_URL", "").strip()
    if update_url:
        config_data["updateUrl"] = update_url
        config_path.write_text(json.dumps(config_data, indent=2), encoding="utf-8")

    _write_dashboard_html(
        out_dir / "index.html",
        bootstrap={
            "latest": report,
            "history": history,
            "snapshots": snapshots,
            "config": config_data,
        },
    )
    _publish_static_assets_local(out_dir)

    return {
        "published_to": str(latest_path),
        "previous_report": previous,
        "dashboard_url": f"file://{out_dir / 'index.html'}",
    }


def _s3_publish(report: dict[str, Any], bucket: str, prefix: str) -> dict[str, Any]:
    """Publish latest.json + history to S3 and sync dashboard HTML."""
    import boto3

    s3 = boto3.client("s3")
    latest_key = f"{prefix}/latest.json".lstrip("/")
    history_key = f"{prefix}/history.json".lstrip("/")
    index_key = f"{prefix}/index.html".lstrip("/")

    previous = None
    try:
        obj = s3.get_object(Bucket=bucket, Key=latest_key)
        previous = json.loads(obj["Body"].read().decode("utf-8"))
    except Exception:
        previous = None

    body = json.dumps(report, indent=2, default=str)
    s3.put_object(
        Bucket=bucket,
        Key=latest_key,
        Body=body.encode("utf-8"),
        ContentType="application/json",
        CacheControl="max-age=60",
    )

    history: list[dict[str, Any]] = []
    try:
        obj = s3.get_object(Bucket=bucket, Key=history_key)
        history = json.loads(obj["Body"].read().decode("utf-8"))
    except Exception:
        history = []

    history.append(
        {
            "generated_at_utc": report.get("generated_at_utc"),
            "as_of": report.get("as_of"),
            "regime": report.get("regime"),
            "recommended_action": report.get("recommended_action"),
            "target_qld_pct": report.get("target_qld_pct"),
            "current_qld_pct": report.get("current_qld_pct"),
            "vix_zscore": report.get("vix_zscore"),
            "total_net_worth_usd": (report.get("portfolio") or {}).get("total_net_worth_usd"),
        }
    )
    history = history[-HISTORY_MAX:]
    snapshots_key = f"{prefix}/{SNAPSHOTS_KEY}".lstrip("/")
    snapshots: list[dict[str, Any]] = []
    try:
        obj = s3.get_object(Bucket=bucket, Key=snapshots_key)
        snapshots = json.loads(obj["Body"].read().decode("utf-8"))
    except Exception:
        snapshots = []
    snapshots = _append_snapshot(snapshots, report)
    _persist_snapshot(_snapshot_from_report(report))
    s3.put_object(
        Bucket=bucket,
        Key=snapshots_key,
        Body=json.dumps(snapshots, indent=2).encode("utf-8"),
        ContentType="application/json",
    )

    s3.put_object(
        Bucket=bucket,
        Key=history_key,
        Body=json.dumps(history, indent=2).encode("utf-8"),
        ContentType="application/json",
    )

    from rebalance.notify.positions_store import publish_dashboard_config

    dashboard_src = Path(__file__).resolve().parents[1] / "static" / "dashboard.html"
    if dashboard_src.exists():
        s3.put_object(
            Bucket=bucket,
            Key=index_key,
            Body=dashboard_src.read_bytes(),
            ContentType="text/html",
            CacheControl="max-age=300",
        )

    publish_dashboard_config(os.getenv("NOTIFY_UPDATE_URL", ""))
    _publish_static_assets_s3(s3, bucket, prefix)

    region = os.getenv("AWS_REGION", "us-east-1")
    dashboard_url = os.getenv("DASHBOARD_URL") or f"https://{bucket}.s3.{region}.amazonaws.com/{index_key}"

    return {
        "published_to": f"s3://{bucket}/{latest_key}",
        "previous_report": previous,
        "dashboard_url": dashboard_url,
    }


def publish_report(report: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Publish to S3 if NOTIFY_BUCKET set, else local output/notify/."""
    bucket = os.getenv("NOTIFY_BUCKET") or config.get("notify", {}).get("s3_bucket")
    if bucket:
        prefix = os.getenv("NOTIFY_PREFIX", config.get("notify", {}).get("s3_prefix", ""))
        try:
            return _s3_publish(report, str(bucket), str(prefix))
        except Exception as exc:
            logger.error("S3 publish failed: %s", exc)
            return {"published_to": None, "previous_report": None, "publish_error": str(exc)}
    return _local_publish(report, config)
