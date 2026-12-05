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
    assert b"AI CRYPTO PRO TERMINAL" in response.data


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
