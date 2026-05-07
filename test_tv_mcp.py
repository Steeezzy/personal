"""Quick test: load TradingView MCP tools via langchain-mcp-adapters."""

import asyncio
import logging

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

async def main():
    from tradingagents.mcp_clients.tradingview_mcp import get_tradingview_tools

    print("Loading TradingView MCP tools...")
    tools = await get_tradingview_tools()

    if not tools:
        print("ERROR: No tools loaded!")
        return

    print(f"\nLoaded {len(tools)} TradingView MCP tools:")
    for t in tools:
        print(f"  - {t.name}: {t.description[:80]}")

    # Quick invoke test on a simple tool (list_presets — no API calls)
    list_tool = next((t for t in tools if t.name == "list_presets"), None)
    if list_tool:
        print("\nTesting list_presets...")
        try:
            result = await list_tool.ainvoke({})
            print(f"  Result (first 300 chars): {str(result)[:300]}")
        except Exception as e:
            print(f"  Error: {e}")

    print("\nDone.")

asyncio.run(main())
