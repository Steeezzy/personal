#!/usr/bin/env python3
"""Run the AI Brain mode — feeds live data through TradingAgents.

Usage:
  python run_brain.py
  python run_brain.py --assets NVDA,AAPL --provider openrouter
"""

import argparse
import logging
import os
import time
import threading

from dotenv import load_dotenv

load_dotenv(".env.autotrade")

from autotrade.config import AutoTradeConfig
from autotrade.ai_brain.brain import AIBrain
from autotrade.engine.paper_trader import PaperTrader
from autotrade.engine.scheduler import TradingScheduler
from autotrade.terminal.dashboard import TerminalDashboard

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("logs/ai_brain.log", mode="a")],
)
logger = logging.getLogger("autotrade.brain")


def main():
    parser = argparse.ArgumentParser(description="AutoTrade AI Brain")
    parser.add_argument("--exchange", default=None)
    parser.add_argument("--assets", default=None)
    parser.add_argument("--timeframe", default=None)
    parser.add_argument("--provider", default=None, help="LLM provider")
    parser.add_argument("--model", default=None, help="Deep think model")
    parser.add_argument("--interval", type=int, default=None, help="AI analysis interval (minutes)")
    args = parser.parse_args()

    config = AutoTradeConfig.from_env()
    config.ai_brain_enabled = True
    if args.exchange: config.exchange = args.exchange
    if args.assets: config.assets = [a.strip() for a in args.assets.split(",")]
    if args.timeframe: config.timeframe = args.timeframe
    if args.provider: config.llm_provider = args.provider
    if args.model: config.deep_think_model = args.model
    if args.interval: config.ai_brain_interval_minutes = args.interval

    os.makedirs("logs", exist_ok=True)

    logger.info("=" * 60)
    logger.info("AutoTrade AI Brain Starting")
    logger.info("Provider: %s | Model: %s", config.llm_provider, config.deep_think_model)
    logger.info("Assets: %s | Interval: %dm", config.assets, config.ai_brain_interval_minutes)
    logger.info("=" * 60)

    brain = AIBrain(config)
    trader = PaperTrader(config)

    def ai_scan():
        """Run AI analysis on all assets and feed signals to trader."""
        for symbol in config.assets:
            try:
                signal = brain.analyze(symbol)
                if signal:
                    trader.process_external_signal(signal)
            except Exception as e:
                logger.error("AI scan error for %s: %s", symbol, e, exc_info=True)

    scheduler = TradingScheduler(
        scan_fn=ai_scan,
        exit_fn=trader.check_exits,
        scan_interval=config.ai_brain_interval_minutes,
        exit_interval=config.exit_check_interval_minutes,
    )

    # Run scheduler in bg, dashboard in fg
    sched_thread = threading.Thread(target=scheduler.start, daemon=True)
    sched_thread.start()

    dashboard = TerminalDashboard(trader, scheduler)
    try:
        dashboard.run()
    except KeyboardInterrupt:
        scheduler.stop()
        logger.info("AI Brain shutting down...")


if __name__ == "__main__":
    main()
