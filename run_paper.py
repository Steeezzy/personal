#!/usr/bin/env python3
"""Run the paper trading engine with terminal dashboard.

Usage:
  python run_paper.py
  python run_paper.py --assets BTC/USDT,ETH/USDT --timeframe 1h --capital 1000
  python run_paper.py --exchange yfinance --assets AAPL,TSLA --timeframe 1d
"""

import argparse
import logging
import os
import sys
import threading

from dotenv import load_dotenv

load_dotenv(".env.autotrade")

from autotrade.config import AutoTradeConfig
from autotrade.engine.paper_trader import PaperTrader
from autotrade.engine.scheduler import TradingScheduler
from autotrade.terminal.dashboard import TerminalDashboard

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("logs/bot.log", mode="a"),
    ],
)
logger = logging.getLogger("autotrade")


def main():
    parser = argparse.ArgumentParser(description="AutoTrade Paper Trader")
    parser.add_argument("--exchange", default=None, help="Exchange (bybit, binance, yfinance)")
    parser.add_argument("--assets", default=None, help="Comma-separated asset list")
    parser.add_argument("--timeframe", default=None, help="Timeframe (1h, 4h, 1d)")
    parser.add_argument("--capital", type=float, default=None, help="Starting capital")
    parser.add_argument("--strategy", default=None, help="Strategy (trend, reversion)")
    parser.add_argument("--no-dashboard", action="store_true", help="Disable terminal dashboard")
    args = parser.parse_args()

    # Load config from env, override with CLI args
    config = AutoTradeConfig.from_env()
    if args.exchange:
        config.exchange = args.exchange
    if args.assets:
        config.assets = [a.strip() for a in args.assets.split(",")]
    if args.timeframe:
        config.timeframe = args.timeframe
    if args.capital:
        config.starting_capital = args.capital
    if args.strategy:
        config.strategy_type = args.strategy

    # Ensure logs dir
    os.makedirs("logs", exist_ok=True)

    logger.info("=" * 60)
    logger.info("AutoTrade Paper Trader Starting")
    logger.info("Exchange: %s | Assets: %s | TF: %s | Capital: $%.2f",
                config.exchange, config.assets, config.timeframe, config.starting_capital)
    logger.info("Strategy: %s | Risk: %.1f%%", config.strategy_type, config.risk.risk_per_trade * 100)
    logger.info("=" * 60)

    # Create paper trader
    trader = PaperTrader(config)

    # Create scheduler
    scheduler = TradingScheduler(
        scan_fn=trader.scan_for_entries,
        exit_fn=trader.check_exits,
        scan_interval=config.scan_interval_minutes,
        exit_interval=config.exit_check_interval_minutes,
    )

    if args.no_dashboard:
        # Run without dashboard
        scheduler.start()
    else:
        # Run scheduler in background thread, dashboard in main thread
        sched_thread = threading.Thread(target=scheduler.start, daemon=True)
        sched_thread.start()

        dashboard = TerminalDashboard(trader, scheduler)
        try:
            dashboard.run()
        except KeyboardInterrupt:
            scheduler.stop()
            logger.info("Shutting down...")


if __name__ == "__main__":
    main()
