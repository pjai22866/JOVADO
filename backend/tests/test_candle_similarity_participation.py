import pandas as pd

from app.engines.research.candle_similarity import (
    _detect_elevated_runs,
    _single_day_features,
)


def test_single_day_similarity_features_include_delivery_and_volume_context() -> None:
    rows = 25
    frame = pd.DataFrame(
        {
            "open": [100.0] * rows,
            "high": [102.0] * rows,
            "low": [99.0] * rows,
            "close": [101.0] * rows,
        }
    )
    proximity = pd.Series([1.0] * rows)
    shock = pd.Series([1.2] * rows)
    percentile = pd.Series([0.85] * rows)
    volume = pd.Series([1.1] * rows)

    features = _single_day_features(frame, proximity, shock, percentile, volume)

    assert features.iloc[-1]["delivery_ratio"] == 1.2
    assert features.iloc[-1]["delivery_percentile"] == 0.85
    assert features.iloc[-1]["volume_ratio"] == 1.1


def test_elevated_run_uses_stock_relative_delivery_percentile() -> None:
    rows = 25
    frame = pd.DataFrame({"deliv_pct": [70.0] * rows})
    shock = pd.Series([1.0] * rows)
    percentile = pd.Series([0.5] * 22 + [0.9, 0.9, 0.9])

    assert _detect_elevated_runs(frame, shock, percentile) == [(22, 24)]
