"""Benchmark comparison vs buy-and-hold ticker."""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)


def build_benchmark_series(
    snapshots: list[dict[str, Any]],
    benchmark_ticker: str = "QQQM",
) -> dict[str, Any]:
    """
    Compare portfolio net worth path to benchmark normalized to same start.

    Returns series for charting and summary stats.
    """
    pts = [
        s
        for s in snapshots
        if s.get("total_net_worth_usd") and (s.get("as_of") or s.get("ts"))
    ]
    if len(pts) < 2:
        return {"series": [], "portfolio_return_pct": None, "benchmark_return_pct": None, "alpha_pct": None}

    pts.sort(key=lambda s: (s.get("as_of") or s.get("ts") or "")[:10])
    start_day = (pts[0].get("as_of") or pts[0].get("ts") or "")[:10]
    end_day = (pts[-1].get("as_of") or pts[-1].get("ts") or "")[:10]
    port_start = float(pts[0]["total_net_worth_usd"])
    port_end = float(pts[-1]["total_net_worth_usd"])

    try:
        bench = yf.download(
            benchmark_ticker,
            start=start_day,
            end=pd.Timestamp(end_day) + pd.Timedelta(days=5),
            progress=False,
            auto_adjust=True,
        )
        if bench.empty:
            raise RuntimeError("empty benchmark")
        closes = bench["Close"]
        if isinstance(closes, pd.DataFrame):
            closes = closes.iloc[:, 0]
        bench_start = float(closes.iloc[0])
    except Exception as exc:
        logger.warning("Benchmark fetch failed: %s", exc)
        return {
            "series": [
                {
                    "date": (p.get("as_of") or p.get("ts") or "")[:10],
                    "portfolio": 100 * float(p["total_net_worth_usd"]) / port_start,
                    "benchmark": None,
                }
                for p in pts
            ],
            "portfolio_return_pct": (port_end - port_start) / port_start,
            "benchmark_return_pct": None,
            "alpha_pct": None,
            "benchmark_ticker": benchmark_ticker,
        }

    series: list[dict[str, Any]] = []
    closes.index = pd.to_datetime(closes.index).tz_localize(None)
    for p in pts:
        day = (p.get("as_of") or p.get("ts") or "")[:10]
        ts = pd.Timestamp(day)
        port_idx = 100 * float(p["total_net_worth_usd"]) / port_start
        bench_slice = closes.loc[:ts]
        bench_idx = 100 * float(bench_slice.iloc[-1]) / bench_start if len(bench_slice) else None
        series.append({"date": day, "portfolio": round(port_idx, 2), "benchmark": round(bench_idx, 2) if bench_idx else None})

    bench_end = float(closes.iloc[-1])
    port_ret = (port_end - port_start) / port_start
    bench_ret = (bench_end - bench_start) / bench_start
    return {
        "series": series,
        "portfolio_return_pct": round(port_ret, 4),
        "benchmark_return_pct": round(bench_ret, 4),
        "alpha_pct": round(port_ret - bench_ret, 4),
        "benchmark_ticker": benchmark_ticker,
    }
