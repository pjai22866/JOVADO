from datetime import date
from decimal import Decimal

import pytest

from app.domains.technical_screener.ohlc import Candle, OHLC_CONDITIONS, evaluate_ohlc, reference_sessions


def bar(opened, high, low, close, volume=100):
    return Candle(*(Decimal(str(value)) for value in (opened, high, low, close)), volume)


BASE = bar(100, 105, 95, 101)
GREEN = bar(100, 105, 95, 104)
RED = bar(104, 105, 95, 100)
RISING = [bar(100+i, 105+i, 95+i, 101+i, 100+i) for i in range(4)]
FALLING = list(reversed(RISING))


@pytest.mark.parametrize(("rule", "prior", "latest"), [
    ("open_equals_low", [], bar(95, 105, 95, 100)),
    ("open_equals_high", [], bar(105, 105, 95, 100)),
    ("gap_up", [BASE], bar(103, 106, 100, 102)),
    ("gap_down", [BASE], bar(99, 106, 95, 103)),
    ("breakout_20", [BASE]*20, bar(101, 115, 99, 108)),
    ("breakdown_20", [BASE]*20, bar(101, 104, 85, 94)),
    ("five_green", [GREEN]*4, GREEN),
    ("five_red", [RED]*4, RED),
    ("higher_highs", RISING[:-1], RISING[-1]),
    ("lower_lows", FALLING[:-1], FALLING[-1]),
    ("price_volume_up", RISING[:-1], RISING[-1]),
    ("price_volume_down", FALLING[:-1], FALLING[-1]),
    ("bullish_reversal", [bar(105, 110, 102, 106), BASE], bar(101, 110, 97, 107)),
    ("bearish_reversal", [bar(99, 102, 90, 100), BASE], bar(101, 105, 88, 92)),
])
def test_reference_patterns(rule, prior, latest):
    result = evaluate_ohlc(OHLC_CONDITIONS[rule], latest, prior, prior[-1] if prior else None)
    assert result["status"] == "MATCH"


@pytest.mark.parametrize("suffix", ["d", "w"])
@pytest.mark.parametrize("count", [1, 3, 5])
def test_close_vs_prior_range_requires_strict_close_and_all_reference_bars(suffix, count):
    up = OHLC_CONDITIONS[f"close_above_{count}{suffix}"]
    down = OHLC_CONDITIONS[f"close_below_{count}{suffix}"]
    prior = [BASE] * count
    touch_high = bar(102, 110, 99, 105)
    touch_low = bar(99, 101, 90, 95)
    assert evaluate_ohlc(up, touch_high, prior, BASE)["status"] == "NO_MATCH"
    assert evaluate_ohlc(down, touch_low, prior, BASE)["status"] == "NO_MATCH"
    assert evaluate_ohlc(up, bar(101, 110, 99, 106), prior, BASE)["reference_level"] == 105
    assert evaluate_ohlc(down, bar(99, 101, 90, 94), prior, BASE)["status"] == "MATCH"
    assert evaluate_ohlc(up, GREEN, [None, *prior[1:]], BASE)["status"] == "DATA_REQUIRED"


def test_previous_week_uses_calendar_boundary_and_verified_sunday_session():
    target = date(2026, 11, 9)
    prior_days = reference_sessions(OHLC_CONDITIONS["close_above_3d"], target)
    prior_week = reference_sessions(OHLC_CONDITIONS["close_above_1w"], target)
    assert prior_days == [date(2026, 11, day) for day in (5, 6, 8)]
    assert prior_week == [date(2026, 11, day) for day in (2, 3, 4, 5, 6, 8)]
    assert reference_sessions(OHLC_CONDITIONS["close_above_5w"], target)[0] == date(2026, 10, 5)


def test_volume_hole_does_not_suppress_price_only_rule():
    latest = bar(103, 108, 98, 104, None)
    assert evaluate_ohlc(OHLC_CONDITIONS["price_volume_up"], latest, RISING[:-1], RISING[-2])["status"] == "DATA_REQUIRED"
    assert evaluate_ohlc(OHLC_CONDITIONS["higher_highs"], latest, RISING[:-1], RISING[-2])["status"] == "MATCH"


def test_bullish_reversal_stages_are_distinct():
    prior = [bar(105, 110, 102, 106), BASE]
    early = OHLC_CONDITIONS["bullish_reversal_early"]
    confirmed = OHLC_CONDITIONS["bullish_reversal"]
    for latest, expected in [
        (bar(100, 108, 97, 101), ("NO_MATCH", "NO_MATCH")),
        (bar(100, 108, 97, 105), ("MATCH", "NO_MATCH")),
        (bar(101, 110, 97, 107), ("NO_MATCH", "MATCH")),
    ]:
        results = [evaluate_ohlc(rule, latest, prior, BASE) for rule in (early, confirmed)]
        assert tuple(result["status"] for result in results) == expected
        assert [result["reference_level"] for result in results] == [101, 105]


def test_price_volume_up_requires_all_four_sessions_and_three_strict_increases():
    rule = OHLC_CONDITIONS["price_volume_up"]
    assert evaluate_ohlc(rule, RISING[-1], [RISING[0], None, RISING[2]], RISING[2])["status"] == "DATA_REQUIRED"
    tied = bar(100, 106, 95, 102, RISING[0].volume)
    assert evaluate_ohlc(rule, RISING[-1], [RISING[0], tied, RISING[2]], RISING[2])["status"] == "NO_MATCH"
