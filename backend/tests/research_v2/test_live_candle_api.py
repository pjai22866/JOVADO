from fastapi.testclient import TestClient

import app.api.chart_intelligence as chart_api
from app.core.config import settings
from app.main import app


def test_live_candle_endpoint_is_credential_safe_when_token_is_missing(monkeypatch) -> None:
    monkeypatch.setattr(settings, "upstox_access_token", None)
    monkeypatch.setattr(chart_api, "get_active_token", lambda _db: None)

    response = TestClient(app).post(
        "/api/v1/chart-intelligence/live-candle",
        json={"symbol": "RELIANCE", "timeframe": "M"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "UNAVAILABLE"
    assert payload["developing_candle"] is None
    assert payload["timeframe"] == "M"
    assert "token" in payload["message"].lower()
    assert "access_token_not_configured" in payload["quality_flags"]
