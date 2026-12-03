"""Analyze years when SPY beat SSO — conditions and indicators."""

from __future__ import annotations

import pandas as pd

from rebalance.config import load_config
from rebalance.data.fetcher import DataFetcher
from rebalance.strategy.regime import compute_rolling_zscore

# NBER recession dates overlapping our window (monthly, approximate for context)
RECESSIONS = [
    ("COVID recession", "2020-02", "2020-04"),
    ("None in 2011*", "2011-01", "2011-12"),  # not NBER recession; EU crisis chop
    ("None in 2015*", "2015-01", "2015-12"),  # flat year
    ("None in 2018*", "2018-01", "2018-12"),  # Q4 correction, not recession
    ("None in 2022*", "2022-01", "2022-12"),  # bear market, not official recession
]


def year_stats(data: pd.DataFrame, year: int) -> dict:
    """Compute market stats for a calendar year."""
    yr = data[data.index.year == year]
    if yr.empty:
        return {}

    vix = yr["vix"]
    spy = yr["spy"]
    sso = yr["sso"]
    spy_ret = spy.iloc[-1] / spy.iloc[0] - 1
    sso_ret = sso.iloc[-1] / sso.iloc[0] - 1

    # Full-series z-score evaluated at year-end
    full_vix = data["vix"]
    zscore_full = compute_rolling_zscore(full_vix, 252)
    yr_z = zscore_full[zscore_full.index.year == year]

    spy_peak = spy.cummax()
    max_dd = (spy / spy_peak - 1).min()
    ratio = yr["vix"] / yr["vix3m"]

    # Days SSO underperformed SPY on daily basis
    spy_daily = spy.pct_change()
    sso_daily = sso.pct_change()
    daily_spread = (sso_daily - spy_daily).dropna()
    sso_losing_days = (daily_spread < 0).mean()

    return {
        "year": year,
        "spy_return": spy_ret,
        "sso_return": sso_ret,
        "sso_minus_spy": sso_ret - spy_ret,
        "vix_avg": vix.mean(),
        "vix_max": vix.max(),
        "vix_min": vix.min(),
        "vix_end": vix.iloc[-1],
        "zscore_avg": yr_z.mean(),
        "zscore_max": yr_z.max(),
        "spy_max_drawdown": max_dd,
        "term_ratio_avg": ratio.mean(),
        "backwardation_days_pct": (ratio > 1.1).mean(),
        "contango_days_pct": (ratio < 0.9).mean(),
        "sso_losing_days_pct": sso_losing_days,
        "volatility_chop": abs(spy_ret) < 0.05 and sso_ret < spy_ret,  # flat SPY, SSO loses
    }


def main() -> None:
    config = load_config()
    data = DataFetcher(config).fetch_all()

    comparison = pd.read_csv(
        "output/results/sso_vs_spy_yearly.csv", index_col="year"
    )
    spy_wins = comparison[~comparison["sso_beat_spy"]].index.tolist()
    sso_wins = comparison[comparison["sso_beat_spy"]].index.tolist()

    print("=" * 100)
    print("YEARS SPY BEAT SSO — WHAT WAS HAPPENING?")
    print("=" * 100)

    context = {
        2011: "EU debt crisis, US debt ceiling fight, Fukushima. Choppy/flat market — NOT a recession.",
        2015: "China deval, oil crash, Fed hike fears. Barely-up year — NOT a recession.",
        2018: "Fed tightening + trade war. Q4 correction (−20% peak-to-trough) — NOT an official recession.",
        2022: "Inflation, aggressive Fed hikes, bear market (−25% SPY). NOT official NBER recession.",
    }

    loss_stats = []
    win_stats = []
    for year in sorted(data.index.year.unique()):
        s = year_stats(data, year)
        if not s:
            continue
        if year in spy_wins:
            loss_stats.append(s)
        elif year in sso_wins:
            win_stats.append(s)

    loss_df = pd.DataFrame(loss_stats)
    win_df = pd.DataFrame(win_stats)

    for _, row in loss_df.iterrows():
        y = int(row["year"])
        print(f"\n{'─'*100}")
        print(f"  {y}  |  SPY {row['spy_return']:+.1%}  SSO {row['sso_return']:+.1%}  (SSO lagged by {row['sso_minus_spy']:+.1%})")
        print(f"  Context: {context.get(y, '')}")
        print(f"  VIX avg {row['vix_avg']:.1f}  max {row['vix_max']:.1f}  |  Z-score avg {row['zscore_avg']:.2f}  max {row['zscore_max']:.2f}")
        print(f"  SPY max drawdown: {row['spy_max_drawdown']:.1%}  |  Term structure backwardation days: {row['backwardation_days_pct']:.0%}")
        chop = "YES — flat/choppy (volatility decay)" if row["volatility_chop"] else "NO — directional move"
        print(f"  Choppy flat market? {chop}")

    print(f"\n{'='*100}")
    print("PATTERN SUMMARY — SPY-win years vs SSO-win years (averages)")
    print("=" * 100)
    metrics = [
        ("SPY return", "spy_return"),
        ("SSO return", "sso_return"),
        ("VIX average", "vix_avg"),
        ("VIX max", "vix_max"),
        ("Z-score average", "zscore_avg"),
        ("Z-score max", "zscore_max"),
        ("SPY max drawdown", "spy_max_drawdown"),
        ("Backwardation days %", "backwardation_days_pct"),
    ]
    print(f"{'Metric':<25} {'SPY wins (n=4)':>18} {'SSO wins (n=13)':>18}")
    print("-" * 65)
    for label, col in metrics:
        print(f"{label:<25} {loss_df[col].mean():>17.2f} {win_df[col].mean():>18.2f}")

    print(f"\n{'='*100}")
    print("INDICATORS THAT COULD HAVE FLAGGED TROUBLE")
    print("=" * 100)
    print("""
Two distinct failure modes for SSO (not just recessions):

  1. BEAR MARKET / CRASH (2018, 2022)
     - SPY negative, SSO much more negative
     - VIX spiked (2018 max ~36, 2022 max ~35)
     - Z-score went elevated (>1.0 in stress periods)
     - Our VIX strategy WOULD rotate toward cash here

  2. FLAT / CHOPPY MARKET (2011, 2015)  ← NOT recessions
     - SPY barely positive, SSO actually lost money
     - Classic leveraged-ETF "volatility decay"
     - VIX was moderate (17-20), NOT extreme
     - Z-score near neutral — NO clear VIX signal
     - Hardest to detect; no recession, no panic

  Pandemic note: 2020 was NOT a SPY-win year — SSO still beat (+19% vs +17%)
  because the crash was fast and the recovery was massive (V-shaped).

  Recession ≠ SSO underperformance. Flat chop hurts SSO more than recessions
  with quick recoveries.
""")

    # Check what our strategy returned in SPY-win years
    print("=" * 100)
    print("HOW DID OUR VIX STRATEGY DO IN SPY-WIN YEARS?")
    print("=" * 100)
    fixed_eq = pd.read_csv("output/results/equity_fixed.csv", index_col=0, parse_dates=True).squeeze()
    for year in spy_wins:
        yr_eq = fixed_eq[fixed_eq.index.year == year]
        if len(yr_eq) >= 2:
            strat_ret = yr_eq.iloc[-1] / yr_eq.iloc[0] - 1
            spy_ret = comparison.loc[year, "spy_return"]
            sso_ret = comparison.loc[year, "sso_return"]
            print(
                f"  {year}: Strategy {strat_ret:+.1%}  |  SPY {spy_ret:+.1%}  |  SSO {sso_ret:+.1%}"
            )


if __name__ == "__main__":
    main()
