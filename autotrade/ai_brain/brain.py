"""AI Brain — connects live market data to TradingAgents' multi-agent LLM pipeline.

Every N minutes:
  1. Fetches live candle data
  2. Calculates indicators
  3. Feeds context into TradingAgents propagate()
  4. Parses the PortfolioDecision output
  5. Converts to a Signal and sends to the PaperTrader
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Optional

from autotrade.config import AutoTradeConfig
from autotrade.data.fetcher import BaseFetcher, create_fetcher
from autotrade.data.models import Candle, Direction, Signal
from autotrade.strategy.base import Strategy

logger = logging.getLogger(__name__)


class AIBrain:
    """Bridges live data to the TradingAgents multi-agent pipeline."""

    # Map TradingAgents ratings to directions
    _RATING_MAP = {
        "buy": Direction.LONG,
        "overweight": Direction.LONG,
        "hold": Direction.NONE,
        "underweight": Direction.SHORT,
        "sell": Direction.SHORT,
    }

    def __init__(self, config: AutoTradeConfig):
        self.config = config
        self.fetcher: BaseFetcher = create_fetcher(
            config.exchange,
            config.bybit_api_key,
            config.bybit_api_secret,
        )
        self._decisions_log = os.path.join(config.logs_dir, "ai_decisions.json")
        self._ta_graph = None

        # Lazy-init the TradingAgents graph
        os.makedirs(config.logs_dir, exist_ok=True)

    def _get_graph(self):
        """Lazily initialize the TradingAgents graph."""
        if self._ta_graph is not None:
            return self._ta_graph

        try:
            from tradingagents.default_config import DEFAULT_CONFIG
            from tradingagents.graph.trading_graph import TradingAgentsGraph

            ta_config = DEFAULT_CONFIG.copy()
            ta_config["llm_provider"] = self.config.llm_provider
            ta_config["deep_think_llm"] = self.config.deep_think_model
            ta_config["quick_think_llm"] = self.config.quick_think_model
            ta_config["max_debate_rounds"] = 1  # Keep fast for live trading
            if self.config.max_tokens:
                ta_config["max_tokens"] = self.config.max_tokens

            self._ta_graph = TradingAgentsGraph(
                debug=False,
                config=ta_config,
                selected_analysts=["market"],  # Speed: only market analyst
            )
            logger.info("TradingAgents graph initialized (provider: %s)", self.config.llm_provider)
            return self._ta_graph
        except Exception as e:
            logger.error("Failed to initialize TradingAgents: %s", e)
            return None

    def analyze(self, symbol: str) -> Optional[Signal]:
        """Run full AI analysis on a symbol and return a Signal.

        Uses the TradingAgents multi-agent pipeline:
        Analysts → Researchers → Trader → Risk Team → Portfolio Manager
        """
        logger.info("🧠 AI Brain analyzing %s...", symbol)

        # Get live candles for indicator context
        candles = self.fetcher.get_candles(symbol, self.config.timeframe, limit=100)
        if len(candles) < 30:
            logger.warning("Not enough candles for AI analysis (%d)", len(candles))
            return None

        # Calculate indicators for context
        indicators = self._compute_indicators(candles)
        current_price = candles[-1].close
        atr = indicators.get("atr", 0)

        # --- Run TradingAgents pipeline ---
        graph = self._get_graph()
        if graph is None:
            logger.warning("AI Brain: TradingAgents unavailable, skipping")
            return None

        try:
            # Use today's date for the analysis
            trade_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

            # For crypto pairs, extract the base ticker (BTC/USDT → BTC)
            ticker = symbol.split("/")[0] if "/" in symbol else symbol

            final_state, decision = graph.propagate(ticker, trade_date)
            logger.info("AI Decision for %s: %s", symbol, decision)

            # Parse the decision into a direction
            direction = self._parse_decision(decision)

            # Log the decision
            self._log_decision(symbol, decision, direction, indicators, final_state)

            if direction == Direction.NONE:
                logger.info("AI Brain: HOLD — no trade for %s", symbol)
                return None

            # Build signal with ATR-based SL/TP
            if atr <= 0:
                atr = current_price * 0.01  # Fallback: 1% of price

            if direction == Direction.LONG:
                sl = current_price - atr
                tp = current_price + (atr * 2.5)
            else:
                sl = current_price + atr
                tp = current_price - (atr * 2.5)

            risk = abs(current_price - sl)
            reward = abs(tp - current_price)
            rr = reward / risk if risk > 0 else 0

            # Extract reasoning from final state
            reasoning = ""
            if isinstance(final_state, dict):
                reasoning = final_state.get("final_trade_decision", "")[:500]

            return Signal(
                direction=direction,
                symbol=symbol,
                entry_price=current_price,
                stop_loss=round(sl, 6),
                take_profit=round(tp, 6),
                rr_ratio=round(rr, 2),
                timestamp=datetime.now(timezone.utc),
                rsi=indicators.get("rsi"),
                macd=indicators.get("macd"),
                atr=round(atr, 6),
                source="ai_brain",
                reasoning=reasoning[:300],
            )

        except Exception as e:
            logger.error("AI Brain analysis failed for %s: %s", symbol, e, exc_info=True)
            return None

    def _parse_decision(self, decision: str) -> Direction:
        """Parse the TradingAgents decision string into a Direction."""
        if not decision:
            return Direction.NONE

        decision_lower = decision.lower().strip()
        for keyword, direction in self._RATING_MAP.items():
            if keyword in decision_lower:
                return direction

        return Direction.NONE

    def _compute_indicators(self, candles: list[Candle]) -> dict:
        """Compute key indicators for context."""
        import pandas as pd
        from autotrade.strategy.base import Strategy

        df = Strategy.candles_to_df(candles)

        rsi = Strategy.rsi(df["close"]).iloc[-1]
        macd = Strategy.macd(df["close"])
        atr = Strategy.atr(df).iloc[-1]
        ema20 = Strategy.ema(df["close"], 20).iloc[-1]
        ema50 = Strategy.ema(df["close"], 50).iloc[-1]

        result = {
            "rsi": round(float(rsi), 2) if not pd.isna(rsi) else None,
            "macd": round(float(macd["histogram"].iloc[-1]), 6) if not pd.isna(macd["histogram"].iloc[-1]) else None,
            "atr": round(float(atr), 6) if not pd.isna(atr) else 0,
            "ema20": round(float(ema20), 6),
            "ema50": round(float(ema50), 6),
            "price": float(df["close"].iloc[-1]),
        }
        return result

    def _log_decision(
        self,
        symbol: str,
        decision: str,
        direction: Direction,
        indicators: dict,
        final_state: object,
    ):
        """Append AI decision to the decisions log."""
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "symbol": symbol,
            "decision_raw": decision,
            "direction": direction.value,
            "indicators": indicators,
        }

        try:
            # Load existing entries
            if os.path.exists(self._decisions_log):
                with open(self._decisions_log) as f:
                    entries = json.load(f)
            else:
                entries = []

            entries.append(entry)

            # Keep last 200 entries
            if len(entries) > 200:
                entries = entries[-200:]

            with open(self._decisions_log, "w") as f:
                json.dump(entries, f, indent=2)

        except Exception as e:
            logger.error("Failed to log AI decision: %s", e)
