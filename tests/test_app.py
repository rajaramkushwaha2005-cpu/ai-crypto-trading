import app as terminal

def test_home_serves_dashboard():
    response = terminal.app.test_client().get("/")
    assert response.status_code == 200
    assert b"AI CRYPTO PRO TERMINAL" in response.data

def test_history_accepts_timeframe_alias(monkeypatch):
    monkeypatch.setattr(terminal, "get_candles", lambda symbol, timeframe, limit: [{"time": 1, "open": 1, "high": 2, "low": 1, "close": 2, "volume": 3}])
    response = terminal.app.test_client().get("/api/history?symbol=BTCUSD&timeframe=15m")
    assert response.status_code == 200
    assert response.get_json()["timeframe"] == "15m"

def test_analysis_endpoint(monkeypatch):
    sample = [{"time": i, "open": 100+i, "high": 102+i, "low": 99+i, "close": 101+i, "volume": 1} for i in range(60)]
    monkeypatch.setattr(terminal, "get_candles", lambda *args: sample)
    response = terminal.app.test_client().get("/api/analysis?symbol=BTCUSD&tf=5m")
    assert response.status_code == 200
    assert response.get_json()["analysis"]["signal"] in ("BUY", "SELL", "WAIT")

def test_real_trading_is_locked():
    response = terminal.app.test_client().get("/api/trading/status")
    assert response.status_code == 200
    assert response.get_json()["real_trading_enabled"] is False
