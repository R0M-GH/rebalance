"""Compare the live Option B rule against whipsaw-resistant alternatives for an SSO/QLD sleeve.

Signal at close t -> position held over t+1 (one-day execution lag). Idle cash earns 13-week
T-bill (^IRX). Turnover costs 10 bps. Research only; no live wiring.

Usage: python scripts/strategy_v2_compare.py [SSO|QLD]
"""

from __future__ import annotations

import sys
from collections.abc import Callable

import numpy as np
import pandas as pd
import yfinance as yf

COST_BPS = 10
TRADING_DAYS = 252
SLICES = [
    ("2007-2012 (GFC)", "2007-01-01", "2012-12-31"),
    ("2013-2019", "2013-01-01", "2019-12-31"),
    ("2020-2022", "2020-01-01", "2022-12-31"),
    ("2023-now", "2023-01-01", None),
    ("2026 YTD", "2026-01-01", None),
]


def load(sleeve: str) -> pd.DataFrame:
    tickers = [sleeve, "SPY", "QQQ", "^VIX", "^IRX"]
    px = yf.download(tickers, start="2005-01-01", auto_adjust=True, progress=False)["Close"]
    px = px.dropna(subset=["SPY", "QQQ", "^VIX"]).ffill()
    df = pd.DataFrame(
        {
            "etf": px[sleeve],
            "spy": px["SPY"],
            "qqq": px["QQQ"],
            "vix": px["^VIX"],
            "rf": px["^IRX"].fillna(0) / 100 / TRADING_DAYS,
        }
    )
    return df


def vix_z(vix: pd.Series, window: int = 252) -> pd.Series:
    return (vix - vix.rolling(window).mean()) / vix.rolling(window).std()


def option_b(df: pd.DataFrame, gate: str) -> pd.Series:
    """Current live rule: gate < MA200 -> 30%, else 85% scaled up to 1.35x by VIX z."""
    g = df[gate]
    ma = g.rolling(200).mean()
    fear = ((vix_z(df["vix"]) + 0.5) / 1.5).clip(0, 1).fillna(0)
    up = (0.85 * (1 + 0.35 * fear)).clip(upper=1.0)
    return pd.Series(np.where(g < ma, 0.30, up), index=df.index).where(ma.notna())


def hysteresis_gate(g: pd.Series, exit_band: float, enter_band: float, ma_n: int = 200) -> pd.Series:
    """1 = risk-on. Exit when g < MA*(1-exit_band); re-enter when g > MA*(1+enter_band)."""
    ma = g.rolling(ma_n).mean()
    state = np.full(len(g), np.nan)
    on = True
    for i, (p, m) in enumerate(zip(g.to_numpy(), ma.to_numpy())):
        if np.isnan(m):
            continue
        if on and p < m * (1 - exit_band):
            on = False
        elif not on and p > m * (1 + enter_band):
            on = True
        state[i] = 1.0 if on else 0.0
    return pd.Series(state, index=g.index)


def confirm_gate(g: pd.Series, days: int, ma_n: int = 200) -> pd.Series:
    """Flip only after `days` consecutive closes on the other side of the MA."""
    ma = g.rolling(ma_n).mean()
    above = (g > ma).astype(float).where(ma.notna())
    state = np.full(len(g), np.nan)
    on, run_against = True, 0
    for i, a in enumerate(above.to_numpy()):
        if np.isnan(a):
            continue
        if (a == 1.0) != on:
            run_against += 1
            if run_against >= days:
                on, run_against = not on, 0
        else:
            run_against = 0
        state[i] = 1.0 if on else 0.0
    return pd.Series(state, index=g.index)


def vol_target(df: pd.DataFrame, target: float, lookback: int = 20, cap: float = 1.0) -> pd.Series:
    """Size the 2x sleeve so its expected vol ~= target, using SPY realized vol."""
    rv = np.log(df["spy"]).diff().rolling(lookback).std() * np.sqrt(TRADING_DAYS)
    return (target / (2 * rv)).clip(upper=cap)


def simulate(df: pd.DataFrame, weight: pd.Series) -> pd.DataFrame:
    w = weight.clip(0, 1).shift(1)  # signal at close t, held over t+1
    r_etf = df["etf"].pct_change()
    turnover = w.diff().abs().fillna(0)
    ret = w * r_etf + (1 - w) * df["rf"] - turnover * COST_BPS / 1e4
    out = pd.DataFrame({"ret": ret, "w": w}).dropna()
    return out


