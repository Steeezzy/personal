"""Scheduler — runs the paper trader on a recurring loop.

- Entry scan every N minutes (default: 60)
- Exit check every M minutes (default: 15)
- Graceful shutdown on SIGINT / SIGTERM
"""

from __future__ import annotations

import logging
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class TradingScheduler:
    """Periodic scheduler for the paper-trading engine."""

    def __init__(
        self,
        scan_fn: Callable,
        exit_fn: Callable,
        scan_interval: int = 60,          # minutes
        exit_interval: int = 15,          # minutes
        on_tick: Optional[Callable] = None,
    ):
        self.scan_fn = scan_fn
        self.exit_fn = exit_fn
        self.scan_interval = scan_interval * 60    # convert to seconds
        self.exit_interval = exit_interval * 60
        self.on_tick = on_tick                     # called every loop iteration

        self._running = False
        self._last_scan = 0.0
        self._last_exit_check = 0.0
        self._start_time: Optional[float] = None

    def start(self):
        """Start the scheduler loop. Blocks until stopped."""
        self._running = True
        self._start_time = time.time()

        # Install signal handlers for graceful shutdown (only works in main thread)
        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGINT, self._handle_shutdown)
            signal.signal(signal.SIGTERM, self._handle_shutdown)

        logger.info(
            "Scheduler started: scan every %dm, exit check every %dm",
            self.scan_interval // 60, self.exit_interval // 60,
        )

        # Run initial scan immediately
        self._run_scan()
        self._run_exit_check()

        while self._running:
            now = time.time()

            # Check if it's time for a scan
            if now - self._last_scan >= self.scan_interval:
                self._run_scan()

            # Check if it's time for an exit check
            if now - self._last_exit_check >= self.exit_interval:
                self._run_exit_check()

            # Callback for dashboard updates
            if self.on_tick:
                try:
                    self.on_tick()
                except Exception:
                    pass

            # Sleep briefly to avoid busy-waiting
            time.sleep(5)

        logger.info("Scheduler stopped.")

    def stop(self):
        """Signal the scheduler to stop."""
        self._running = False

    @property
    def uptime_seconds(self) -> float:
        if self._start_time is None:
            return 0.0
        return time.time() - self._start_time

    @property
    def next_scan_in(self) -> float:
        """Seconds until next scan."""
        elapsed = time.time() - self._last_scan
        return max(0, self.scan_interval - elapsed)

    @property
    def next_exit_check_in(self) -> float:
        """Seconds until next exit check."""
        elapsed = time.time() - self._last_exit_check
        return max(0, self.exit_interval - elapsed)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _run_scan(self):
        """Execute a scan for entry signals."""
        self._last_scan = time.time()
        logger.info("Running entry scan at %s", datetime.now(timezone.utc).isoformat())
        try:
            self.scan_fn()
        except Exception as e:
            logger.error("Scan failed: %s", e, exc_info=True)

    def _run_exit_check(self):
        """Execute an exit check."""
        self._last_exit_check = time.time()
        try:
            self.exit_fn()
        except Exception as e:
            logger.error("Exit check failed: %s", e, exc_info=True)

    def _handle_shutdown(self, signum, frame):
        """Handle SIGINT/SIGTERM for graceful shutdown."""
        logger.info("Received signal %d, shutting down gracefully...", signum)
        self._running = False
