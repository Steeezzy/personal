"""Core data models used across the AutoTrade system.

All models are plain dataclasses so they can be serialized to JSON/CSV
without heavy ORM dependencies.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, Optional


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class Direction(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"
    NONE = "NONE"


class TradeStatus(str, Enum):
    OPEN = "OPEN"
    CLOSED_TP = "CLOSED_TP"       # Hit take-profit
    CLOSED_SL = "CLOSED_SL"       # Hit stop-loss
    CLOSED_MANUAL = "CLOSED_MANUAL"
    CLOSED_DAILY_LIMIT = "CLOSED_DAILY_LIMIT"


# ---------------------------------------------------------------------------
# Candle
# ---------------------------------------------------------------------------

@dataclass
class Candle:
    """A single OHLCV candle."""
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    symbol: str = ""

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "symbol": self.symbol,
        }


# ---------------------------------------------------------------------------
# Signal
# ---------------------------------------------------------------------------

@dataclass
class Signal:
    """A trading signal produced by a strategy or AI brain."""
    direction: Direction
    symbol: str
    entry_price: float
    stop_loss: float
    take_profit: float
    rr_ratio: float
    timestamp: datetime = field(default_factory=datetime.utcnow)
    # Indicator snapshot at signal time
    rsi: Optional[float] = None
    macd: Optional[float] = None
    ema_fast: Optional[float] = None
    ema_slow: Optional[float] = None
    atr: Optional[float] = None
    volume_ratio: Optional[float] = None
    source: str = "strategy"          # "strategy", "ai_brain", "webhook"
    reasoning: str = ""

    def to_dict(self) -> Dict:
        return {
            "direction": self.direction.value,
            "symbol": self.symbol,
            "entry_price": self.entry_price,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "rr_ratio": round(self.rr_ratio, 2),
            "timestamp": self.timestamp.isoformat(),
            "rsi": self.rsi,
            "macd": self.macd,
            "ema_fast": self.ema_fast,
            "ema_slow": self.ema_slow,
            "atr": self.atr,
            "volume_ratio": self.volume_ratio,
            "source": self.source,
            "reasoning": self.reasoning,
        }


# ---------------------------------------------------------------------------
# Trade
# ---------------------------------------------------------------------------

@dataclass
class Trade:
    """A completed or open trade."""
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    symbol: str = ""
    direction: Direction = Direction.NONE
    entry_price: float = 0.0
    exit_price: Optional[float] = None
    stop_loss: float = 0.0
    take_profit: float = 0.0
    rr_ratio: float = 0.0
    position_size: float = 0.0           # In base currency units
    position_value: float = 0.0          # In quote currency (USD)
    status: TradeStatus = TradeStatus.OPEN
    pnl: float = 0.0                     # Realized P&L in USD
    pnl_pct: float = 0.0                 # Realized P&L as % of position
    # Indicator snapshot
    rsi_at_entry: Optional[float] = None
    # Timestamps
    entry_time: datetime = field(default_factory=datetime.utcnow)
    exit_time: Optional[datetime] = None
    source: str = "strategy"

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "direction": self.direction.value,
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "rr_ratio": round(self.rr_ratio, 2),
            "position_size": self.position_size,
            "position_value": round(self.position_value, 2),
            "status": self.status.value,
            "pnl": round(self.pnl, 2),
            "pnl_pct": round(self.pnl_pct, 4),
            "rsi_at_entry": self.rsi_at_entry,
            "entry_time": self.entry_time.isoformat(),
            "exit_time": self.exit_time.isoformat() if self.exit_time else None,
            "source": self.source,
        }

    def to_csv_row(self) -> list:
        """Return a flat list for CSV writing."""
        return [
            self.entry_time.strftime("%Y-%m-%d %H:%M"),
            self.symbol,
            self.direction.value,
            self.entry_price,
            self.stop_loss,
            self.take_profit,
            round(self.rr_ratio, 2),
            self.rsi_at_entry or "",
            self.status.value,
            round(self.pnl, 2),
        ]

    @staticmethod
    def csv_header() -> list:
        return [
            "time", "pair", "direction", "entry",
            "sl", "tp", "rr", "rsi", "status", "pnl",
        ]


# ---------------------------------------------------------------------------
# Position (live tracking of an open trade)
# ---------------------------------------------------------------------------

@dataclass
class Position:
    """An open position being tracked in real-time."""
    trade: Trade
    current_price: float = 0.0

    @property
    def unrealized_pnl(self) -> float:
        if self.trade.direction == Direction.LONG:
            return (self.current_price - self.trade.entry_price) * self.trade.position_size
        elif self.trade.direction == Direction.SHORT:
            return (self.trade.entry_price - self.current_price) * self.trade.position_size
        return 0.0

    @property
    def unrealized_pnl_pct(self) -> float:
        if self.trade.position_value == 0:
            return 0.0
        return self.unrealized_pnl / self.trade.position_value

    def should_close_sl(self) -> bool:
        """Check if stop-loss has been hit."""
        if self.trade.direction == Direction.LONG:
            return self.current_price <= self.trade.stop_loss
        elif self.trade.direction == Direction.SHORT:
            return self.current_price >= self.trade.stop_loss
        return False

    def should_close_tp(self) -> bool:
        """Check if take-profit has been hit."""
        if self.trade.direction == Direction.LONG:
            return self.current_price >= self.trade.take_profit
        elif self.trade.direction == Direction.SHORT:
            return self.current_price <= self.trade.take_profit
        return False
