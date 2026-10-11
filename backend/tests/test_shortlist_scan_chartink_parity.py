"""Regression coverage for Shortlist Scan's Chartink trend branches."""

import pandas as pd

from app.engines.research import shortlist


def _valid_sma100_only_history(days: int = 150) -> pd.DataFrame:
    """A liquid, contracting valid Shortlist candidate without SMA200 data."""
    closes = [100.0 + (0.1 if index % 2 == 0 else -0.1) for index in range(days - 1)]
    closes.append(100.2)
    frame = pd.DataFrame(
        {
            "symbol": "SMA100ONLY",
            "date": pd.date_range("2026-01-01", periods=days, freq="B"),
            "close": closes,
            # Earlier wider candles make the final bar a valid ATR contraction.
            "high": [close + (2.0 if index < days - 1 else 0.2) for index, close in enumerate(closes)],
            "low": [close - (2.0 if index < days - 1 else 0.2) for index, close in enumerate(closes)],
            "volume": 3_000_000,
        }
    )
    return frame


def test_shortlist_accepts_valid_sma100_branch_without_sma200(monkeypatch):
    """Chartink's OR condition must not force 200 days of price history."""
    monkeypatch.setattr(shortlist, "_load_all_prices", _valid_sma100_only_history)

    alerts = shortlist.compute_shortlist_alerts()

    assert [alert["symbol"] for alert in alerts] == ["SMA100ONLY"]


def test_shortlist_requires_sma100_history(monkeypatch):
    monkeypatch.setattr(shortlist, "_load_all_prices", lambda: _valid_sma100_only_history(days=99))

    assert shortlist.compute_shortlist_alerts() == []
