from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.domains.technical_screener.ohlc import Candle
from app.domains.technical_screener.trend import TREND_CONDITIONS, _ao_pattern, _divergence, evaluate_trend


def bars_for(closes):
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(len(closes))]
    bars = [Candle(Decimal(close), Decimal(close + 1), Decimal(close - 1), Decimal(close), 100)
            for close in closes]
    return bars, days


def test_catalog_and_minimum_history_for_every_rule():
    groups = Counter(rule.card()["group"] for rule in TREND_CONDITIONS.values())
    assert groups == {"MACD": 10, "ADX": 8, "Supertrend": 4, "Awesome Oscillator": 8, "Rate of Change": 4}
    for rule in TREND_CONDITIONS.values():
        bars, dates = bars_for(range(100, 100 + rule.minimum_sessions))
        assert evaluate_trend(rule, bars, dates)["status"] in ("MATCH", "NO_MATCH")
        assert evaluate_trend(rule, bars[1:], dates[1:])["status"] == "DATA_REQUIRED"
        result = evaluate_trend(rule, bars[:-1] + [None], dates)
        assert result["status"] == "DATA_REQUIRED"
        assert str(dates[-1]) in result["reason"]


@pytest.mark.parametrize(("name", "expected"), [
    ("macd_above_zero", 7),
    ("adx_strong_trending", 100),
    ("price_above_supertrend", 199 - 3 * 2),
    ("roc_cross_above_zero", 100 * 12 / 187),
    ("ao_bullish_reversal", 14.5),
])
def test_indicator_values_on_linear_price(name, expected):
    bars, dates = bars_for(range(100, 200))
    result = evaluate_trend(TREND_CONDITIONS[name], bars, dates)
    assert result["trend_value"] == pytest.approx(expected)
    if name.endswith(("reversal", "above_zero")) and not name.startswith("macd"):
        assert result["status"] == "NO_MATCH"
    else:
        assert result["status"] == "MATCH"


@pytest.mark.parametrize(("name", "last_prices"), [
    ("supertrend_bearish_reversal", [130, 129]),
    ("mdi_cross_above_pdi", [130, 129]),
    ("macd_cross_below_signal", [130, 129]),
    ("roc_cross_below_zero", [130, 129]),
])
def test_crossings_only_match_on_the_confirmation_bar(name, last_prices):
    rule = TREND_CONDITIONS[name]
    bars, dates = bars_for([*range(100, 200), *last_prices])
    assert evaluate_trend(rule, bars[:-1], dates[:-1])["status"] == "MATCH"
    assert evaluate_trend(rule, bars, dates)["status"] == "NO_MATCH"


@pytest.mark.parametrize("side", [1, -1])
def test_ao_saucers_and_twin_peaks(side):
    def pattern(values, kind):
        return _ao_pattern([side * value for value in values], side, kind)

    assert pattern([4, 3, 2, 2.5], "saucer")
    assert not pattern([4, 3, 2, 2], "saucer")
    assert not pattern([0, 3, 2, 2.5], "saucer")
    assert pattern([-4, -6, -3, -4, -2], "twin_peak")
    assert not pattern([-4, -6, 1, -4, -2], "twin_peak")
    assert not pattern([-4, -6, -3, -7, -2], "twin_peak")


def test_divergence_requires_a_newly_confirmed_price_pivot():
    closes = [110, 109, 108, 100, 108, 109, 110, 107, 95, 109, 110, 111]
    bars, dates = bars_for(closes)
    levels = [0, 0, 0, -10, 0, 0, 0, 0, -5, 0, 0, 0]
    rule = TREND_CONDITIONS["macd_bullish_divergence"]
    assert not _divergence(rule, bars[:-2], levels[:-2], dates[:-2])[0]
    matched, pivots = _divergence(rule, bars[:-1], levels[:-1], dates[:-1])
    assert matched
    assert [item["date"] for item in pivots] == [dates[3], dates[8]]
    assert not _divergence(rule, bars, levels, dates)[0]
