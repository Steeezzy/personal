"""Paper trading engine.

Orchestrates: DataFetcher → Strategy → RiskManager → Portfolio
Scans watchlist for entry signals, checks open positions for exits.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional

from autotrade.config import AutoTradeConfig
from autotrade.data.fetcher import BaseFetcher, create_fetcher
from autotrade.data.models import Direction, Signal, Trade, TradeStatus
from autotrade.engine.portfolio import Portfolio
from autotrade.risk.manager import RiskManager
from autotrade.strategy.base import Strategy
from autotrade.strategy.reversion import MeanReversionStrategy
from autotrade.strategy.trend import TrendFollowingStrategy

logger = logging.getLogger(__name__)


class PaperTrader:
    """Paper trading engine — no real orders."""

    def __init__(self, config: AutoTradeConfig):
        self.config = config
        self.fetcher: BaseFetcher = create_fetcher(
            config.exchange,
            config.bybit_api_key,
            config.bybit_api_secret,
        )
        self.portfolio = Portfolio(
            starting_capital=config.starting_capital,
            logs_dir=config.logs_dir,
        )
        self.risk_mgr = RiskManager(config.risk)

        # Select strategy
        if config.strategy_type == "reversion":
            self.strategy: Strategy = MeanReversionStrategy(config.strategy)
        else:
            self.strategy: Strategy = TrendFollowingStrategy(config.strategy)

        self.recent_signals: List[Signal] = []
        self._max_recent = 50

        logger.info(
            "PaperTrader initialized: exchange=%s, assets=%s, strategy=%s, capital=$%.2f",
            config.exchange, config.assets, self.strategy.name, config.starting_capital,
        )

    # ------------------------------------------------------------------
    # Main loop actions
    # ------------------------------------------------------------------

    def scan_for_entries(self):
        """Scan all assets in the watchlist for entry signals."""
        logger.info("=== ENTRY SCAN START ===")

        for symbol in self.config.assets:
            try:
                self._scan_symbol(symbol)
            except Exception as e:
                logger.error("Error scanning %s: %s", symbol, e, exc_info=True)

        logger.info("=== ENTRY SCAN END === Open: %d positions", self.portfolio.open_count)

    def check_exits(self):
        """Check all open positions for SL/TP exits."""
        if not self.portfolio.positions:
            return

        logger.info("--- EXIT CHECK ---")

        # Fetch current prices
        prices: Dict[str, float] = {}
        for pos in list(self.portfolio.positions.values()):
            symbol = pos.trade.symbol
            if symbol not in prices:
                try:
                    prices[symbol] = self.fetcher.get_current_price(symbol)
                except Exception as e:
                    logger.error("Failed to get price for %s: %s", symbol, e)
                    continue

        # Update portfolio prices
        self.portfolio.update_prices(prices)

        # Check exits
        for pos in list(self.portfolio.positions.values()):
            trade_id = pos.trade.id
            symbol = pos.trade.symbol
            current = prices.get(symbol)
            if current is None or current <= 0:
                continue

            pos.current_price = current

            if pos.should_close_sl():
                logger.info("🛑 STOP LOSS HIT for %s %s @ %.6f",
                            pos.trade.direction.value, symbol, current)
                closed = self.portfolio.close_position(
                    trade_id, current, TradeStatus.CLOSED_SL
                )
                if closed:
                    self.risk_mgr.record_trade_result(closed)

            elif pos.should_close_tp():
                logger.info("✅ TAKE PROFIT HIT for %s %s @ %.6f",
                            pos.trade.direction.value, symbol, current)
                closed = self.portfolio.close_position(
                    trade_id, current, TradeStatus.CLOSED_TP
                )
                if closed:
                    self.risk_mgr.record_trade_result(closed)

    def process_external_signal(self, signal: Signal):
        """Process a signal from an external source (webhook, AI brain)."""
        self._execute_signal(signal)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _scan_symbol(self, symbol: str):
        """Generate and evaluate a signal for a single symbol."""
        # Check if we already have a position in this symbol
        for pos in self.portfolio.positions.values():
            if pos.trade.symbol == symbol:
                logger.debug("Already have position in %s, skipping", symbol)
                return

        # Fetch candles
        candles = self.fetcher.get_candles(
            symbol, self.config.timeframe, limit=200
        )
        if len(candles) < 60:
            logger.warning("Not enough candles for %s (%d)", symbol, len(candles))
            return

        # Fetch higher timeframe for trend filter
        htf_candles = None
        if self.config.higher_timeframe != self.config.timeframe:
            htf_candles = self.fetcher.get_candles(
                symbol, self.config.higher_timeframe, limit=100
            )

        # Generate signal
        signal = self.strategy.generate_signal(candles, htf_candles)
        if signal is None:
            logger.debug("No signal for %s", symbol)
            return

        logger.info(
            "📊 SIGNAL: %s %s @ %.6f | RSI: %.1f | R:R: %.2f",
            signal.direction.value, symbol, signal.entry_price,
            signal.rsi or 0, signal.rr_ratio,
        )

        # Track the signal
        self.recent_signals.append(signal)
        if len(self.recent_signals) > self._max_recent:
            self.recent_signals = self.recent_signals[-self._max_recent:]

        self._execute_signal(signal)

    def _execute_signal(self, signal: Signal):
        """Run risk checks and open a position if approved."""
        # Risk gate
        allowed, reason = self.risk_mgr.can_open_trade(
            self.portfolio.balance, self.portfolio.open_count
        )
        if not allowed:
            logger.info("⛔ Trade blocked: %s", reason)
            return

        # Signal validation
        valid, reason = self.risk_mgr.validate_signal(signal)
        if not valid:
            logger.info("⛔ Signal rejected: %s", reason)
            return

        # Position sizing
        size = self.risk_mgr.calculate_position_size(
            self.portfolio.equity,
            signal.entry_price,
            signal.stop_loss,
        )
        if size <= 0:
            logger.warning("Position size is 0, skipping")
            return

        # Check if we have enough balance
        required = size * signal.entry_price
        if required > self.portfolio.balance:
            # Scale down to fit
            size = self.portfolio.balance * 0.95 / signal.entry_price
            if size <= 0:
                logger.warning("Insufficient balance for trade")
                return

        # Open the position
        self.portfolio.open_position(signal, size)
        self.risk_mgr.record_trade_opened()

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get_status(self) -> dict:
        """Return full system status for the dashboard."""
        return {
            "portfolio": self.portfolio.get_stats(),
            "risk": self.risk_mgr.get_status(),
            "strategy": self.strategy.name,
            "exchange": self.config.exchange,
            "assets": self.config.assets,
            "timeframe": self.config.timeframe,
            "recent_signals": [s.to_dict() for s in self.recent_signals[-10:]],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
