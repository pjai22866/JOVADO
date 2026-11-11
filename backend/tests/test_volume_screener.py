from datetime import date, timedelta
from types import SimpleNamespace

from app.domains.technical_screener.volume import VOLUME_CONDITIONS, evaluate_volume


def bar(close=11, high=21, low=1, volume=100):
    return SimpleNamespace(close=close, high=high, low=low, volume=volume)


def evaluate(condition, rows):
    dates = [date(2026, 9, 1) + timedelta(days=i) for i in range(len(rows))]
    return evaluate_volume(VOLUME_CONDITIONS[condition], rows, dates)


def test_pressure_bands_are_exclusive_at_the_boundary():
    rows = [bar(close=12)] * 21
    assert evaluate("cmf_some_buying", rows)["status"] == "NO_MATCH"
    assert evaluate("cmf_strong_buying", rows)["status"] == "MATCH"
    assert evaluate("cmf_very_strong_buying", rows)["status"] == "NO_MATCH"
    rows = [bar(close=9)] * 21
    assert evaluate("cmf_very_strong_selling", rows)["status"] == "MATCH"


def test_fresh_zero_cross_and_missing_volume():
    rows = [bar()] * 21 + [bar(close=21)]
    result = evaluate("cmf_bullish_cross", rows)
    assert result["status"] == "MATCH"
    assert result["previous_cmf"] == 0
    assert evaluate("cmf_bullish_cross", rows[1:] + [bar(close=21)])["status"] == "NO_MATCH"
    rows[-2] = bar(volume=None)
    result = evaluate("cmf_bullish_cross", rows)
    assert result["status"] == "DATA_REQUIRED"
    assert "2026-09-21" in result["reason"]


def test_bullish_divergence_only_fires_when_second_pivot_is_confirmed():
    rows = [bar(close=1)] * 31 + [bar(close=21)] * 12
    rows[24] = bar(close=1, low=0.8)
    rows[40] = bar(close=21, low=0.6)
    result = evaluate("cmf_bullish_divergence", rows)
    assert result["status"] == "MATCH"
    assert [p["price"] for p in result["pivots"]] == [0.8, 0.6]
    assert result["pivots"][0]["cmf"] < result["pivots"][1]["cmf"]
    assert evaluate("cmf_bullish_divergence", rows[1:] + [bar(close=21)])["status"] == "NO_MATCH"
