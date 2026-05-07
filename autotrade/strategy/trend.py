"""Trend-following strategy: EMA 20/50 crossover + RSI + MACD + Volume filter.

Entry conditions (LONG):
  1. EMA20 crosses above EMA50
  2. RSI is between 45-60  (momentum confirmation, not overbought)
  3. MACD histogram is positive
  4. Volume is >= 1.2x the 20-period average
  5. 4h trend filter: EMA20 > EMA50 on higher timeframe

SHORT is the mirror of LONG.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import List, Optional

from autotrade.config import StrategyConfig
from autotrade.data.models import Candle, Direction, Signal
from autotrade.strategy.base import Strategy

logger = logging.getLogger(__name__)


class TrendFollowingStrategy(Strategy):
    """EMA crossover + RSI + MACD + Volume trend-following strategy."""

    name = "trend_following"

    def __init__(self, config: Optional[StrategyConfig] = None):
        self.cfg = config or StrategyConfig()

    def generate_signal(
        self,
        candles: List[Candle],
        higher_tf_candles: Optional[List[Candle]] = None,
    ) -> Optional[Signal]:
        if len(candles) < self.cfg.ema_slow + 10:
            logger.debug("Not enough candles for trend strategy (%d)", len(candles))
            return None

        df = self.candles_to_df(candles)
        symbol = candles[-1].symbol

        # --- Compute indicators ---
        ema_fast = self.ema(df["close"], self.cfg.ema_fast)
        ema_slow = self.ema(df["close"], self.cfg.ema_slow)
        rsi_values = self.rsi(df["close"], self.cfg.rsi_period)
        macd_data = self.macd(
            df["close"],
            self.cfg.macd_fast,
            self.cfg.macd_slow,
            self.cfg.macd_signal,
        )
        atr_values = self.atr(df, self.cfg.atr_period)
        vol_ratio = self.volume_ratio(df["volume"])

        # Latest values
        ema_f = ema_fast.iloc[-1]
        ema_s = ema_slow.iloc[-1]
        ema_f_prev = ema_fast.iloc[-2]
        ema_s_prev = ema_slow.iloc[-2]
        current_rsi = rsi_values.iloc[-1]
        macd_hist = macd_data["histogram"].iloc[-1]
        current_atr = atr_values.iloc[-1]
        current_vol_ratio = vol_ratio.iloc[-1]
        current_price = df["close"].iloc[-1]

        # --- Higher timeframe trend filter ---
        htf_bullish = True
        htf_bearish = True
        if higher_tf_candles and len(higher_tf_candles) >= self.cfg.ema_slow + 5:
            htf_df = self.candles_to_df(higher_tf_candles)
            htf_ema_f = self.ema(htf_df["close"], self.cfg.ema_fast).iloc[-1]
            htf_ema_s = self.ema(htf_df["close"], self.cfg.ema_slow).iloc[-1]
            htf_bullish = htf_ema_f > htf_ema_s
            htf_bearish = htf_ema_f < htf_ema_s

        # --- Check for EMA crossover ---
        cross_up = (ema_f_prev <= ema_s_prev) and (ema_f > ema_s)
        cross_down = (ema_f_prev >= ema_s_prev) and (ema_f < ema_s)

        # --- Volume filter ---
        volume_ok = current_vol_ratio >= self.cfg.volume_multiplier

        direction = Direction.NONE

        # LONG conditions
        if (
            cross_up
            and self.cfg.rsi_entry_low <= current_rsi <= self.cfg.rsi_entry_high
            and macd_hist > 0
            and volume_ok
            and htf_bullish
        ):
            direction = Direction.LONG

        # SHORT conditions (mirror)
        elif (
            cross_down
            and (100 - self.cfg.rsi_entry_high) <= current_rsi <= (100 - self.cfg.rsi_entry_low)
            and macd_hist < 0
            and volume_ok
            and htf_bearish
        ):
            direction = Direction.SHORT

        if direction == Direction.NONE:
            return None

        # --- Calculate SL / TP ---
        if current_atr <= 0 or pd.isna(current_atr):
            logger.warning("ATR is invalid (%.4f), skipping signal", current_atr)
            return None

        if direction == Direction.LONG:
            sl = current_price - (current_atr * self.cfg.atr_period / self.cfg.atr_period)  # 1x ATR
            sl = current_price - current_atr  # Simplified: 1x ATR below
            tp = current_price + (current_atr * 2.5)
        else:
            sl = current_price + current_atr
            tp = current_price - (current_atr * 2.5)

        # R:R ratio
        risk = abs(current_price - sl)
        reward = abs(tp - current_price)
        rr = reward / risk if risk > 0 else 0

        return Signal(
            direction=direction,
            symbol=symbol,
            entry_price=current_price,
            stop_loss=round(sl, 6),
            take_profit=round(tp, 6),
            rr_ratio=round(rr, 2),
            timestamp=datetime.now(timezone.utc),
            rsi=round(current_rsi, 2),
            macd=round(macd_hist, 6),
            ema_fast=round(ema_f, 6),
            ema_slow=round(ema_s, 6),
            atr=round(current_atr, 6),
            volume_ratio=round(current_vol_ratio, 2),
            source="strategy",
        )


# Convenience alias
import pandas as pd  # noqa: E402 — already imported in base
