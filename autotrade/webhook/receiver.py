"""Flask webhook receiver for TradingView alerts.

Listens on a configurable port for POST /webhook with JSON payload:
  {"signal": "LONG|SHORT", "pair": "BTCUSDT", "price": 50000}

Converts to an internal Signal and feeds into the PaperTrader.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from flask import Flask, jsonify, request

from autotrade.data.models import Direction, Signal

logger = logging.getLogger(__name__)

# Module-level reference so the paper trader can be wired up externally
_paper_trader = None


def create_webhook_app(
    secret: str = "",
    paper_trader=None,
) -> Flask:
    """Create and configure the Flask webhook app."""
    global _paper_trader
    _paper_trader = paper_trader

    app = Flask(__name__)
    app.config["SECRET"] = secret

    @app.route("/webhook", methods=["POST"])
    def webhook():
        """Receive a TradingView alert webhook."""
        # Auth check
        if secret:
            token = request.headers.get("X-Webhook-Secret", "")
            if token != secret:
                return jsonify({"error": "Unauthorized"}), 401

        data = request.get_json(silent=True)
        if not data:
            return jsonify({"error": "Invalid JSON"}), 400

        # Parse signal
        signal_str = data.get("signal", "").upper()
        pair = data.get("pair", "")
        price = data.get("price", 0)

        if signal_str not in ("LONG", "SHORT"):
            return jsonify({"error": f"Invalid signal: {signal_str}"}), 400
        if not pair:
            return jsonify({"error": "Missing pair"}), 400
        if not price or float(price) <= 0:
            return jsonify({"error": "Invalid price"}), 400

        price = float(price)
        direction = Direction.LONG if signal_str == "LONG" else Direction.SHORT

        # Build a basic signal — the paper trader's risk manager will
        # calculate proper SL/TP if not provided.
        atr_estimate = price * 0.01  # 1% fallback
        if direction == Direction.LONG:
            sl = price - atr_estimate
            tp = price + (atr_estimate * 2.5)
        else:
            sl = price + atr_estimate
            tp = price - (atr_estimate * 2.5)

        risk = abs(price - sl)
        reward = abs(tp - price)
        rr = reward / risk if risk > 0 else 0

        signal = Signal(
            direction=direction,
            symbol=pair,
            entry_price=price,
            stop_loss=round(sl, 6),
            take_profit=round(tp, 6),
            rr_ratio=round(rr, 2),
            timestamp=datetime.now(timezone.utc),
            source="webhook",
        )

        logger.info("📡 Webhook signal: %s %s @ %.2f", signal_str, pair, price)

        # Forward to paper trader
        if _paper_trader is not None:
            _paper_trader.process_external_signal(signal)
            return jsonify({"status": "accepted", "signal": signal.to_dict()}), 200
        else:
            logger.warning("Paper trader not connected to webhook")
            return jsonify({"status": "received_but_no_trader", "signal": signal.to_dict()}), 200

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()})

    return app
