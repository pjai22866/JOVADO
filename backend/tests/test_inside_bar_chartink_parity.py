"""Regression coverage for the supplied Chartink Inside Bar thresholds."""

import pandas as pd

from app.engines.research import inside_bar


def _bars(symbol: str, *, close: float, volume: float) -> list[dict]:
    return [
        {"symbol": symbol, "date": "2026-10-08", "high": 110.0, "low": 100.0, "close": 105.0, "volume": 200_000.0},
        {"symbol": symbol, "date": "2026-10-09", "high": 109.0, "low": 101.0, "close": close, "volume": volume},
    ]


def test_inside_bar_chartink_thresholds_are_strict(monkeypatch):
    frame = pd.DataFrame(
        _bars("PASS", close=101.0, volume=100_001.0)
        + _bars("CLOSE_EQUAL", close=100.0, volume=100_001.0)
        + _bars("VOLUME_EQUAL", close=101.0, volume=100_000.0)
    )
    monkeypatch.setattr(inside_bar, "_load_all_prices", lambda: frame)

    alerts = inside_bar.compute_inside_bar_alerts()

    assert [alert["symbol"] for alert in alerts] == ["PASS"]
