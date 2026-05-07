"""Mean-reversion strategy: RSI extremes + price proximity to EMA20.

Entry conditions:
  LONG:  RSI < 35 (oversold)  + price within 1% of EMA20
  SHORT: RSI > 65 (overbought) + price within 1% of EMA20
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import List, Optional

import pandas as pd

from autotrade.config import StrategyConfig
from autotrade.data.models import Candle, Direction, Signal
from autotrade.strategy.base import Strategy

logger = logging.getLogger(__name__)


class MeanReversionStrategy(Strategy):
    """RSI oversold/overbought mean-reversion strategy."""

    name = "mean_reversion"

    def __init__(self, config: Optional[StrategyConfig] = None):
        self.cfg = config or StrategyConfig()

    def generate_signal(
        self,
        candles: List[Candle],
        higher_tf_candles: Optional[List[Candle]] = None,
    ) -> Optional[Signal]:
        min_candles = max(self.cfg.ema_fast, self.cfg.rsi_period, self.cfg.atr_period) + 5
        if len(candles) < min_candles:
            logger.debug("Not enough candles for reversion strategy (%d)", len(candles))
            return None

        df = self.candles_to_df(candles)
        symbol = candles[-1].symbol

        # --- Compute indicators ---
        ema20 = self.ema(df["close"], self.cfg.ema_fast)
        rsi_values = self.rsi(df["close"], self.cfg.rsi_period)
        atr_values = self.atr(df, self.cfg.atr_period)

        current_price = df["close"].iloc[-1]
        current_rsi = rsi_values.iloc[-1]
        current_ema = ema20.iloc[-1]
        current_atr = atr_values.iloc[-1]

        if pd.isna(current_rsi) or pd.isna(current_ema) or pd.isna(current_atr):
            return None

        # --- Price proximity to EMA20 ---
        proximity_pct = abs(current_price - current_ema) / current_ema * 100
        within_range = proximity_pct <= self.cfg.ema_proximity_pct

        direction = Direction.NONE

        # LONG: oversold
        if current_rsi < self.cfg.rsi_oversold and within_range:
            direction = Direction.LONG

        # SHORT: overbought
        elif current_rsi > self.cfg.rsi_overbought and within_range:
            direction = Direction.SHORT

        if direction == Direction.NONE:
            return None

        # --- SL / TP (ATR-based) ---
        if current_atr <= 0:
            return None

        if direction == Direction.LONG:
            sl = current_price - current_atr
            tp = current_price + (current_atr * 2.5)
        else:
            sl = current_price + current_atr
            tp = current_price - (current_atr * 2.5)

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
            ema_fast=round(current_ema, 6),
            atr=round(current_atr, 6),
            source="strategy",
        )
