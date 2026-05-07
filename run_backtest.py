#!/usr/bin/env python3
"""Run a backtest on historical data.

Usage:
  python run_backtest.py
  python run_backtest.py --assets BTC/USDT --months 3 --strategy trend
  python run_backtest.py --exchange yfinance --assets AAPL --months 6
"""

import argparse
import logging
import os

from dotenv import load_dotenv

load_dotenv(".env.autotrade")

from rich.console import Console
from rich.table import Table
from rich import box

from autotrade.config import AutoTradeConfig
from autotrade.backtest.backtester import Backtester

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
console = Console()


def main():
    parser = argparse.ArgumentParser(description="AutoTrade Backtester")
    parser.add_argument("--exchange", default=None)
    parser.add_argument("--assets", default=None, help="Comma-separated assets (runs each)")
    parser.add_argument("--months", type=int, default=3)
    parser.add_argument("--timeframe", default=None)
    parser.add_argument("--strategy", default=None)
    parser.add_argument("--capital", type=float, default=None)
    args = parser.parse_args()

    config = AutoTradeConfig.from_env()
    if args.exchange: config.exchange = args.exchange
    if args.assets: config.assets = [a.strip() for a in args.assets.split(",")]
    if args.timeframe: config.timeframe = args.timeframe
    if args.strategy: config.strategy_type = args.strategy
    if args.capital: config.starting_capital = args.capital

    backtester = Backtester(config)

    for symbol in config.assets:
        console.rule(f"[bold cyan]Backtest: {symbol}[/]")
        result = backtester.run(symbol, months=args.months)

        # Print results table
        table = Table(title=f"Backtest Results — {symbol}", box=box.ROUNDED, border_style="cyan")
        table.add_column("Metric", style="dim")
        table.add_column("Value", justify="right", style="bold")

        r = result.to_dict()
        pnl_color = "green" if r["total_pnl"] >= 0 else "red"
        table.add_row("Period", r["period"])
        table.add_row("Strategy", r["strategy"])
        table.add_row("Starting Capital", f"${r['starting_capital']}")
        table.add_row("Ending Capital", f"${r['ending_capital']}")
        table.add_row("Total P&L", f"[{pnl_color}]${r['total_pnl']} ({r['total_pnl_pct']}%)[/]")
        table.add_row("Total Trades", str(r["total_trades"]))
        table.add_row("Wins / Losses", f"{r['wins']} / {r['losses']}")
        table.add_row("Win Rate", f"{r['win_rate']}%")
        table.add_row("Avg R:R", str(r["avg_rr"]))
        table.add_row("Best Trade", f"[green]${r['best_trade']}[/]")
        table.add_row("Worst Trade", f"[red]${r['worst_trade']}[/]")
        table.add_row("Max Drawdown", f"${r['max_drawdown']} ({r['max_drawdown_pct']}%)")
        table.add_row("Sharpe Ratio", str(r["sharpe_ratio"]))

        console.print(table)

        if r.get("monthly_breakdown"):
            m_table = Table(title="Monthly Breakdown", box=box.SIMPLE)
            m_table.add_column("Month")
            m_table.add_column("P&L", justify="right")
            for m in r["monthly_breakdown"]:
                color = "green" if m["pnl"] >= 0 else "red"
                m_table.add_row(m["month"], f"[{color}]${m['pnl']}[/]")
            console.print(m_table)

        console.print(f"\n[dim]Results saved to {config.results_dir}/backtest/[/dim]\n")


if __name__ == "__main__":
    main()
