"""Confirmed-candle, structure-backed classical chart-pattern analysis.

This module intentionally does not inherit a signal from a public repository.
It consumes JOVADO's confirmed swing points, uses ATR-relative tolerances, and
returns auditable geometry. A detected shape is descriptive evidence only.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import CanonicalMarketSnapshot, ContractModel, DataStatus, MarketTimeframe, SnapshotStatus, TIMEFRAME_ORDER, TimeframeSnapshot
from app.domains.research_v2.indicators import rounded, true_ranges, wilder_average
from app.domains.research_v2.market_structure import MarketStructureReport, SwingKind, SwingLayer, SwingPoint, TimeframeMarketStructure
from app.domains.research_v2.versions import CHART_PATTERN_ENGINE_VERSION


class ChartPatternKind(StrEnum):
    DOUBLE_TOP = "DOUBLE_TOP"
    DOUBLE_BOTTOM = "DOUBLE_BOTTOM"
    RISING_WEDGE = "RISING_WEDGE"
    FALLING_WEDGE = "FALLING_WEDGE"
    ASCENDING_TRIANGLE = "ASCENDING_TRIANGLE"
    DESCENDING_TRIANGLE = "DESCENDING_TRIANGLE"
    SYMMETRICAL_TRIANGLE = "SYMMETRICAL_TRIANGLE"
    RECTANGLE_RANGE = "RECTANGLE_RANGE"
    BULL_FLAG = "BULL_FLAG"
    BEAR_FLAG = "BEAR_FLAG"
    BULL_PENNANT = "BULL_PENNANT"
    BEAR_PENNANT = "BEAR_PENNANT"
    CUP_WITH_HANDLE = "CUP_WITH_HANDLE"


class ChartPatternDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class ChartPatternState(StrEnum):
    FORMING = "FORMING"
    CONFIRMED = "CONFIRMED"
    INVALIDATED = "INVALIDATED"


class DevelopingPatternState(StrEnum):
    FORMING = "FORMING"
    PROBING_BREAKOUT = "PROBING_BREAKOUT"
    PROBING_BREAKDOWN = "PROBING_BREAKDOWN"
    BREAKOUT_CLOSE_PENDING = "BREAKOUT_CLOSE_PENDING"
    BREAKDOWN_CLOSE_PENDING = "BREAKDOWN_CLOSE_PENDING"
    INVALIDATION_CLOSE_PENDING = "INVALIDATION_CLOSE_PENDING"


class ChartPatternConfig(ContractModel):
    atr_period: int = Field(default=14, ge=2)
    minimum_history: int = Field(default=20, ge=8)
    equal_extreme_tolerance_atr: Decimal = Field(default=Decimal("0.50"), gt=0)
    boundary_buffer_atr: Decimal = Field(default=Decimal("0.10"), ge=0)
    flat_slope_atr_per_bar: Decimal = Field(default=Decimal("0.05"), gt=0)
    minimum_slope_atr_per_bar: Decimal = Field(default=Decimal("0.02"), gt=0)
    minimum_convergence_ratio: Decimal = Field(default=Decimal("0.15"), gt=0, lt=1)
    maximum_rectangle_width_change: Decimal = Field(default=Decimal("0.30"), gt=0, lt=1)
    maximum_pattern_age_bars: int = Field(default=36, ge=4, le=240)
    maximum_line_pair_candidates: int = Field(default=5, ge=2, le=20)
    flagpole_lookback_bars: int = Field(default=24, ge=4, le=120)
    minimum_flagpole_atr: Decimal = Field(default=Decimal("2.50"), gt=0)
    maximum_consolidation_to_flagpole: Decimal = Field(default=Decimal("0.70"), gt=0, lt=1)
    cup_rim_tolerance_atr: Decimal = Field(default=Decimal("0.75"), gt=0)
    maximum_handle_retrace: Decimal = Field(default=Decimal("0.50"), gt=0, lt=1)
    max_patterns_per_timeframe: int = Field(default=16, ge=1, le=100)


DEFAULT_CHART_PATTERN_CONFIG = ChartPatternConfig()


class ChartPatternMatch(ContractModel):
    pattern_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    timeframe: MarketTimeframe
    kind: ChartPatternKind
    expected_direction: ChartPatternDirection
    breakout_direction: ChartPatternDirection | None = None
    state: ChartPatternState
    start_index: int = Field(ge=0)
    end_index: int = Field(ge=0)
    pivot_ids: tuple[str, ...] = Field(min_length=3)
    pivot_candle_ids: tuple[str, ...] = Field(min_length=3)
    occurred_at: datetime
    confirmed_at: datetime | None = None
    upper_boundary: Decimal = Field(gt=0)
    lower_boundary: Decimal = Field(gt=0)
    breakout_above: Decimal = Field(gt=0)
    breakdown_below: Decimal = Field(gt=0)
    invalidation_level: Decimal | None = Field(default=None, gt=0)
    measured_move: Decimal = Field(gt=0)
    projection_target: Decimal | None = Field(default=None, gt=0)
    evidence: tuple[str, ...] = ()
    decision_eligible: Literal[False] = False

    @model_validator(mode="after")
    def validate_geometry(self) -> ChartPatternMatch:
        if self.end_index < self.start_index:
            raise ValueError("chart pattern end cannot predate start")
        if self.upper_boundary <= self.lower_boundary:
            raise ValueError("upper boundary must exceed lower boundary")
        if self.state == ChartPatternState.CONFIRMED:
            if self.confirmed_at is None or self.breakout_direction is None:
                raise ValueError("confirmed chart pattern requires direction and timestamp")
        elif self.confirmed_at is not None or self.breakout_direction is not None:
            raise ValueError("unconfirmed chart pattern cannot carry breakout confirmation")
        return self


class DevelopingChartPatternPreview(ContractModel):
    """A current-candle probe; it never converts a pattern into a trade signal."""

    pattern_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    kind: ChartPatternKind
    expected_direction: ChartPatternDirection
    state: DevelopingPatternState
    observed_at: datetime
    completion_ratio: Decimal | None = Field(default=None, ge=0, lt=1)
    price: Decimal = Field(gt=0)
    breakout_above: Decimal = Field(gt=0)
    breakdown_below: Decimal = Field(gt=0)
    message: str = Field(min_length=1, max_length=500)
    trade_authorization: Literal[False] = False


class TimeframeChartPatterns(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    candles_used: int = Field(ge=0)
    swing_layer: SwingLayer | None = None
    confirmed_through: datetime | None = None
    patterns: tuple[ChartPatternMatch, ...] = ()
    primary_pattern: ChartPatternMatch | None = None
    developing_preview: DevelopingChartPatternPreview | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_timeframe(self) -> TimeframeChartPatterns:
        if self.status == DataStatus.READY:
            if self.swing_layer is None or self.confirmed_through is None:
                raise ValueError("ready chart patterns require a swing layer and confirmed timestamp")
        elif self.patterns or self.primary_pattern is not None or self.swing_layer is not None:
            raise ValueError("unavailable chart patterns cannot expose pattern output")
        elif self.reason is None:
            raise ValueError("unavailable chart patterns require a reason")
        return self


class ChartPatternReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = CHART_PATTERN_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    structure_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    timeframes: tuple[TimeframeChartPatterns, ...]
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False

    @model_validator(mode="after")
    def validate_report(self) -> ChartPatternReport:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("chart pattern report must use canonical timeframe order")
        return self


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _atr(frame: TimeframeSnapshot, config: ChartPatternConfig) -> Decimal:
    values = wilder_average(true_ranges(frame.confirmed_candles), config.atr_period)
    value = values[-1] if values else None
    if value is None or value <= 0:
        ranges = [float(candle.high - candle.low) for candle in frame.confirmed_candles]
        value = sum(ranges) / len(ranges) if ranges else 0.0
    return rounded(Decimal(str(value)))


def _line_at(first: SwingPoint, last: SwingPoint, index: int) -> Decimal:
    span = last.origin_index - first.origin_index
    return last.price if span <= 0 else first.price + (last.price - first.price) * Decimal(index - first.origin_index) / Decimal(span)


def _latest_pair(swings: tuple[SwingPoint, ...], kind: SwingKind) -> tuple[SwingPoint, SwingPoint] | None:
    points = [item for item in swings if item.kind == kind]
    return (points[-2], points[-1]) if len(points) >= 2 else None


def _state(*, expected: ChartPatternDirection, close: Decimal, upper: Decimal, lower: Decimal, buffer: Decimal, confirmed_at: datetime) -> tuple[ChartPatternState, ChartPatternDirection | None, datetime | None, Decimal | None, Decimal | None]:
    above, below = close > upper + buffer, close < lower - buffer
    if expected == ChartPatternDirection.BULLISH:
        if above:
            return ChartPatternState.CONFIRMED, ChartPatternDirection.BULLISH, confirmed_at, lower - buffer, upper
        if below:
            return ChartPatternState.INVALIDATED, None, None, lower - buffer, None
    elif expected == ChartPatternDirection.BEARISH:
        if below:
            return ChartPatternState.CONFIRMED, ChartPatternDirection.BEARISH, confirmed_at, upper + buffer, lower
        if above:
            return ChartPatternState.INVALIDATED, None, None, upper + buffer, None
    else:
        if above:
            return ChartPatternState.CONFIRMED, ChartPatternDirection.BULLISH, confirmed_at, lower - buffer, upper
        if below:
            return ChartPatternState.CONFIRMED, ChartPatternDirection.BEARISH, confirmed_at, upper + buffer, lower
    return ChartPatternState.FORMING, None, None, None, None


def _match(*, frame: TimeframeSnapshot, kind: ChartPatternKind, expected: ChartPatternDirection, pivots: tuple[SwingPoint, ...], upper: Decimal, lower: Decimal, atr: Decimal, config: ChartPatternConfig, evidence: tuple[str, ...], measured_move: Decimal | None = None) -> ChartPatternMatch | None:
    if upper <= lower or atr <= 0:
        return None
    current, buffer = frame.confirmed_candles[-1], atr * config.boundary_buffer_atr
    state, breakout_direction, confirmed_at, invalidation, base = _state(expected=expected, close=current.close, upper=upper, lower=lower, buffer=buffer, confirmed_at=current.end_at)
    measured = rounded(measured_move if measured_move is not None else upper - lower)
    if measured <= 0:
        return None
    target = None
    if state == ChartPatternState.CONFIRMED and breakout_direction == ChartPatternDirection.BULLISH and base is not None:
        target = rounded(base + measured)
    elif state == ChartPatternState.CONFIRMED and breakout_direction == ChartPatternDirection.BEARISH and base is not None:
        possible = rounded(base - measured)
        target = possible if possible > 0 else None
    return ChartPatternMatch(
        pattern_id=_stable_id(CHART_PATTERN_ENGINE_VERSION, frame.timeframe.value, kind.value, *(pivot.swing_id for pivot in pivots)),
        timeframe=frame.timeframe, kind=kind, expected_direction=expected, breakout_direction=breakout_direction, state=state,
        start_index=min(pivot.origin_index for pivot in pivots), end_index=max(pivot.origin_index for pivot in pivots),
        pivot_ids=tuple(pivot.swing_id for pivot in pivots), pivot_candle_ids=tuple(pivot.origin_candle_id for pivot in pivots),
        occurred_at=min(pivot.occurred_at for pivot in pivots), confirmed_at=confirmed_at,
        upper_boundary=rounded(upper), lower_boundary=rounded(lower), breakout_above=rounded(upper + buffer), breakdown_below=rounded(lower - buffer),
        invalidation_level=rounded(invalidation) if invalidation is not None else None, measured_move=measured, projection_target=target, evidence=evidence,
    )


def _chronological(pivots: tuple[SwingPoint, ...]) -> tuple[SwingPoint, ...]:
    return tuple(sorted(pivots, key=lambda item: (item.origin_index, item.swing_id)))


def _recent_pairs(swings: tuple[SwingPoint, ...], kind: SwingKind, limit: int) -> tuple[tuple[SwingPoint, SwingPoint], ...]:
    points = [item for item in swings if item.kind == kind]
    pairs: list[tuple[SwingPoint, SwingPoint]] = []
    for left_index in range(max(0, len(points) - limit), len(points) - 1):
        for right_index in range(left_index + 1, len(points)):
            pairs.append((points[left_index], points[right_index]))
    return tuple(pairs)


def _prior_impulse(frame: TimeframeSnapshot, start_index: int, direction: ChartPatternDirection, config: ChartPatternConfig) -> tuple[Decimal, Decimal] | None:
    """Return the pre-consolidation impulse and its anchor without inventing a trend."""

    candles = frame.confirmed_candles
    if start_index < 2:
        return None
    window = candles[max(0, start_index - config.flagpole_lookback_bars) : start_index + 1]
    if len(window) < 3:
        return None
    if direction == ChartPatternDirection.BULLISH:
        anchor = min(item.low for item in window[:-1])
        move = candles[start_index].high - anchor
    else:
        anchor = max(item.high for item in window[:-1])
        move = anchor - candles[start_index].low
    return (rounded(move), rounded(anchor)) if move > 0 else None


def _double_patterns(frame: TimeframeSnapshot, swings: tuple[SwingPoint, ...], atr: Decimal, config: ChartPatternConfig) -> list[ChartPatternMatch]:
    found: list[ChartPatternMatch] = []
    tolerance = atr * config.equal_extreme_tolerance_atr
    for first, middle, last in zip(swings, swings[1:], swings[2:]):
        if len(frame.confirmed_candles) - 1 - last.origin_index > config.maximum_pattern_age_bars:
            continue
        if first.kind == SwingKind.HIGH and middle.kind == SwingKind.LOW and last.kind == SwingKind.HIGH and abs(first.price - last.price) <= tolerance:
            candidate = _match(frame=frame, kind=ChartPatternKind.DOUBLE_TOP, expected=ChartPatternDirection.BEARISH, pivots=(first, middle, last), upper=max(first.price, last.price), lower=middle.price, atr=atr, config=config, evidence=("two confirmed swing highs are equal within ATR tolerance", "middle swing low is the neckline"))
            if candidate:
                found.append(candidate)
        if first.kind == SwingKind.LOW and middle.kind == SwingKind.HIGH and last.kind == SwingKind.LOW and abs(first.price - last.price) <= tolerance:
            candidate = _match(frame=frame, kind=ChartPatternKind.DOUBLE_BOTTOM, expected=ChartPatternDirection.BULLISH, pivots=(first, middle, last), upper=middle.price, lower=min(first.price, last.price), atr=atr, config=config, evidence=("two confirmed swing lows are equal within ATR tolerance", "middle swing high is the neckline"))
            if candidate:
                found.append(candidate)
    return found


def _line_patterns(frame: TimeframeSnapshot, swings: tuple[SwingPoint, ...], atr: Decimal, config: ChartPatternConfig) -> list[ChartPatternMatch]:
    result: list[ChartPatternMatch] = []
    now = len(frame.confirmed_candles) - 1
    for high_one, high_two in _recent_pairs(swings, SwingKind.HIGH, config.maximum_line_pair_candidates):
        for low_one, low_two in _recent_pairs(swings, SwingKind.LOW, config.maximum_line_pair_candidates):
            pivots = _chronological((high_one, low_one, high_two, low_two))
            start, end = pivots[0].origin_index, pivots[-1].origin_index
            if end <= start or now - end > config.maximum_pattern_age_bars:
                continue
            upper_start, lower_start = _line_at(high_one, high_two, start), _line_at(low_one, low_two, start)
            upper_now, lower_now = _line_at(high_one, high_two, now), _line_at(low_one, low_two, now)
            width_start, width_now = upper_start - lower_start, upper_now - lower_now
            if width_start <= 0 or width_now <= 0:
                continue
            high_slope = (high_two.price - high_one.price) / Decimal(max(1, high_two.origin_index - high_one.origin_index))
            low_slope = (low_two.price - low_one.price) / Decimal(max(1, low_two.origin_index - low_one.origin_index))
            min_slope, flat_slope = atr * config.minimum_slope_atr_per_bar, atr * config.flat_slope_atr_per_bar
            converged = width_now <= width_start * (Decimal("1") - config.minimum_convergence_ratio)

            def add(kind: ChartPatternKind, direction: ChartPatternDirection, note: str, *, move: Decimal | None = None, extra: tuple[str, ...] = ()) -> None:
                candidate = _match(
                    frame=frame, kind=kind, expected=direction, pivots=pivots,
                    upper=upper_now, lower=lower_now, atr=atr, config=config,
                    measured_move=move,
                    evidence=(note, "boundaries are fitted from confirmed TradON swing points", *extra),
                )
                if candidate:
                    result.append(candidate)

            if converged and high_slope > min_slope and low_slope > min_slope and low_slope > high_slope:
                add(ChartPatternKind.RISING_WEDGE, ChartPatternDirection.BEARISH, "both boundaries rise while the lower boundary rises faster")
            elif converged and high_slope < -min_slope and low_slope < -min_slope and high_slope < low_slope:
                add(ChartPatternKind.FALLING_WEDGE, ChartPatternDirection.BULLISH, "both boundaries fall while the upper boundary falls faster")
            elif converged and abs(high_slope) <= flat_slope and low_slope > min_slope:
                add(ChartPatternKind.ASCENDING_TRIANGLE, ChartPatternDirection.BULLISH, "flat swing-high boundary with rising swing lows")
            elif converged and high_slope < -min_slope and abs(low_slope) <= flat_slope:
                add(ChartPatternKind.DESCENDING_TRIANGLE, ChartPatternDirection.BEARISH, "falling swing highs with a flat swing-low boundary")
            elif converged and high_slope < -min_slope and low_slope > min_slope:
                add(ChartPatternKind.SYMMETRICAL_TRIANGLE, ChartPatternDirection.NEUTRAL, "descending highs and ascending lows converge")
            else:
                width_change = abs(width_now - width_start) / width_start
                if abs(high_slope) <= flat_slope and abs(low_slope) <= flat_slope and width_change <= config.maximum_rectangle_width_change:
                    add(ChartPatternKind.RECTANGLE_RANGE, ChartPatternDirection.NEUTRAL, "parallel, near-flat confirmed swing boundaries define a range")

            consolidation_range = max(width_start, width_now)
            parallel = abs(high_slope - low_slope) <= max(abs(high_slope), abs(low_slope)) * Decimal("0.65")
            bull_pole = _prior_impulse(frame, start, ChartPatternDirection.BULLISH, config)
            bear_pole = _prior_impulse(frame, start, ChartPatternDirection.BEARISH, config)
            if parallel and high_slope < -min_slope and low_slope < -min_slope and bull_pole is not None:
                move, _ = bull_pole
                if move >= atr * config.minimum_flagpole_atr and consolidation_range <= move * config.maximum_consolidation_to_flagpole:
                    add(ChartPatternKind.BULL_FLAG, ChartPatternDirection.BULLISH, "prior bullish impulse followed by a downward parallel consolidation", move=move, extra=("flagpole is ATR-qualified",))
            if parallel and high_slope > min_slope and low_slope > min_slope and bear_pole is not None:
                move, _ = bear_pole
                if move >= atr * config.minimum_flagpole_atr and consolidation_range <= move * config.maximum_consolidation_to_flagpole:
                    add(ChartPatternKind.BEAR_FLAG, ChartPatternDirection.BEARISH, "prior bearish impulse followed by an upward parallel consolidation", move=move, extra=("flagpole is ATR-qualified",))
            if converged and high_slope < -min_slope and low_slope > min_slope:
                if bull_pole is not None and bull_pole[0] >= atr * config.minimum_flagpole_atr and consolidation_range <= bull_pole[0] * config.maximum_consolidation_to_flagpole:
                    add(ChartPatternKind.BULL_PENNANT, ChartPatternDirection.BULLISH, "prior bullish impulse followed by a converging consolidation", move=bull_pole[0], extra=("flagpole is ATR-qualified",))
                if bear_pole is not None and bear_pole[0] >= atr * config.minimum_flagpole_atr and consolidation_range <= bear_pole[0] * config.maximum_consolidation_to_flagpole:
                    add(ChartPatternKind.BEAR_PENNANT, ChartPatternDirection.BEARISH, "prior bearish impulse followed by a converging consolidation", move=bear_pole[0], extra=("flagpole is ATR-qualified",))
    return result


def _cup_with_handle_patterns(frame: TimeframeSnapshot, swings: tuple[SwingPoint, ...], atr: Decimal, config: ChartPatternConfig) -> list[ChartPatternMatch]:
    """Find a structurally complete cup plus a shallow handle from confirmed swings."""

    result: list[ChartPatternMatch] = []
    for left_rim, cup_low, right_rim, handle_low in zip(swings, swings[1:], swings[2:], swings[3:]):
        if (left_rim.kind, cup_low.kind, right_rim.kind, handle_low.kind) != (SwingKind.HIGH, SwingKind.LOW, SwingKind.HIGH, SwingKind.LOW):
            continue
        if len(frame.confirmed_candles) - 1 - handle_low.origin_index > config.maximum_pattern_age_bars:
            continue
        rim = max(left_rim.price, right_rim.price)
        if abs(left_rim.price - right_rim.price) > atr * config.cup_rim_tolerance_atr:
            continue
        cup_depth = rim - cup_low.price
        handle_retrace = right_rim.price - handle_low.price
        if cup_depth <= 0 or handle_low.price <= cup_low.price or handle_retrace <= 0:
            continue
        if handle_retrace > cup_depth * config.maximum_handle_retrace:
            continue
        impulse = _prior_impulse(frame, left_rim.origin_index, ChartPatternDirection.BULLISH, config)
        if impulse is None or impulse[0] < atr * config.minimum_flagpole_atr:
            continue
        pivots = _chronological((left_rim, cup_low, right_rim, handle_low))
        candidate = _match(
            frame=frame,
            kind=ChartPatternKind.CUP_WITH_HANDLE,
            expected=ChartPatternDirection.BULLISH,
            pivots=pivots,
            upper=rim,
            lower=handle_low.price,
            atr=atr,
            config=config,
            measured_move=cup_depth,
            evidence=(
                "prior bullish trend with two ATR-tolerant cup rims",
                "handle retraces less than the configured portion of cup depth",
                "cup and handle use confirmed TradON swing points",
            ),
        )
        if candidate:
            result.append(candidate)
    return result


def _developing_preview(frame: TimeframeSnapshot, patterns: tuple[ChartPatternMatch, ...]) -> DevelopingChartPatternPreview | None:
    candle = frame.developing_candle
    active = next((item for item in patterns if item.state == ChartPatternState.FORMING), None)
    if candle is None or active is None:
        return None
    close, high, low = candle.close, candle.high, candle.low
    if active.expected_direction == ChartPatternDirection.BULLISH:
        if close >= active.breakout_above:
            state, message = DevelopingPatternState.BREAKOUT_CLOSE_PENDING, "Live close is above the breakout boundary; wait for this timeframe candle to close."
        elif high >= active.breakout_above:
            state, message = DevelopingPatternState.PROBING_BREAKOUT, "Live high crossed the breakout boundary, but the closing confirmation is still pending."
        elif close <= active.breakdown_below:
            state, message = DevelopingPatternState.INVALIDATION_CLOSE_PENDING, "Live close is below the invalidation boundary; wait for the timeframe candle to close."
        else:
            state, message = DevelopingPatternState.FORMING, "Pattern remains inside its boundaries on the current developing candle."
    elif active.expected_direction == ChartPatternDirection.BEARISH:
        if close <= active.breakdown_below:
            state, message = DevelopingPatternState.BREAKDOWN_CLOSE_PENDING, "Live close is below the breakdown boundary; wait for this timeframe candle to close."
        elif low <= active.breakdown_below:
            state, message = DevelopingPatternState.PROBING_BREAKDOWN, "Live low crossed the breakdown boundary, but the closing confirmation is still pending."
        elif close >= active.breakout_above:
            state, message = DevelopingPatternState.INVALIDATION_CLOSE_PENDING, "Live close is above the invalidation boundary; wait for the timeframe candle to close."
        else:
            state, message = DevelopingPatternState.FORMING, "Pattern remains inside its boundaries on the current developing candle."
    elif close >= active.breakout_above:
        state, message = DevelopingPatternState.BREAKOUT_CLOSE_PENDING, "Live close is above the upper boundary; direction is not final until this candle closes."
    elif close <= active.breakdown_below:
        state, message = DevelopingPatternState.BREAKDOWN_CLOSE_PENDING, "Live close is below the lower boundary; direction is not final until this candle closes."
    elif high >= active.breakout_above:
        state, message = DevelopingPatternState.PROBING_BREAKOUT, "Live high touched the upper boundary; wait for the candle close."
    elif low <= active.breakdown_below:
        state, message = DevelopingPatternState.PROBING_BREAKDOWN, "Live low touched the lower boundary; wait for the candle close."
    else:
        state, message = DevelopingPatternState.FORMING, "Pattern remains inside its boundaries on the current developing candle."
    return DevelopingChartPatternPreview(
        pattern_id=active.pattern_id,
        kind=active.kind,
        expected_direction=active.expected_direction,
        state=state,
        observed_at=candle.observed_at,
        completion_ratio=candle.completion_ratio,
        price=candle.close,
        breakout_above=active.breakout_above,
        breakdown_below=active.breakdown_below,
        message=message,
    )


def _unavailable(frame: TimeframeSnapshot, reason: str, status: DataStatus) -> TimeframeChartPatterns:
    return TimeframeChartPatterns(timeframe=frame.timeframe, status=status, candles_used=len(frame.confirmed_candles), confirmed_through=frame.confirmed_through, quality_flags=frame.quality_flags, reason=reason)


def analyze_timeframe_chart_patterns(frame: TimeframeSnapshot, structure: TimeframeMarketStructure, config: ChartPatternConfig = DEFAULT_CHART_PATTERN_CONFIG) -> TimeframeChartPatterns:
    if frame.status != DataStatus.READY:
        return _unavailable(frame, frame.reason or f"source timeframe status is {frame.status}", frame.status)
    if structure.status != DataStatus.READY or structure.external is None or structure.internal is None:
        return _unavailable(frame, structure.reason or "market structure is unavailable", structure.status)
    if len(frame.confirmed_candles) < config.minimum_history:
        return _unavailable(frame, f"requires at least {config.minimum_history} confirmed candles; received {len(frame.confirmed_candles)}", DataStatus.INSUFFICIENT_DATA)
    layer = SwingLayer.EXTERNAL if len(structure.external.swings) >= 3 else SwingLayer.INTERNAL
    swings = structure.external.swings if layer == SwingLayer.EXTERNAL else structure.internal.swings
    atr = _atr(frame, config)
    candidates = (
        _double_patterns(frame, swings, atr, config)
        + _line_patterns(frame, swings, atr, config)
        + _cup_with_handle_patterns(frame, swings, atr, config)
    )
    latest: dict[ChartPatternKind, ChartPatternMatch] = {}
    for candidate in candidates:
        current = latest.get(candidate.kind)
        if current is None or (candidate.end_index, candidate.start_index) > (current.end_index, current.start_index):
            latest[candidate.kind] = candidate
    state_rank = {
        ChartPatternState.FORMING: 0,
        ChartPatternState.CONFIRMED: 1,
        ChartPatternState.INVALIDATED: 2,
    }
    patterns = tuple(sorted(latest.values(), key=lambda item: (state_rank[item.state], -item.end_index, item.kind.value))[:config.max_patterns_per_timeframe])
    flags = list(frame.quality_flags)
    if layer == SwingLayer.INTERNAL:
        flags.append("external_swings_insufficient:internal_swings_used")
    return TimeframeChartPatterns(
        timeframe=frame.timeframe,
        status=DataStatus.READY,
        candles_used=len(frame.confirmed_candles),
        swing_layer=layer,
        confirmed_through=frame.confirmed_through,
        patterns=patterns,
        primary_pattern=patterns[0] if patterns else None,
        developing_preview=_developing_preview(frame, patterns),
        quality_flags=tuple(flags),
        reason=None if patterns else "No mature geometry in the latest confirmed swing sequence; this is not a bullish or bearish call.",
    )


def analyze_chart_patterns(snapshot: CanonicalMarketSnapshot, structure: MarketStructureReport, config: ChartPatternConfig = DEFAULT_CHART_PATTERN_CONFIG) -> ChartPatternReport:
    if structure.snapshot_id != snapshot.snapshot_id:
        raise ValueError("chart patterns require market structure from the same canonical snapshot")
    by_timeframe = {item.timeframe: item for item in structure.timeframes}
    assessments = tuple(analyze_timeframe_chart_patterns(frame, by_timeframe[frame.timeframe], config) for frame in snapshot.timeframes)
    ready = sum(item.status == DataStatus.READY for item in assessments)
    status = SnapshotStatus.COMPLETE if ready == len(TIMEFRAME_ORDER) else SnapshotStatus.PARTIAL if ready else SnapshotStatus.UNAVAILABLE
    flags = [f"timeframe_coverage:{ready}/{len(TIMEFRAME_ORDER)}"] if ready != len(TIMEFRAME_ORDER) else []
    if snapshot.status != SnapshotStatus.COMPLETE:
        flags.append(f"source_snapshot:{snapshot.status.value.lower()}")
    return ChartPatternReport(report_id=_stable_id(CHART_PATTERN_ENGINE_VERSION, snapshot.snapshot_id, structure.report_id, config.model_dump_json()), snapshot_id=snapshot.snapshot_id, structure_report_id=structure.report_id, instrument_id=snapshot.instrument.instrument_id, symbol=snapshot.instrument.trading_symbol, as_of=snapshot.as_of, status=status, timeframes=assessments, quality_flags=tuple(flags))
