"""Central configuration for the AutoTrade system.

Loads from environment variables (.env.autotrade) with sensible defaults.
All settings are gathered into a single AutoTradeConfig dataclass.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class RiskConfig:
    """Risk management parameters."""
    risk_per_trade: float = 0.02          # 2% of portfolio
    max_open_trades: int = 3
    max_trades_per_day: int = 5
    sl_atr_multiplier: float = 1.0        # Stop loss = 1x ATR
    tp_atr_multiplier: float = 2.5        # Take profit = 2.5x ATR
    min_rr_ratio: float = 2.0
    daily_loss_limit: float = 0.05        # 5% — halt if hit
    # Adaptive sizing
    win_streak_threshold: int = 3         # After N wins → increase risk
    win_streak_risk: float = 0.03         # 3% risk after streak
    loss_streak_threshold: int = 2        # After N losses → decrease risk
    loss_streak_risk: float = 0.015       # 1.5% risk after streak


@dataclass
class StrategyConfig:
    """Strategy parameters."""
    # Trend following
    ema_fast: int = 20
    ema_slow: int = 50
    rsi_period: int = 14
    rsi_entry_low: float = 45.0
    rsi_entry_high: float = 60.0
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    volume_multiplier: float = 1.2        # Volume must be 1.2x average
    # Mean reversion
    rsi_oversold: float = 35.0
    rsi_overbought: float = 65.0
    ema_proximity_pct: float = 1.0        # Price within 1% of EMA20
    # ATR
    atr_period: int = 14


@dataclass
class AutoTradeConfig:
    """Master configuration for the AutoTrade system."""

    # --- Exchange & Assets ---
    exchange: str = "bybit"                        # bybit, binance, yfinance
    assets: List[str] = field(default_factory=lambda: ["BTC/USDT", "ETH/USDT"])
    timeframe: str = "1h"                          # 1h, 4h, 1d
    higher_timeframe: str = "4h"                   # For trend filter

    # --- Capital ---
    starting_capital: float = 1000.0

    # --- Strategy ---
    strategy_type: str = "trend"                   # trend, reversion
    strategy: StrategyConfig = field(default_factory=StrategyConfig)

    # --- Risk ---
    risk: RiskConfig = field(default_factory=RiskConfig)

    # --- Scheduling ---
    scan_interval_minutes: int = 60                # Scan for entries
    exit_check_interval_minutes: int = 15          # Check for exits

    # --- AI Brain ---
    ai_brain_enabled: bool = False
    ai_brain_interval_minutes: int = 15
    llm_provider: str = "openrouter"
    deep_think_model: str = "deepseek/deepseek-r1"
    quick_think_model: str = "deepseek/deepseek-chat"
    max_tokens: int = 15000

    # --- Webhook ---
    webhook_port: int = 5000
    webhook_secret: str = ""

    # --- UI ---
    ui_port: int = 8080

    # --- Paths ---
    data_dir: str = ""
    logs_dir: str = ""
    results_dir: str = ""

    # --- Exchange API keys (loaded from env) ---
    bybit_api_key: str = ""
    bybit_api_secret: str = ""
    binance_api_key: str = ""
    binance_api_secret: str = ""

    def __post_init__(self):
        """Set default paths and load env vars."""
        base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        if not self.data_dir:
            self.data_dir = os.path.join(base, "data_cache")
        if not self.logs_dir:
            self.logs_dir = os.path.join(base, "logs")
        if not self.results_dir:
            self.results_dir = os.path.join(base, "results")

        # Create directories
        for d in [self.data_dir, self.logs_dir, self.results_dir]:
            os.makedirs(d, exist_ok=True)

    @classmethod
    def from_env(cls) -> "AutoTradeConfig":
        """Build config from environment variables with defaults."""
        assets_str = os.getenv("AUTOTRADE_ASSETS", "BTC/USDT,ETH/USDT")
        assets = [a.strip() for a in assets_str.split(",")]

        return cls(
            exchange=os.getenv("AUTOTRADE_EXCHANGE", "bybit"),
            assets=assets,
            timeframe=os.getenv("AUTOTRADE_TIMEFRAME", "1h"),
            higher_timeframe=os.getenv("AUTOTRADE_HIGHER_TF", "4h"),
            starting_capital=float(os.getenv("AUTOTRADE_CAPITAL", "1000")),
            strategy_type=os.getenv("AUTOTRADE_STRATEGY", "trend"),
            ai_brain_enabled=os.getenv("AUTOTRADE_AI_BRAIN", "false").lower() == "true",
            llm_provider=os.getenv("AUTOTRADE_LLM_PROVIDER", "openrouter"),
            deep_think_model=os.getenv("AUTOTRADE_DEEP_MODEL", "deepseek/deepseek-r1"),
            quick_think_model=os.getenv("AUTOTRADE_QUICK_MODEL", "deepseek/deepseek-chat"),
            max_tokens=int(os.getenv("AUTOTRADE_MAX_TOKENS", "8000")),
            webhook_port=int(os.getenv("AUTOTRADE_WEBHOOK_PORT", "5000")),
            webhook_secret=os.getenv("AUTOTRADE_WEBHOOK_SECRET", ""),
            ui_port=int(os.getenv("AUTOTRADE_UI_PORT", "8080")),
            bybit_api_key=os.getenv("BYBIT_API_KEY", ""),
            bybit_api_secret=os.getenv("BYBIT_API_SECRET", ""),
            binance_api_key=os.getenv("BINANCE_API_KEY", ""),
            binance_api_secret=os.getenv("BINANCE_API_SECRET", ""),
        )
