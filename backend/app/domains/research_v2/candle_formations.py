from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import (
    CanonicalCandle,
    CanonicalMarketSnapshot,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.indicators import rounded, true_ranges, wilder_average
from app.domains.research_v2.versions import CANDLE_FORMATION_ENGINE_VERSION


class CandleDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class CandleBodyClass(StrEnum):
    DOJI = "DOJI"
    SMALL = "SMALL"
    NORMAL = "NORMAL"
    LARGE = "LARGE"
    WIDE_RANGE = "WIDE_RANGE"


class PatternDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class PatternFamily(StrEnum):
    SINGLE_CANDLE = "SINGLE_CANDLE"
    TWO_CANDLE = "TWO_CANDLE"
    THREE_CANDLE = "THREE_CANDLE"
    MULTI_CANDLE = "MULTI_CANDLE"
    COMPRESSION = "COMPRESSION"
    GAP = "GAP"


class CandlePattern(StrEnum):
    DOJI = "DOJI"
    DRAGONFLY_DOJI = "DRAGONFLY_DOJI"
    GRAVESTONE_DOJI = "GRAVESTONE_DOJI"
    SPINNING_TOP = "SPINNING_TOP"
    BULLISH_MARUBOZU = "BULLISH_MARUBOZU"
    BEARISH_MARUBOZU = "BEARISH_MARUBOZU"
    HAMMER = "HAMMER"
    HANGING_MAN = "HANGING_MAN"
    INVERTED_HAMMER = "INVERTED_HAMMER"
    SHOOTING_STAR = "SHOOTING_STAR"
    LONG_LOWER_SHADOW = "LONG_LOWER_SHADOW"
    LONG_UPPER_SHADOW = "LONG_UPPER_SHADOW"
    BULLISH_ENGULFING = "BULLISH_ENGULFING"
    BEARISH_ENGULFING = "BEARISH_ENGULFING"
    BULLISH_HARAMI = "BULLISH_HARAMI"
    BEARISH_HARAMI = "BEARISH_HARAMI"
    BULLISH_HARAMI_CROSS = "BULLISH_HARAMI_CROSS"
    BEARISH_HARAMI_CROSS = "BEARISH_HARAMI_CROSS"
    BULLISH_DOJI_STAR = "BULLISH_DOJI_STAR"
    BEARISH_DOJI_STAR = "BEARISH_DOJI_STAR"
    PIERCING_LINE = "PIERCING_LINE"
    DARK_CLOUD_COVER = "DARK_CLOUD_COVER"
    ON_NECK = "ON_NECK"
    TWEEZER_BOTTOM = "TWEEZER_BOTTOM"
    TWEEZER_TOP = "TWEEZER_TOP"
    INSIDE_BAR = "INSIDE_BAR"
    OUTSIDE_BAR = "OUTSIDE_BAR"
    MORNING_STAR = "MORNING_STAR"
    EVENING_STAR = "EVENING_STAR"
    MORNING_DOJI_STAR = "MORNING_DOJI_STAR"
    EVENING_DOJI_STAR = "EVENING_DOJI_STAR"
    THREE_WHITE_SOLDIERS = "THREE_WHITE_SOLDIERS"
    THREE_BLACK_CROWS = "THREE_BLACK_CROWS"
    THREE_INSIDE_UP = "THREE_INSIDE_UP"
    THREE_INSIDE_DOWN = "THREE_INSIDE_DOWN"
    THREE_OUTSIDE_UP = "THREE_OUTSIDE_UP"
    THREE_OUTSIDE_DOWN = "THREE_OUTSIDE_DOWN"
    RISING_THREE_METHODS = "RISING_THREE_METHODS"
    FALLING_THREE_METHODS = "FALLING_THREE_METHODS"
    BULLISH_ABANDONED_BABY = "BULLISH_ABANDONED_BABY"
    BEARISH_ABANDONED_BABY = "BEARISH_ABANDONED_BABY"
    BULLISH_TRI_STAR = "BULLISH_TRI_STAR"
    BEARISH_TRI_STAR = "BEARISH_TRI_STAR"
    BULLISH_KICKING = "BULLISH_KICKING"
    BEARISH_KICKING = "BEARISH_KICKING"
    UPSIDE_TASUKI_GAP = "UPSIDE_TASUKI_GAP"
    DOWNSIDE_TASUKI_GAP = "DOWNSIDE_TASUKI_GAP"
    RISING_WINDOW = "RISING_WINDOW"
    FALLING_WINDOW = "FALLING_WINDOW"
    MOTHER_BAR_COMPRESSION = "MOTHER_BAR_COMPRESSION"
    NESTED_INSIDE_BAR = "NESTED_INSIDE_BAR"
    NR4 = "NR4"
    NR7 = "NR7"
    BULLISH_FAKEY = "BULLISH_FAKEY"
    BEARISH_FAKEY = "BEARISH_FAKEY"
    BULLISH_COMPRESSION_BREAKOUT = "BULLISH_COMPRESSION_BREAKOUT"
    BEARISH_COMPRESSION_BREAKOUT = "BEARISH_COMPRESSION_BREAKOUT"


class InsideRelationship(StrEnum):
    STRICT = "STRICT"
    BOUNDARY = "BOUNDARY"


class CandleFormationConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2)
    doji_body_ratio: Decimal = Field(default=Decimal("0.10"), gt=0, lt=1)
    small_body_ratio: Decimal = Field(default=Decimal("0.30"), gt=0, lt=1)
    large_body_ratio: Decimal = Field(default=Decimal("0.60"), gt=0, lt=1)
    wide_range_atr: Decimal = Field(default=Decimal("1.25"), gt=0)
    marubozu_body_ratio: Decimal = Field(default=Decimal("0.80"), gt=0, lt=1)
    shadow_long_ratio: Decimal = Field(default=Decimal("0.55"), gt=0, lt=1)
    wick_small_ratio: Decimal = Field(default=Decimal("0.12"), ge=0, lt=1)
    hammer_wick_to_body: Decimal = Field(default=Decimal("2.0"), gt=0)
    tweezer_tolerance_atr: Decimal = Field(default=Decimal("0.10"), ge=0)
    boundary_tolerance_atr: Decimal = Field(default=Decimal("0.02"), ge=0)
    minimum_inside_bars: int = Field(default=2, ge=2, le=10)
    maximum_inside_bars: int = Field(default=12, ge=2, le=30)
    trend_context_bars: int = Field(default=4, ge=2, le=10)
    maximum_patterns: int = Field(default=300, ge=20, le=2000)

    @model_validator(mode="after")
    def validate_thresholds(self) -> CandleFormationConfig:
        if not self.doji_body_ratio < self.small_body_ratio < self.large_body_ratio:
            raise ValueError("body ratios must increase from doji to small to large")
        if self.maximum_inside_bars < self.minimum_inside_bars:
            raise ValueError("maximum inside bars cannot be below minimum")
        return self


