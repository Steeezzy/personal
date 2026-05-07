"""Rich terminal dashboard for real-time paper trading monitoring."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich import box
from rich.text import Text


class TerminalDashboard:
    """Live terminal UI using Rich."""

    def __init__(self, paper_trader, scheduler):
        self.trader = paper_trader
        self.scheduler = scheduler
        self.console = Console()

    def render(self) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="footer", size=3),
        )
        layout["body"].split_row(
            Layout(name="left", ratio=2),
            Layout(name="right", ratio=3),
        )
        layout["left"].split_column(
            Layout(name="portfolio"),
            Layout(name="risk"),
        )
        layout["right"].split_column(
            Layout(name="positions"),
            Layout(name="signals"),
        )

        status = self.trader.get_status()
        portfolio = status.get("portfolio", {})
        risk = status.get("risk", {})

        # Header
        layout["header"].update(Panel(
            f"[bold cyan]⚡ AutoTrade[/] | {status.get('exchange','')} | "
            f"{', '.join(status.get('assets',[]))} | {status.get('timeframe','')} | "
            f"Strategy: {status.get('strategy','')}",
            style="green",
        ))

        # Portfolio
        pnl = portfolio.get('total_pnl', 0)
        pnl_color = "green" if pnl >= 0 else "red"
        port_table = Table(box=box.SIMPLE, show_header=False, padding=(0, 1))
        port_table.add_column("Metric", style="dim")
        port_table.add_column("Value", justify="right")
        port_table.add_row("Equity", f"[bold]${portfolio.get('equity', 0):.2f}[/]")
        port_table.add_row("Balance", f"${portfolio.get('balance', 0):.2f}")
        port_table.add_row("P&L", f"[{pnl_color}]${pnl:.2f} ({portfolio.get('total_pnl_pct', 0):.2f}%)[/]")
        port_table.add_row("Win Rate", f"{portfolio.get('win_rate', 0):.1f}%")
        port_table.add_row("Trades", str(portfolio.get('total_trades', 0)))
        layout["portfolio"].update(Panel(port_table, title="📊 Portfolio", border_style="blue"))

        # Risk
        risk_table = Table(box=box.SIMPLE, show_header=False, padding=(0, 1))
        risk_table.add_column("Metric", style="dim")
        risk_table.add_column("Value", justify="right")
        risk_table.add_row("Risk %", f"{risk.get('risk_pct', 2.0)}%")
        risk_table.add_row("Daily Trades", str(risk.get('daily_trades', 0)))
        risk_table.add_row("Daily P&L", f"${risk.get('daily_pnl', 0):.2f}")
        risk_table.add_row("Wins", f"🔥 {risk.get('consecutive_wins', 0)}")
        risk_table.add_row("Losses", f"❄️ {risk.get('consecutive_losses', 0)}")
        layout["risk"].update(Panel(risk_table, title="🛡️ Risk", border_style="yellow"))

        # Positions
        positions = portfolio.get("positions", [])
        pos_table = Table(box=box.SIMPLE_HEAVY, padding=(0, 1))
        pos_table.add_column("Symbol", style="cyan")
        pos_table.add_column("Dir", justify="center")
        pos_table.add_column("Entry", justify="right")
        pos_table.add_column("Current", justify="right")
        pos_table.add_column("P&L", justify="right")
        for p in positions:
            color = "green" if p['pnl'] >= 0 else "red"
            pos_table.add_row(
                p['symbol'],
                f"[{'green' if p['direction']=='LONG' else 'red'}]{p['direction']}[/]",
                f"{p['entry']:.4f}",
                f"{p['current']:.4f}",
                f"[{color}]${p['pnl']:.2f}[/]",
            )
        if not positions:
            pos_table.add_row("--", "--", "--", "--", "--")
        layout["positions"].update(Panel(pos_table, title=f"📈 Open Positions ({len(positions)})", border_style="green"))

        # Recent signals
        signals = status.get("recent_signals", [])[-5:]
        sig_table = Table(box=box.SIMPLE, padding=(0, 1))
        sig_table.add_column("Time", style="dim")
        sig_table.add_column("Symbol")
        sig_table.add_column("Dir", justify="center")
        sig_table.add_column("R:R", justify="right")
        sig_table.add_column("Source")
        for s in reversed(signals):
            ts = s.get('timestamp', '')[:19].replace('T', ' ')
            color = "green" if s['direction'] == 'LONG' else "red" if s['direction'] == 'SHORT' else "yellow"
            sig_table.add_row(ts, s['symbol'], f"[{color}]{s['direction']}[/]", str(s['rr_ratio']), s.get('source', ''))
        if not signals:
            sig_table.add_row("--", "--", "--", "--", "--")
        layout["signals"].update(Panel(sig_table, title="📡 Recent Signals", border_style="magenta"))

        # Footer
        uptime = int(self.scheduler.uptime_seconds)
        next_scan = int(self.scheduler.next_scan_in)
        next_exit = int(self.scheduler.next_exit_check_in)
        layout["footer"].update(Panel(
            f"Uptime: {uptime//3600:02d}:{(uptime%3600)//60:02d}:{uptime%60:02d} | "
            f"Next scan: {next_scan//60}m{next_scan%60}s | "
            f"Next exit check: {next_exit//60}m{next_exit%60}s | "
            f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC",
            style="dim",
        ))

        return layout

    def run(self):
        """Start the live terminal dashboard (blocks)."""
        with Live(self.render(), refresh_per_second=1, console=self.console) as live:
            while self.scheduler._running:
                live.update(self.render())
                time.sleep(1)
