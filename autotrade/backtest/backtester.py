"""Backtesting engine.

Replays historical candles through the strategy + risk engine,
simulating the paper trader on past data to generate performance metrics.
"""

from __future__ import annotations

import csv
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from autotrade.config import AutoTradeConfig
from autotrade.data.fetcher import BaseFetcher, create_fetcher
from autotrade.data.models import Candle, Direction, Signal, Trade, TradeStatus
from autotrade.engine.portfolio import Portfolio
from autotrade.risk.manager import RiskManager
from autotrade.strategy.base import Strategy
from autotrade.strategy.reversion import MeanReversionStrategy
from autotrade.strategy.trend import TrendFollowingStrategy

logger = logging.getLogger(__name__)


@dataclass
class BacktestResult:
    """Summary of a backtest run."""
    symbol: str = ""
    timeframe: str = ""
    period_start: str = ""
    period_end: str = ""
    strategy: str = ""
    starting_capital: float = 0.0
    ending_capital: float = 0.0
    total_pnl: float = 0.0
    total_pnl_pct: float = 0.0
    total_trades: int = 0
    wins: int = 0
    losses: int = 0
    win_rate: float = 0.0
    avg_rr: float = 0.0
    best_trade: float = 0.0
    worst_trade: float = 0.0
    max_drawdown: float = 0.0
    max_drawdown_pct: float = 0.0
    sharpe_ratio: float = 0.0
    monthly_breakdown: List[Dict] = field(default_factory=list)
    trades: List[Dict] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "period": f"{self.period_start} → {self.period_end}",
            "strategy": self.strategy,
            "starting_capital": self.starting_capital,
            "ending_capital": round(self.ending_capital, 2),
            "total_pnl": round(self.total_pnl, 2),
            "total_pnl_pct": round(self.total_pnl_pct, 2),
            "total_trades": self.total_trades,
            "wins": self.wins,
            "losses": self.losses,
            "win_rate": round(self.win_rate, 1),
            "avg_rr": round(self.avg_rr, 2),
            "best_trade": round(self.best_trade, 2),
            "worst_trade": round(self.worst_trade, 2),
            "max_drawdown": round(self.max_drawdown, 2),
            "max_drawdown_pct": round(self.max_drawdown_pct, 2),
            "sharpe_ratio": round(self.sharpe_ratio, 2),
            "monthly_breakdown": self.monthly_breakdown,
        }


