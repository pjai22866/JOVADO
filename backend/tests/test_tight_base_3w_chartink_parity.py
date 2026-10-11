"""Regression coverage for the supplied Chartink 3-Week Tight Base rule."""

import numpy as np
import pandas as pd

from app.engines.research import tight_base_3w


def test_tight_base_3w_has_no_extra_raw_volume_gate(monkeypatch):
    """Chartink requires only positive daily volume and quiet prior weekly volume."""
    dates = pd.date_range("2026-01-05", periods=200, freq="B")
    close = np.linspace(100.0, 120.0, len(dates))
    frame = pd.DataFrame(
        {
            "symbol": "TIGHTTEST",
            "date": dates,
            "open": close,
            "high": close + 0.5,
            "low": close - 0.5,
            "close": close,
            "volume": 1.0,
        }
    )
    weekly = tight_base_3w._to_weekly(frame)
    prior_week_end = weekly.iloc[-2]["date"]
    frame.loc[(frame["date"] > prior_week_end - pd.Timedelta(days=7)) & (frame["date"] <= prior_week_end), "volume"] = 0.1
    monkeypatch.setattr(tight_base_3w, "_load_all_prices", lambda: frame)

    alerts = tight_base_3w.compute_tight_base_3w_alerts()

    assert [alert["symbol"] for alert in alerts] == ["TIGHTTEST"]
    assert alerts[0]["ratio_3w"] < 1.15
