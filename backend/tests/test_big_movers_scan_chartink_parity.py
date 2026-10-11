"""Regression coverage for the supplied Big Movers Chartink rule."""

import pandas as pd

from app.engines.research import big_movers


def _history(symbol: str, *, close: float, volume: float) -> pd.DataFrame:
    days = 130
    # Keep the 100 low inside the trailing 126-session window, not just in
    # the oldest four rows that Chartink's 126-day minimum does not inspect.
    lows = [160.0] * days
    lows[4] = 100.0
    return pd.DataFrame(
        {
            "symbol": symbol,
            "date": pd.date_range("2026-01-01", periods=days, freq="B"),
            "low": lows,
            "close": [close] * days,
            "volume": [volume] * days,
        }
    )


def test_big_movers_uses_strict_70_percent_low_and_turnover_conditions(monkeypatch):
    # 171 is strictly above 1.7 * 100, with well above ₹7 Cr daily turnover.
    passing = _history("MOVERPASS", close=171.0, volume=1_000_000.0)
    # Exact 70% from the low is not enough because Chartink uses `>`.
    boundary_move = _history("MOVEBOUNDARY", close=170.0, volume=1_000_000.0)
    # A strong move still fails when both turnover averages are below ₹7 Cr.
    weak_turnover = _history("TURNOVERFAIL", close=171.0, volume=400_000.0)
    source = pd.concat([passing, boundary_move, weak_turnover], ignore_index=True)
    monkeypatch.setattr(big_movers, "_load_all_prices", lambda: source)

    alerts = big_movers.compute_big_movers_alerts()

    assert [alert["symbol"] for alert in alerts] == ["MOVERPASS"]