DEFAULT_CANDLE_FORMATION_CONFIG = CandleFormationConfig()


class CandleAnatomy(ContractModel):
    candle_id: str = Field(min_length=1, max_length=512)
    timeframe: MarketTimeframe
    index: int = Field(ge=0)
    direction: CandleDirection
    body_class: CandleBodyClass
    range: Decimal = Field(ge=0)
    body: Decimal = Field(ge=0)
    upper_wick: Decimal = Field(ge=0)
    lower_wick: Decimal = Field(ge=0)
    body_ratio: Decimal = Field(ge=0, le=1)
    upper_wick_ratio: Decimal = Field(ge=0, le=1)
    lower_wick_ratio: Decimal = Field(ge=0, le=1)
    close_location_ratio: Decimal = Field(ge=0, le=1)
    range_atr: Decimal | None = Field(default=None, ge=0)


class PatternMatch(ContractModel):
    pattern_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    pattern: CandlePattern
    family: PatternFamily
    direction: PatternDirection
    start_index: int = Field(ge=0)
    end_index: int = Field(ge=0)
    candle_ids: tuple[str, ...]
    occurred_at: datetime
    confirmed_at: datetime
    mother_candle_id: str | None = Field(default=None, min_length=1, max_length=512)
    mother_index: int | None = Field(default=None, ge=0)
    inside_count: int | None = Field(default=None, ge=1)
    inside_relationship: InsideRelationship | None = None
    is_primary: bool = False
    evidence: tuple[str, ...] = ()
    decision_eligible: Literal[False] = False

    @model_validator(mode="after")
    def validate_indices(self) -> PatternMatch:
        if self.end_index < self.start_index:
            raise ValueError("pattern end cannot predate start")
        if not self.candle_ids:
            raise ValueError("pattern requires candle evidence")
        compression_fields = (self.mother_candle_id, self.mother_index, self.inside_count)
        if self.pattern == CandlePattern.MOTHER_BAR_COMPRESSION:
            if any(value is None for value in compression_fields):
                raise ValueError("mother-bar compression requires mother evidence")
        elif any(value is not None for value in compression_fields):
            raise ValueError("mother fields are reserved for mother-bar compression")
        return self


