"""Risk management engine.

Controls:
  - Position sizing (ATR-based, % of portfolio)
  - Max open trades
  - Max trades per day
  - Daily loss limit (halt trading)
  - Adaptive sizing (increase after win streak, decrease after loss streak)
  - Minimum R:R ratio enforcement
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List

from autotrade.config import RiskConfig
from autotrade.data.models import Signal, Trade, TradeStatus

logger = logging.getLogger(__name__)


@dataclass
class DailyStats:
    """Track daily trading stats for limit enforcement."""
    date: date = field(default_factory=date.today)
    trades_opened: int = 0
    realized_pnl: float = 0.0
    starting_balance: float = 0.0

    def reset_if_new_day(self, current_balance: float):
        today = date.today()
        if self.date != today:
            self.date = today
            self.trades_opened = 0
            self.realized_pnl = 0.0
            self.starting_balance = current_balance


class RiskManager:
    """Enforces risk rules and calculates position sizes."""

    def __init__(self, config: RiskConfig | None = None):
        self.cfg = config or RiskConfig()
        self.daily = DailyStats()
        # Streak tracking for adaptive sizing
        self._consecutive_wins: int = 0
        self._consecutive_losses: int = 0

    # ------------------------------------------------------------------
    # Gate checks
    # ------------------------------------------------------------------

    def can_open_trade(
        self,
        current_balance: float,
        open_positions: int,
    ) -> tuple[bool, str]:
        """Check all pre-trade gates. Returns (allowed, reason)."""
        self.daily.reset_if_new_day(current_balance)

        # Max open trades
        if open_positions >= self.cfg.max_open_trades:
            return False, f"Max open trades reached ({self.cfg.max_open_trades})"

        # Max trades per day
        if self.daily.trades_opened >= self.cfg.max_trades_per_day:
            return False, f"Max daily trades reached ({self.cfg.max_trades_per_day})"

        # Daily loss limit
        if self.daily.starting_balance > 0:
            daily_loss_pct = abs(self.daily.realized_pnl) / self.daily.starting_balance
            if self.daily.realized_pnl < 0 and daily_loss_pct >= self.cfg.daily_loss_limit:
                return False, (
                    f"Daily loss limit hit ({daily_loss_pct:.1%} >= "
                    f"{self.cfg.daily_loss_limit:.0%})"
                )

        return True, "OK"

    def validate_signal(self, signal: Signal) -> tuple[bool, str]:
        """Validate a signal meets risk criteria."""
        if signal.rr_ratio < self.cfg.min_rr_ratio:
            return False, (
                f"R:R ratio {signal.rr_ratio:.2f} below minimum "
                f"{self.cfg.min_rr_ratio:.1f}"
            )
        return True, "OK"

    # ------------------------------------------------------------------
    # Position sizing
    # ------------------------------------------------------------------

    def calculate_position_size(
        self,
        balance: float,
        entry_price: float,
        stop_loss: float,
    ) -> float:
        """Calculate position size in base-currency units.

        Uses adaptive risk percentage based on win/loss streaks.
        """
        risk_pct = self._get_adaptive_risk()
        risk_amount = balance * risk_pct         # USD to risk
        risk_per_unit = abs(entry_price - stop_loss)

        if risk_per_unit <= 0:
            logger.warning("Invalid risk per unit (%.6f), returning 0 size", risk_per_unit)
            return 0.0

        size = risk_amount / risk_per_unit
        logger.info(
            "Position size: %.6f units (risk %.1f%% of $%.2f = $%.2f, "
            "risk/unit $%.6f)",
            size, risk_pct * 100, balance, risk_amount, risk_per_unit,
        )
        return size

    def _get_adaptive_risk(self) -> float:
        """Return the current risk percentage based on streak."""
        if self._consecutive_wins >= self.cfg.win_streak_threshold:
            logger.info(
                "Win streak (%d) → using %.1f%% risk",
                self._consecutive_wins, self.cfg.win_streak_risk * 100,
            )
            return self.cfg.win_streak_risk

        if self._consecutive_losses >= self.cfg.loss_streak_threshold:
            logger.info(
                "Loss streak (%d) → using %.1f%% risk",
                self._consecutive_losses, self.cfg.loss_streak_risk * 100,
            )
            return self.cfg.loss_streak_risk

        return self.cfg.risk_per_trade

    # ------------------------------------------------------------------
    # Streak tracking
    # ------------------------------------------------------------------

    def record_trade_result(self, trade: Trade):
        """Update streak counters and daily stats after a trade closes."""
        won = trade.pnl > 0

        if won:
            self._consecutive_wins += 1
            self._consecutive_losses = 0
        else:
            self._consecutive_losses += 1
            self._consecutive_wins = 0

        # Update daily P&L
        self.daily.realized_pnl += trade.pnl
        logger.info(
            "Trade %s result: %s (P&L $%.2f) | Wins: %d, Losses: %d | Daily P&L: $%.2f",
            trade.id, "WIN" if won else "LOSS", trade.pnl,
            self._consecutive_wins, self._consecutive_losses,
            self.daily.realized_pnl,
        )

    def record_trade_opened(self):
        """Increment the daily trade counter."""
        self.daily.reset_if_new_day(0)
        self.daily.trades_opened += 1

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------

    @property
    def current_risk_pct(self) -> float:
        return self._get_adaptive_risk()

    @property
    def consecutive_wins(self) -> int:
        return self._consecutive_wins

    @property
    def consecutive_losses(self) -> int:
        return self._consecutive_losses

    def get_status(self) -> dict:
        """Return current risk manager state as a dict."""
        return {
            "risk_pct": round(self.current_risk_pct * 100, 1),
            "consecutive_wins": self._consecutive_wins,
            "consecutive_losses": self._consecutive_losses,
            "daily_trades": self.daily.trades_opened,
            "daily_pnl": round(self.daily.realized_pnl, 2),
            "daily_loss_limit_hit": (
                self.daily.realized_pnl < 0
                and self.daily.starting_balance > 0
                and abs(self.daily.realized_pnl) / self.daily.starting_balance
                >= self.cfg.daily_loss_limit
            ),
        }
