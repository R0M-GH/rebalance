"""Precompute the Strategy Lab data for the web app (web/src/data/lab.json).

Same engine as aggressive_compare.py (synthetic leveraged ETFs from 1999 so 2000-02 and 2008 are in,
signal at close t -> position over t+1, T-bills on idle cash, 10 bps per unit of turnover), plus a
0.5%/yr borrowing spread on the leveraged part: with it, synthetic 3x tracks real UPRO since 2009.

Output (all returns as decimals):
  months:   ["1999-04", ...]            month-end labels
  monthly:  {id: [r, ...]}              monthly returns, for the growth chart and contribution maths
  stats:    {id: {year: {...}}}         daily-accurate stats when starting on Jan 1 of `year` (1999 = Mar 15)
  periods:  {id: {label: cagr}}         annualized return through each crash / boom period

Usage: python scripts/build_lab.py   (re-run now and then to extend the data)
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import sys

from aggressive_compare import EXPENSE, TD, confirm_gate, load, run

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rebalance.strategy.trend_switch import calm_gate  # noqa: E402 - the live rule's own swing signal

SPREAD = 0.005
START = "1999-03-15"
OUT = Path(__file__).resolve().parents[1] / "web" / "src" / "data" / "lab.json"

PERIODS = [
    ("Dot-com crash", "2000-03-24", "2002-10-09"),
    ("2008 crash", "2007-10-09", "2009-03-09"),
    ("2010s bull", "2010-01-01", "2019-12-31"),
    ("COVID", "2020-02-19", "2020-03-23"),
    ("2022 bear", "2022-01-03", "2022-10-12"),
    ("2023 to now", "2023-01-01", None),
]

STRATEGIES = [
    ("spy", "S&P 500", "Just hold the S&P (VOO). The bar to beat.", "1x"),
    ("f", "Rule F 2x", "2x S&P (SSO) while the S&P is above its 200-day average; 1x S&P after 5 closes below. Live until Dec 2026.", "2x / 1x"),
    ("tier", "Rule F 3 tiers (live)", "Uptrend + calm: 75% UPRO + 25% VOO. Uptrend but swings over 25%/yr: all VOO. Downtrend: half VOO, half T-bills.", "2.5x / 1x / 0.5x"),
    ("f25", "Rule F 2.5x", "75% UPRO + 25% VOO in uptrends; all VOO after 5 closes below the 200-day. Live Dec 6-7, 2026.", "2.5x / 1x"),
    ("f3", "Rule F 3x", "3x S&P (UPRO) in uptrends; 1x S&P in downtrends.", "3x / 1x"),
    ("f3c", "3x or cash", "UPRO in uptrends; T-bills (cash) in downtrends.", "3x / 0x"),
    ("n2", "Nasdaq 2x", "2x Nasdaq (QLD) while the Nasdaq trends up; 1x Nasdaq otherwise.", "2x / 1x"),
    ("n3", "Nasdaq 3x", "3x Nasdaq (TQQQ) while the Nasdaq trends up; 1x Nasdaq otherwise.", "3x / 1x"),
    ("upro", "3x, always", "Hold UPRO through everything, no rule.", "3x"),
]


def synth(r: pd.Series, rf: pd.Series, lev: float) -> pd.Series:
    return lev * r - (lev - 1) * (rf + SPREAD / TD) - EXPENSE / TD


def warm_gates(index: pd.Index) -> tuple[pd.Series, pd.Series, pd.Series]:
    """S&P and Nasdaq trend gates computed from 1997, so the 200-day average exists on day one.

    ``load()`` starts when QQQ does (Mar 1999); gating on that alone left every rule in cash until Dec 1999.
    """
    import yfinance as yf

    long = yf.download(["SPY", "^NDX"], start="1997-01-01", auto_adjust=True, progress=False)["Close"]
    calm = calm_gate(long["SPY"].dropna())["calm"]
    return confirm_gate(long["SPY"]).reindex(index), confirm_gate(long["^NDX"]).reindex(index), calm.reindex(index)


def daily_returns() -> tuple[dict[str, pd.Series], pd.Series]:
    px = load()
    rf = px["rf"]
    spy_r, qqq_r = px["SPY"].pct_change(), px["QQQ"].pct_change()
    rets = {
        "SPY": spy_r,
        "QQQ": qqq_r,
        "SSO": synth(spy_r, rf, 2),
        "UPRO": synth(spy_r, rf, 3),
        "QLD": synth(qqq_r, rf, 2),
        "TQQQ": synth(qqq_r, rf, 3),
    }
    g, gq, calm = warm_gates(px.index)
    up, mid = g * calm, g * (1 - calm)
    one = 1 + 0 * g
    weights = {
        "spy": {"SPY": one},
        "f": {"SSO": g, "SPY": 1 - g},
        "tier": {"UPRO": 0.75 * up, "SPY": 0.25 * up + mid + 0.5 * (1 - g)},  # rest of downtrend in T-bills
        "f25": {"UPRO": 0.75 * g, "SPY": 1 - 0.75 * g},
        "f3": {"UPRO": g, "SPY": 1 - g},
        "f3c": {"UPRO": g},
        "n2": {"QLD": gq, "QQQ": 1 - gq},
        "n3": {"TQQQ": gq, "QQQ": 1 - gq},
        "upro": {"UPRO": one},
    }
    out = {k: run(w, rets, rf).loc[START:] for k, w in weights.items()}
    return out, spy_r.loc[START:]


def stats_from(r: pd.Series, bench: pd.Series) -> dict[str, float]:
    eq = (1 + r).cumprod()
    yrs = len(r) / TD
    log = np.log1p(r)
    roll5 = log.rolling(TD * 5).sum()
    roll5_b = np.log1p(bench.reindex(r.index)).rolling(TD * 5).sum()
    beat = (roll5 > roll5_b)[roll5.notna()]
    yearly = (1 + r).groupby(r.index.year).prod() - 1
    return {
        "cagr": round(float(eq.iloc[-1] ** (1 / yrs) - 1), 4),
        "maxdd": round(float((eq / eq.cummax() - 1).min()), 4),
        "worstYear": round(float(yearly.min()), 4),
        "worst5y": round(float(np.expm1(roll5.min() / 5)), 4) if roll5.notna().any() else None,
        "beat5y": round(float(beat.mean()), 3) if len(beat) else None,
        "growth": round(float(eq.iloc[-1]), 3),
    }


def main() -> None:
    daily, bench = daily_returns()
    monthly = {k: (1 + r).resample("ME").prod() - 1 for k, r in daily.items()}
    months = [d.strftime("%Y-%m") for d in monthly["spy"].index]
    last_year = daily["spy"].index[-1].year
    years = list(range(1999, last_year - 1))  # leave at least ~2 years of data
    data = {
        "generated": str(date.today()),
        "through": str(daily["spy"].index[-1].date()),
        "assumptions": "Synthetic leveraged funds from 1999 (index return x leverage, minus T-bill + 0.5% borrowing and 0.95% fees), "
        "switch at the close and trade the next day, 0.1% cost per trade, idle cash in T-bills. Dividends included.",
        "strategies": [{"id": i, "name": n, "blurb": b, "leverage": lev} for i, n, b, lev in STRATEGIES],
        "months": months,
        "monthly": {k: [round(float(v), 5) for v in s] for k, s in monthly.items()},
        "stats": {
            k: {str(y): stats_from(r.loc[f"{y}-01-01":] if y > 1999 else r, bench) for y in years} for k, r in daily.items()
        },
        "periods": {
            k: {
                label: round(float((1 + r.loc[a:b]).prod() - 1), 4)
                for label, a, b in PERIODS
            }
            for k, r in daily.items()
        },
        "periodRanges": {label: [a, b] for label, a, b in PERIODS},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB), through {data['through']}")
    for s in STRATEGIES:
        st = data["stats"][s[0]]["1999"]
        print(f"  {s[1]:14s} {st['cagr']*100:5.1f}%/yr  worst drop {st['maxdd']*100:6.1f}%  $10k -> ${st['growth']*10000:,.0f}")


if __name__ == "__main__":
    main()
