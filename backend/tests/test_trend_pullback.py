import pandas as pd

from app.engines.research.trend_pullback import read_40_pullback, read_trend_support


def _frame(closes: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "DATE": pd.date_range("2026-01-01", periods=len(closes), freq="h"),
            "open": closes,
            "high": [close + 0.5 for close in closes],
            "low": [close - 0.5 for close in closes],
            "close": closes,
        }
    )


def test_active_parent_trend_holds_50_after_latest_60_leg():
    closes = [100 + index for index in range(55)]
    closes += [155 - index * 0.25 for index in range(12)]
    closes += [152 + index * 0.4 for index in range(12)]

    read = read_trend_support(_frame(closes), "1d")

    assert read.state == "ACTIVE_60_SUPPORT"
    assert read.rsi is not None and read.rsi >= 50


def test_lower_timeframe_reports_completed_pullback_not_no_setup():
    closes = [100 + index for index in range(55)]
    closes += [155 - index * 0.8 for index in range(22)]
    closes += [137 + (index % 2) * 0.2 for index in range(8)]
    closes += [138 + index * 0.7 for index in range(10)]

    read = read_40_pullback(_frame(closes), "1h")

    assert read.state == "PULLBACK_COMPLETED"
    assert read.entry_above is not None
    assert read.invalid_below is not None
