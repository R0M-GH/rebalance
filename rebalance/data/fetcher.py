"""Historical market data fetching and caching via yfinance."""

from __future__ import annotations

import logging
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)


class DataFetcher:
    """
    Fetch and cache daily OHLCV data for VIX, VIX3M, SSO, and SPY.

    Phase 1 backtests use SSO/SPY. Live Option B uses gate (QQQ) + VIX from
    ``fetch_live_signal_data()``.
    """

    REQUIRED_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]

    def __init__(self, config: dict[str, Any]) -> None:
        """
        Initialize fetcher with configuration.

        Args:
            config: Full application config dict from load_config().
        """
        self._data_cfg = config["data"]
        self._backtest_cfg = config["backtest"]
        self._config = config
        self._cache_dir = self._resolve_cache_dir()

    def _resolve_cache_dir(self) -> Path:
        """Use /tmp in Lambda (read-only filesystem except /tmp)."""
        if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
            cache = Path("/tmp/rebalance/cache")
            cache.mkdir(parents=True, exist_ok=True)
            return cache
        cache_rel = self._data_cfg.get("cache_dir", "data/cache")
        path = Path(cache_rel)
        try:
            path.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            fallback = Path("/tmp/rebalance/cache")
            fallback.mkdir(parents=True, exist_ok=True)
            logger.warning("Cache dir %s not writable; using %s", path, fallback)
            return fallback

    @property
    def tickers(self) -> dict[str, str]:
        """Return mapping of logical names to yfinance ticker symbols."""
        return {
            "vix": self._data_cfg["vix_ticker"],
            "vix3m": self._data_cfg["vix3m_ticker"],
            "sso": self._data_cfg["sso_ticker"],
            "spy": self._data_cfg["spy_ticker"],
        }

    def _cache_path(self, ticker: str) -> Path:
        """Return path to cached CSV for a ticker."""
        safe_name = ticker.replace("^", "").replace("/", "_")
        return self._cache_dir / f"{safe_name}.csv"

    def _fetch_ticker(
        self,
        ticker: str,
        start: str,
        end: str | None,
    ) -> pd.DataFrame:
        """
        Download single ticker history from yfinance or cache.

        Args:
            ticker: yfinance symbol.
            start: Start date YYYY-MM-DD.
            end: End date YYYY-MM-DD or None for today.

        Returns:
            DataFrame with DatetimeIndex and OHLCV columns.

        Raises:
            RuntimeError: If download returns empty data.
        """
        cache_file = self._cache_path(ticker)
        end_str = end or date.today().isoformat()

        if cache_file.exists():
            cached = pd.read_csv(cache_file, index_col=0, parse_dates=True)
            cached.index = pd.to_datetime(cached.index).tz_localize(None)
            cache_start = cached.index.min()
            cache_end = cached.index.max()
            req_start = pd.Timestamp(start)
            req_end = pd.Timestamp(end_str)

            if cache_start <= req_start and cache_end >= req_end - pd.Timedelta(days=5):
                logger.info("Using cached data for %s", ticker)
                return cached.loc[req_start:req_end]

        logger.info("Downloading %s from yfinance (%s to %s)", ticker, start, end_str)
        try:
            df = yf.download(
                ticker,
                start=start,
                end=end_str,
                progress=False,
                auto_adjust=True,
            )
        except Exception as exc:
            raise RuntimeError(f"Failed to download {ticker}: {exc}") from exc

        if df.empty:
            raise RuntimeError(f"No data returned for ticker {ticker}")

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df.index = pd.to_datetime(df.index).tz_localize(None)
        df.to_csv(cache_file)
        logger.info("Cached %d rows for %s", len(df), ticker)
        return df

    def fetch_all(
        self,
        start: str | None = None,
        end: str | None = None,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """
        Fetch and align all required tickers into a single DataFrame.

        Args:
            start: Override start date; defaults to config backtest start.
            end: Override end date; defaults to config end or today.
            force_refresh: If True, ignore cache and re-download.

        Returns:
            DataFrame indexed by date with columns:
            vix, vix3m, sso, spy (Close prices), plus sso/spy full OHLCV prefixed.

        Raises:
            RuntimeError: If aligned dataset is empty after merge.
        """
        start_date = start or self._backtest_cfg["start_date"]
        end_date = end or self._backtest_cfg.get("end_date")

        if force_refresh:
            for ticker in self.tickers.values():
                cache = self._cache_path(ticker)
                if cache.exists():
                    cache.unlink()

        frames: dict[str, pd.Series] = {}
        for name, ticker in self.tickers.items():
            raw = self._fetch_ticker(ticker, start_date, end_date)
            frames[name] = raw["Close"].rename(name)

        combined = pd.DataFrame(frames)
        combined = combined.dropna(how="any")
        combined.index.name = "date"

        if combined.empty:
            raise RuntimeError(
                "Aligned dataset is empty after merge. "
                "Check ticker symbols and date range."
            )

        logger.info(
            "Aligned dataset: %d rows from %s to %s",
            len(combined),
            combined.index.min().date(),
            combined.index.max().date(),
        )
        return combined

    def fetch_live_signal_data(
        self,
        start: str | None = None,
        end: str | None = None,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """
        Fetch aligned data for live Option B signal (gate + VIX term structure).

        Returns:
            DataFrame with columns gate, vix, vix3m (Close prices).
        """
        live_cfg = self._config.get("live_trading", {})
        gate_ticker = str(live_cfg.get("gate_ticker", self._data_cfg["spy_ticker"]))
        start_date = start or self._backtest_cfg["start_date"]
        end_date = end or self._backtest_cfg.get("end_date")

        if force_refresh:
            for ticker in (gate_ticker, self._data_cfg["vix_ticker"], self._data_cfg["vix3m_ticker"]):
                cache = self._cache_path(ticker)
                if cache.exists():
                    cache.unlink()

        gate = self._fetch_ticker(gate_ticker, start_date, end_date)["Close"].rename("gate")
        vix = self._fetch_ticker(self._data_cfg["vix_ticker"], start_date, end_date)["Close"].rename("vix")
        try:
            vix3m = self._fetch_ticker(
                self._data_cfg["vix3m_ticker"], start_date, end_date
            )["Close"].rename("vix3m")
        except Exception as exc:
            logger.warning("VIX3M fetch failed (%s); continuing without it.", exc)
            vix3m = pd.Series(dtype=float, name="vix3m")

        combined = pd.concat([gate, vix, vix3m], axis=1)
        # ^VIX3M on Yahoo frequently lags by several days. It is not used by the live
        # Option B signal (gate + VIX only), so carry it forward and only require the
        # columns the signal actually needs — otherwise a stale VIX3M trims the dataset
        # back to its last date and freezes the report's as_of.
        combined["vix3m"] = combined["vix3m"].ffill()
        combined = combined.dropna(subset=["gate", "vix"])
        combined.index.name = "date"
        if combined.empty:
            raise RuntimeError(
                f"Live signal dataset empty for gate={gate_ticker}. Check tickers and dates."
            )
        logger.info(
            "Live signal dataset (%s gate): %d rows from %s to %s",
            gate_ticker,
            len(combined),
            combined.index.min().date(),
            combined.index.max().date(),
        )
        return combined

    def fetch_live_vix(self) -> tuple[float, float]:
        """
        Fetch latest VIX and VIX3M for live trading (Phase 2).

        Returns:
            Tuple of (vix_spot, vix_3month).

        Raises:
            RuntimeError: If live fetch fails.
        """
        vix = yf.Ticker(self._data_cfg["vix_ticker"])
        vix3m = yf.Ticker(self._data_cfg["vix3m_ticker"])

        try:
            vix_price = float(vix.history(period="5d")["Close"].iloc[-1])
            vix3m_price = float(vix3m.history(period="5d")["Close"].iloc[-1])
        except Exception as exc:
            raise RuntimeError(f"Live VIX fetch failed: {exc}") from exc

        return vix_price, vix3m_price

    def get_vix_history_for_zscore(self, window: int = 252) -> pd.Series:
        """
        Fetch recent VIX history for rolling z-score calculation (Phase 2).

        Args:
            window: Number of trading days required.

        Returns:
            VIX close series with at least `window` observations.
        """
        end = datetime.now().date().isoformat()
        start = (pd.Timestamp(end) - pd.Timedelta(days=int(window * 1.8))).strftime(
            "%Y-%m-%d"
        )
        df = self._fetch_ticker(self._data_cfg["vix_ticker"], start, end)
        return df["Close"]