class Backtester:
    """Replay historical data through the trading system."""

    def __init__(self, config: AutoTradeConfig):
        self.config = config
        self.fetcher = create_fetcher(
            config.exchange,
            config.bybit_api_key,
            config.bybit_api_secret,
        )

        if config.strategy_type == "reversion":
            self.strategy: Strategy = MeanReversionStrategy(config.strategy)
        else:
            self.strategy: Strategy = TrendFollowingStrategy(config.strategy)

    def run(
        self,
        symbol: str,
        months: int = 3,
        end_date: Optional[datetime] = None,
    ) -> BacktestResult:
        """Run backtest on historical data.

        Args:
            symbol: The asset to backtest.
            months: Number of months of historical data.
            end_date: End of the backtest period (default: now).
        """
        if end_date is None:
            end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=months * 30)

        logger.info(
            "Backtest: %s | %s → %s | Strategy: %s | Capital: $%.2f",
            symbol, start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"),
            self.strategy.name, self.config.starting_capital,
        )

        # --- Fetch historical data ---
        candles = self.fetcher.get_historical(
            symbol, self.config.timeframe, start_date, end_date
        )
        if len(candles) < 100:
            logger.error("Not enough historical data (%d candles)", len(candles))
            return BacktestResult(symbol=symbol, strategy=self.strategy.name)

        logger.info("Fetched %d historical candles", len(candles))

        # --- Simulate ---
        portfolio = Portfolio(
            starting_capital=self.config.starting_capital,
            logs_dir=os.path.join(self.config.results_dir, "backtest"),
        )
        risk_mgr = RiskManager(self.config.risk)

        # Track equity curve for drawdown
        equity_curve: List[float] = []
        peak_equity = self.config.starting_capital

        # Window size for strategy (need enough lookback)
        lookback = max(
            self.config.strategy.ema_slow + 10,
            self.config.strategy.atr_period + 5,
            60,
        )

        for i in range(lookback, len(candles)):
            window = candles[max(0, i - 200) : i + 1]
            current_candle = candles[i]
            current_price = current_candle.close

            # --- Check exits first ---
            for pos in list(portfolio.positions.values()):
                if pos.trade.symbol != symbol:
                    continue

                pos.current_price = current_price

                # Check if SL/TP was hit during this candle (using high/low)
                if pos.trade.direction == Direction.LONG:
                    if current_candle.low <= pos.trade.stop_loss:
                        closed = portfolio.close_position(
                            pos.trade.id, pos.trade.stop_loss, TradeStatus.CLOSED_SL
                        )
                        if closed:
                            risk_mgr.record_trade_result(closed)
                        continue
                    if current_candle.high >= pos.trade.take_profit:
                        closed = portfolio.close_position(
                            pos.trade.id, pos.trade.take_profit, TradeStatus.CLOSED_TP
                        )
                        if closed:
                            risk_mgr.record_trade_result(closed)
                        continue
                elif pos.trade.direction == Direction.SHORT:
                    if current_candle.high >= pos.trade.stop_loss:
                        closed = portfolio.close_position(
                            pos.trade.id, pos.trade.stop_loss, TradeStatus.CLOSED_SL
                        )
                        if closed:
                            risk_mgr.record_trade_result(closed)
                        continue
                    if current_candle.low <= pos.trade.take_profit:
                        closed = portfolio.close_position(
                            pos.trade.id, pos.trade.take_profit, TradeStatus.CLOSED_TP
                        )
                        if closed:
                            risk_mgr.record_trade_result(closed)
                        continue

            # --- Check for entry signals ---
            # Only if no open position in this symbol
            has_position = any(
                p.trade.symbol == symbol for p in portfolio.positions.values()
            )
            if not has_position:
                signal = self.strategy.generate_signal(window)
                if signal:
                    allowed, _ = risk_mgr.can_open_trade(
                        portfolio.balance, portfolio.open_count
                    )
                    valid, _ = risk_mgr.validate_signal(signal)

                    if allowed and valid:
                        size = risk_mgr.calculate_position_size(
                            portfolio.equity, signal.entry_price, signal.stop_loss
                        )
                        if size > 0:
                            required = size * signal.entry_price
                            if required > portfolio.balance:
                                size = portfolio.balance * 0.95 / signal.entry_price

                            if size > 0:
                                portfolio.open_position(signal, size)
                                risk_mgr.record_trade_opened()

            # Track equity
            equity = portfolio.equity
            equity_curve.append(equity)
            if equity > peak_equity:
                peak_equity = equity

        # --- Close any remaining positions at last price ---
        last_price = candles[-1].close
        for pos in list(portfolio.positions.values()):
            portfolio.close_position(pos.trade.id, last_price, TradeStatus.CLOSED_MANUAL)

        # --- Calculate metrics ---
        result = self._calculate_metrics(
            portfolio, equity_curve, peak_equity,
            symbol, start_date, end_date,
        )

        # --- Save results ---
        self._save_results(result, symbol)

        return result

    def _calculate_metrics(
        self,
        portfolio: Portfolio,
        equity_curve: List[float],
        peak_equity: float,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
    ) -> BacktestResult:
        """Calculate backtest performance metrics."""
        trades = portfolio.closed_trades
        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]
        total = len(trades)

        # Max drawdown
        max_dd = 0.0
        running_peak = self.config.starting_capital
        for eq in equity_curve:
            if eq > running_peak:
                running_peak = eq
            dd = running_peak - eq
            if dd > max_dd:
                max_dd = dd

        max_dd_pct = max_dd / self.config.starting_capital * 100 if self.config.starting_capital else 0

        # Average R:R
        avg_rr = (
            sum(t.rr_ratio for t in trades) / total if total else 0
        )

        # Monthly breakdown
        monthly: Dict[str, float] = {}
        for t in trades:
            month_key = t.entry_time.strftime("%Y-%m")
            monthly[month_key] = monthly.get(month_key, 0) + t.pnl
        monthly_breakdown = [
            {"month": k, "pnl": round(v, 2)} for k, v in sorted(monthly.items())
        ]

        # Sharpe ratio (simplified: daily returns)
        if len(equity_curve) > 1:
            import numpy as np
            returns = np.diff(equity_curve) / np.array(equity_curve[:-1])
            if returns.std() > 0:
                sharpe = (returns.mean() / returns.std()) * (252 ** 0.5)
            else:
                sharpe = 0.0
        else:
            sharpe = 0.0

        return BacktestResult(
            symbol=symbol,
            timeframe=self.config.timeframe,
            period_start=start_date.strftime("%Y-%m-%d"),
            period_end=end_date.strftime("%Y-%m-%d"),
            strategy=self.strategy.name,
            starting_capital=self.config.starting_capital,
            ending_capital=portfolio.equity,
            total_pnl=portfolio.total_pnl,
            total_pnl_pct=portfolio.total_pnl_pct * 100,
            total_trades=total,
            wins=len(wins),
            losses=len(losses),
            win_rate=len(wins) / total * 100 if total else 0,
            avg_rr=avg_rr,
            best_trade=max((t.pnl for t in trades), default=0),
            worst_trade=min((t.pnl for t in trades), default=0),
            max_drawdown=max_dd,
            max_drawdown_pct=max_dd_pct,
            sharpe_ratio=sharpe,
            monthly_breakdown=monthly_breakdown,
            trades=[t.to_dict() for t in trades],
        )

    def _save_results(self, result: BacktestResult, symbol: str):
        """Save backtest results to disk."""
        out_dir = os.path.join(self.config.results_dir, "backtest")
        os.makedirs(out_dir, exist_ok=True)

        # JSON summary
        json_path = os.path.join(out_dir, f"results_{symbol.replace('/', '_')}.json")
        with open(json_path, "w") as f:
            json.dump(result.to_dict(), f, indent=2)

        # CSV of trades
        csv_path = os.path.join(out_dir, f"results_{symbol.replace('/', '_')}.csv")
        with open(csv_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(Trade.csv_header())
            for t in result.trades:
                writer.writerow([
                    t.get("entry_time", ""), t.get("symbol", ""),
                    t.get("direction", ""), t.get("entry_price", ""),
                    t.get("stop_loss", ""), t.get("take_profit", ""),
                    t.get("rr_ratio", ""), t.get("rsi_at_entry", ""),
                    t.get("status", ""), t.get("pnl", ""),
                ])

        logger.info("Backtest results saved to %s", out_dir)
