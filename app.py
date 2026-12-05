import os
import time
from functools import wraps

import requests
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False

BASE_URL = os.getenv("DELTA_BASE_URL", "https://api.india.delta.exchange").rstrip("/")
TIMEFRAMES = {
    "1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800,
    "1h": 3600, "2h": 7200, "4h": 14400, "6h": 21600,
    "12h": 43200, "1d": 86400, "1w": 604800
}
CACHE = {}
SESSION = requests.Session()
SESSION.headers.update({"Accept": "application/json", "User-Agent": "AI-Crypto-Pro-Terminal/2.0"})


class DeltaAPIError(RuntimeError):
    pass


def delta_get(path, params=None, ttl=0):
    key = (path, tuple(sorted((params or {}).items())))
    now = time.time()
    if ttl and key in CACHE and now - CACHE[key]["time"] < ttl:
        return CACHE[key]["value"]
    response = SESSION.get(BASE_URL + path, params=params or {}, timeout=(4, 15))
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("success") is False:
        raise DeltaAPIError(str(payload.get("error", "Delta Exchange API error")))
    value = payload.get("result", payload) if isinstance(payload, dict) else payload
    if ttl:
        CACHE[key] = {"time": now, "value": value}
    return value


def safe_symbol(value):
    symbol = (value or "BTCUSD").strip().upper()
    if not symbol or len(symbol) > 40 or not all(c.isalnum() or c in "-_" for c in symbol):
        raise ValueError("Invalid market symbol")
    return symbol


