"""Regression checks for the user-supplied IPO/new listing formula."""

import pandas as pd

from app.engines.research import ipo


def _series(symbol: str, days: int, close: float = 100.0) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": symbol,
            "date": pd.date_range("2026-01-01", periods=days, freq="B"),
            "close": close,
        }
    )


def test_ipo_includes_exactly_120_completed_bars(monkeypatch):
    frame = _series("STOCK120", 120)
    monkeypatch.setattr(ipo, "_load_all_prices", lambda: frame)

    alerts = ipo.compute_ipo_alerts()

    assert [alert["symbol"] for alert in alerts] == ["STOCK120"]
    assert alerts[0]["days_listed"] == 120


def test_ipo_excludes_a_series_with_a_positive_close_120_days_ago(monkeypatch):
    monkeypatch.setattr(ipo, "_load_all_prices", lambda: _series("OLDEST", 121))

    assert ipo.compute_ipo_alerts() == []


def test_ipo_marks_rights_issue_symbols_as_non_stock_series():
    assert ipo._is_rights_issue("KSHITIJ-RE")
    assert ipo._is_rights_issue("DUCON-RE1")
    assert not ipo._is_rights_issue("KSHITIJ")
