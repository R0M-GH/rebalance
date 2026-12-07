"""Is the 200-day rule real, or fit to 1999-2026? Evidence from data the rule was never tuned on.

1. Regimes, 1928-now: how the S&P behaves the day after closing above vs below its 200-day average.
2. Out of sample, 1928-1998: Rule F (2x and 2.5x) vs holding, on 70 years it was never tested on.
3. Every switch since 1928: how often the rule "wins" a stretch, and how big the wins vs losses are.

S&P 500 index (^GSPC) closes plus dividends from Robert Shiller's monthly S&P data (Yale, public;
trailing 12-month dividend / price, spread evenly over the month's days; last yield carried forward
past the end of his series). Dividends matter here: a 2.5x position earns 2.5x of them.
T-bills from ^IRX after 1960, 2%/yr before. Leveraged funds are synthetic:
L x (price + dividend return) - (L-1) x (T-bill + 0.5%) - 0.95%/yr fees. Trades at the next close.
Usage: uv run --with xlrd python scripts/trend_evidence.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

SHILLER_URL = "http://www.econ.yale.edu/~shiller/data/ie_data.xls"
CACHE = Path(__file__).resolve().parents[1] / "data" / "cache" / "shiller_ie_data.xls"

TD = 252
SPREAD, FEE, COST = 0.005, 0.0095, 0.001


def dividend_yield(index: pd.DatetimeIndex) -> pd.Series:
    """Daily dividend return from Shiller's monthly dividend yield."""
    if not CACHE.exists():
        import urllib.request

        CACHE.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(SHILLER_URL, headers={"User-Agent": "research-script"})
        CACHE.write_bytes(urllib.request.urlopen(req, timeout=60).read())  # noqa: S310 - fixed https/http data URL
    raw = pd.read_excel(CACHE, sheet_name="Data", header=7)[["Date", "P", "D"]].dropna()
    raw = raw[pd.to_numeric(raw["Date"], errors="coerce").notna()]
    year = raw["Date"].astype(float).astype(int)
    month = ((raw["Date"].astype(float) - year) * 100).round().astype(int)
    monthly = pd.Series((raw["D"] / raw["P"]).to_numpy(), index=pd.PeriodIndex.from_fields(year=year, month=month, freq="M"))
    return monthly.reindex(index.to_period("M")).ffill().to_numpy() / TD


def load() -> tuple[pd.Series, pd.Series, pd.Series]:
    px = yf.download(["^GSPC", "^IRX"], start="1927-01-01", auto_adjust=True, progress=False)["Close"]
    spx = px["^GSPC"].dropna()
    rf = (px["^IRX"].reindex(spx.index).ffill() / 100).fillna(0.02) / TD
    div = pd.Series(dividend_yield(spx.index), index=spx.index)
    return spx, rf, div


def gate(closes: pd.Series, n: int = 200, days: int = 5) -> pd.Series:
    ma = closes.rolling(n).mean()
    above, ok = (closes > ma).to_numpy(), ma.notna().to_numpy()
    out, on, run = np.full(len(closes), np.nan), True, 0
    for i in range(len(closes)):
        if not ok[i]:
            continue
        if above[i] != on:
            run += 1
            if run >= days:
                on, run = not on, 0
        else:
            run = 0
        out[i] = float(on)
    return pd.Series(out, index=closes.index)


def lev(r: pd.Series, rf: pd.Series, x: float) -> pd.Series:
    return x * r - (x - 1) * (rf + SPREAD / TD) - FEE / TD * (x > 1)


def rule(r: pd.Series, rf: pd.Series, g: pd.Series, x: float) -> pd.Series:
    """x-times leverage while the gate is on, 1x when off; position set at yesterday's close."""
    w = g.shift(1)
    out = w * lev(r, rf, x) + (1 - w) * r - w.diff().abs() * COST * x
    return out.dropna()


def stats(r: pd.Series) -> str:
    eq = (1 + r).cumprod()
    cagr = eq.iloc[-1] ** (TD / len(r)) - 1
    dd = (eq / eq.cummax() - 1).min()
    return f"{cagr * 100:5.1f}%/yr  worst drop {dd * 100:4.0f}%"