def stats(sim: pd.DataFrame) -> dict[str, float]:
    r = sim["ret"]
    if len(r) < 20:
        return {}
    eq = (1 + r).cumprod()
    years = len(r) / TRADING_DAYS
    cagr = eq.iloc[-1] ** (1 / years) - 1
    vol = r.std() * np.sqrt(TRADING_DAYS)
    dd = (eq / eq.cummax() - 1).min()
    switches = (sim["w"].diff().abs() > 0.25).sum() / years
    return {
        "CAGR%": cagr * 100,
        "Vol%": vol * 100,
        "Sharpe": (r.mean() * TRADING_DAYS) / vol if vol else np.nan,
        "MaxDD%": dd * 100,
        "Calmar": cagr / abs(dd) if dd else np.nan,
        "BigMoves/yr": switches,
        "AvgExp%": sim["w"].mean() * 100,
    }


def strategies(df: pd.DataFrame) -> dict[str, Callable[[], pd.Series]]:
    spy, qqq = df["spy"], df["qqq"]
    fear_up = option_b(df, "spy")  # reuse uptrend sizing curve
    up_sizing = fear_up.where(spy >= spy.rolling(200).mean())
    up_sizing = up_sizing.fillna(0.85)
    return {
        "Buy&hold 100%": lambda: pd.Series(1.0, index=df.index),
        "Buy&hold 70%": lambda: pd.Series(0.7, index=df.index),
        "LIVE: QQQ MA200 (Option B)": lambda: option_b(df, "qqq"),
        "SPY MA200 (Option B)": lambda: option_b(df, "spy"),
        "SPY MA200 5-day confirm": lambda: 0.30 + 0.70 * confirm_gate(spy, 5),
        "SPY MA200 band -3%/+1%": lambda: 0.30 + 0.70 * hysteresis_gate(spy, 0.03, 0.01),
        "SPY band -3%/+1%, fear-amp": lambda: np.where(
            hysteresis_gate(spy, 0.03, 0.01) == 1, up_sizing, 0.30
        ),
        "Vol-target 25%": lambda: vol_target(df, 0.25),
        "Vol-target 30%": lambda: vol_target(df, 0.30),
        "Vol-target 25% + SPY band": lambda: vol_target(df, 0.25)
        * (0.4 + 0.6 * hysteresis_gate(spy, 0.03, 0.01)),
        "Vol-target 30% + SPY band": lambda: vol_target(df, 0.30)
        * (0.4 + 0.6 * hysteresis_gate(spy, 0.03, 0.01)),
        "Vol-target 30% + SPY 5d confirm": lambda: vol_target(df, 0.30)
        * (0.4 + 0.6 * confirm_gate(spy, 5)),
    }


def main() -> None:
    sleeve = sys.argv[1] if len(sys.argv) > 1 else "SSO"
    df = load(sleeve).dropna(subset=["etf"])
    rows, slice_rows, recent = [], [], {}
    for name, fn in strategies(df).items():
        w = pd.Series(fn(), index=df.index)
        sim = simulate(df, w).loc["2007-06-01":]
        rows.append({"strategy": name, **stats(sim)})
        for label, a, b in SLICES:
            s = stats(sim.loc[a:b])
            slice_rows.append({"strategy": name, "slice": label, "CAGR%": s.get("CAGR%"), "MaxDD%": s.get("MaxDD%")})
        recent[name] = w.loc["2026-10-26":].round(2)
    pd.set_option("display.width", 200)
    print(f"\n=== {sleeve} sleeve, {df.index[0].date()} -> {df.index[-1].date()} (stats from 2007-06) ===")
    print(pd.DataFrame(rows).set_index("strategy").round(2).to_string())
    sl = pd.DataFrame(slice_rows).pivot(index="strategy", columns="slice")
    print("\n--- CAGR% by period ---")
    print(sl["CAGR%"][[s[0] for s in SLICES]].round(1).to_string())
    print("\n--- MaxDD% by period ---")
    print(sl["MaxDD%"][[s[0] for s in SLICES]].round(1).to_string())
    print("\n--- Target weight, last 5 weeks (weekly) ---")
    print(pd.DataFrame(recent).resample("W-FRI").last().T.to_string())


if __name__ == "__main__":
    main()
