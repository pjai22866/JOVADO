"""Daily price-action rules using complete, dated NSE candle windows."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from operator import gt, lt
from typing import Callable, Literal

from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar


@dataclass(frozen=True)
class Candle:
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int | None
    date: date | None = None
    opened_at: datetime | None = None


@dataclass(frozen=True)
class OhlcCondition:
    id: str
    title: str
    group: str
    description: str
    lookback: int
    evaluate: Callable
    unit: Literal["sessions", "weeks"] = "sessions"
    needs_volume: bool = False

    def card(self):
        return {key: getattr(self, key) for key in ("id", "title", "group", "description")}


def _range_rule(identifier, title, group, count, unit, above):
    comparator, edge, boundary = (gt, "high", max) if above else (lt, "low", min)
    direction = "above" if above else "below"

    def check(prior, latest):
        reference = boundary(getattr(row, edge) for row in prior)
        return comparator(latest.close, reference), reference

    period = ("completed NSE calendar " if unit == "weeks" else "completed trading ")
    return OhlcCondition(identifier, title, group,
                         f"Daily close is strictly {direction} the {edge} of the previous {count} {period}{unit}.",
                         count, check, unit)


def _trend(field, comparator, with_volume=False):
    def check(prior, latest):
        candles = [*prior, latest]
        fields = (field, "volume") if with_volume else (field,)
        matched = all(
            comparator(getattr(newer, attr), getattr(older, attr))
            for attr in fields for older, newer in zip(candles, candles[1:])
        )
        return matched, None
    return check


def _reversal(prior, latest, bullish, *, early=False):
    older, setup = prior
    direction = gt if bullish else lt
    reference = setup.close if early else setup.high if bullish else setup.low
    matched = (direction(older.high, setup.high) and direction(older.low, setup.low)
               and direction(latest.close, latest.open) and direction(latest.close, reference))
    return matched and (not early or latest.close <= setup.high), reference


BULLISH = "Bullish Screener"
BEARISH = "Bearish Screener"
OHLC_CONDITIONS = {
    rule.id: rule for rule in (
        OhlcCondition("open_equals_low", "Open Equals Low", BULLISH,
                      "Session open exactly equals its low.", 0,
                      lambda p, c: (c.open == c.low, c.low)),
        OhlcCondition("gap_up", "Gap Up", BULLISH,
                      "Session open is strictly above the prior trading session’s close.", 1,
                      lambda p, c: (c.open > p[-1].close, p[-1].close)),
        _range_rule("breakout_20", "Breakout 20 Candles", BULLISH, 20, "sessions", True),
        OhlcCondition("five_green", "Five Green Candles", BULLISH,
                      "Each of the last five daily candles closed above its own open.", 4,
                      lambda p, c: (all(row.close > row.open for row in [*p, c]), None)),
        OhlcCondition("higher_highs", "Price High Trending Up · 3 Steps", BULLISH,
                      "Daily highs rose on three successive comparisons across four sessions.", 3, _trend("high", gt)),
        OhlcCondition("bullish_reversal", "Lower High / Lower Low Bullish Reversal", BULLISH,
                      "A lower-high and lower-low candle is followed by a green candle closing above its high.",
                      2, lambda p, c: _reversal(p, c, True)),
        OhlcCondition("bullish_reversal_early", "Early Bullish Reversal", BULLISH,
                      "After a lower high and lower low, a green candle closes above the setup close and at or below the setup high.",
                      2, lambda p, c: _reversal(p, c, True, early=True)),
        OhlcCondition("price_volume_up", "Price and Volume Trending Up · 3 Steps", BULLISH,
                      "Across four consecutive NSE sessions, each Close and traded volume is strictly higher than the previous session.",
                      3, _trend("close", gt, True), needs_volume=True),
        OhlcCondition("open_equals_high", "Open Equals High", BEARISH,
                      "Session open exactly equals its high.", 0,
                      lambda p, c: (c.open == c.high, c.high)),
        OhlcCondition("gap_down", "Gap Down", BEARISH,
                      "Session open is strictly below the prior trading session’s close.", 1,
                      lambda p, c: (c.open < p[-1].close, p[-1].close)),
        _range_rule("breakdown_20", "Breakdown 20 Candles", BEARISH, 20, "sessions", False),
        OhlcCondition("five_red", "Five Red Candles", BEARISH,
                      "Each of the last five daily candles closed below its own open.", 4,
                      lambda p, c: (all(row.close < row.open for row in [*p, c]), None)),
        OhlcCondition("lower_lows", "Price Low Trending Down · 3 Steps", BEARISH,
                      "Daily lows fell on three successive comparisons across four sessions.", 3, _trend("low", lt)),
        OhlcCondition("bearish_reversal", "Higher High / Higher Low Bearish Reversal", BEARISH,
                      "A higher-high and higher-low candle is followed by a red candle closing below its low.",
                      2, lambda p, c: _reversal(p, c, False)),
        OhlcCondition("price_volume_down", "Price and Volume Trending Down · 3 Steps", BEARISH,
                      "Close and traded volume both decreased on three successive comparisons across four sessions.",
                      3, _trend("close", lt, True), needs_volume=True),
        *(
            _range_rule(
                f"close_{direction}_{count}{suffix}",
                f"Close {direction.title()} Previous {'Day' if suffix == 'd' and count == 1 else 'Week' if count == 1 else f'{count} {label}'} {edge}",
                group, count, unit, direction == "above",
            )
            for suffix, label, unit, group in (
                ("d", "Days", "sessions", "Previous Day High / Low"),
                ("w", "Weeks", "weeks", "Previous Week High / Low"),
            )
            for count in (1, 3, 5)
            for direction, edge in (("above", "High"), ("below", "Low"))
        ),
    )
}


def reference_sessions(condition, target):
    return reference_dates(target, condition.lookback, condition.unit)


def reference_dates(target, lookback, unit="sessions"):
    """Require every scheduled session in the selected period."""
    if lookback == 0:
        return []
    week_start = target - timedelta(days=target.weekday())
    start = (week_start - timedelta(weeks=lookback) if unit == "weeks"
             else target - timedelta(days=lookback * 3 + 7))
    end = week_start - timedelta(days=1) if unit == "weeks" else target - timedelta(days=1)
    calendars = []
    for year in range(start.year, end.year + 1):
        try:
            calendars.append(build_nse_capital_market_calendar(year))
        except ValueError:
            if unit == "weeks" or year == target.year:
                raise ValueError("Verified NSE calendar is unavailable for this reference period") from None
    dates = [
        session.trading_date for calendar in calendars for session in calendar.sessions
        if start <= session.trading_date <= end
    ]
    if unit == "sessions":
        if len(dates) < lookback:
            raise ValueError("Verified NSE calendar does not cover all prior sessions")
        dates = dates[-lookback:]
        start = dates[0]
    if not dates or any(
        start <= day <= end for calendar in calendars for day in calendar.pending_special_session_dates
    ):
        raise ValueError("NSE session timing is incomplete for this reference period")
    return dates


def valid_ohlc(row):
    if row is None:
        return None
    values = (row.open, row.high, row.low, row.close)
    if any(value is None or not value.is_finite() or value <= 0 for value in values):
        return None
    if row.low > min(row.open, row.close) or row.high < max(row.open, row.close):
        return None
    return Candle(*values, row.volume, getattr(row, "date", None),
                  getattr(row, "opened_at", getattr(row, "ts", None)))


def evaluate_ohlc(condition, latest, prior, previous, *, unit="session"):
    current = valid_ohlc(latest)
    bars = [valid_ohlc(row) for row in prior]
    prev = valid_ohlc(previous)
    reason = None
    reference = None
    status = "DATA_REQUIRED"
    if current is None:
        reason = "Missing or invalid OHLC for the signal " + ("date." if unit == "session" else f"{unit}.")
    elif None in bars:
        reason = f"Missing or invalid OHLC for {bars.count(None)} reference {unit}(s)."
    elif condition.needs_volume and any(row.volume is None or row.volume <= 0 for row in [*bars, current]):
        reason = f"Missing traded volume for the required {unit}s."
    else:
        matched, reference = condition.evaluate(bars, current)
        status = "MATCH" if matched else "NO_MATCH"
    change = (current.close / prev.close - 1) * 100 if current and prev else None
    return {
        "open": float(current.open) if current else None,
        "high": float(current.high) if current else None,
        "low": float(current.low) if current else None,
        "close": float(current.close) if current else None,
        "volume": current.volume if current else None,
        "change_pct": float(change) if change is not None else None,
        "reference_level": float(reference) if reference is not None else None,
        "status": status,
        "reason": reason,
    }
