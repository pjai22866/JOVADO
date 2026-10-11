"""Regression coverage for the supplied Chartink Daily Breakout rule."""

import pandas as pd

from app.engines.research import daily_breakout


def test_daily_breakout_has_no_extra_raw_volume_floor(monkeypatch):
    closes = [100.0] * 20 + [101.0]
    frame = pd.DataFrame(
        {
            "symbol": "BREAKTEST",
            "date": pd.date_range("2026-09-11", periods=len(closes), freq="B"),
            "close": closes,
            "volume": [1.0] * 20 + [2.0],
        }
    )
    monkeypatch.setattr(daily_breakout, "_load_all_prices", lambda: frame)

    alerts = daily_breakout.compute_daily_breakout_alerts()

    assert [alert["symbol"] for alert in alerts] == ["BREAKTEST"]
    assert alerts[0]["high_20d"] == 100.0
    assert alerts[0]["vol_x_avg"] == 2.0
