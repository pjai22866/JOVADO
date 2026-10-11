"""Regression coverage for Industry Strong's Chartink trend branches."""

import pandas as pd

from app.engines.research import ind_strong


def _valid_sma100_only_history(days: int = 150) -> pd.DataFrame:
    """A liquid Industry Strong candidate that has SMA100 but no SMA200."""
    closes = [100.0 + (0.1 if index % 2 == 0 else -0.1) for index in range(days - 1)]
    closes.append(100.2)
    return pd.DataFrame(
        {
            "symbol": "SMA100ONLY",
            "date": pd.date_range("2026-01-01", periods=days, freq="B"),
            "close": closes,
            "high": [close + 1.0 for close in closes],
            "low": [close - 1.0 for close in closes],
            # ₹600 Cr average daily turnover at a ₹100 share price.
            "volume": 6_000_000,
        }
    )


def test_industry_strong_accepts_valid_sma100_branch_without_sma200(monkeypatch):
    """Chartink's SMA100 OR SMA200 condition must not require SMA200."""
    monkeypatch.setattr(ind_strong, "_load_all_prices", _valid_sma100_only_history)

    alerts = ind_strong.compute_ind_strong_alerts()

    assert [alert["symbol"] for alert in alerts] == ["SMA100ONLY"]


def test_industry_strong_requires_sma100_history(monkeypatch):
    monkeypatch.setattr(ind_strong, "_load_all_prices", lambda: _valid_sma100_only_history(days=99))

    assert ind_strong.compute_ind_strong_alerts() == []
