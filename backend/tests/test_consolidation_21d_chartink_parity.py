"""Regression coverage for the supplied Chartink 21-Day Consolidation rule."""

import pandas as pd

from app.engines.research import consolidation_21d


def _history(symbol: str, *, final_volume: float = 200.0) -> pd.DataFrame:
    """A 30%-wide base that breaks out today with 21-day volume expansion."""
    closes = [80.0, 80.0, 80.0, 70.0] + [100.0] * 20 + [101.0]
    volumes = [100.0] * 24 + [final_volume]
    return pd.DataFrame(
        {
            "symbol": symbol,
            "date": pd.date_range("2026-09-07", periods=len(closes), freq="B"),
            "close": closes,
            "volume": volumes,
        }
    )


def test_21d_consolidation_matches_chartink_boundaries(monkeypatch):
    """30% range and prior close equality are allowed; volume must be strict."""
    qualifying = _history("QUALIFIES")
    # 2000 + x over 21 bars, where x == 1.5 * SMA(21), must not qualify.
    volume_at_exact_threshold = 3000.0 / 19.5
    volume_equal = _history("VOLUME_EQUAL", final_volume=volume_at_exact_threshold)
    source = pd.concat([qualifying, volume_equal], ignore_index=True)
    monkeypatch.setattr(consolidation_21d, "_load_all_prices", lambda: source)

    alerts = consolidation_21d.compute_consolidation_21d_alerts()

    assert [alert["symbol"] for alert in alerts] == ["QUALIFIES"]
    assert alerts[0]["high_21d"] == 100.0
    assert alerts[0]["range_pct"] == 30.0
    assert alerts[0]["vol_x_avg"] == 1.91
