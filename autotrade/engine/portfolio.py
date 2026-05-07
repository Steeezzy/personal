"""Portfolio state management.

Tracks balance, open positions, closed trades, and P&L.
Persists state to JSON for crash recovery.
"""

from __future__ import annotations

import csv
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

from autotrade.data.models import (
    Direction,
    Position,
    Signal,
    Trade,
    TradeStatus,
)

logger = logging.getLogger(__name__)


class Portfolio:
    """Manages paper-trading portfolio state."""

    def __init__(
        self,
        starting_capital: float = 1000.0,
        logs_dir: str = "logs",
    ):
        self.starting_capital = starting_capital
        self.balance = starting_capital
        self.positions: Dict[str, Position] = {}   # trade_id -> Position
        self.closed_trades: List[Trade] = []
        self.logs_dir = logs_dir
        self._state_file = os.path.join(logs_dir, "portfolio_state.json")
        self._csv_file = os.path.join(logs_dir, "trades.csv")

        os.makedirs(logs_dir, exist_ok=True)

        # Try to restore state from disk
        self._load_state()

        # Initialize CSV file with headers if it doesn't exist
        if not os.path.exists(self._csv_file):
            with open(self._csv_file, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(Trade.csv_header())

    # ------------------------------------------------------------------
    # Trade lifecycle
    # ------------------------------------------------------------------

    def open_position(self, signal: Signal, position_size: float) -> Trade:
        """Open a new paper position from a signal."""
        position_value = position_size * signal.entry_price

        trade = Trade(
            symbol=signal.symbol,
            direction=signal.direction,
            entry_price=signal.entry_price,
            stop_loss=signal.stop_loss,
            take_profit=signal.take_profit,
            rr_ratio=signal.rr_ratio,
            position_size=position_size,
            position_value=position_value,
            status=TradeStatus.OPEN,
            rsi_at_entry=signal.rsi,
            entry_time=datetime.now(timezone.utc),
            source=signal.source,
        )

        # Deduct margin from balance
        self.balance -= position_value

        self.positions[trade.id] = Position(
            trade=trade,
            current_price=signal.entry_price,
        )

        logger.info(
            "OPENED %s %s @ %.6f | SL: %.6f | TP: %.6f | Size: %.6f ($%.2f) | Balance: $%.2f",
            trade.direction.value, trade.symbol, trade.entry_price,
            trade.stop_loss, trade.take_profit, position_size, position_value,
            self.balance,
        )

        self._save_state()
        return trade

    def close_position(
        self,
        trade_id: str,
        exit_price: float,
        status: TradeStatus = TradeStatus.CLOSED_MANUAL,
    ) -> Optional[Trade]:
        """Close a position and realize P&L."""
        position = self.positions.get(trade_id)
        if not position:
            logger.warning("Position %s not found", trade_id)
            return None

        trade = position.trade
        trade.exit_price = exit_price
        trade.exit_time = datetime.now(timezone.utc)
        trade.status = status

        # Calculate realized P&L
        if trade.direction == Direction.LONG:
            trade.pnl = (exit_price - trade.entry_price) * trade.position_size
        else:
            trade.pnl = (trade.entry_price - exit_price) * trade.position_size

        trade.pnl_pct = trade.pnl / trade.position_value if trade.position_value else 0

        # Return capital + P&L to balance
        self.balance += trade.position_value + trade.pnl

        # Move to closed trades
        del self.positions[trade_id]
        self.closed_trades.append(trade)

        # Log to CSV
        self._append_csv(trade)

        logger.info(
            "CLOSED %s %s @ %.6f (%s) | P&L: $%.2f (%.2f%%) | Balance: $%.2f",
            trade.direction.value, trade.symbol, exit_price,
            status.value, trade.pnl, trade.pnl_pct * 100, self.balance,
        )

        self._save_state()
        return trade

    def update_prices(self, prices: Dict[str, float]):
        """Update current prices for all open positions."""
        for pos in self.positions.values():
            symbol = pos.trade.symbol
            if symbol in prices:
                pos.current_price = prices[symbol]

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    @property
    def open_count(self) -> int:
        return len(self.positions)

    @property
    def equity(self) -> float:
        """Balance + unrealized P&L from all open positions."""
        unrealized = sum(p.unrealized_pnl for p in self.positions.values())
        # Balance already has margin deducted; equity = balance + margin held + unrealized
        margin_held = sum(p.trade.position_value for p in self.positions.values())
        return self.balance + margin_held + unrealized

    @property
    def total_pnl(self) -> float:
        return self.equity - self.starting_capital

    @property
    def total_pnl_pct(self) -> float:
        return self.total_pnl / self.starting_capital if self.starting_capital else 0

    def get_stats(self) -> dict:
        """Return portfolio statistics."""
        wins = [t for t in self.closed_trades if t.pnl > 0]
        losses = [t for t in self.closed_trades if t.pnl <= 0]
        total_trades = len(self.closed_trades)

        return {
            "balance": round(self.balance, 2),
            "equity": round(self.equity, 2),
            "starting_capital": self.starting_capital,
            "total_pnl": round(self.total_pnl, 2),
            "total_pnl_pct": round(self.total_pnl_pct * 100, 2),
            "open_positions": self.open_count,
            "total_trades": total_trades,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": round(len(wins) / total_trades * 100, 1) if total_trades else 0,
            "avg_win": round(sum(t.pnl for t in wins) / len(wins), 2) if wins else 0,
            "avg_loss": round(sum(t.pnl for t in losses) / len(losses), 2) if losses else 0,
            "best_trade": round(max((t.pnl for t in self.closed_trades), default=0), 2),
            "worst_trade": round(min((t.pnl for t in self.closed_trades), default=0), 2),
            "positions": [
                {
                    "id": p.trade.id,
                    "symbol": p.trade.symbol,
                    "direction": p.trade.direction.value,
                    "entry": p.trade.entry_price,
                    "current": p.current_price,
                    "pnl": round(p.unrealized_pnl, 2),
                    "pnl_pct": round(p.unrealized_pnl_pct * 100, 2),
                }
                for p in self.positions.values()
            ],
        }

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _save_state(self):
        """Persist portfolio state to JSON."""
        state = {
            "balance": self.balance,
            "starting_capital": self.starting_capital,
            "positions": {
                tid: {
                    "trade": p.trade.to_dict(),
                    "current_price": p.current_price,
                }
                for tid, p in self.positions.items()
            },
            "closed_count": len(self.closed_trades),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            with open(self._state_file, "w") as f:
                json.dump(state, f, indent=2)
        except Exception as e:
            logger.error("Failed to save portfolio state: %s", e)

    def _load_state(self):
        """Restore portfolio state from JSON on startup."""
        if not os.path.exists(self._state_file):
            return

        try:
            with open(self._state_file) as f:
                state = json.load(f)

            self.balance = state.get("balance", self.starting_capital)
            logger.info(
                "Restored portfolio state: balance=$%.2f, %d open positions",
                self.balance, len(state.get("positions", {})),
            )

            # Restore open positions
            for tid, pdata in state.get("positions", {}).items():
                td = pdata["trade"]
                trade = Trade(
                    id=td["id"],
                    symbol=td["symbol"],
                    direction=Direction(td["direction"]),
                    entry_price=td["entry_price"],
                    stop_loss=td["stop_loss"],
                    take_profit=td["take_profit"],
                    rr_ratio=td["rr_ratio"],
                    position_size=td["position_size"],
                    position_value=td["position_value"],
                    status=TradeStatus(td["status"]),
                    rsi_at_entry=td.get("rsi_at_entry"),
                    entry_time=datetime.fromisoformat(td["entry_time"]),
                    source=td.get("source", "strategy"),
                )
                self.positions[tid] = Position(
                    trade=trade,
                    current_price=pdata["current_price"],
                )

        except Exception as e:
            logger.error("Failed to load portfolio state: %s", e)

    def _append_csv(self, trade: Trade):
        """Append a closed trade to the CSV log."""
        try:
            with open(self._csv_file, "a", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(trade.to_csv_row())
        except Exception as e:
            logger.error("Failed to write trade CSV: %s", e)
