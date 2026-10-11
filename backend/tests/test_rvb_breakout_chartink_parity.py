"""Regression coverage for the single Chartink-derived RVB Breakout engine."""

import pandas as pd

from app.engines.research import rvb_breakout


def test_rvb_breakout_uses_fresh_breakout_and_four_prior_contraction_days(monkeypatch):
    """The Chartink rule has no raw-volume threshold, so low volume passes."""
    closes = [100.0] * 60 + [102.0]
    frame = pd.DataFrame(
        {
            "symbol": "RVBTEST",
            "date": pd.date_range("2026-01-01", periods=len(closes), freq="B"),
            "close": closes,
        }
    )
    monkeypatch.setattr(rvb_breakout, "_load_all_prices", lambda: frame)

    alerts = rvb_breakout.compute_rvb_breakout_alerts()

    assert [alert["symbol"] for alert in alerts] == ["RVBTEST"]
    assert alerts[0]["close"] == 102.0
