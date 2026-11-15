"""Price-action and candlestick screeners over completed bars."""
from datetime import datetime
from dataclasses import replace
from functools import lru_cache

from app.domains.market_data.equity_sessions import EquitySessionPolicy, IST
from app.domains.research_v2.candle_formations import CandlePattern, analyze_timeframe_candle_formations
from app.domains.research_v2.contracts import (
    AdjustmentMode, CanonicalCandle, CandleState, DataStatus, MarketDataSource,
    MarketTimeframe, ProviderKind, TimeframeSnapshot,
)
from app.domains.technical_screener.ohlc import OHLC_CONDITIONS, OhlcCondition, valid_ohlc
from app.domains.technical_screener.hourly import hourly_close


def _narrow_range(prior, latest):
    previous_minimum = min(bar.high - bar.low for bar in prior)
    current_range = latest.high - latest.low
    return 0 < current_range < previous_minimum, previous_minimum


def _cross_previous_open(prior, latest):
    bar = prior[-1]
    return (bar.close <= bar.open < latest.close or latest.close < bar.open <= bar.close), bar.open


def _break_previous_high(prior, latest):
    reference = prior[-1].high
    return latest.high > reference, reference


def _break_previous_low(prior, latest):
    reference = prior[-1].low
    return latest.low < reference, reference


STOCKEZEE_PREVIOUS_DAY_HIGH = OhlcCondition(
    "stockezee_previous_day_high", "StockeZee Previous Day High Breakout",
    "StockeZee Compatibility", "Daily high breaks the previous session’s high.",
    1, _break_previous_high,
)


PRICE_ACTION_CONDITIONS = {
    rule.id: rule for rule in (
        OhlcCondition("nr4", "NR4", "Narrow Range", "The latest daily range is smaller than each of the prior three sessions.", 3, _narrow_range),
        OhlcCondition("nr7", "NR7", "Narrow Range", "The latest daily range is smaller than each of the prior six sessions.", 6, _narrow_range),
        OhlcCondition("previous_day_high", "Close Above Previous Day High", "Breakouts", "Daily close above the preceding session’s high.", 1, OHLC_CONDITIONS["close_above_1d"].evaluate),
        OhlcCondition("previous_day_low", "Close Below Previous Day Low", "Breakouts", "Daily close below the preceding session’s low.", 1, OHLC_CONDITIONS["close_below_1d"].evaluate),
        OhlcCondition("previous_day_open", "Previous Day Open Breakout", "Breakouts", "Consecutive daily closes cross the preceding session’s opening price in either direction.", 1, _cross_previous_open),
        OhlcCondition("range_high", "Range High Breakout", "Breakouts", "Daily close above the highest high of the preceding 20 sessions.", 20, OHLC_CONDITIONS["breakout_20"].evaluate),
        OhlcCondition("range_low", "Range Low Breakout", "Breakouts", "Daily close below the lowest low of the preceding 20 sessions.", 20, OHLC_CONDITIONS["breakdown_20"].evaluate),
    )
}

DAILY_PRICE_ACTION_CONDITIONS = {
    "previous_day_high_breakout": replace(
        STOCKEZEE_PREVIOUS_DAY_HIGH, id="previous_day_high_breakout",
        title="Previous Day High Breakout", group="Breakouts",
    ),
    "previous_day_low_breakout": OhlcCondition(
        "previous_day_low_breakout", "Previous Day Low Breakout", "Breakouts",
        "Daily low breaks below the previous session’s low.", 1, _break_previous_low,
    ),
    **PRICE_ACTION_CONDITIONS,
}

_HOURLY_PRICE_ACTION_LABELS = {
    "nr4": ("NR4", "The latest 1H range is smaller than each of the preceding three 1H ranges."),
    "nr7": ("NR7", "The latest 1H range is smaller than each of the preceding six 1H ranges."),
    "previous_day_high": ("Previous 1H High Breakout", "1H close above the preceding 1H candle’s high."),
    "previous_day_low": ("Previous 1H Low Breakout", "1H close below the preceding 1H candle’s low."),
    "previous_day_open": ("Previous 1H Open Breakout", "Consecutive 1H closes cross the preceding 1H candle’s open in either direction."),
    "range_high": ("Range High Breakout", "1H close above the highest high of the preceding 20 completed 1H candles."),
    "range_low": ("Range Low Breakout", "1H close below the lowest low of the preceding 20 completed 1H candles."),
}
HOURLY_PRICE_ACTION_CONDITIONS = {
    condition: replace(rule, title=title, description=description)
    for condition, rule in PRICE_ACTION_CONDITIONS.items()
    for title, description in [_HOURLY_PRICE_ACTION_LABELS[condition]]
}

ORB_CARD = {
    "id": "opening_range",
    "title": "Opening Range Breakout",
    "group": "Intraday",
    "description": "The latest completed one-minute close is above or below the first 5, 15 or 30 minutes’ range.",
}


@lru_cache(maxsize=64)
def _daily_session(day):
    return EquitySessionPolicy().resolve("", day)


