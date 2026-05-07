"""Live and historical candle data fetcher.

Supports:
- Crypto: Bybit / Binance via ccxt
- Stocks: yfinance (already a project dependency)

All fetchers return a uniform List[Candle] regardless of the data source.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import pandas as pd

from autotrade.data.models import Candle

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Abstract interface
# ---------------------------------------------------------------------------

class BaseFetcher(ABC):
    """Uniform candle-fetching interface."""

    @abstractmethod
    def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 200,
        since: Optional[datetime] = None,
    ) -> List[Candle]:
        """Fetch the most recent *limit* candles for *symbol*."""

    @abstractmethod
    def get_current_price(self, symbol: str) -> float:
        """Return the latest price for *symbol*."""

    def get_historical(
        self,
        symbol: str,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> List[Candle]:
        """Fetch a full date range (paginated internally)."""
        all_candles: List[Candle] = []
        cursor = start

        # Estimate candle duration
        tf_minutes = _timeframe_to_minutes(timeframe)
        page_size = 500

        while cursor < end:
            candles = self.get_candles(
                symbol, timeframe, limit=page_size, since=cursor
            )
            if not candles:
                break

            # Only keep candles within the requested range
            for c in candles:
                if c.timestamp <= end:
                    all_candles.append(c)

            last_ts = candles[-1].timestamp
            # Advance cursor past the last candle we received
            cursor = last_ts + timedelta(minutes=tf_minutes)

            # Safety: if we didn't advance, break to avoid infinite loop
            if cursor <= candles[0].timestamp:
                break

        return all_candles


# ---------------------------------------------------------------------------
# Crypto fetcher (ccxt)
# ---------------------------------------------------------------------------

class CryptoFetcher(BaseFetcher):
    """Fetch crypto candles via ccxt from Bybit or Binance."""

    def __init__(
        self,
        exchange_id: str = "bybit",
        api_key: str = "",
        api_secret: str = "",
    ):
        try:
            import ccxt
        except ImportError:
            raise ImportError("ccxt is required for crypto fetching: pip install ccxt")

        exchange_class = getattr(ccxt, exchange_id, None)
        if exchange_class is None:
            raise ValueError(f"Exchange '{exchange_id}' not found in ccxt")

        config = {"enableRateLimit": True}
        if api_key:
            config["apiKey"] = api_key
            config["secret"] = api_secret

        self.exchange = exchange_class(config)
        self.exchange_id = exchange_id
        logger.info("CryptoFetcher initialized for %s", exchange_id)

    def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 200,
        since: Optional[datetime] = None,
    ) -> List[Candle]:
        since_ms = int(since.timestamp() * 1000) if since else None

        try:
            ohlcv = self.exchange.fetch_ohlcv(
                symbol, timeframe=timeframe, since=since_ms, limit=limit
            )
        except Exception as e:
            logger.error("Failed to fetch candles for %s: %s", symbol, e)
            return []

        candles = []
        for row in ohlcv:
            ts, o, h, l, c, v = row
            candles.append(Candle(
                timestamp=datetime.fromtimestamp(ts / 1000, tz=timezone.utc),
                open=float(o),
                high=float(h),
                low=float(l),
                close=float(c),
                volume=float(v),
                symbol=symbol,
            ))
        return candles

    def get_current_price(self, symbol: str) -> float:
        try:
            ticker = self.exchange.fetch_ticker(symbol)
            return float(ticker["last"])
        except Exception as e:
            logger.error("Failed to get price for %s: %s", symbol, e)
            return 0.0


# ---------------------------------------------------------------------------
# Stock fetcher (yfinance)
# ---------------------------------------------------------------------------

class StockFetcher(BaseFetcher):
    """Fetch stock candles via yfinance."""

    # yfinance interval mapping
    _YF_INTERVALS = {
        "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
        "1h": "1h", "4h": "4h", "1d": "1d", "1w": "1wk",
    }
    # yfinance max period per interval
    _YF_MAX_PERIOD = {
        "1m": "7d", "5m": "60d", "15m": "60d", "30m": "60d",
        "1h": "730d", "4h": "730d", "1d": "max", "1w": "max",
    }

    def __init__(self):
        try:
            import yfinance  # noqa: F401
        except ImportError:
            raise ImportError("yfinance is required for stock fetching")
        logger.info("StockFetcher initialized (yfinance)")

    def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 200,
        since: Optional[datetime] = None,
    ) -> List[Candle]:
        import yfinance as yf

        yf_interval = self._YF_INTERVALS.get(timeframe, "1h")

        if since:
            start_str = since.strftime("%Y-%m-%d")
            end_str = (datetime.utcnow() + timedelta(days=1)).strftime("%Y-%m-%d")
            data = yf.Ticker(symbol).history(
                start=start_str, end=end_str, interval=yf_interval
            )
        else:
            # Use period-based fetch
            tf_minutes = _timeframe_to_minutes(timeframe)
            days_needed = max(1, (limit * tf_minutes) // (60 * 24) + 5)
            period = f"{days_needed}d"
            data = yf.Ticker(symbol).history(period=period, interval=yf_interval)

        if data.empty:
            logger.warning("No data from yfinance for %s", symbol)
            return []

        # Remove timezone info for uniformity
        if data.index.tz is not None:
            data.index = data.index.tz_convert("UTC")
        else:
            data.index = data.index.tz_localize("UTC")

        candles = []
        for idx, row in data.iterrows():
            candles.append(Candle(
                timestamp=idx.to_pydatetime(),
                open=float(row["Open"]),
                high=float(row["High"]),
                low=float(row["Low"]),
                close=float(row["Close"]),
                volume=float(row.get("Volume", 0)),
                symbol=symbol,
            ))

        # Trim to limit (keep most recent)
        if len(candles) > limit:
            candles = candles[-limit:]

        return candles

    def get_current_price(self, symbol: str) -> float:
        import yfinance as yf
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info
            return float(info.get("regularMarketPrice", 0) or info.get("currentPrice", 0))
        except Exception as e:
            logger.error("Failed to get price for %s: %s", symbol, e)
            return 0.0


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_fetcher(
    exchange: str,
    api_key: str = "",
    api_secret: str = "",
) -> BaseFetcher:
    """Create the appropriate fetcher for the given exchange name."""
    exchange_lower = exchange.lower()

    if exchange_lower in ("bybit", "binance", "okx", "kraken"):
        return CryptoFetcher(exchange_lower, api_key, api_secret)
    elif exchange_lower in ("yfinance", "stocks"):
        return StockFetcher()
    else:
        raise ValueError(
            f"Unsupported exchange: {exchange}. "
            f"Use: bybit, binance, yfinance"
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _timeframe_to_minutes(tf: str) -> int:
    """Convert a timeframe string like '1h' or '4h' to minutes."""
    units = {"m": 1, "h": 60, "d": 1440, "w": 10080}
    suffix = tf[-1].lower()
    number = int(tf[:-1])
    return number * units.get(suffix, 60)
