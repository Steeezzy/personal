#!/usr/bin/env python3
"""Test script to verify all TradingAgents agents are working.

Usage:
    python test_agents.py
    python test_agents.py --ticker AAPL
    python test_agents.py --quick  # Skip LLM calls, just check imports
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime

# Load env
from dotenv import load_dotenv
load_dotenv(".env.autotrade")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("test_agents")


def test_imports():
    """Test that all modules can be imported."""
    print("\n" + "="*60)
    print("TEST 1: Module Imports")
    print("="*60)

    results = {}
    modules = [
        ("autotrade.config", "AutoTradeConfig"),
        ("autotrade.engine.paper_trader", "PaperTrader"),
        ("autotrade.engine.scheduler", "TradingScheduler"),
        ("autotrade.data.models", "Signal, Trade, Direction"),
        ("autotrade.ai_brain.brain", "AIBrain"),
        ("autotrade.webhook.receiver", "create_webhook_app"),
        ("autotrade.ui.app", "create_dashboard_app"),
        ("tradingagents.graph.trading_graph", "TradingAgentsGraph"),
        ("tradingagents.default_config", "DEFAULT_CONFIG"),
        ("tradingagents.agents.analysts", "market_analyst, news_analyst"),
        ("tradingagents.agents.researchers", "bull_researcher, bear_researcher"),
        ("tradingagents.agents.trader", "trader_agent"),
        ("tradingagents.agents.risk_mgmt", "risk_management_team"),
    ]

    for module_name, expected in modules:
        try:
            __import__(module_name)
            results[module_name] = "✅"
            print(f"  ✅ {module_name:40s} — {expected}")
        except Exception as e:
            results[module_name] = "❌"
            print(f"  ❌ {module_name:40s} — {e}")

    return all(v == "✅" for v in results.values()), results


def test_tradingagents_graph(ticker="AAPL"):
    """Test that TradingAgentsGraph initializes and runs."""
    print("\n" + "="*60)
    print("TEST 2: TradingAgents Graph Initialization")
    print("="*60)

    try:
        from tradingagents.default_config import DEFAULT_CONFIG
        from tradingagents.graph.trading_graph import TradingAgentsGraph

        config = DEFAULT_CONFIG.copy()
        config["max_debate_rounds"] = 1
        config["max_risk_discuss_rounds"] = 1

        # Use quick models for testing - default to Ollama (local, free)
        config["llm_provider"] = os.getenv("AUTOTRADE_LLM_PROVIDER", "ollama")
        config["deep_think_llm"] = os.getenv("AUTOTRADE_DEEP_MODEL", "llama3.2:1b")
        config["quick_think_llm"] = os.getenv("AUTOTRADE_QUICK_MODEL", "llama3.2:1b")

        print(f"  Provider: {config['llm_provider']}")
        print(f"  Model: {config['deep_think_llm']}")

        graph = TradingAgentsGraph(
            debug=False,
            config=config,
            selected_analysts=["market", "news"],  # Lightweight for test
        )
        print("  ✅ TradingAgentsGraph initialized successfully")
        return True, graph, config
    except Exception as e:
        print(f"  ❌ Failed to initialize TradingAgentsGraph: {e}")
        logger.error("Graph init error:", exc_info=True)
        return False, None, None


def test_propagate(graph, ticker="AAPL", trade_date=None):
    """Test that propagate() runs and all agents produce output."""
    print("\n" + "="*60)
    print("TEST 3: Agent Pipeline (propagate)")
    print("="*60)

    if trade_date is None:
        trade_date = datetime.now().strftime("%Y-%m-%d")

    print(f"  Ticker: {ticker}")
    print(f"  Date: {trade_date}")
    print(f"  Running propagate... (this may take 1-3 minutes)\n")

    try:
        start = time.time()
        final_state, decision = graph.propagate(ticker, trade_date)
        elapsed = time.time() - start
        print(f"  ✅ propagate() completed in {elapsed:.1f}s")
        print(f"  Final decision: {decision}\n")

        # Check each agent's output
        agent_checks = [
            ("market_report", "Market Analyst", final_state.get("market_report")),
            ("news_report", "News Analyst", final_state.get("news_report")),
            ("investment_debate_state", "Researchers", final_state.get("investment_debate_state")),
            ("trader_investment_plan", "Trader", final_state.get("trader_investment_plan")),
            ("risk_debate_state", "Risk Management", final_state.get("risk_debate_state")),
            ("final_trade_decision", "Portfolio Manager", final_state.get("final_trade_decision")),
        ]

        results = {}
        for key, name, value in agent_checks:
            if value and str(value).strip():
                results[key] = "✅"
                # Show preview
                preview = str(value)[:80].replace("\n", " ")
                print(f"  ✅ {name:20s} — {preview}...")
            else:
                results[key] = "❌"
                print(f"  ❌ {name:20s} — No output")

        return all(v == "✅" for v in results.values()), results, final_state

    except Exception as e:
        print(f"  ❌ propagate() failed: {e}")
        logger.error("Propagate error:", exc_info=True)
        return False, {}, None


def test_ai_brain_parsing():
    """Test that AIBrain correctly parses decisions."""
    print("\n" + "="*60)
    print("TEST 4: AI Brain Decision Parsing")
    print("="*60)

    try:
        from autotrade.ai_brain.brain import AIBrain
        from autotrade.data.models import Direction

        # Create a mock config
        from autotrade.config import AutoTradeConfig
        config = AutoTradeConfig()
        config.llm_provider = "openrouter"
        config.deep_think_model = "deepseek/deepseek-chat"

        brain = AIBrain(config)

        # Test decision parsing
        test_cases = [
            ("BUY recommendation based on strong fundamentals", Direction.LONG),
            ("SELL signal detected", Direction.SHORT),
            ("HOLD position for now", Direction.NONE),
            ("OVERWEIGHT — bullish outlook", Direction.LONG),
            ("UNDERWEIGHT — bearish market", Direction.SHORT),
        ]

        results = {}
        for text, expected in test_cases:
            direction = brain._parse_decision(text)
            if direction == expected:
                results[text[:30]] = "✅"
                print(f"  ✅ '{text[:40]}...' → {direction.value}")
            else:
                results[text[:30]] = "❌"
                print(f"  ❌ '{text[:40]}...' → {direction.value} (expected {expected.value})")

        return all(v == "✅" for v in results.values()), results

    except Exception as e:
        print(f"  ❌ AI Brain test failed: {e}")
        logger.error("AI Brain error:", exc_info=True)
        return False, {}


def test_webhook():
    """Test that the webhook receiver can be created."""
    print("\n" + "="*60)
    print("TEST 5: Webhook Receiver")
    print("="*60)

    try:
        from autotrade.webhook.receiver import create_webhook_app
        from autotrade.data.models import Direction, Signal
        from datetime import timezone

        app = create_webhook_app(secret="test-secret")
        print("  ✅ Webhook app created successfully")

        # Test with mock signal
        with app.test_client() as client:
            # Test health endpoint
            res = client.get("/health")
            if res.status_code == 200:
                print("  ✅ Health endpoint works")
            else:
                print(f"  ❌ Health endpoint failed: {res.status_code}")

            # Test unauthorized webhook
            res = client.post("/webhook", json={"signal": "LONG", "pair": "BTCUSDT", "price": 50000})
            if res.status_code == 401:
                print("  ✅ Auth check works (rejected without secret)")
            else:
                print(f"  ❌ Auth check failed: {res.status_code}")

            # Test valid webhook
            res = client.post(
                "/webhook",
                json={"signal": "LONG", "pair": "BTCUSDT", "price": 50000},
                headers={"X-Webhook-Secret": "test-secret"}
            )
            if res.status_code == 200:
                print("  ✅ Valid webhook accepted")
            else:
                print(f"  ❌ Valid webhook rejected: {res.status_code} {res.get_json()}")

        return True
    except Exception as e:
        print(f"  ❌ Webhook test failed: {e}")
        logger.error("Webhook error:", exc_info=True)
        return False


def main():
    parser = argparse.ArgumentParser(description="Test TradingAgents agents")
    parser.add_argument("--ticker", default="AAPL", help="Test ticker (default: AAPL)")
    parser.add_argument("--quick", action="store_true", help="Skip LLM calls, just test imports")
    args = parser.parse_args()

    print("\n" + "🧪" * 30)
    print("  TradingAgents Agent Verification")
    print("🧪" * 30)

    results = {}

    # Test 1: Imports
    ok, results["imports"] = test_imports()

    if args.quick:
        print("\n⚡ Quick mode: skipping LLM tests")
    else:
        # Test 2: Graph init
        ok, graph, config = test_tradingagents_graph(args.ticker)
        results["graph_init"] = ok

        if ok:
            # Test 3: Propagate
            ok, agent_results, final_state = test_propagate(graph, args.ticker)
            results["propagate"] = ok
            results["agents"] = agent_results

        # Test 4: AI Brain
        ok, results["ai_brain"] = test_ai_brain_parsing()

    # Test 5: Webhook
    results["webhook"] = test_webhook()

    # Summary
    print("\n" + "="*60)
    print("FINAL RESULTS")
    print("="*60)
    for key, value in results.items():
        if isinstance(value, dict):
            for sub_key, sub_val in value.items():
                print(f"  {sub_val} {key}: {sub_key}")
        else:
            print(f"  {'✅' if value else '❌'} {key}")

    all_passed = all(
        (v if not isinstance(v, dict) else all(x == "✅" for x in v.values()))
        for v in results.values()
    )

    print("\n" + "="*60)
    if all_passed:
        print("🎉 ALL TESTS PASSED!")
    else:
        print("❌ SOME TESTS FAILED — check the output above")
    print("="*60 + "\n")

    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
