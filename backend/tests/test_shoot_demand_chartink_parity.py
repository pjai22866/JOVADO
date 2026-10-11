"""Regression coverage for the supplied Chartink Shoot Demand rule."""

import pandas as pd

from app.engines.research import shoot_demand


def test_shoot_demand_matches_five_percent_move_after_two_quiet_days(monkeypatch):
    frame = pd.DataFrame(
        [
            {"symbol": "PASS", "date": "2026-10-06", "close": 100.0},
            {"symbol": "PASS", "date": "2026-10-07", "close": 102.0},
            {"symbol": "PASS", "date": "2026-10-08", "close": 101.0},
            {"symbol": "PASS", "date": "2026-10-09", "close": 107.0},
            {"symbol": "TOO_VOLATILE", "date": "2026-10-06", "close": 100.0},
            {"symbol": "TOO_VOLATILE", "date": "2026-10-07", "close": 107.0},
            {"symbol": "TOO_VOLATILE", "date": "2026-10-08", "close": 101.0},
            {"symbol": "TOO_VOLATILE", "date": "2026-10-09", "close": 107.0},
        ]
    )
    monkeypatch.setattr(shoot_demand, "_load_all_prices", lambda: frame)

    alerts = shoot_demand.compute_shoot_demand_alerts()

    assert [alert["symbol"] for alert in alerts] == ["PASS"]
    assert alerts[0]["today_gain_pct"] == 5.94
