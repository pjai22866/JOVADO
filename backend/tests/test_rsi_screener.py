from datetime import date, timedelta

import pytest

from app.domains.technical_screener.rsi import RSI_HISTORY_HOURS, evaluate_rsi, evaluate_rsi_closes


def screen(condition, values, listed=None):
    start = date(2026, 10, 1)
    days = [start + timedelta(days=i) for i in range(len(values))]
    return evaluate_rsi(condition, days, dict(zip(days, values)), listed)


def test_levels_and_fresh_midline_crossovers():
    assert screen("rsi_above_70", list(range(1, 17)))["rsi"] == 100
    assert screen("rsi_below_30", list(range(16, 0, -1)))["rsi"] == 0
    neutral = [10, 11] * 7 + [10]
    above = screen("rsi_cross_above_50", neutral + [11])
    below = screen("rsi_cross_below_50", neutral + [9])
    assert above["previous_rsi"] == below["previous_rsi"] == 50
    assert above["status"] == below["status"] == "MATCH"
    assert screen("rsi_cross_above_50", neutral + [11, 12])["status"] == "NO_MATCH"
    assert screen("rsi_cross_below_50", neutral + [9, 8])["status"] == "NO_MATCH"


def test_missing_and_recently_listed_stocks():
    rising = list(range(1, 17))
    assert screen("rsi_above_70", rising[:-1] + [None])["status"] == "DATA_REQUIRED"
    assert screen("rsi_above_70", rising[:7] + [None] + rising[8:])["status"] == "DATA_REQUIRED"
    assert screen("rsi_cross_above_50", rising[:-1])["status"] == "DATA_REQUIRED"
    assert screen("rsi_above_70", [None, None] + rising, date(2026, 10, 3))["status"] == "MATCH"
    assert screen("rsi_above_70", [10] * 16)["status"] == "DATA_REQUIRED"


def test_60_40_levels_and_fresh_crossovers():
    at_60 = [100 + offset for i in range(7) for offset in (i, i + 3)] + [107]
    at_40 = [200 - close for close in at_60]
    for level, direction, closes, step in ((60, "above", at_60, 4), (40, "below", at_40, -4)):
        level_condition = f"rsi_{direction}_{level}"
        cross_condition = f"rsi_cross_{direction}_{level}"
        boundary = screen(level_condition, closes)
        assert boundary["rsi"] == pytest.approx(level)
        assert boundary["status"] == "NO_MATCH"

        crossed = closes + [closes[-1] + step]
        assert screen(level_condition, crossed)["status"] == "MATCH"
        cross = screen(cross_condition, crossed)
        assert cross["previous_rsi"] == pytest.approx(level)
        assert cross["status"] == "MATCH"

        stayed = crossed + [crossed[-1] + step]
        assert screen(level_condition, stayed)["status"] == "MATCH"
        assert screen(cross_condition, stayed)["status"] == "NO_MATCH"
        assert screen(cross_condition, closes + [None])["status"] == "DATA_REQUIRED"


def test_hourly_rsi_requires_complete_warmup_history():
    closes = list(range(1, RSI_HISTORY_HOURS + 1))

    def hourly(values):
        return evaluate_rsi_closes("rsi_above_60", values, unit="hourly", history_required=RSI_HISTORY_HOURS)

    assert hourly(closes)["rsi"] == 100
    assert hourly(closes[1:])["status"] == "DATA_REQUIRED"
    assert hourly(closes[:-1] + [None])["status"] == "DATA_REQUIRED"