def main() -> None:
    spx, rf, div = load()
    r = (spx.pct_change() + div).dropna()  # total return
    g = gate(spx)
    was_above = (spx > spx.rolling(200).mean()).shift(1).reindex(r.index)
    print(f"S&P closes {spx.index[0].date()} to {spx.index[-1].date()}\n")

    print("1. The day after a close ABOVE vs BELOW the 200-day average, 1928-now")
    worst = r <= r.quantile(0.01)
    for name, m in (("above", was_above == True), ("below", was_above == False)):  # noqa: E712
        x = r[m]
        print(f"   {name}: {m.mean() * 100:4.0f}% of days  return {x.mean() * TD * 100:5.1f}%/yr  "
              f"volatility {x.std() * np.sqrt(TD) * 100:4.0f}%  share of the worst 1% days {worst[m].sum() / worst.sum() * 100:3.0f}%")
    for name, (a, b) in {"1928-1998 only": ("1928", "1998"), "1999-now only": ("1999", None)}.items():
        ra, wa = r.loc[a:b], was_above.loc[a:b]
        print(f"   {name}: vol above {ra[wa == True].std() * np.sqrt(TD) * 100:.0f}% vs below {ra[wa == False].std() * np.sqrt(TD) * 100:.0f}%, "  # noqa: E712
              f"return above {ra[wa == True].mean() * TD * 100:.1f}% vs below {ra[wa == False].mean() * TD * 100:.1f}%")  # noqa: E712

    print("\n2. Out of sample: 1928-1998, decades before the rule was chosen")
    for label, a, b in (("1928-1998", "1928-06", "1998-12-31"), ("1999-now (the period used to pick it)", "1999-03-15", None)):
        print(f"   {label}")
        print(f"     S&P (1x):              {stats(r.loc[a:b])}")
        print(f"     2.5x, always:          {stats(lev(r, rf, 2.5).loc[a:b])}")
        print(f"     Rule F 2x:             {stats(rule(r, rf, g, 2).loc[a:b])}")
        print(f"     Rule F 2.5x (live):    {stats(rule(r, rf, g, 2.5).loc[a:b])}")
    print("   Rule F 2.5x, 1928-1998, other averages and confirm days (no tuning possible here):")
    for n in (100, 150, 200, 250):
        cells = [stats(rule(r, rf, gate(spx, n, d), 2.5).loc["1928-06":"1998"]).split()[0] for d in (1, 3, 5, 10)]
        print(f"     {n}-day  confirm 1/3/5/10: {' | '.join(cells)}")

    print("\n3. Every switch since 1928 (2.5x rule), scored like the app's History page:")
    print("   each stretch, what the rule held minus what the other side would have done")
    mix, one = lev(r, rf, 2.5), r
    s = g.dropna()
    flips = list(s.index[s.diff().fillna(0) != 0])
    rows = []
    for start, end in zip(flips, flips[1:] + [s.index[-1]]):
        up = s.loc[start] == 1
        a = (1 + mix.loc[start:end].iloc[1:]).prod() - 1
        b = (1 + one.loc[start:end].iloc[1:]).prod() - 1
        rows.append({"year": start.year, "to": "2.5x" if up else "1x", "edge": ((a - b) if up else (b - a)) * 100,
                     "days": len(mix.loc[start:end]) - 1})
    e = pd.DataFrame(rows)
    won, lost = e[e.edge > 0], e[e.edge <= 0]
    print(f"   {len(e)} stretches: ahead in {len(won)} ({len(won) / len(e) * 100:.0f}%), behind in {len(lost)}")
    print(f"   median win +{won.edge.median():.1f} pts, median loss {lost.edge.median():.1f} pts; "
          f"sum of wins +{won.edge.sum():.0f}, sum of losses {lost.edge.sum():.0f}")
    short = e[e.days <= 30]
    print(f"   stretches of 30 trading days or less: {len(short)}, ahead in {(short.edge > 0).mean() * 100:.0f}% (whipsaws)")
    print("   biggest wins: " + ", ".join(f"{x.year} {x.to} {x.edge:+.0f}" for x in e.nlargest(6, "edge").itertuples()))
    print("   biggest losses: " + ", ".join(f"{x.year} {x.to} {x.edge:+.0f}" for x in e.nsmallest(4, "edge").itertuples()))

if __name__ == "__main__":
    main()
