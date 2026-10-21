from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from app.engines.research.delivery_snapshot import build_delivery_snapshot


def _history(delivery: list[float], *, last_delivery_date: date | None = None) -> pd.DataFrame:
    start = date(2026, 9, 1)
    dates = [start + timedelta(days=index) for index in range(len(delivery))]
    if last_delivery_date is not None:
        dates[-1] = last_delivery_date
    return pd.DataFrame({
        "DATE": pd.to_datetime(dates),
        "open": [100.0] * len(delivery),
        "high": [102.0] * len(delivery),
        "low": [99.0] * len(delivery),
        "close": [101.0 + index for index in range(len(delivery))],
        "volume": [100_000] * (len(delivery) - 1) + [200_000],
        "deliv_pct": delivery,
    })


def test_snapshot_preserves_both_named_delivery_trend_definitions() -> None:
    # The 5D/20D baseline is still stable while the 5D/prior-15D view has
    # already turned falling.  Both readings are valid and must not silently
    # overwrite one another.
    snapshot = build_delivery_snapshot(_history([50.0] * 15 + [47.0] * 5))

    assert snapshot["baseline_trend"] == "STABLE"
    assert snapshot["short_trend"] == "FALLING"
    assert snapshot["five_vs_20d"] >= 0.95
    assert snapshot["five_vs_prior_15d"] < 1


def test_snapshot_uses_previous_twenty_sessions_for_volume_baseline() -> None:
    snapshot = build_delivery_snapshot(_history([40.0] * 21))

    assert snapshot["volume"]["avg_20d"] == 100000.0
    assert snapshot["volume"]["vs_own_20d"] == 2.0
    assert snapshot["volume"]["label"] == "SPIKE"


def test_snapshot_flags_delivery_that_lags_the_price_history() -> None:
    history = _history([40.0] * 20)
    history.loc[len(history) - 1, "deliv_pct"] = None

    snapshot = build_delivery_snapshot(history)

    assert snapshot["status"] == "STALE"
    assert snapshot["data_as_of"] != snapshot["price_data_as_of"]


def test_snapshot_marks_bullish_delivery_divergence_as_research_context() -> None:
    history = _history([40.0] * 15 + [48.0] * 5)
    history.loc[:, "close"] = [120.0, 100.0, *range(101, 119)]
    history.loc[:, "open"] = history["close"] + 1
    history.loc[:, "volume"] = [100_000, 100_000, *([1_000_000] * 18)]

    snapshot = build_delivery_snapshot(history)

    assert snapshot["delivery_signal"]["divergence"] == "BULLISH"
    assert snapshot["delivery_signal"]["observation"] == "POTENTIAL_ACCUMULATION"


def test_snapshot_uses_the_same_prior_session_baseline_for_dry_up_and_participation() -> None:
    history = _history([45.0] * 31)
    history.loc[:, "volume"] = [100_000] * 28 + [50_000, 50_000, 50_000]

    snapshot = build_delivery_snapshot(history)

    assert snapshot["volume"]["dry_up"]["is_active"] is True
    assert snapshot["volume"]["dry_up"]["consecutive_days"] == 3
    assert snapshot["participation"]["volume"]["dry_up"] == snapshot["volume"]["dry_up"]
    assert snapshot["participation"]["confidence"]["total"] == 4


def test_snapshot_normalises_mixed_numeric_values_before_calculating_obv() -> None:
    """Telegram reads ORM values that can be Decimal/string object columns."""
    history = _history([40.0] * 21).astype({"close": "object", "volume": "object"})
    history.loc[0, "close"] = "101.0"
    history.loc[1, "close"] = "102.0"
    history.loc[0, "volume"] = "100000"

    snapshot = build_delivery_snapshot(history)

    assert snapshot["status"] == "READY"
    assert snapshot["obv"]["trend"] == "RISING"
