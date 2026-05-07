"""TradingView MCP integration — wraps tradingview-mcp-server as LangChain tools.

Uses langchain-mcp-adapters to start the Node MCP server as a subprocess
and expose its 8 tools (screen_stocks, screen_forex, screen_crypto,
screen_etf, lookup_symbols, list_fields, get_preset, list_presets) as
LangChain tools that TradingAgents agents can call.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from typing import List, AsyncIterator

from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)

# The MCP server is a Node script — invoked via npx
_MCP_SERVER_CMD = ["npx", "-y", "tradingview-mcp-server"]

# Cache for the tool list so we only start the subprocess once
_cache: List[BaseTool] = []


async def get_tradingview_tools() -> List[BaseTool]:
    """Return TradingView MCP tools as LangChain tools (cached).

    Starts the MCP server in a subprocess on first call, then caches
    the tool list for subsequent calls.
    """
    global _cache
    if _cache:
        return _cache

    try:
        from langchain_mcp_adapters.client import MultiServerMCPClient

        client = MultiServerMCPClient(
            {
                "tradingview": {
                    "command": "npx",
                    "args": ["-y", "tradingview-mcp-server"],
                    "transport": "stdio",
                }
            }
        )

        tools = await client.get_tools()
        _cache = tools
        logger.info("TradingView MCP: loaded %d tools", len(tools))
        for t in tools:
            logger.info("  - %s", t.name)
        return tools

    except Exception as e:
        logger.error("Failed to initialize TradingView MCP: %s", e)
        return []


def get_tradingview_tools_sync() -> List[BaseTool]:
    """Synchronous wrapper around get_tradingview_tools().

    LangChain tool init often happens at import time (synchronous), so we
    need a synchronous entry point.  We use asyncio.run() internally.
    """
    import asyncio
    try:
        return asyncio.run(get_tradingview_tools())
    except Exception as e:
        logger.error("Failed to get TradingView tools (sync): %s", e)
        return []
