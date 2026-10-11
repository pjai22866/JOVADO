"""Regression coverage for the supplied S/R Swing Wave Chartink rule."""

import pandas as pd

from app.engines.research import sr_swave


def _daily_history() -> pd.DataFrame:
    days = 800
    return pd.DataFrame(
        {
            "symbol": "LOWVOLRSI",
            "date": pd.date_range("2023-01-02", periods=days, freq="B"),
            "open": [100.0] * days,
            "high": [101.0] * days,
            "low": [99.0] * days,
            "close": [100.0] * days,
            # Deliberately below the former raw-volume gate.  The supplied
            # Chartink formula has no volume criterion.
            "volume": [1.0] * days,
        }
    )


def _rising_rsi(close: pd.Series, n: int = 9) -> pd.Series:
    result = pd.Series([60.0] * len(close), index=close.index)
    result.iloc[-2:] = [61.0, 62.0]
    return result


def _wma_below_rsi(series: pd.Series, n: int = 21) -> pd.Series:
    return pd.Series([55.0] * len(series), index=series.index)


def _resample_frame(periods: int) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.date_range("2024-01-01", periods=periods, freq="W"),
            "open": [100.0] * periods,
            "high": [101.0] * periods,
            "low": [99.0] * periods,
            "close": [100.0] * periods,
            "volume": [1.0] * periods,
        }
    )


def test_sr_swave_has_no_extra_raw_volume_filter(monkeypatch):
    monkeypatch.setattr(sr_swave, "_load_all_prices_deep", _daily_history)
    monkeypatch.setattr(sr_swave, "_wilder_rsi", _rising_rsi)
    monkeypatch.setattr(sr_swave, "_wma", _wma_below_rsi)
    monkeypatch.setattr(sr_swave, "_to_weekly", lambda _g: _resample_frame(30))
    monkeypatch.setattr(sr_swave, "_to_monthly", lambda _g: _resample_frame(25))

    alerts = sr_swave.compute_sr_swave_alerts()

    assert [alert["symbol"] for alert in alerts] == ["LOWVOLRSI"]
