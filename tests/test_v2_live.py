"""Live (intraday) quote + "if it closed now" preview."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from rebalance.v2.live import build_live, if_closed_now, latest_quotes


def _closes(values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.bdate_range("2025-01-01", periods=len(values)), dtype=float)


def _bars(day: str, spy: float) -> pd.DataFrame:
    idx = pd.DatetimeIndex([pd.Timestamp(f"{day} 15:00", tz="UTC"), pd.Timestamp(f"{day} 15:01", tz="UTC")])
    return pd.DataFrame({"SPY": [spy - 1, spy], "VOO": [500.0, np.nan]}, index=idx)


def test_a_close_below_the_line_would_start_the_count():
    closes = _closes(list(np.linspace(80, 100, 220)) + [110.0] * 5)  # risk-on, well above the 200-day
    out = if_closed_now(closes, 50.0)
    assert out["risk_on"] is True and out["pending_days"] == 1
    assert out["spy_vs_ma_pct"] < 0
    # One close can't change the tier: both signals need 5 in a row.
    assert out["flips"] is False and out["tier"] in ("up", "turbulent")


def test_the_fifth_close_would_flip():
    closes = _closes(list(np.linspace(80, 100, 220)) + [80.0] * 4)  # uptrend, then 4 closes below
    assert if_closed_now(closes, 80.0)["flips"] is True
    out = if_closed_now(closes, 80.0)
    assert out["flips"] is True and out["risk_on"] is False


def test_latest_quotes_uses_the_newest_bar_per_ticker():
    prices, at = latest_quotes(_bars("2026-12-07", 731.0))
    assert prices == {"SPY": 731.0, "VOO": 500.0}
    assert at.isoformat() == "2026-12-07T15:01:00+00:00"


def test_preview_only_while_todays_close_is_not_yet_counted():
    closes = _closes([100.0] * 225)
    last_day = closes.index[-1].date().isoformat()
    next_day = (closes.index[-1] + pd.Timedelta(days=3)).date().isoformat()
    during = build_live(closes, _bars(next_day, 99.0))
    after = build_live(closes, _bars(last_day, 99.0))
    assert during["preview"] is not None and during["line"] == pytest.approx(100.0)
    assert after["preview"] is None and after["spy"] == 99.0


def test_no_bars_means_no_quote():
    assert build_live(_closes([100.0] * 225), pd.DataFrame()) is None