class TimeframeCandleFormations(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    candles_used: int = Field(ge=0)
    confirmed_through: datetime | None = None
    latest_anatomy: CandleAnatomy | None = None
    patterns: tuple[PatternMatch, ...] = ()
    primary_pattern: PatternMatch | None = None
    developing_patterns: tuple[CandlePattern, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


class CandleFormationReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = CANDLE_FORMATION_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeCandleFormations, ...]
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> CandleFormationReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("formation report must contain canonical timeframe order")
        return self


_PATTERN_META: dict[CandlePattern, tuple[PatternFamily, PatternDirection, int]] = {
    CandlePattern.DOJI: (PatternFamily.SINGLE_CANDLE, PatternDirection.NEUTRAL, 10),
    CandlePattern.DRAGONFLY_DOJI: (PatternFamily.SINGLE_CANDLE, PatternDirection.BULLISH, 40),
    CandlePattern.GRAVESTONE_DOJI: (PatternFamily.SINGLE_CANDLE, PatternDirection.BEARISH, 40),
    CandlePattern.SPINNING_TOP: (PatternFamily.SINGLE_CANDLE, PatternDirection.NEUTRAL, 15),
    CandlePattern.BULLISH_MARUBOZU: (PatternFamily.SINGLE_CANDLE, PatternDirection.BULLISH, 30),
    CandlePattern.BEARISH_MARUBOZU: (PatternFamily.SINGLE_CANDLE, PatternDirection.BEARISH, 30),
    CandlePattern.HAMMER: (PatternFamily.SINGLE_CANDLE, PatternDirection.BULLISH, 35),
    CandlePattern.HANGING_MAN: (PatternFamily.SINGLE_CANDLE, PatternDirection.BEARISH, 35),
    CandlePattern.INVERTED_HAMMER: (PatternFamily.SINGLE_CANDLE, PatternDirection.BULLISH, 35),
    CandlePattern.SHOOTING_STAR: (PatternFamily.SINGLE_CANDLE, PatternDirection.BEARISH, 35),
    CandlePattern.LONG_LOWER_SHADOW: (PatternFamily.SINGLE_CANDLE, PatternDirection.BULLISH, 20),
    CandlePattern.LONG_UPPER_SHADOW: (PatternFamily.SINGLE_CANDLE, PatternDirection.BEARISH, 20),
}

for _pattern in CandlePattern:
    if _pattern in _PATTERN_META:
        continue
    if _pattern in {CandlePattern.MOTHER_BAR_COMPRESSION, CandlePattern.NESTED_INSIDE_BAR, CandlePattern.NR4, CandlePattern.NR7, CandlePattern.BULLISH_FAKEY, CandlePattern.BEARISH_FAKEY, CandlePattern.BULLISH_COMPRESSION_BREAKOUT, CandlePattern.BEARISH_COMPRESSION_BREAKOUT}:
        family = PatternFamily.COMPRESSION
    elif _pattern in {CandlePattern.BULLISH_ABANDONED_BABY, CandlePattern.BEARISH_ABANDONED_BABY, CandlePattern.BULLISH_KICKING, CandlePattern.BEARISH_KICKING, CandlePattern.UPSIDE_TASUKI_GAP, CandlePattern.DOWNSIDE_TASUKI_GAP, CandlePattern.RISING_WINDOW, CandlePattern.FALLING_WINDOW}:
        family = PatternFamily.GAP
    elif _pattern in {CandlePattern.RISING_THREE_METHODS, CandlePattern.FALLING_THREE_METHODS}:
        family = PatternFamily.MULTI_CANDLE
    elif _pattern in {CandlePattern.MORNING_STAR, CandlePattern.EVENING_STAR, CandlePattern.MORNING_DOJI_STAR, CandlePattern.EVENING_DOJI_STAR, CandlePattern.THREE_WHITE_SOLDIERS, CandlePattern.THREE_BLACK_CROWS, CandlePattern.THREE_INSIDE_UP, CandlePattern.THREE_INSIDE_DOWN, CandlePattern.THREE_OUTSIDE_UP, CandlePattern.THREE_OUTSIDE_DOWN, CandlePattern.BULLISH_TRI_STAR, CandlePattern.BEARISH_TRI_STAR}:
        family = PatternFamily.THREE_CANDLE
    else:
        family = PatternFamily.TWO_CANDLE
    direction = PatternDirection.BULLISH if _pattern.value.startswith(("BULLISH", "MORNING", "THREE_WHITE", "THREE_INSIDE_UP", "THREE_OUTSIDE_UP", "RISING", "UPSIDE", "PIERCING", "TWEEZER_BOTTOM")) else PatternDirection.BEARISH if _pattern.value.startswith(("BEARISH", "EVENING", "THREE_BLACK", "THREE_INSIDE_DOWN", "THREE_OUTSIDE_DOWN", "FALLING", "DOWNSIDE", "DARK", "TWEEZER_TOP")) else PatternDirection.NEUTRAL
    priority = 80 if family in {PatternFamily.MULTI_CANDLE, PatternFamily.COMPRESSION, PatternFamily.GAP} else 65 if family == PatternFamily.THREE_CANDLE else 50
    _PATTERN_META[_pattern] = (family, direction, priority)


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _direction(candle: CanonicalCandle) -> CandleDirection:
    if candle.close > candle.open:
        return CandleDirection.BULLISH
    if candle.close < candle.open:
        return CandleDirection.BEARISH
    return CandleDirection.NEUTRAL


def _metrics(candle: CanonicalCandle) -> tuple[float, float, float, float, float, float, float, float]:
    high, low, open_, close = map(float, (candle.high, candle.low, candle.open, candle.close))
    total = max(high - low, 0.0)
    body = abs(close - open_)
    upper = max(high - max(open_, close), 0.0)
    lower = max(min(open_, close) - low, 0.0)
    if total == 0:
        return total, body, upper, lower, 0.0, 0.0, 0.0, 0.5
    return total, body, upper, lower, body / total, upper / total, lower / total, (close - low) / total


def _anatomy(candle: CanonicalCandle, index: int, atr: float | None, config: CandleFormationConfig) -> CandleAnatomy:
    total, body, upper, lower, body_ratio, upper_ratio, lower_ratio, close_location = _metrics(candle)
    range_atr = None if atr is None or atr <= 0 else total / atr
    if body_ratio <= float(config.doji_body_ratio):
        body_class = CandleBodyClass.DOJI
    elif range_atr is not None and range_atr >= float(config.wide_range_atr):
        body_class = CandleBodyClass.WIDE_RANGE
    elif body_ratio <= float(config.small_body_ratio):
        body_class = CandleBodyClass.SMALL
    elif body_ratio >= float(config.large_body_ratio):
        body_class = CandleBodyClass.LARGE
    else:
        body_class = CandleBodyClass.NORMAL
    return CandleAnatomy(
        candle_id=candle.candle_id,
        timeframe=candle.timeframe,
        index=index,
        direction=_direction(candle),
        body_class=body_class,
        range=rounded(total),
        body=rounded(body),
        upper_wick=rounded(upper),
        lower_wick=rounded(lower),
        body_ratio=rounded(body_ratio),
        upper_wick_ratio=rounded(upper_ratio),
        lower_wick_ratio=rounded(lower_ratio),
        close_location_ratio=rounded(close_location),
        range_atr=None if range_atr is None else rounded(range_atr),
    )


def _make_match(pattern: CandlePattern, frame: TimeframeSnapshot, start: int, end: int, *, evidence: tuple[str, ...] = (), mother_index: int | None = None, inside_count: int | None = None, relationship: InsideRelationship | None = None) -> PatternMatch:
    family, direction, _ = _PATTERN_META[pattern]
    candles = frame.confirmed_candles
    return PatternMatch(
        pattern_id=_stable_id(CANDLE_FORMATION_ENGINE_VERSION, frame.timeframe, pattern, *(c.candle_id for c in candles[start : end + 1])),
        timeframe=frame.timeframe,
        pattern=pattern,
        family=family,
        direction=direction,
        start_index=start,
        end_index=end,
        candle_ids=tuple(c.candle_id for c in candles[start : end + 1]),
        occurred_at=candles[start].start_at,
        confirmed_at=candles[end].end_at,
        mother_candle_id=candles[mother_index].candle_id if mother_index is not None else None,
        mother_index=mother_index,
        inside_count=inside_count,
        inside_relationship=relationship,
        evidence=evidence,
    )


def _prior_trend(candles: tuple[CanonicalCandle, ...], index: int, bars: int) -> int:
    start = max(0, index - bars)
    if index - start < 2:
        return 0
    change = float(candles[index - 1].close - candles[start].close)
    return 1 if change > 0 else -1 if change < 0 else 0


def _inside(child: CanonicalCandle, mother: CanonicalCandle, tolerance: float) -> InsideRelationship | None:
    if float(child.high) < float(mother.high) and float(child.low) > float(mother.low):
        return InsideRelationship.STRICT
    if float(child.high) <= float(mother.high) + tolerance and float(child.low) >= float(mother.low) - tolerance:
        return InsideRelationship.BOUNDARY
    return None


def _single_patterns(frame: TimeframeSnapshot, anatomy: list[CandleAnatomy], config: CandleFormationConfig) -> list[PatternMatch]:
    matches: list[PatternMatch] = []
    for index, (candle, item) in enumerate(zip(frame.confirmed_candles, anatomy)):
        total, body, upper, lower, body_ratio, upper_ratio, lower_ratio, _ = _metrics(candle)
        if total <= 0:
            continue
        trend = _prior_trend(frame.confirmed_candles, index, config.trend_context_bars)
        if body_ratio <= float(config.doji_body_ratio):
            matches.append(_make_match(CandlePattern.DOJI, frame, index, index))
            if lower_ratio >= 0.60 and upper_ratio <= float(config.wick_small_ratio):
                matches.append(_make_match(CandlePattern.DRAGONFLY_DOJI, frame, index, index))
            if upper_ratio >= 0.60 and lower_ratio <= float(config.wick_small_ratio):
                matches.append(_make_match(CandlePattern.GRAVESTONE_DOJI, frame, index, index))
        if body_ratio <= float(config.small_body_ratio) and upper_ratio >= 0.20 and lower_ratio >= 0.20:
            matches.append(_make_match(CandlePattern.SPINNING_TOP, frame, index, index))
        if body_ratio >= float(config.marubozu_body_ratio) and upper_ratio <= float(config.wick_small_ratio) and lower_ratio <= float(config.wick_small_ratio):
            pattern = CandlePattern.BULLISH_MARUBOZU if candle.close > candle.open else CandlePattern.BEARISH_MARUBOZU if candle.close < candle.open else None
            if pattern:
                matches.append(_make_match(pattern, frame, index, index))
        lower_shape = lower >= max(body * float(config.hammer_wick_to_body), total * 0.45) and upper_ratio <= 0.20
        upper_shape = upper >= max(body * float(config.hammer_wick_to_body), total * 0.45) and lower_ratio <= 0.20
        if lower_shape:
            matches.append(_make_match(CandlePattern.HANGING_MAN if trend > 0 else CandlePattern.HAMMER, frame, index, index, evidence=("long lower rejection wick",)))
        if upper_shape:
            matches.append(_make_match(CandlePattern.SHOOTING_STAR if trend > 0 else CandlePattern.INVERTED_HAMMER, frame, index, index, evidence=("long upper rejection wick",)))
        if lower_ratio >= float(config.shadow_long_ratio):
            matches.append(_make_match(CandlePattern.LONG_LOWER_SHADOW, frame, index, index))
        if upper_ratio >= float(config.shadow_long_ratio):
            matches.append(_make_match(CandlePattern.LONG_UPPER_SHADOW, frame, index, index))
    return matches


def _two_patterns(frame: TimeframeSnapshot, anatomy: list[CandleAnatomy], atrs: list[float | None], config: CandleFormationConfig) -> list[PatternMatch]:
    matches: list[PatternMatch] = []
    candles = frame.confirmed_candles
    for index in range(1, len(candles)):
        previous, current = candles[index - 1], candles[index]
        previous_low_body, previous_high_body = sorted((previous.open, previous.close))
        current_low_body, current_high_body = sorted((current.open, current.close))
        previous_bullish, current_bullish = previous.close > previous.open, current.close > current.open
        previous_bearish, current_bearish = previous.close < previous.open, current.close < current.open
        current_doji = anatomy[index].body_class == CandleBodyClass.DOJI
        if previous_bearish and current_bullish and current_low_body <= previous_low_body and current_high_body >= previous_high_body:
            matches.append(_make_match(CandlePattern.BULLISH_ENGULFING, frame, index - 1, index))
        if previous_bullish and current_bearish and current_low_body <= previous_low_body and current_high_body >= previous_high_body:
            matches.append(_make_match(CandlePattern.BEARISH_ENGULFING, frame, index - 1, index))
        contained_body = current_low_body >= previous_low_body and current_high_body <= previous_high_body
        if contained_body and previous_bearish:
            matches.append(_make_match(CandlePattern.BULLISH_HARAMI_CROSS if current_doji else CandlePattern.BULLISH_HARAMI, frame, index - 1, index))
        if contained_body and previous_bullish:
            matches.append(_make_match(CandlePattern.BEARISH_HARAMI_CROSS if current_doji else CandlePattern.BEARISH_HARAMI, frame, index - 1, index))
        if current_doji and previous_bearish and current.high < previous.close:
            matches.append(_make_match(CandlePattern.BULLISH_DOJI_STAR, frame, index - 1, index))
        if current_doji and previous_bullish and current.low > previous.close:
            matches.append(_make_match(CandlePattern.BEARISH_DOJI_STAR, frame, index - 1, index))
        midpoint = (previous.open + previous.close) / 2
        if previous_bearish and current_bullish and current.open <= previous.close and current.close > midpoint and current.close < previous.open:
            matches.append(_make_match(CandlePattern.PIERCING_LINE, frame, index - 1, index))
        if previous_bullish and current_bearish and current.open >= previous.close and current.close < midpoint and current.close > previous.open:
            matches.append(_make_match(CandlePattern.DARK_CLOUD_COVER, frame, index - 1, index))
        tolerance = (atrs[index] or 0.0) * float(config.tweezer_tolerance_atr)
        if previous_bearish and current_bullish and abs(float(current.close - previous.low)) <= max(tolerance, float(previous.high - previous.low) * 0.05) and current.close < previous.close:
            matches.append(_make_match(CandlePattern.ON_NECK, frame, index - 1, index))
        if previous_bearish and current_bullish and abs(float(previous.low - current.low)) <= tolerance:
            matches.append(_make_match(CandlePattern.TWEEZER_BOTTOM, frame, index - 1, index))
        if previous_bullish and current_bearish and abs(float(previous.high - current.high)) <= tolerance:
            matches.append(_make_match(CandlePattern.TWEEZER_TOP, frame, index - 1, index))
        boundary = (atrs[index] or 0.0) * float(config.boundary_tolerance_atr)
        relationship = _inside(current, previous, boundary)
        if relationship:
            matches.append(_make_match(CandlePattern.INSIDE_BAR, frame, index - 1, index, evidence=(relationship.value,)))
        if current.high > previous.high and current.low < previous.low:
            matches.append(_make_match(CandlePattern.OUTSIDE_BAR, frame, index - 1, index))
        if current.low > previous.high:
            matches.append(_make_match(CandlePattern.RISING_WINDOW, frame, index - 1, index))
        if current.high < previous.low:
            matches.append(_make_match(CandlePattern.FALLING_WINDOW, frame, index - 1, index))
        if anatomy[index - 1].body_ratio >= config.marubozu_body_ratio and anatomy[index].body_ratio >= config.marubozu_body_ratio:
            if previous_bearish and current_bullish and current.low > previous.high:
                matches.append(_make_match(CandlePattern.BULLISH_KICKING, frame, index - 1, index))
            if previous_bullish and current_bearish and current.high < previous.low:
                matches.append(_make_match(CandlePattern.BEARISH_KICKING, frame, index - 1, index))
    return matches


def _three_patterns(frame: TimeframeSnapshot, anatomy: list[CandleAnatomy]) -> list[PatternMatch]:
    matches: list[PatternMatch] = []
    candles = frame.confirmed_candles
    for index in range(2, len(candles)):
        first, middle, last = candles[index - 2 : index + 1]
        first_bear, first_bull = first.close < first.open, first.close > first.open
        last_bull, last_bear = last.close > last.open, last.close < last.open
        first_mid = (first.open + first.close) / 2
        small_middle = anatomy[index - 1].body_class in {CandleBodyClass.DOJI, CandleBodyClass.SMALL}
        if first_bear and small_middle and last_bull and last.close > first_mid:
            pattern = CandlePattern.MORNING_DOJI_STAR if anatomy[index - 1].body_class == CandleBodyClass.DOJI else CandlePattern.MORNING_STAR
            matches.append(_make_match(pattern, frame, index - 2, index))
        if first_bull and small_middle and last_bear and last.close < first_mid:
            pattern = CandlePattern.EVENING_DOJI_STAR if anatomy[index - 1].body_class == CandleBodyClass.DOJI else CandlePattern.EVENING_STAR
            matches.append(_make_match(pattern, frame, index - 2, index))
        three = candles[index - 2 : index + 1]
        if all(item.close > item.open for item in three) and all(current.close > previous.close for previous, current in zip(three, three[1:])) and all(current.open <= previous.close and current.open >= previous.open for previous, current in zip(three, three[1:])):
            matches.append(_make_match(CandlePattern.THREE_WHITE_SOLDIERS, frame, index - 2, index))
        if all(item.close < item.open for item in three) and all(current.close < previous.close for previous, current in zip(three, three[1:])) and all(current.open >= previous.close and current.open <= previous.open for previous, current in zip(three, three[1:])):
            matches.append(_make_match(CandlePattern.THREE_BLACK_CROWS, frame, index - 2, index))
        second_inside_body = min(middle.open, middle.close) >= min(first.open, first.close) and max(middle.open, middle.close) <= max(first.open, first.close)
        second_engulfs_body = min(middle.open, middle.close) <= min(first.open, first.close) and max(middle.open, middle.close) >= max(first.open, first.close)
        if first_bear and second_inside_body and last_bull and last.close > first.open:
            matches.append(_make_match(CandlePattern.THREE_INSIDE_UP, frame, index - 2, index))
        if first_bull and second_inside_body and last_bear and last.close < first.open:
            matches.append(_make_match(CandlePattern.THREE_INSIDE_DOWN, frame, index - 2, index))
        if first_bear and middle.close > middle.open and second_engulfs_body and last_bull and last.close > middle.close:
            matches.append(_make_match(CandlePattern.THREE_OUTSIDE_UP, frame, index - 2, index))
        if first_bull and middle.close < middle.open and second_engulfs_body and last_bear and last.close < middle.close:
            matches.append(_make_match(CandlePattern.THREE_OUTSIDE_DOWN, frame, index - 2, index))
        if first_bear and last_bull and anatomy[index - 1].body_class == CandleBodyClass.DOJI and middle.high < first.low and last.low > middle.high:
            matches.append(_make_match(CandlePattern.BULLISH_ABANDONED_BABY, frame, index - 2, index))
        if first_bull and last_bear and anatomy[index - 1].body_class == CandleBodyClass.DOJI and middle.low > first.high and last.high < middle.low:
            matches.append(_make_match(CandlePattern.BEARISH_ABANDONED_BABY, frame, index - 2, index))
        if first.close > first.open and middle.close > middle.open and middle.low > first.high and last.close < last.open and last.close > first.high:
            matches.append(_make_match(CandlePattern.UPSIDE_TASUKI_GAP, frame, index - 2, index))
        if first.close < first.open and middle.close < middle.open and middle.high < first.low and last.close > last.open and last.close < first.low:
            matches.append(_make_match(CandlePattern.DOWNSIDE_TASUKI_GAP, frame, index - 2, index))
        if all(anatomy[item].body_class == CandleBodyClass.DOJI for item in range(index - 2, index + 1)):
            if middle.low < first.low and last.low > middle.low:
                matches.append(_make_match(CandlePattern.BULLISH_TRI_STAR, frame, index - 2, index))
            if middle.high > first.high and last.high < middle.high:
                matches.append(_make_match(CandlePattern.BEARISH_TRI_STAR, frame, index - 2, index))
    return matches


def _multi_patterns(frame: TimeframeSnapshot, anatomy: list[CandleAnatomy], atrs: list[float | None], config: CandleFormationConfig) -> list[PatternMatch]:
    matches: list[PatternMatch] = []
    candles = frame.confirmed_candles
    for index in range(3, len(candles)):
        ranges = [float(item.high - item.low) for item in candles[index - 3 : index + 1]]
        if ranges[-1] == min(ranges):
            matches.append(_make_match(CandlePattern.NR4, frame, index - 3, index))
    for index in range(6, len(candles)):
        ranges = [float(item.high - item.low) for item in candles[index - 6 : index + 1]]
        if ranges[-1] == min(ranges):
            matches.append(_make_match(CandlePattern.NR7, frame, index - 6, index))
    for index in range(len(candles)):
        boundary = (atrs[index] or 0.0) * float(config.boundary_tolerance_atr)
        count = 0
        relationships: list[InsideRelationship] = []
        for child_index in range(index + 1, min(len(candles), index + 1 + config.maximum_inside_bars)):
            relation = _inside(candles[child_index], candles[index], boundary)
            if relation is None:
                break
            relationships.append(relation)
            count += 1
        if count >= config.minimum_inside_bars:
            end = index + count
            relationship = InsideRelationship.STRICT if all(item == InsideRelationship.STRICT for item in relationships) else InsideRelationship.BOUNDARY
            matches.append(_make_match(CandlePattern.MOTHER_BAR_COMPRESSION, frame, index, end, mother_index=index, inside_count=count, relationship=relationship, evidence=(f"{count} consecutive bars contained by mother range",)))
            nested = all(_inside(candles[child], candles[child - 1], boundary) == InsideRelationship.STRICT for child in range(index + 2, end + 1))
            if nested:
                matches.append(_make_match(CandlePattern.NESTED_INSIDE_BAR, frame, index, end, evidence=("each inside bar contracts within the preceding bar",)))
            if end + 1 < len(candles):
                breakout = candles[end + 1]
                if breakout.close > candles[index].high:
                    matches.append(_make_match(CandlePattern.BULLISH_COMPRESSION_BREAKOUT, frame, index, end + 1, evidence=("confirmed close above mother high",)))
                elif breakout.close < candles[index].low:
                    matches.append(_make_match(CandlePattern.BEARISH_COMPRESSION_BREAKOUT, frame, index, end + 1, evidence=("confirmed close below mother low",)))
        if index >= 2:
            mother, inside_bar, current = candles[index - 2], candles[index - 1], candles[index]
            if _inside(inside_bar, mother, boundary):
                if current.low < mother.low and current.close > mother.low and current.close < mother.high:
                    matches.append(_make_match(CandlePattern.BULLISH_FAKEY, frame, index - 2, index, evidence=("downside mother-range breach reclaimed on close",)))
                if current.high > mother.high and current.close < mother.high and current.close > mother.low:
                    matches.append(_make_match(CandlePattern.BEARISH_FAKEY, frame, index - 2, index, evidence=("upside mother-range breach rejected on close",)))
    for index in range(4, len(candles)):
        group = candles[index - 4 : index + 1]
        first, last = group[0], group[-1]
        middle = group[1:4]
        if first.close > first.open and last.close > last.open and last.close > first.high and all(item.high < first.high and item.low > first.low for item in middle):
            matches.append(_make_match(CandlePattern.RISING_THREE_METHODS, frame, index - 4, index))
        if first.close < first.open and last.close < last.open and last.close < first.low and all(item.high < first.high and item.low > first.low for item in middle):
            matches.append(_make_match(CandlePattern.FALLING_THREE_METHODS, frame, index - 4, index))
    return matches


def _deduplicate_and_mark_primary(matches: list[PatternMatch], maximum: int) -> tuple[PatternMatch, ...]:
    unique: dict[tuple[CandlePattern, tuple[str, ...]], PatternMatch] = {}
    for match in matches:
        unique[(match.pattern, match.candle_ids)] = match
    ordered = sorted(unique.values(), key=lambda item: (item.end_index, item.start_index, item.pattern.value))
    if len(ordered) > maximum:
        ordered = ordered[-maximum:]
    by_end: dict[int, list[PatternMatch]] = {}
    for match in ordered:
        by_end.setdefault(match.end_index, []).append(match)
    primary_ids = {
        max(items, key=lambda item: (_PATTERN_META[item.pattern][2], item.start_index * -1, item.pattern.value)).pattern_id
        for items in by_end.values()
    }
    return tuple(item.model_copy(update={"is_primary": item.pattern_id in primary_ids}) for item in ordered)


def analyze_timeframe_candle_formations(frame: TimeframeSnapshot, config: CandleFormationConfig = DEFAULT_CANDLE_FORMATION_CONFIG) -> TimeframeCandleFormations:
    if frame.status != DataStatus.READY or not frame.confirmed_candles:
        return TimeframeCandleFormations(timeframe=frame.timeframe, status=frame.status, candles_used=len(frame.confirmed_candles), confirmed_through=frame.confirmed_through, reason=frame.reason or "no confirmed candles")
    atrs = wilder_average(true_ranges(frame.confirmed_candles), config.atr_period)
    anatomy = [_anatomy(candle, index, atrs[index], config) for index, candle in enumerate(frame.confirmed_candles)]
    matches = _deduplicate_and_mark_primary([
        *_single_patterns(frame, anatomy, config),
        *_two_patterns(frame, anatomy, atrs, config),
        *_three_patterns(frame, anatomy),
        *_multi_patterns(frame, anatomy, atrs, config),
    ], config.maximum_patterns)
    latest_primary = next((item for item in reversed(matches) if item.is_primary), None)
    preview_patterns: tuple[CandlePattern, ...] = ()
    if frame.developing_candle is not None:
        preview_frame = frame.model_copy(update={"confirmed_candles": (*frame.confirmed_candles, frame.developing_candle.model_copy(update={"state": "CONFIRMED", "completion_ratio": Decimal("1"), "observed_at": frame.developing_candle.end_at})), "confirmed_through": frame.developing_candle.end_at, "developing_candle": None, "completion_ratio": None})
        preview = analyze_timeframe_candle_formations(preview_frame, config)
        preview_patterns = tuple(item.pattern for item in preview.patterns if item.end_index == len(frame.confirmed_candles))
    return TimeframeCandleFormations(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        candles_used=len(frame.confirmed_candles),
        confirmed_through=frame.confirmed_through,
        latest_anatomy=anatomy[-1],
        patterns=matches,
        primary_pattern=latest_primary,
        developing_patterns=preview_patterns,
    )


def analyze_candle_formations(snapshot: CanonicalMarketSnapshot, config: CandleFormationConfig = DEFAULT_CANDLE_FORMATION_CONFIG) -> CandleFormationReport:
    timeframes = tuple(analyze_timeframe_candle_formations(frame, config) for frame in snapshot.timeframes)
    ready_count = sum(item.status == DataStatus.READY for item in timeframes)
    status = SnapshotStatus.COMPLETE if ready_count == len(TIMEFRAME_ORDER) else SnapshotStatus.PARTIAL if ready_count else SnapshotStatus.UNAVAILABLE
    return CandleFormationReport(
        report_id=_stable_id(CANDLE_FORMATION_ENGINE_VERSION, snapshot.snapshot_id),
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        timeframes=timeframes,
        quality_flags=() if status == SnapshotStatus.COMPLETE else (f"timeframe_coverage:{ready_count}/{len(TIMEFRAME_ORDER)}",),
    )
