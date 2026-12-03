"""Aggressive-growth candidates vs plain S&P / Nasdaq buy-and-hold, 1999 onward.

Leveraged ETFs are rebuilt synthetically from the underlying's daily total return so the test
covers the 2000-2002 Nasdaq crash and 2008 (QLD/TQQQ did not exist yet):

    r_lev = L * r_idx - (L - 1) * rf - expense / 252

The synthetic series is checked against the real ETF where they overlap.
Signal at close t -> position over t+1. Idle cash earns T-bills. 10 bps per unit turnover.
Research only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import yfinance as yf

TD = 252
COST_BPS = 10
EXPENSE = 0.0095


def load() -> pd.DataFrame:
    px = yf.download(
        ["SPY", "QQQ", "QLD", "TQQQ", "SSO", "^IRX"], start="1998-01-01", auto_adjust=True, progress=False
    )["Close"]
    px = px.dropna(subset=["SPY", "QQQ"])
    rf = (px["^IRX"].ffill().fillna(0) / 100 / TD).rename("rf")
    return pd.concat([px.drop(columns="^IRX"), rf], axis=1)


def synth(r_idx: pd.Series, rf: pd.Series, lev: float) -> pd.Series:
    return lev * r_idx - (lev - 1) * rf - EXPENSE / TD


def confirm_gate(g: pd.Series, days: int = 5, n: int = 200) -> pd.Series:
    ma = g.rolling(n).mean()
    above = (g > ma).to_numpy()
    valid = ma.notna().to_numpy()
    out = np.full(len(g), np.nan)
    on, run = True, 0
    for i in range(len(g)):
        if not valid[i]:
            continue
        if above[i] != on:
            run += 1
            if run >= days:
                on, run = not on, 0
        else:
            run = 0
        out[i] = float(on)
    return pd.Series(out, index=g.index)


def realized_vol(r: pd.Series, n: int = 20) -> pd.Series:
    return r.rolling(n).std() * np.sqrt(TD)


def run(weights: dict[str, pd.Series], rets: dict[str, pd.Series], rf: pd.Series) -> pd.Series:
    """weights: sleeve name -> weight series (sum <= 1, remainder in T-bills)."""
    w = pd.DataFrame(weights).shift(1)
    r = pd.DataFrame(rets)[w.columns]
    cash = 1 - w.sum(axis=1)
    turnover = w.diff().abs().sum(axis=1)
    return ((w * r).sum(axis=1) + cash * rf - turnover * COST_BPS / 1e4).dropna()


def stats(r: pd.Series, bench: pd.Series) -> dict[str, float]:
    eq = (1 + r).cumprod()
    yrs = len(r) / TD
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    dd = (eq / eq.cummax() - 1).min()
    yearly = (1 + r).groupby(r.index.year).prod() - 1
    # rolling 5y: how often did we beat plain S&P
    roll = np.log1p(r).rolling(TD * 5).sum()
    roll_b = np.log1p(bench.reindex(r.index)).rolling(TD * 5).sum()
    beat = (roll > roll_b)[roll.notna()].mean()
    return {
        "CAGR%": cagr * 100,
        "MaxDD%": dd * 100,
        "WorstYr%": yearly.min() * 100,
        "Sharpe": r.mean() / r.std() * np.sqrt(TD),
        "Beat S&P 5y%": beat * 100,
        "$10k->": 10_000 * eq.iloc[-1],
    }


def main() -> None:
    px = load()
    rf = px["rf"]
    spy_r, qqq_r = px["SPY"].pct_change(), px["QQQ"].pct_change()

    # sanity: synthetic vs real
    for real, idx, lev in [("QLD", qqq_r, 2), ("TQQQ", qqq_r, 3), ("SSO", spy_r, 2)]:
        rr = px[real].pct_change().dropna()
        s = synth(idx, rf, lev).reindex(rr.index)
        a = (1 + rr).prod() ** (TD / len(rr)) - 1
        b = (1 + s).prod() ** (TD / len(s)) - 1
        print(f"check {real}: real CAGR {a:.1%} vs synthetic {b:.1%} since {rr.index[0].date()}")

    rets = {
        "SPY": spy_r,
        "QQQ": qqq_r,
        "SSO": synth(spy_r, rf, 2),
        "QLD": synth(qqq_r, rf, 2),
        "TQQQ": synth(qqq_r, rf, 3),
    }
    g_spy, g_qqq = confirm_gate(px["SPY"]), confirm_gate(px["QQQ"])
    vol_q = realized_vol(qqq_r)
    one = pd.Series(1.0, index=px.index)

    def vt(target: float, lev: float) -> pd.Series:
        # fraction of portfolio in the leveraged fund so its vol ~ target
        return (target / (lev * vol_q)).clip(upper=1.0)

    candidates = {
        "S&P buy&hold (SPY)": {"SPY": one},
        "Nasdaq buy&hold (QQQ)": {"QQQ": one},
        "SSO buy&hold": {"SSO": one},
        "QLD buy&hold": {"QLD": one},
        "TQQQ buy&hold": {"TQQQ": one},
        "CURRENT live rule (SSO)": {
            "SSO": pd.Series(np.where(px["QQQ"] < px["QQQ"].rolling(200).mean(), 0.30, 0.92), index=px.index)
        },
        "A: QLD when QQQ trend up, else T-bills": {"QLD": g_qqq},
        "B: QLD when trend up, else QQQ": {"QLD": g_qqq, "QQQ": 1 - g_qqq},
        "C: TQQQ when trend up, else T-bills": {"TQQQ": g_qqq},
        "D: TQQQ when trend up, else QQQ": {"TQQQ": g_qqq, "QQQ": 1 - g_qqq},
        "E: QLD vol-sized (45%) + trend, rest QQQ": {
            "QLD": vt(0.45, 2) * g_qqq,
            "QQQ": (1 - vt(0.45, 2) * g_qqq) * g_qqq + (1 - g_qqq) * 0.5,
        },
        "F: SSO when SPY trend up, else SPY": {"SSO": g_spy, "SPY": 1 - g_spy},
    }

    periods = [
        ("1999-now", "1999-03-15", None),
        ("2000-02 crash", "2000-01-01", "2002-12-31"),
        ("2008-09", "2007-10-01", "2009-06-30"),
        ("2010-2019", "2010-01-01", "2019-12-31"),
        ("2020-2022", "2020-01-01", "2022-12-31"),
        ("2023-now", "2023-01-01", None),
        ("2026", "2026-01-01", None),
    ]
    rows, by_period = [], {}
    for name, w in candidates.items():
        r = run(w, rets, rf).loc["1999-03-15":]
        rows.append({"strategy": name, **stats(r, spy_r)})
        by_period[name] = {
            label: ((1 + r.loc[a:b]).prod() ** (TD / max(1, len(r.loc[a:b]))) - 1) * 100 for label, a, b in periods
        }
    pd.set_option("display.width", 220)
    print("\n=== Full period 1999-03 -> now (annualized) ===")
    print(pd.DataFrame(rows).set_index("strategy").round(1).to_string())
    print("\n=== CAGR% by period ===")
    print(pd.DataFrame(by_period).T.round(1).to_string())
    print("\nGate state today: QQQ trend up =", bool(g_qqq.iloc[-1]), "| SPY trend up =", bool(g_spy.iloc[-1]))
    print("QQQ vs MA200:", round((px["QQQ"].iloc[-1] / px["QQQ"].rolling(200).mean().iloc[-1] - 1) * 100, 2), "%")


if __name__ == "__main__":
    main()
