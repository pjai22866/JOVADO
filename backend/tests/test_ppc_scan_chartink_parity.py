"""Regression coverage for PPC's supplied Chartink conditions."""

import pandas as pd

from app.engines.research import ppc


def _valid_low_share_volume_history() -> pd.DataFrame:
    """A valid ₹70 Cr turnover PPC candidate with under 50k average shares.

    Chartink's supplied rule has a turnover requirement only; it does not
    impose a separate raw-share-volume floor.
    """
    days = 205
    closes = [1_000_000.0] * days
    closes[-1] = 1_001_000.0
    highs = [1_000_100.0] * days
    lows = [999_900.0] * days
    highs[-1] = 1_001_500.0
    lows[-1] = 1_000_000.0
    volumes = [1_000.0] * days
    volumes[-1] = 2_000.0
    return pd.DataFrame(
        {
            "symbol": "LOWVOLVALID",
            "date": pd.date_range("2025-01-01", periods=days, freq="B"),
            "close": closes,
            "high": highs,
            "low": lows,
            "volume": volumes,
        }
    )


def test_ppc_has_no_extra_raw_volume_floor(monkeypatch):
    monkeypatch.setattr(ppc, "_load_all_prices", _valid_low_share_volume_history)

    alerts = ppc.compute_ppc_alerts()

    assert [alert["symbol"] for alert in alerts] == ["LOWVOLVALID"]
