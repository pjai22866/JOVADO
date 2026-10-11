"""Regression coverage for Bullish Swing's supplied Chartink OHLCV rule."""

import numpy as np
import pandas as pd

from app.engines.research import bullish_swing


def _history(symbol: str, final_six: list[float]) -> pd.DataFrame:
    # 245 earlier candles + the trailing six gives the required 251 rows.
    closes = list(np.linspace(100.0, 180.0, 245)) + final_six
    return pd.DataFrame(
        {
            "symbol": symbol,
            "date": pd.date_range("2025-01-01", periods=len(closes), freq="B"),
            "high": [close + 1.0 for close in closes],
            "close": closes,
            "volume": [100_000.0] * len(closes),
        }
    )


def test_bullish_swing_allows_negative_pullback_but_rejects_positive_spike(monkeypatch):
    allowed_pullback = _history(
        "NEGATIVE_PULLBACK_ALLOWED",
        [180.0, 184.0, 176.0, 179.0, 182.0, 185.0],
    )
    rejected_spike = _history(
        "POSITIVE_SPIKE_REJECTED",
        [180.0, 182.0, 184.0, 186.0, 188.0, 194.0],
    )
    monkeypatch.setattr(
        bullish_swing,
        "_load_all_prices",
        lambda: pd.concat([allowed_pullback, rejected_spike], ignore_index=True),
    )

    alerts = bullish_swing.compute_bullish_swing_alerts()

    assert [alert["symbol"] for alert in alerts] == ["NEGATIVE_PULLBACK_ALLOWED"]


def test_bullish_swing_needs_250_completed_prior_candles(monkeypatch):
    insufficient_history = _history("TOO_NEW", [180.0, 184.0, 176.0, 179.0, 182.0, 185.0]).iloc[1:]
    monkeypatch.setattr(bullish_swing, "_load_all_prices", lambda: insufficient_history)

    assert bullish_swing.compute_bullish_swing_alerts() == []
