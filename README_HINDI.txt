AI CRYPTO PROFESSIONAL TERMINAL

Windows par chalane ke liye:
1. ZIP extract karein.
2. Is folder mein Command Prompt kholein.
3. python -m venv venv
4. venv\Scripts\activate
5. pip install -r requirements.txt
6. python app.py
7. Browser mein http://127.0.0.1:5000 kholein.

Render:
Build: pip install -r requirements.txt
Start: gunicorn app:app

Features:
- Delta India public market list
- Live WebSocket candlesticks and ticker
- 1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 12h, 1d, 1w
- EMA20, EMA50, Bollinger Bands, Volume, RSI, MACD
- Indicator agreement BUY/SELL/WAIT analysis
- Drawing tool selector and order review ticket

IMPORTANT:
AI analysis is currently transparent rule-based technical analysis, not an LLM-based AI prediction.
Order approval ticket is review-only and DOES NOT send orders. Real order execution is intentionally not enabled yet. Never place API secrets in frontend code or share them in chat. Real trading requires secure server-side credentials, API permissions, testing, and a separate explicit confirmation workflow.
