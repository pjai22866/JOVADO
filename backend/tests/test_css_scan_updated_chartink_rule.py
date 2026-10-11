"""Regression coverage for the user-supplied updated CSS rule."""

import pandas as pd

from app.engines.research import css


def _qualifying_history(days: int = 150) -> pd.DataFrame:
    closes = [100.0 + (0.1 if index % 2 == 0 else -0.1) for index in range(days - 1)]
    closes.append(100.2)
    return pd.DataFrame(
        {
            "symbol": "CSSMATCH",
            "date": pd.date_range("2026-01-01", periods=days, freq="B"),
            "close": closes,
            "high": [close + (2.0 if index < days - 1 else 0.2) for index, close in enumerate(closes)],
            "low": [close - (2.0 if index < days - 1 else 0.2) for index, close in enumerate(closes)],
            "volume": 2_000_000,
        }
    )


def test_updated_css_emits_a_liquid_contraction_candidate(monkeypatch):
    monkeypatch.setattr(css, "_load_all_prices", _qualifying_history)

    alerts = css.compute_css_alerts()

    assert [alert["symbol"] for alert in alerts] == ["CSSMATCH"]
    assert alerts[0]["turnover_cr"] > 10


def test_updated_css_requires_the_sma100_history_used_by_its_rule(monkeypatch):
    monkeypatch.setattr(css, "_load_all_prices", lambda: _qualifying_history(days=99))

    assert css.compute_css_alerts() == []
