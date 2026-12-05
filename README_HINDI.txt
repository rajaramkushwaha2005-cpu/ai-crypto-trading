# AI Crypto Pro Terminal

Professional-style market analysis dashboard for Delta Exchange India.

## Features
- Flask backend serves the dashboard from `templates/index.html`.
- Delta Exchange India perpetual markets plus searchable Binance USDT/USDC spot crypto markets.
- Unified crypto/stock search and chart history endpoints. Stocks use Twelve Data for NSE/BSE and supported global exchanges.
- Multiple timeframes, Lightweight Charts, EMA 20/50, RSI 14, MACD, Bollinger bands and volume.
- Rule-based indicator agreement signal and 5m/15m/1h/4h multi-timeframe analysis.
- Risk/reward calculator, browser price alerts and local paper-trading journal.
- Real exchange order placement is deliberately **disabled**. No real order is submitted.

## Run on Windows
1. Install Python 3.10 or newer.
2. Open Command Prompt in the project folder.
3. Run `python -m venv venv`
4. Run `venv\Scripts\activate`
5. Run `pip install -r requirements.txt`
6. Run `python app.py`
7. Open `http://127.0.0.1:5000`

For Render, build with `pip install -r requirements.txt` and start with `gunicorn app:app`.

## Environment
- `DELTA_BASE_URL` defaults to `https://api.india.delta.exchange`.
- `TWELVEDATA_API_KEY` is required for stock symbol search and candles. Add it only in Render → Environment; never commit it to GitHub. Twelve Data exchange entitlements and plan limits determine whether Indian/global symbols are delayed or real-time.
- Public market data does not need private API credentials.
- Never place exchange API secrets in browser JavaScript, HTML, GitHub, or screenshots.

## Multi-market rollout notes
- Crypto search covers active Delta India markets and Binance spot pairs. Exchange availability and regional restrictions may affect access.
- Stock search/history is routed through Twelve Data. Configure `TWELVEDATA_API_KEY` in Render. NSE and many international feeds can be delayed or plan-restricted; confirm entitlements before relying on prices.
- The first multi-market release reuses the existing chart/indicator engine. Stock order-book depth, WebSocket streaming, advanced indicator library and a trained AI model are not included yet.

## Honest limitations
- Signals are deterministic technical-indicator rules, **not an AI/ML prediction model** and not investment advice.
- Browser polling refreshes candles every five seconds; this is not a WebSocket feed.
- Drawing annotations are basic and do not reproduce the full TradingView drawing suite.
- Paper journal and alerts live in the current browser's localStorage; they are not synced across devices.
- Confirm public endpoint response formats against the current Delta Exchange India API docs before relying on them.

## Tests
Install dependencies and run `pytest -q`.

## Real trading is not enabled
Before enabling real orders, add and independently test server-side HMAC signing for the current Delta India API, authenticated user sessions, CSRF protection, strict symbol/size/precision validation, balance and margin checks, leverage caps, reduce-only and position controls, idempotency, order-status reconciliation, audit logs, rate limits, and a per-order confirmation showing exact contract, side, quantity, order type, price, stop and target. Store credentials only in deployment secrets. Never auto-submit a trade from an AI signal.