def get_candles(symbol, timeframe, limit=350):
    if timeframe not in TIMEFRAMES:
        raise ValueError("Unsupported timeframe")
    limit = max(50, min(int(limit), 1000))
    end = int(time.time())
    start = end - TIMEFRAMES[timeframe] * limit
    rows = delta_get("/v2/history/candles", {
        "resolution": timeframe, "symbol": symbol, "start": start, "end": end
    })
    candles = []
    for row in rows or []:
        try:
            candles.append({
                "time": int(row["time"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row.get("volume") or 0)
            })
        except (KeyError, TypeError, ValueError):
            continue
    candles.sort(key=lambda item: item["time"])
    return candles


def ema(values, period):
    if not values:
        return []
    alpha = 2.0 / (period + 1.0)
    result = [float(values[0])]
    for value in values[1:]:
        result.append(float(value) * alpha + result[-1] * (1.0 - alpha))
    return result


def rsi(values, period=14):
    if len(values) < 2:
        return [50.0] * len(values)
    gains, losses = 0.0, 0.0
    result = [50.0]
    for index in range(1, len(values)):
        change = values[index] - values[index - 1]
        gains = (gains * (period - 1) + max(change, 0.0)) / period
        losses = (losses * (period - 1) + max(-change, 0.0)) / period
        if losses == 0:
            result.append(100.0 if gains > 0 else 50.0)
        else:
            result.append(100.0 - 100.0 / (1.0 + gains / losses))
    return result


def analyze(candles):
    if len(candles) < 55:
        raise ValueError("At least 55 candles are needed for reliable indicator calculation")
    closes = [item["close"] for item in candles]
    e20, e50 = ema(closes, 20), ema(closes, 50)
    rsi_values = rsi(closes, 14)
    macd_line = [a - b for a, b in zip(ema(closes, 12), ema(closes, 26))]
    macd_signal = ema(macd_line, 9)
    last = closes[-1]
    checks = [
        e20[-1] > e50[-1],
        rsi_values[-1] > 50,
        macd_line[-1] > macd_signal[-1]
    ]
    score = sum(1 if item else -1 for item in checks)
    signal = "BUY" if score == 3 else "SELL" if score == -3 else "WAIT"
    confidence = round(abs(score) / 3 * 100)
    reasons = [
        "EMA 20 above EMA 50" if checks[0] else "EMA 20 below EMA 50",
        "RSI 14: {:.1f}".format(rsi_values[-1]),
        "MACD bullish crossover bias" if checks[2] else "MACD bearish crossover bias"
    ]
    if 45 <= rsi_values[-1] <= 55:
        reasons.append("RSI is near its neutral zone; momentum is not decisive")
    if signal == "WAIT":
        reasons.append("Indicators are mixed; wait for confirmation")
    return {
        "signal": signal, "confidence": confidence, "price": last,
        "ema20": e20[-1], "ema50": e50[-1], "rsi": rsi_values[-1],
        "macd": macd_line[-1], "macd_signal": macd_signal[-1],
        "reasons": reasons,
        "updated": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "disclaimer": "Rule-based technical analysis, not a prediction or guarantee."
    }


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify(ok=True, service="AI Crypto Pro Terminal", version="2.0")


@app.get("/api/markets")
def markets():
    try:
        products = delta_get("/v2/products", {"page_size": 200}, ttl=180)
        output = []
        for product in products or []:
            symbol = product.get("symbol")
            status = str(product.get("trading_status", "")).lower()
            if symbol and status not in ("suspended", "delisted", "expired"):
                output.append({
                    "symbol": symbol,
                    "name": product.get("description") or symbol,
                    "product_id": product.get("id"),
                    "contract_type": product.get("contract_type")
                })
        return jsonify(ok=True, markets=output)
    except Exception as exc:
        return jsonify(ok=False, error=str(exc)), 502


@app.get("/api/history")
def history():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        timeframe = request.args.get("tf") or request.args.get("timeframe") or "5m"
        candles = get_candles(symbol, timeframe, request.args.get("limit", 350))
        return jsonify(ok=True, candles=candles, symbol=symbol, timeframe=timeframe)
    except Exception as exc:
        return jsonify(ok=False, error=str(exc)), 400 if isinstance(exc, ValueError) else 502


@app.get("/api/ticker")
def ticker():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        result = delta_get("/v2/tickers/" + symbol, ttl=3)
        return jsonify(ok=True, ticker=result)
    except Exception as exc:
        return jsonify(ok=False, error=str(exc)), 502


@app.get("/api/orderbook")
def orderbook():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        depth = max(1, min(int(request.args.get("depth", 15)), 50))
        result = delta_get("/v2/l2orderbook/" + symbol, {"depth": depth}, ttl=1)
        return jsonify(ok=True, orderbook=result)
    except Exception as exc:
        return jsonify(ok=False, error=str(exc)), 502


@app.get("/api/analysis")
def analysis():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        timeframe = request.args.get("timeframe") or request.args.get("tf") or "5m"
        candles = get_candles(symbol, timeframe, 250)
        result = analyze(candles)
        return jsonify(ok=True, analysis=result, symbol=symbol, timeframe=timeframe)
    except Exception as exc:
        return jsonify(ok=False, error=str(exc)), 400 if isinstance(exc, ValueError) else 502


@app.get("/api/multi-timeframe")
def multi_timeframe():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        frames = ["5m", "15m", "1h", "4h"]
        output = []
        for timeframe in frames:
            try:
                result = analyze(get_candles(symbol, timeframe, 180))
                output.append({"timeframe": timeframe, "signal": result["signal"], "confidence": result["confidence"], "price": result["price"]})
            except Exception as exc:
                output.append({"timeframe": timeframe, "signal": "UNAVAILABLE", "error": str(exc)})
        return jsonify(ok=True, results=output)
    except Exception as exc:
        return jsonify(ok=False, error=str(exc)), 400


@app.get("/api/trading/status")
def trading_status():
    configured = bool(os.getenv("DELTA_API_KEY") and os.getenv("DELTA_API_SECRET"))
    # Real order placement intentionally remains locked until account authentication,
    # CSRF protection, explicit per-order confirmation and risk limits are implemented.
    return jsonify(
        ok=True, real_trading_enabled=False,
        credentials_configured=configured,
        message="Real trading is locked. Paper trading and analysis only."
    )


@app.errorhandler(404)
def not_found(_error):
    if request.path.startswith("/api/"):
        return jsonify(ok=False, error="API endpoint not found"), 404
    return "Page not found", 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
