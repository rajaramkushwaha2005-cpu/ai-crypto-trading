import math
import os
import time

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
SESSION.headers.update({"Accept": "application/json", "User-Agent": "AI-Crypto-Pro-Terminal/2.1"})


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
        if len(CACHE) > 500:
            expired = [item for item, entry in CACHE.items() if now - entry["time"] > 300]
            for item in expired:
                CACHE.pop(item, None)
            if len(CACHE) > 500:
                CACHE.pop(next(iter(CACHE)))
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
    try:
        limit = max(55, min(int(limit), 1000))
    except (TypeError, ValueError):
        raise ValueError("Limit must be a whole number")
    end = int(time.time())
    start = end - TIMEFRAMES[timeframe] * limit
    rows = delta_get("/v2/history/candles", {
        "resolution": timeframe, "symbol": symbol, "start": start, "end": end
    }, ttl=2)
    by_time = {}
    for row in rows or []:
        try:
            candle = {
                "time": int(row["time"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row.get("volume") or 0)
            }
            values = [candle[k] for k in ("open", "high", "low", "close", "volume")]
            if not all(math.isfinite(v) for v in values):
                continue
            if candle["low"] > min(candle["open"], candle["close"]) or candle["high"] < max(candle["open"], candle["close"]):
                continue
            if candle["low"] > candle["high"] or candle["volume"] < 0:
                continue
            by_time[candle["time"]] = candle
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return [by_time[t] for t in sorted(by_time)][-limit:]


def ema(values, period):
    if not values:
        return []
    alpha = 2.0 / (period + 1.0)
    result = [float(values[0])]
    for value in values[1:]:
        result.append(float(value) * alpha + result[-1] * (1.0 - alpha))
    return result


def rsi(values, period=14):
    if len(values) <= period:
        return [50.0] * len(values)
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = sum(max(change, 0.0) for change in changes[:period]) / period
    losses = sum(max(-change, 0.0) for change in changes[:period]) / period
    result = [50.0] * period

    def current_rsi(avg_gain, avg_loss):
        if avg_loss == 0:
            return 100.0 if avg_gain > 0 else 50.0
        return 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))

    result.append(current_rsi(gains, losses))
    for change in changes[period:]:
        gains = (gains * (period - 1) + max(change, 0.0)) / period
        losses = (losses * (period - 1) + max(-change, 0.0)) / period
        result.append(current_rsi(gains, losses))
    return result


def analyze(candles):
    if len(candles) < 55:
        raise ValueError("At least 55 candles are needed for indicator calculation")
    closes = [item["close"] for item in candles]
    e20, e50 = ema(closes, 20), ema(closes, 50)
    rsi_values = rsi(closes, 14)
    macd_line = [a - b for a, b in zip(ema(closes, 12), ema(closes, 26))]
    macd_signal = ema(macd_line, 9)
    checks = [
        e20[-1] > e50[-1],
        rsi_values[-1] > 50,
        macd_line[-1] > macd_signal[-1]
    ]
    bullish_votes = sum(checks)
    bearish_votes = len(checks) - bullish_votes
    signal = "BUY" if bullish_votes == 3 else "SELL" if bearish_votes == 3 else "WAIT"
    agreement = round(max(bullish_votes, bearish_votes) / len(checks) * 100)
    reasons = [
        "EMA 20 above EMA 50" if checks[0] else "EMA 20 below EMA 50",
        "RSI 14: {:.1f}".format(rsi_values[-1]),
        "MACD bullish momentum" if checks[2] else "MACD bearish momentum"
    ]
    if 45 <= rsi_values[-1] <= 55:
        reasons.append("RSI is near its neutral zone; momentum is not decisive")
    if signal == "WAIT":
        reasons.append("Indicators are mixed; wait for confirmation")
    return {
        "signal": signal, "confidence": agreement, "agreement": agreement,
        "bullish_votes": bullish_votes, "bearish_votes": bearish_votes,
        "price": closes[-1], "ema20": e20[-1], "ema50": e50[-1],
        "rsi": rsi_values[-1], "macd": macd_line[-1],
        "macd_signal": macd_signal[-1], "reasons": reasons,
        "updated": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "disclaimer": "Rule-based technical analysis, not a prediction or guarantee."
    }


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify(ok=True, service="AI Crypto Pro Terminal", version="2.1")


