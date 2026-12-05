import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as terminal


def sample_candles(count=80):
    return [
        {
            "time": i * 300,
            "open": 100 + i,
            "high": 102 + i,
            "low": 99 + i,
            "close": 101 + i,
            "volume": 10,
        }
        for i in range(count)
    ]


def test_home_serves_dashboard():
    response = terminal.app.test_client().get("/")
    assert response.status_code == 200
    assert b"AI MULTI-MARKET PRO TERMINAL" in response.data


def test_history_accepts_timeframe_alias(monkeypatch):
    monkeypatch.setattr(
        terminal, "get_candles",
        lambda symbol, timeframe, limit: sample_candles(60),
    )
    response = terminal.app.test_client().get(
        "/api/history?symbol=BTCUSD&timeframe=15m"
    )
    assert response.status_code == 200
    assert response.get_json()["timeframe"] == "15m"


def test_history_rejects_unsupported_timeframe():
    response = terminal.app.test_client().get(
        "/api/history?symbol=BTCUSD&tf=2m"
    )
    assert response.status_code == 400


def test_history_rejects_invalid_symbol():
    response = terminal.app.test_client().get(
        "/api/history?symbol=BTCUSD%2F..%2Fsecret&tf=5m"
    )
    assert response.status_code == 400


def test_analysis_endpoint(monkeypatch):
    monkeypatch.setattr(
        terminal, "get_candles",
        lambda *args: sample_candles(80),
    )
    response = terminal.app.test_client().get(
        "/api/analysis?symbol=BTCUSD&tf=5m"
    )
    assert response.status_code == 200
    analysis = response.get_json()["analysis"]
    assert analysis["signal"] in ("BUY", "SELL", "WAIT")
    assert 0 <= analysis["confidence"] <= 100
    assert analysis["confidence"] == 100


def test_rsi_stays_in_valid_range():
    values = [float(i) for i in range(40)]
    result = terminal.rsi(values)
    assert len(result) == len(values)
    assert all(0 <= value <= 100 for value in result)
    assert result[-1] == 100


def test_real_trading_is_locked():
    response = terminal.app.test_client().get("/api/trading/status")
    assert response.status_code == 200
    assert response.get_json()["real_trading_enabled"] is False



def test_markets_only_returns_live_perpetual_contracts(monkeypatch):
    captured = {}

    def fake_delta_get(path, params=None, ttl=0):
        captured.update(params or {})
        return [
            {"symbol": "C-BTC-32000-290127", "contract_type": "call_options", "state": "live"},
            {"symbol": "BTCUSD", "contract_type": "perpetual_futures", "state": "live"},
            {"symbol": "ETHUSD", "contract_type": "perpetual_futures", "state": "expired"},
        ]

    monkeypatch.setattr(terminal, "delta_get", fake_delta_get)
    response = terminal.app.test_client().get("/api/markets")
    assert response.status_code == 200
    symbols = [item["symbol"] for item in response.get_json()["markets"]]
    assert symbols == ["BTCUSD"]
    assert captured["contract_types"] == "perpetual_futures"
    assert captured["states"] == "live"


def test_universal_stock_history_uses_configured_provider(monkeypatch):
    monkeypatch.setattr(terminal, "TWELVEDATA_KEY", "test-key")
    captured = {}
    def fake_external_json(url, params=None, ttl=0):
        captured.update(params or {})
        return {
            "values": [
                {"datetime": "2026-12-04", "open": "10", "high": "12", "low": "9", "close": "11", "volume": "100"}
            ]
        }
    monkeypatch.setattr(terminal, "external_json", fake_external_json)
    response = terminal.app.test_client().get(
        "/api/universal-history?asset=stock&symbol=INFY&exchange=NSE&tf=1d"
    )
    assert response.status_code == 200
    candle = response.get_json()["candles"][0]
    assert candle["close"] == 11.0
    assert candle["volume"] == 100.0
    assert captured["timezone"] == "UTC"


def test_stock_search_requires_server_side_key(monkeypatch):
    monkeypatch.setattr(terminal, "TWELVEDATA_KEY", "")
    response = terminal.app.test_client().get("/api/universal-search?q=RELIANCE&asset=stocks")
    assert response.status_code == 502
    assert "TWELVEDATA_API_KEY" in response.get_json()["error"]


def test_universal_search_crypto(monkeypatch):
    monkeypatch.setattr(terminal, "delta_get", lambda *args, **kwargs: [
        {"symbol": "BTCUSD", "description": "Bitcoin", "contract_type": "perpetual_futures", "state": "live"}
    ])
    monkeypatch.setattr(terminal, "external_json", lambda *args, **kwargs: {
        "symbols": [{"symbol": "BTCUSDT", "baseAsset": "BTC", "quoteAsset": "USDT", "status": "TRADING"}]
    })
    response = terminal.app.test_client().get("/api/universal-search?q=BTC&asset=crypto")
    assert response.status_code == 200
    assert {x["symbol"] for x in response.get_json()["results"]} == {"BTCUSD", "BTCUSDT"}


def test_universal_history_rejects_unknown_asset():
    response = terminal.app.test_client().get(
        "/api/universal-history?asset=forex&symbol=EURUSD&tf=5m"
    )
    assert response.status_code == 400
    assert "Asset must be crypto or stock" in response.get_json()["error"]
