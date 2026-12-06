"""Higher-risk variants of Rule F vs Rule F and S&P buy-and-hold, 1999 onward.

Same engine as aggressive_compare.py: synthetic leveraged ETFs from the index's daily return
(so 2000-02 and 2008 are included), signal at close t -> position over t+1, T-bills on idle
cash, 10 bps per unit of turnover. Every rule uses the same 200-day / 5-close gate as Rule F;
nothing here is tuned to the data.

Extra robustness columns:
  Worst 5y%     worst annualized return over any 5-year stretch
  Underwater y  longest time below a previous high, in years
  Beat 10y%     share of 10-year windows that beat S&P buy-and-hold

Research only. Usage: python scripts/high_risk_compare.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from aggressive_compare import TD, confirm_gate, load, realized_vol, run, stats, synth


def robustness(r: pd.Series, bench: pd.Series) -> dict[str, float]:
    eq = (1 + r).cumprod()
    log = np.log1p(r)
    worst5 = np.expm1(log.rolling(TD * 5).sum().min() / 5)
    under = eq < eq.cummax()
    longest, cur = 0, 0
    for u in under.to_numpy():
        cur = cur + 1 if u else 0
        longest = max(longest, cur)
    roll10 = log.rolling(TD * 10).sum()
    roll10_b = np.log1p(bench.reindex(r.index)).rolling(TD * 10).sum()
    beat10 = (roll10 > roll10_b)[roll10.notna()].mean()
    return {"Worst 5y%": worst5 * 100, "Underwater y": longest / TD, "Beat 10y%": beat10 * 100}


def main() -> None:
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
    g_spy, g_qqq = confirm_gate(px["SPY"]), confirm_gate(px["QQQ"])
    vol_spy = realized_vol(spy_r)

    def sized(target: float, lev: float) -> pd.Series:
        """Fraction in a lev-x S&P fund so the position runs at ~target annual volatility."""
        return (target / (lev * vol_spy)).clip(upper=1.0)

    upro_vt = sized(0.45, 3) * g_spy
    candidates = {
        "S&P buy&hold (SPY)": {"SPY": 1 + 0 * g_spy},
        "F (live): SSO / SPY on SPY trend": {"SSO": g_spy, "SPY": 1 - g_spy},
        "F3: UPRO / SPY on SPY trend": {"UPRO": g_spy, "SPY": 1 - g_spy},
        "F3-cash: UPRO / T-bills on SPY trend": {"UPRO": g_spy},
        "F3-sized: UPRO at 45% vol, rest SPY": {"UPRO": upro_vt, "SPY": 1 - upro_vt},
        "N2: QLD / QQQ on QQQ trend": {"QLD": g_qqq, "QQQ": 1 - g_qqq},
        "N3: TQQQ / QQQ on QQQ trend": {"TQQQ": g_qqq, "QQQ": 1 - g_qqq},
        "Mix: half F, half N2": {"SSO": 0.5 * g_spy, "SPY": 0.5 * (1 - g_spy), "QLD": 0.5 * g_qqq, "QQQ": 0.5 * (1 - g_qqq)},
    }

    periods = [
        ("2000-02", "2000-01-01", "2002-12-31"),
        ("2008-09", "2007-10-01", "2009-06-30"),
        ("2010-19", "2010-01-01", "2019-12-31"),
        ("2020-22", "2020-01-01", "2022-12-31"),
        ("2023-now", "2023-01-01", None),
    ]
    rows, by_period = [], {}
    for name, w in candidates.items():
        r = run(w, rets, rf).loc["1999-03-15":]
        s = stats(r, spy_r)
        rows.append({"strategy": name, **{k: s[k] for k in ("CAGR%", "MaxDD%", "WorstYr%", "Beat S&P 5y%", "$10k->")}, **robustness(r, spy_r)})
        by_period[name] = {lab: ((1 + r.loc[a:b]).prod() ** (TD / max(1, len(r.loc[a:b]))) - 1) * 100 for lab, a, b in periods}

    pd.set_option("display.width", 250)
    print("=== 1999-03 -> now ===")
    print(pd.DataFrame(rows).set_index("strategy").round(1).to_string())
    print("\n=== CAGR% by period ===")
    print(pd.DataFrame(by_period).T.round(1).to_string())
    print("\nToday: SPY trend up =", bool(g_spy.iloc[-1]), "| QQQ trend up =", bool(g_qqq.iloc[-1]))


if __name__ == "__main__":
    main()
