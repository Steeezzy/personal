"""Flask web dashboard for the AutoTrade system.

Serves:
  - REST API endpoints for portfolio, trades, signals, backtest
  - Agent status and system logs
  - Static HTML/CSS/JS dashboard
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template, request, send_from_directory

logger = logging.getLogger(__name__)

# Module-level references wired up at startup
_paper_trader = None
_config = None
_active_brain = None
_scheduler = None
_trader = None


def create_dashboard_app(paper_trader=None, config=None) -> Flask:
    """Create the Flask dashboard application."""
    global _paper_trader, _config
    _paper_trader = paper_trader
    _config = config

    template_dir = os.path.join(os.path.dirname(__file__), "templates")
    static_dir = os.path.join(os.path.dirname(__file__), "static")

    app = Flask(
        __name__,
        template_folder=template_dir,
        static_folder=static_dir,
    )

    # ----- Pages -----

    @app.route("/")
    def dashboard():
        return render_template("dashboard.html")

    @app.route("/trades")
    def trades_page():
        return render_template("trades.html")

    @app.route("/backtest")
    def backtest_page():
        return render_template("backtest.html")

    @app.route("/settings")
    def settings_page():
        return render_template("settings.html")

    @app.route("/agents")
    def agents_page():
        return render_template("agents.html")

    # ----- API Endpoints -----

    @app.route("/api/portfolio")
    def api_portfolio():
        if _paper_trader is None:
            return jsonify({"error": "Paper trader not running"}), 503
        return jsonify(_paper_trader.get_status())

    @app.route("/api/trades")
    def api_trades():
        if _paper_trader is None:
            return jsonify({"trades": []})
        trades = [t.to_dict() for t in _paper_trader.portfolio.closed_trades]
        # Newest first
        trades.reverse()
        return jsonify({"trades": trades, "total": len(trades)})

    @app.route("/api/signals")
    def api_signals():
        if _paper_trader is None:
            return jsonify({"signals": []})
        signals = [s.to_dict() for s in _paper_trader.recent_signals[-20:]]
        signals.reverse()
        return jsonify({"signals": signals})

    @app.route("/api/backtest", methods=["GET"])
    def api_backtest_results():
        """Return the latest backtest results if available."""
        if _config is None:
            return jsonify({"error": "No config"}), 503

        results_dir = os.path.join(_config.results_dir, "backtest")
        if not os.path.exists(results_dir):
            return jsonify({"results": None})

        # Find latest results file
        json_files = [f for f in os.listdir(results_dir) if f.endswith(".json")]
        if not json_files:
            return jsonify({"results": None})

        latest = sorted(json_files)[-1]
        with open(os.path.join(results_dir, latest)) as f:
            data = json.load(f)
        return jsonify({"results": data})

    @app.route("/api/ai-decisions")
    def api_ai_decisions():
        if _config is None:
            return jsonify({"decisions": []})
        log_path = os.path.join(_config.logs_dir, "ai_decisions.json")
        if not os.path.exists(log_path):
            return jsonify({"decisions": []})
        with open(log_path) as f:
            decisions = json.load(f)
        decisions.reverse()
        return jsonify({"decisions": decisions[:50]})

    @app.route("/api/settings", methods=["GET"])
    def api_get_settings():
        if _config is None:
            return jsonify({})
        return jsonify({
            "exchange": _config.exchange,
            "assets": _config.assets,
            "timeframe": _config.timeframe,
            "strategy": _config.strategy_type,
            "starting_capital": _config.starting_capital,
            "risk_per_trade": _config.risk.risk_per_trade,
            "max_open_trades": _config.risk.max_open_trades,
            "daily_loss_limit": _config.risk.daily_loss_limit,
            "ai_brain_enabled": _config.ai_brain_enabled,
            "llm_provider": _config.llm_provider,
        })

    @app.route("/api/health")
    def api_health():
        return jsonify({
            "status": "ok",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "trader_active": _paper_trader is not None,
        })

    @app.route("/api/agent-status")
    def api_agent_status():
        """Return status of all system components."""
        scheduler_running = _scheduler is not None and getattr(_scheduler, '_running', False)
        status = {
            "trader_active": _trader is not None,
            "ai_brain_active": _active_brain is not None,
            "scheduler_running": scheduler_running,
            "webhook_active": _webhook_enabled,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        # Add scheduler details if available
        if _scheduler is not None:
            status["scheduler"] = {
                "running": getattr(_scheduler, '_running', False),
                "uptime_seconds": round(_scheduler.uptime_seconds, 1),
                "next_scan_in": round(_scheduler.next_scan_in, 1),
                "next_exit_check_in": round(_scheduler.next_exit_check_in, 1),
            }

        # Add AI brain info if available
        if _active_brain is not None:
            status["ai_brain"] = {
                "provider": _config.llm_provider if _config else "unknown",
                "model": _config.deep_think_model if _config else "unknown",
            }

        # Add portfolio stats if available
        if _trader is not None:
            status["portfolio"] = _trader.get_status()

        return jsonify(status)

    @app.route("/api/logs")
    def api_logs():
        """Return recent log lines from bot.log and ai_brain.log."""
        log_dir = _config.logs_dir if _config else "logs"
        lines = int(request.args.get("lines", 50))

        all_lines = []

        # Read bot.log
        bot_log = os.path.join(log_dir, "bot.log")
        if os.path.exists(bot_log):
            try:
                with open(bot_log, "r") as f:
                    content = f.readlines()
                    for line in content[-lines:]:
                        all_lines.append({"source": "bot", "message": line.rstrip()})
            except Exception:
                pass

        # Read ai_brain.log
        ai_log = os.path.join(log_dir, "ai_brain.log")
        if os.path.exists(ai_log):
            try:
                with open(ai_log, "r") as f:
                    content = f.readlines()
                    for line in content[-lines:]:
                        all_lines.append({"source": "ai_brain", "message": line.rstrip()})
            except Exception:
                pass

        # Sort by insertion order (already in order)
        return jsonify({"logs": all_lines[-lines:], "total": len(all_lines)})

    return app
