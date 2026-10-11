"""Regression tests for the Setup Scan's Chartink-equivalent branches."""

import pandas as pd

from app.engines.research import setup


def _valid_sma100_only_history(days: int = 150) -> pd.DataFrame:
    """Create a liquid setup with enough history for SMA100 but not SMA200.

    The final bar is above SMA50/SMA100, has a strong close, and follows an
    alternating series so yesterday's Wilder RSI(7) remains below 60.
    """
    closes = [100.0 + (0.1 if index % 2 == 0 else -0.1) for index in range(days - 1)]
    closes.append(100.2)
    frame = pd.DataFrame(
        {
            "symbol": "SMA100ONLY",
            "date": pd.date_range("2026-01-01", periods=days, freq="B"),
            "close": closes,
            "high": [close + 1 for close in closes],
            "low": [close - 1 for close in closes],
            "volume": 3_000_000,
        }
    )
    return frame


def test_setup_accepts_valid_sma100_branch_without_sma200(monkeypatch):
    """SMA200 may be unavailable: Chartink permits the valid SMA100 branch."""
    monkeypatch.setattr(setup, "_load_all_prices", _valid_sma100_only_history)

    alerts = setup.compute_setup_alerts()

    assert [alert["symbol"] for alert in alerts] == ["SMA100ONLY"]


def test_setup_needs_sma100_history(monkeypatch):
    """The scanner must still wait until its 100-day calculations are valid."""
    monkeypatch.setattr(setup, "_load_all_prices", lambda: _valid_sma100_only_history(days=99))

    assert setup.compute_setup_alerts() == []