def _pattern_check(pattern):
    def check(prior, latest):
        candles = []
        observed = datetime.now(IST)
        timeframe = MarketTimeframe.HOURLY if latest.opened_at is not None else MarketTimeframe.DAILY
        for bar in (*prior, latest):
            if bar.opened_at is not None:
                start, end = bar.opened_at, hourly_close(bar.opened_at)
            else:
                session = _daily_session(bar.date)
                start, end = session.opens_at, session.daily_final_at
            candles.append(CanonicalCandle(
                candle_id=start.isoformat(), timeframe=timeframe, state=CandleState.CONFIRMED,
                start_at=start, end_at=end, observed_at=observed,
                trading_date=start.astimezone(IST).date(), open=bar.open, high=bar.high, low=bar.low, close=bar.close,
                completion_ratio=1,
            ))
        frame = TimeframeSnapshot(
            timeframe=timeframe, status=DataStatus.READY,
            source=MarketDataSource(provider=ProviderKind.POSTGRESQL,
                                    provider_instrument_key="india.intraday_candles" if latest.opened_at else "india.prices",
                                    retrieved_at=observed, adjustment_mode=AdjustmentMode.RAW),
            confirmed_candles=tuple(candles), confirmed_through=candles[-1].end_at,
        )
        matches = analyze_timeframe_candle_formations(frame).patterns
        return any(match.pattern == pattern and match.end_index == len(candles) - 1 for match in matches), None
    return check


CANDLESTICK_CONDITIONS = {
    pattern.value.lower(): OhlcCondition(
        pattern.value.lower(), pattern.value.replace("_", " ").title(), group, description, lookback,
        _pattern_check(pattern),
    )
    for pattern, group, lookback, description in (
        (CandlePattern.DOJI, "Single Candle", 0, "Open and close are within 10% of the candle range."),
        (CandlePattern.DRAGONFLY_DOJI, "Single Candle", 0, "Doji with a long lower wick and a small upper wick."),
        (CandlePattern.GRAVESTONE_DOJI, "Single Candle", 0, "Doji with a long upper wick and a small lower wick."),
        (CandlePattern.SPINNING_TOP, "Single Candle", 0, "Small body with visible upper and lower wicks."),
        (CandlePattern.HAMMER, "Single Candle", 4, "Long lower wick with a short upper wick and no rising context."),
        (CandlePattern.HANGING_MAN, "Single Candle", 4, "Hammer-shaped candle after a rise over the preceding four candles."),
        (CandlePattern.INVERTED_HAMMER, "Single Candle", 4, "Long upper wick with a short lower wick and no rising context."),
        (CandlePattern.SHOOTING_STAR, "Single Candle", 4, "Inverted-hammer shape after a rise over the preceding four candles."),
        (CandlePattern.BULLISH_MARUBOZU, "Single Candle", 0, "Rising candle with a large body and short wicks."),
        (CandlePattern.BEARISH_MARUBOZU, "Single Candle", 0, "Falling candle with a large body and short wicks."),
        (CandlePattern.BULLISH_ENGULFING, "Two Candles", 1, "Rising candle body covers the prior falling body."),
        (CandlePattern.BEARISH_ENGULFING, "Two Candles", 1, "Falling candle body covers the prior rising body."),
        (CandlePattern.BULLISH_HARAMI, "Two Candles", 1, "A non-doji body contained within the preceding falling candle’s body."),
        (CandlePattern.BEARISH_HARAMI, "Two Candles", 1, "A non-doji body contained within the preceding rising candle’s body."),
        (CandlePattern.MORNING_STAR, "Three Candles", 2, "A falling candle and small non-doji candle precede a rising close above the first body midpoint."),
        (CandlePattern.EVENING_STAR, "Three Candles", 2, "A rising candle and small non-doji candle precede a falling close below the first body midpoint."),
    )
}


def evaluate_opening_range(opening_rows, latest_row, provider_opening_row=None):
    opening = [valid_ohlc(row) for row in opening_rows]
    latest = valid_ohlc(latest_row)
    complete = opening and all(bar is not None and bar.volume is not None and bar.volume >= 0 for bar in opening)
    high = max(bar.high for bar in opening) if complete and any(bar.volume > 0 for bar in opening) else None
    low = min(bar.low for bar in opening) if high is not None else None
    source = "1m candles" if high is not None else None
    if high is None and (provider := valid_ohlc(provider_opening_row)) is not None:
        if provider.volume is not None and provider.volume > 0:
            high, low = provider.high, provider.low
            source = "Upstox 15m candle"
    direction = None
    if high is None:
        reason = "The opening range is incomplete."
    elif latest is None or latest.volume is None or latest.volume <= 0:
        reason = "The latest completed minute has no verified traded close."
    else:
        reason = None
        direction = "Above" if latest.close > high else "Below" if latest.close < low else None
    return {
        "open": float(latest.open) if latest else None,
        "high": float(latest.high) if latest else None,
        "low": float(latest.low) if latest else None,
        "close": float(latest.close) if latest else None,
        "volume": latest.volume if latest else None,
        "range_high": float(high) if high is not None else None,
        "range_low": float(low) if low is not None else None,
        "opening_range_source": source,
        "direction": direction,
        "status": "DATA_REQUIRED" if reason else "MATCH" if direction else "NO_MATCH",
        "reason": reason,
    }