@app.get("/api/markets")
def markets():
    try:
        products = delta_get(
            "/v2/products",
            {"contract_types": "perpetual_futures", "states": "live", "page_size": 500},
            ttl=180
        )
        output = []
        for product in products or []:
            symbol = product.get("symbol")
            contract_type = product.get("contract_type") or product.get("product_type")
            state = str(product.get("state") or product.get("trading_status") or "live").lower()
            # Keep the chart selector focused on active perpetual markets. Options
            # often have sparse/no traded candles and were making the chart appear blank.
            if symbol and contract_type == "perpetual_futures" and state == "live":
                output.append({
                    "symbol": symbol, "name": product.get("description") or symbol,
                    "product_id": product.get("id"), "contract_type": contract_type
                })
        output.sort(key=lambda item: (item["symbol"] != "BTCUSD", item["symbol"]))
        return jsonify(ok=True, markets=output)
    except (requests.RequestException, ValueError, DeltaAPIError) as exc:
        app.logger.warning("Market list request failed: %s", exc)
        return jsonify(ok=False, error="Market list is temporarily unavailable"), 502


@app.get("/api/history")
def history():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        timeframe = request.args.get("tf") or request.args.get("timeframe") or "5m"
        candles = get_candles(symbol, timeframe, request.args.get("limit", 350))
        return jsonify(ok=True, candles=candles, symbol=symbol, timeframe=timeframe)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    except (requests.RequestException, DeltaAPIError, KeyError, TypeError, ValueError) as exc:
        app.logger.warning("Candle request failed: %s", exc)
        return jsonify(ok=False, error="Market candle data is temporarily unavailable"), 502


@app.get("/api/ticker")
def ticker():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        result = delta_get("/v2/tickers/" + symbol, ttl=3)
        return jsonify(ok=True, ticker=result)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    except (requests.RequestException, DeltaAPIError) as exc:
        app.logger.warning("Ticker request failed: %s", exc)
        return jsonify(ok=False, error="Ticker data is temporarily unavailable"), 502


@app.get("/api/orderbook")
def orderbook():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        try:
            depth = max(1, min(int(request.args.get("depth", 15)), 50))
        except ValueError:
            raise ValueError("Depth must be a whole number")
        result = delta_get("/v2/l2orderbook/" + symbol, {"depth": depth}, ttl=1)
        return jsonify(ok=True, orderbook=result)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    except (requests.RequestException, DeltaAPIError) as exc:
        app.logger.warning("Order book request failed: %s", exc)
        return jsonify(ok=False, error="Order book is temporarily unavailable"), 502


@app.get("/api/analysis")
def analysis():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        timeframe = request.args.get("timeframe") or request.args.get("tf") or "5m"
        result = analyze(get_candles(symbol, timeframe, 250))
        return jsonify(ok=True, analysis=result, symbol=symbol, timeframe=timeframe)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    except (requests.RequestException, DeltaAPIError) as exc:
        app.logger.warning("Analysis request failed: %s", exc)
        return jsonify(ok=False, error="Analysis data is temporarily unavailable"), 502


@app.get("/api/multi-timeframe")
def multi_timeframe():
    try:
        symbol = safe_symbol(request.args.get("symbol"))
        output = []
        for timeframe in ("5m", "15m", "1h", "4h"):
            try:
                result = analyze(get_candles(symbol, timeframe, 180))
                output.append({
                    "timeframe": timeframe, "signal": result["signal"],
                    "confidence": result["confidence"], "price": result["price"]
                })
            except (ValueError, requests.RequestException, DeltaAPIError) as exc:
                app.logger.info("MTF %s unavailable: %s", timeframe, exc)
                output.append({"timeframe": timeframe, "signal": "UNAVAILABLE", "error": "Data unavailable"})
        return jsonify(ok=True, results=output)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400


@app.get("/api/trading/status")
def trading_status():
    # Real order placement intentionally remains locked until a secure approval
    # workflow and exchange account safeguards have been implemented.
    return jsonify(
        ok=True, real_trading_enabled=False,
        message="Real trading is locked. Analysis and paper trading only."
    )


@app.errorhandler(404)
def not_found(_error):
    if request.path.startswith("/api/"):
        return jsonify(ok=False, error="API endpoint not found"), 404
    return "Page not found", 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
