from decimal import Decimal

import pandas as pd

from app.engines.research.gfs_rsi_band import analyze_rsi_band
from app.engines.research.stock_profile import resample_ohlcv


def _frame(closes: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "DATE": pd.date_range("2025-01-01", periods=len(closes), freq="B"),
            "open": closes,
            "high": [close + 1 for close in closes],
            "low": [close - 1 for close in closes],
            "close": closes,
        }
    )


def test_pullback_cycle_remains_visible_after_rsi_returns_above_60():
    # Momentum, washout, a small base, then breakout.  The most recent RSI
    # value is above 60; the engine must retain the preceding reclaim cycle
    # rather than treating the last 60 reading as a new empty sequence.
    closes = [100 + i * 0.75 for i in range(55)]
    closes += [141 - i * 1.0 for i in range(45)]
    closes += [97 + (i % 3) * 0.35 for i in range(20)]
    closes += [98 + i * 1.8 for i in range(20)]

    read = analyze_rsi_band(_frame(closes), "1d")

    assert read.stage == "PULLBACK_COMPLETED"
    assert read.side == "BULLISH"
    assert read.pattern == "DEEP_SWEEP"
    assert read.trigger_level is not None
    assert read.invalidation_level is not None
    assert read.rsi is not None and read.rsi >= 60


def test_short_history_is_explicitly_pending_not_a_setup():
    read = analyze_rsi_band(_frame([100 + i for i in range(30)]), "1d")

    assert read.stage == "INSUFFICIENT_DATA"
    assert read.rsi is None


def test_bearish_rally_near_60_is_a_soft_60_zone_base():
    closes = [200 - index for index in range(85)]
    closes += [115 + index * 0.4 for index in range(20)]

    read = analyze_rsi_band(_frame(closes), "1d")

    assert read.side == "BEARISH"
    assert read.stage == "SIXTY_ZONE_BASE"


def test_resample_handles_decimal_delivery_values_from_database_rows():
    frame = _frame([100, 101, 102, 103, 104])
    frame["volume"] = [Decimal("1000")] * len(frame)
    frame["deliv_pct"] = [Decimal("48.5")] * len(frame)

    weekly = resample_ohlcv(frame, "W-FRI")

    assert not weekly.empty
    assert weekly["deliv_pct"].notna().all()
