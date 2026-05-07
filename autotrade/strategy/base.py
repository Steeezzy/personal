"""Abstract strategy interface.

Every strategy takes a list of candles and returns a Signal (or None).
Indicator computation helpers are provided here so concrete strategies
can stay focused on entry/exit logic.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List, Optional

import pandas as pd

from autotrade.data.models import Candle, Signal


class Strategy(ABC):
    """Base class for all trading strategies."""

    name: str = "base"

    @abstractmethod
    def generate_signal(
        self,
        candles: List[Candle],
        higher_tf_candles: Optional[List[Candle]] = None,
    ) -> Optional[Signal]:
        """Analyze candles and return a Signal if conditions are met.

        Args:
            candles: Primary timeframe candles (e.g. 1h), newest last.
            higher_tf_candles: Higher timeframe candles for trend filter.

        Returns:
            A Signal object if entry conditions are met, else None.
        """

    # ------------------------------------------------------------------
    # Indicator helpers (shared by all strategies)
    # ------------------------------------------------------------------

    @staticmethod
    def candles_to_df(candles: List[Candle]) -> pd.DataFrame:
        """Convert candle list to a pandas DataFrame."""
        df = pd.DataFrame([c.to_dict() for c in candles])
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        df.set_index("timestamp", inplace=True)
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = df[col].astype(float)
        return df

    @staticmethod
    def ema(series: pd.Series, period: int) -> pd.Series:
        return series.ewm(span=period, adjust=False).mean()

    @staticmethod
    def sma(series: pd.Series, period: int) -> pd.Series:
        return series.rolling(window=period).mean()

    @staticmethod
    def rsi(series: pd.Series, period: int = 14) -> pd.Series:
        delta = series.diff()
        gain = delta.where(delta > 0, 0.0)
        loss = -delta.where(delta < 0, 0.0)
        avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period).mean()
        avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period).mean()
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))

    @staticmethod
    def macd(
        series: pd.Series,
        fast: int = 12,
        slow: int = 26,
        signal: int = 9,
    ) -> Dict[str, pd.Series]:
        ema_fast = series.ewm(span=fast, adjust=False).mean()
        ema_slow = series.ewm(span=slow, adjust=False).mean()
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal, adjust=False).mean()
        histogram = macd_line - signal_line
        return {
            "macd": macd_line,
            "signal": signal_line,
            "histogram": histogram,
        }

    @staticmethod
    def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Average True Range."""
        high = df["high"]
        low = df["low"]
        close = df["close"]
        prev_close = close.shift(1)
        tr = pd.concat([
            (high - low),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ], axis=1).max(axis=1)
        return tr.rolling(window=period).mean()

    @staticmethod
    def volume_ratio(volume: pd.Series, period: int = 20) -> pd.Series:
        """Current volume divided by SMA of volume."""
        avg_vol = volume.rolling(window=period).mean()
        return volume / avg_vol
