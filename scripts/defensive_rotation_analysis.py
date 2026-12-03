"""Compare defensive assets and signals in SSO bad years."""

from __future__ import annotations

import yfinance as yf
import pandas as pd

BAD_YEARS = [2011, 2015, 2018, 2022]


def main() -> None:
    tickers = ["SPY", "SSO", "GLD", "^VIX", "^VIX3M"]
    frames: dict[str, pd.Series] = {}
    for t in tickers:
        df = yf.download(t, start="2010-01-01", progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        frames[t] = df["Close"]

    df = pd.DataFrame(frames).dropna()
    df.columns = ["spy", "sso", "gld", "vix", "vix3m"]
    df["spy_ma200"] = df["spy"].rolling(200).mean()
    df["vix_zscore"] = (df["vix"] - df["vix"].rolling(252).mean()) / df["vix"].rolling(252).std()
    df["term_ratio"] = df["vix"] / df["vix3m"]
    df["spy_dd"] = df["spy"] / df["spy"].cummax() - 1

    print("RETURNS IN SSO BAD YEARS")
    print(f"{'Year':<6} {'SSO':>8} {'SPY':>8} {'GLD':>8} {'Cash':>8}")
    for y in BAD_YEARS:
        yr = df[df.index.year == y]

        def ret(col: str) -> float:
            return float(yr[col].iloc[-1] / yr[col].iloc[0] - 1)

        print(f"{y:<6} {ret('sso'):>7.1%} {ret('spy'):>7.1%} {ret('gld'):>7.1%} {'0.0%':>8}")

    print()
    print("SIGNAL HIT RATES (% of days ON during bad years)")
    for y in BAD_YEARS:
        yr = df[df.index.year == y]
        z = (yr["vix_zscore"] > 1).mean()
        ma = (yr["spy"] < yr["spy_ma200"]).mean()
        dd = (yr["spy_dd"] < -0.10).mean()
        ts = (yr["term_ratio"] > 1.1).mean()
        print(f"  {y}: z-score>1 {z:.0%} | SPY<200MA {ma:.0%} | drawdown>10% {dd:.0%} | backwardation {ts:.0%}")


if __name__ == "__main__":
    main()
