# TradingView Alert Setup Guide

This guide walks you through connecting TradingView alerts to your AutoTrade automated trading bot.

## Prerequisites

1. **TradingView account** (Pro or higher required for webhooks)
2. **API Keys** in `.env.autotrade`:
   ```bash
   # LLM Provider (required for AI Brain)
   # Option A: Local Llama (FREE, fast, runs on your laptop) — RECOMMENDED
   AUTOTRADE_LLM_PROVIDER=ollama
   AUTOTRADE_DEEP_MODEL=llama3.2:1b
   AUTOTRADE_QUICK_MODEL=llama3.2:1b

   # Option B: OpenRouter (cloud, requires credits)
   # OPENROUTER_API_KEY=sk-or-v1-...
   # AUTOTRADE_LLM_PROVIDER=openrouter
   # AUTOTRADE_DEEP_MODEL=deepseek/deepseek-chat
   # AUTOTRADE_QUICK_MODEL=deepseek/deepseek-chat

   # Exchange API (for live price data)
   BYBIT_API_KEY=...                       # Bybit (recommended for crypto)
   BYBIT_API_SECRET=...
   # OR
   BINANCE_API_KEY=...                    # Binance
   BINANCE_API_SECRET=...

   # Webhook secret (choose a strong secret)
   AUTOTRADE_WEBHOOK_SECRET=my-secret-123
   ```

3. **Install dependencies:**
   ```bash
   pip install -e .
   ```

---

## Step 1: Start the Full System

```bash
# Start everything: UI + Paper Trader + AI Brain + Webhook
python run_ui.py --ai-brain --webhook

# Or without AI Brain (strategy-only mode):
python run_ui.py --webhook
```

You should see:
```
============================================================
AutoTrade System Starting
  UI:         http://localhost:8090
  Exchange:   bybit
  Assets:     ['BTC/USDT', 'ETH/USDT']
  Timeframe:  1h
  AI Brain:   ✅ Enabled
  Webhook:    ✅ Enabled (port 5010)
============================================================
```

Open the dashboard: **http://localhost:8090**

---

## Step 2: Expose Webhook Publicly

TradingView needs a **public URL** to send alerts. Use one of these methods:

### Option A: ngrok (Easiest)
```bash
# Install ngrok: https://ngrok.com/download
ngrok http 5010
```
Copy the `https://xxxx.ngrok.io` URL — this is your webhook URL.

### Option B: Cloudflare Tunnel
```bash
cloudflared tunnel --url http://localhost:5000
```

### Option C: Your Own Server
If you have a VPS, use a reverse proxy (nginx/caddy) to forward a domain to port 5000.

---

## Step 3: Configure TradingView Alert

1. Open **TradingView** and go to any chart (e.g., BTCUSDT on Bybit)
2. Right-click on the chart → **Add Alert**
3. Configure the alert:

| Setting | Value |
|---------|-------|
| Condition | Whatever triggers your alert (e.g., "Crossing" RSI < 30) |
| Webhook URL | `https://your-ngrok-url.ngrok.io/webhook` |
| Webhook Secret | Add header: `X-Webhook-Secret: my-secret-123` |

**Note:** The webhook expects `signal` to be exactly `"LONG"` or `"SHORT"` (not "BUY" or "SELL").

4. In the **Message** box, paste this JSON:
```json
{
  "signal": "LONG",
  "pair": "BTC/USDT",
  "price": {{close}}
}
```

Or for a SHORT signal:
```json
{
  "signal": "SHORT",
  "pair": "BTC/USDT",
  "price": {{close}}
}
```

**Note:** `{{close}}` is a TradingView placeholder that gets replaced with the current price.

5. Click **Create Alert**

---

## Step 4: Verify It Works

1. On your AutoTrade dashboard (`http://localhost:8080`), go to **Dashboard**
2. Check the **System Status Bar** — all pills should be green
3. Trigger a test alert from TradingView (or wait for a real one)
4. You should see:
   - A new entry in **Recent Signals**
   - A new **Open Position** (if the signal passes risk checks)
   - Activity in the **Agents** page (if AI Brain is enabled)

---

## Step 5: Understanding the Flow

```
TradingView Alert
    ↓
POST https://your-url/webhook
    ↓
Webhook Receiver (port 5000)
    ↓
PaperTrader.process_external_signal()
    ↓
Risk Manager (validates signal)
    ↓
Portfolio.open_position() → Position opened
    ↓
Dashboard updates in real-time
```

