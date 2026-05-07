#!/usr/bin/env python3
"""Run the full AutoTrade system: web dashboard + paper trader + AI Brain + TradingView webhook.

Usage:
  python run_ui.py                          # Dashboard + paper trader + scheduler
  python run_ui.py --ai-brain                # + AI Brain (TradingAgents agents)
  python run_ui.py --ai-brain --webhook      # + TradingView webhook receiver
  python run_ui.py --port 8080 --ai-brain
"""

import argparse
import logging
import os
import threading

from dotenv import load_dotenv

load_dotenv(".env.autotrade")

from autotrade.config import AutoTradeConfig
from autotrade.engine.paper_trader import PaperTrader
from autotrade.engine.scheduler import TradingScheduler
from autotrade.ui.app import create_dashboard_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("autotrade.ui")

# Module-level references for cross-component wiring
_active_brain = None
_active_webhook_app = None


def main():
    parser = argparse.ArgumentParser(description="AutoTrade Web Dashboard + Full Trading Bot")
    parser.add_argument("--port", type=int, default=None, help="UI port (default: 8080)")
    parser.add_argument("--no-trader", action="store_true", help="UI only, no paper trader")
    parser.add_argument("--exchange", default=None, help="Exchange (bybit, binance, yfinance)")
    parser.add_argument("--assets", default=None, help="Comma-separated assets")
    parser.add_argument("--timeframe", default=None, help="Timeframe (1h, 4h, 1d)")
    parser.add_argument("--ai-brain", action="store_true", help="Enable AI Brain (TradingAgents agents)")
    parser.add_argument("--webhook", action="store_true", help="Enable TradingView webhook receiver")
    parser.add_argument("--no-webhook", action="store_true", help="Disable webhook even if configured")
    args = parser.parse_args()

    config = AutoTradeConfig.from_env()
    if args.port: config.ui_port = args.port
    if args.exchange: config.exchange = args.exchange
    if args.assets: config.assets = [a.strip() for a in args.assets.split(",")]
    if args.timeframe: config.timeframe = args.timeframe

    # AI Brain flag: CLI > env > config default
    ai_brain_enabled = args.ai_brain or config.ai_brain_enabled
    webhook_enabled = (args.webhook or config.webhook_secret) and not args.no_webhook

    # ---- Paper Trader + Scheduler ----
    trader = None
    scheduler = None
    brain = None

    if not args.no_trader:
        trader = PaperTrader(config)

        # ---- AI Brain Integration ----
        if ai_brain_enabled:
            try:
                from autotrade.ai_brain.brain import AIBrain
                brain = AIBrain(config)
                _active_brain = brain
                logger.info("AI Brain initialized (provider: %s)", config.llm_provider)

                # Create AI-enhanced scan function
                original_scan = trader.scan_for_entries

                def ai_enhanced_scan():
                    """Run strategy scan + AI Brain analysis."""
                    original_scan()
                    for symbol in config.assets:
                        try:
                            signal = brain.analyze(symbol)
                            if signal:
                                trader.process_external_signal(signal)
                        except Exception as e:
                            logger.error("AI Brain error for %s: %s", symbol, e, exc_info=True)

                scan_fn = ai_enhanced_scan
            except Exception as e:
                logger.error("Failed to initialize AI Brain: %s", e, exc_info=True)
                scan_fn = trader.scan_for_entries
        else:
            scan_fn = trader.scan_for_entries

        scheduler = TradingScheduler(
            scan_fn=scan_fn,
            exit_fn=trader.check_exits,
            scan_interval=config.scan_interval_minutes,
            exit_interval=config.exit_check_interval_minutes,
        )

        # Run scheduler in background
        sched_thread = threading.Thread(target=scheduler.start, daemon=True)
        sched_thread.start()
        logger.info("Paper trader + scheduler started in background")

    # ---- TradingView Webhook Server ----
    if webhook_enabled:
        try:
            from autotrade.webhook.receiver import _paper_trader
            # Wire webhook to our paper trader (module-level reference)
            import autotrade.webhook.receiver as webhook_module
            webhook_module._paper_trader = trader
            from autotrade.webhook.receiver import create_webhook_app
            webhook_app = create_webhook_app(
                secret=config.webhook_secret,
                paper_trader=trader,
            )
            _active_webhook_app = webhook_app
            webhook_thread = threading.Thread(
                target=lambda: webhook_app.run(
                    host="0.0.0.0",
                    port=config.webhook_port,
                    debug=False,
                ),
                daemon=True,
            )
            webhook_thread.start()
            logger.info("TradingView webhook listening on port %d", config.webhook_port)
        except Exception as e:
            logger.error("Failed to start webhook: %s", e, exc_info=True)

    # ---- Expose components to the UI ----
    import autotrade.ui.app as ui_module
    ui_module._active_brain = brain
    ui_module._scheduler = scheduler
    ui_module._trader = trader
    ui_module._webhook_enabled = webhook_enabled

    app = create_dashboard_app(paper_trader=trader, config=config)

    # ---- Startup Summary ----
    logger.info("=" * 60)
    logger.info("AutoTrade System Starting")
    logger.info("  UI:         http://localhost:%d", config.ui_port)
    logger.info("  Exchange:   %s", config.exchange)
    logger.info("  Assets:     %s", config.assets)
    logger.info("  Timeframe:  %s", config.timeframe)
    logger.info("  AI Brain:   %s", "✅ Enabled" if brain else "❌ Disabled")
    logger.info("  Webhook:    %s (port %d)", "✅ Enabled" if webhook_enabled else "❌ Disabled", config.webhook_port)
    logger.info("=" * 60)

    app.run(host="0.0.0.0", port=config.ui_port, debug=False)


if __name__ == "__main__":
    main()
