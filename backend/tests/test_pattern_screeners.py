from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

from app.domains.technical_screener.ohlc import Candle, evaluate_ohlc
from app.domains.technical_screener.hourly import HALF_HOUR, IST, MINUTE, combine_half_hours
from app.domains.technical_screener.patterns import (
    CANDLESTICK_CONDITIONS, PRICE_ACTION_CONDITIONS, evaluate_opening_range,
)
from app.services.bulk_hourly_close_sync import _due_captures


def candle(open_, high, low, close, day=11, volume=100):
    return Candle(*map(Decimal, (open_, high, low, close)), volume, date(2026, 11, day))


def test_nr4_uses_range_and_rejects_ties_and_missing_sessions():
    rule = PRICE_ACTION_CONDITIONS["nr4"]
    prior = [candle(104, 108, 100, 105)] * 3
    assert evaluate_ohlc(rule, candle(103, 106, 101, 105), prior, prior[-1])["status"] == "MATCH"
    assert evaluate_ohlc(rule, prior[-1], prior, prior[-1])["status"] == "NO_MATCH"
    assert evaluate_ohlc(rule, prior[-1], [None, *prior[1:]], prior[-1])["status"] == "DATA_REQUIRED"


def test_engulfing_matches_only_a_completed_signal_pair():
    rule = CANDLESTICK_CONDITIONS["bullish_engulfing"]
    previous = candle(109, 110, 102, 103, day=9)
    assert evaluate_ohlc(rule, candle(102, 113, 101, 111), [previous], previous)["status"] == "MATCH"
    assert evaluate_ohlc(rule, candle(104, 113, 103, 111), [previous], previous)["status"] == "NO_MATCH"
    assert evaluate_ohlc(rule, candle(102, 113, 101, 111), [None], None)["status"] == "DATA_REQUIRED"


def test_orb_reports_actual_bounds_and_requires_the_opening_window():
    opening = [candle(105, 109, 102, 108), candle(108, 110, 104, 107)]
    result = evaluate_opening_range(opening, candle(109, 114, 108, 112))
    assert (result["status"], result["direction"], result["range_high"], result["range_low"]) == ("MATCH", "Above", 110, 102)
    assert evaluate_opening_range(opening, candle(109, 112, 108, 110))["status"] == "NO_MATCH"
    assert evaluate_opening_range(opening, candle(103, 104, 97, 99))["direction"] == "Below"
    assert evaluate_opening_range([opening[0], None], candle(109, 114, 108, 112))["status"] == "DATA_REQUIRED"
    assert evaluate_opening_range(opening, candle(109, 114, 108, 112, volume=0))["status"] == "DATA_REQUIRED"


def test_hourly_capture_requests_both_halves_and_keeps_the_terminal_minute():
    half = datetime(2026, 11, 11, 9, 45, 8, tzinfo=IST)
    assert [duration for _, duration in _due_captures(half)] == [HALF_HOUR]
    assert [duration for _, duration in _due_captures(half + HALF_HOUR)] == [HALF_HOUR, MINUTE]
    deadline = (half + HALF_HOUR).replace(minute=17)
    assert [duration for _, duration in _due_captures(deadline)] == [HALF_HOUR]
    assert not _due_captures(deadline.replace(minute=18))
    assert not _due_captures(half.replace(hour=15, minute=45))


def test_hourly_candlestick_uses_two_complete_aligned_halves():
    start = datetime(2026, 11, 11, 9, 15, tzinfo=IST)
    first = replace(candle(103, 106, 100, 105), opened_at=start)
    second = replace(candle(105, 111, 104, 110), opened_at=start + HALF_HOUR)
    result = combine_half_hours(first, second, Decimal(110))
    assert (result.open, result.high, result.low, result.close, result.volume) == (103, 111, 100, 110, 200)
    assert combine_half_hours(first, None) is None
    assert combine_half_hours(first, second, Decimal(109)) is None
    assert combine_half_hours(first, replace(second, opened_at=start + MINUTE)) is None
    previous = replace(candle(109, 110, 104, 105), opened_at=start)
    current = replace(result, opened_at=start + 2 * HALF_HOUR)
    rule = CANDLESTICK_CONDITIONS["bullish_engulfing"]
    assert evaluate_ohlc(rule, current, [previous], previous, unit="candle")["status"] == "MATCH"