With AI Brain enabled:
```
Scheduled Scan (every N minutes)
    ↓
AI Brain.analyze(symbol)
    ↓
TradingAgents Multi-Agent Pipeline:
  → Market Analyst
  → News Analyst
  → Researchers (Bull vs Bear debate)
  → Trader (investment decision)
  → Risk Management (debate)
  → Portfolio Manager (final decision)
    ↓
Signal → PaperTrader.process_external_signal()
    ↓
Dashboard shows full agent reasoning
```

---

## TradingView MCP Integration (NEW!)

The system now includes **TradingView MCP** — the AI agents can directly use TradingView's stock screener tools:

### What's Available

The Market Analyst agent now has access to 8 TradingView MCP tools:
- `screen_stocks` — Screen stocks by fundamentals/technicals
- `screen_forex` — Screen forex pairs
- `screen_crypto` — Screen cryptocurrencies
- `screen_etf` — Screen ETFs
- `lookup_symbols` — Look up specific tickers
- `list_fields` — Discover available screening fields
- `get_preset` — Get a pre-built strategy
- `list_presets` — List all preset strategies

### How It Works

```
AI Brain.analyze(symbol)
    ↓
TradingAgents Graph (Market Analyst has TradingView MCP tools)
    ↓
Market Analyst can NOW use screen_stocks(), get_preset(), etc.
    ↓
Researchers → Trader → Risk → Portfolio Manager
    ↓
Final Decision → Signal → Paper Trader
```

### Preset Strategies Available

The agents can use these pre-built screening strategies:
- `quality_stocks` — ROE >12%, low debt, golden cross
- `value_stocks` — P/E <15, P/B <1.5, ROE >10%
- `momentum_stocks` — RSI 50-70, golden cross, 1M perf >5%
- `growth_stocks` — ROE >20%, operating margin >15%
- `deep_value` — P/E <10, P/B <1.5, positive FCF
- `breakout_scanner` — Near 52-week high, golden cross, high volume
- And 8 more...

### Verify MCP is Working

```bash
# Check the system startup logs
grep "TradingView MCP" logs/bot.log
# Should see: "TradingView MCP: loaded 8 tools"

# Or check the Agents page
open http://localhost:8090/agents
# Look for "TradingView MCP: 8 tools loaded" in the system logs section
```

---

## Troubleshooting

### Webhook not receiving alerts
- Check webhook is listening: look for `TradingView webhook listening on port 5010` in logs
- Test locally: `curl -X POST http://localhost:5010/webhook -H "X-Webhook-Secret: my-secret-123" -H "Content-Type: application/json" -d '{"signal":"LONG","pair":"BTC/USDT","price":50000}'`
- Check ngrok: `curl https://your-ngrok-url.ngrok.io/health` should return `{"status": "ok", ...}`

### AI Brain not working
- Run `python test_agents.py` to verify all agents work
- Check `logs/ai_brain.log` for errors
- Verify LLM API key is set correctly
- Try a simpler model first (e.g., `deepseek/deepseek-chat`)

### No signals appearing
- Check TradingView alert fired (look at alert history in TV)
- Check `logs/bot.log` for webhook entries
- Verify the JSON format matches exactly

---

## Recommended Configuration

### Option A: Local Llama (FREE, FAST) — RECOMMENDED
```bash
# Uses Ollama (local LLM runner)
AUTOTRADE_LLM_PROVIDER=ollama
AUTOTRADE_DEEP_MODEL=llama3.2:1b
AUTOTRADE_QUICK_MODEL=llama3.2:1b
AUTOTRADE_STRATEGY=trend
AUTOTRADE_RISK=0.02
AUTOTRADE_MAX_TRADES=3
```

### Option B: Cloud (requires API credits)
```bash
AUTOTRADE_LLM_PROVIDER=openrouter
AUTOTRADE_DEEP_MODEL=deepseek/deepseek-chat
AUTOTRADE_QUICK_MODEL=deepseek/deepseek-chat
AUTOTRADE_STRATEGY=trend
AUTOTRADE_RISK=0.02
AUTOTRADE_MAX_TRADES=3
```

### General Settings
- **Exchange:** Bybit (good free API) or `yfinance` (no API key needed)
- **Timeframe:** 1h or 4h (avoid noise of lower timeframes)
- **Strategy:** `trend` (works better with AI Brain)
- **Risk:** 2% per trade, max 3 open trades
