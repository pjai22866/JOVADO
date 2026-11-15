from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CanonicalCandle,
    CanonicalMarketSnapshot,
    CompletionRatio,
    ContractModel,
    DataStatus,
    MarketTimeframe,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.indicators import rounded
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    SwingPoint,
    analyze_market_structure,
)
from app.domains.research_v2.versions import RELATIVE_STRENGTH_ENGINE_VERSION


class BenchmarkKind(StrEnum):
    MARKET = "MARKET"
    SECTOR = "SECTOR"
    CUSTOM = "CUSTOM"


class RelativeStrengthCoverage(StrEnum):
    FULL = "FULL"
    PROVISIONAL = "PROVISIONAL"


class RelativeDirection(StrEnum):
    OUTPERFORMING = "OUTPERFORMING"
    UNDERPERFORMING = "UNDERPERFORMING"
    MATCHING = "MATCHING"


class RelativeMomentum(StrEnum):
    IMPROVING = "IMPROVING"
    FADING = "FADING"
    STABLE = "STABLE"
    UNAVAILABLE = "UNAVAILABLE"


class RelativeState(StrEnum):
    LEADING_AND_IMPROVING = "LEADING_AND_IMPROVING"
    LEADING_BUT_FADING = "LEADING_BUT_FADING"
    LAGGING_BUT_IMPROVING = "LAGGING_BUT_IMPROVING"
    LAGGING_AND_WEAKENING = "LAGGING_AND_WEAKENING"
    MATCHING_BENCHMARK = "MATCHING_BENCHMARK"
    OUTPERFORMING_MOMENTUM_UNAVAILABLE = "OUTPERFORMING_MOMENTUM_UNAVAILABLE"
    UNDERPERFORMING_MOMENTUM_UNAVAILABLE = "UNDERPERFORMING_MOMENTUM_UNAVAILABLE"


class PullbackRelativeState(StrEnum):
    HOLDING_RELATIVE_STRENGTH = "HOLDING_RELATIVE_STRENGTH"
    LOSING_RELATIVE_STRENGTH = "LOSING_RELATIVE_STRENGTH"
    NOT_IN_PULLBACK = "NOT_IN_PULLBACK"
    UNAVAILABLE = "UNAVAILABLE"


class RelativePivotKind(StrEnum):
    HIGH = "HIGH"
    LOW = "LOW"


class RelativeBreakDirection(StrEnum):
    UP = "UP"
    DOWN = "DOWN"


class RelativeDivergenceKind(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"


class RelativeStrengthConfig(ContractModel):
    short_window: int = Field(default=5, ge=2, le=20)
    medium_window: int = Field(default=20, ge=5, le=60)
    long_window: int = Field(default=60, ge=20, le=250)
    direction_boundary: Decimal = Field(default=Decimal("0.01"), ge=0, le=Decimal("0.25"))
    momentum_boundary: Decimal = Field(default=Decimal("0.005"), ge=0, le=Decimal("0.25"))
    pivot_left_bars: int = Field(default=2, ge=1, le=10)
    pivot_right_bars: int = Field(default=2, ge=1, le=10)
    breakout_boundary: Decimal = Field(default=Decimal("0.001"), ge=0, le=Decimal("0.05"))

    @model_validator(mode="after")
    def validate_windows(self) -> RelativeStrengthConfig:
        if not self.short_window < self.medium_window < self.long_window:
            raise ValueError("relative-strength windows must be strictly increasing")
        return self


DEFAULT_RELATIVE_STRENGTH_CONFIG = RelativeStrengthConfig()


class BenchmarkSnapshot(ContractModel):
    kind: BenchmarkKind
    snapshot: CanonicalMarketSnapshot


class RelativeStrengthRequest(ContractModel):
    snapshot: CanonicalMarketSnapshot
    market_benchmark: BenchmarkSnapshot
    sector_benchmark: BenchmarkSnapshot | None = None

    @model_validator(mode="after")
    def validate_benchmark_roles(self) -> RelativeStrengthRequest:
        if self.market_benchmark.kind != BenchmarkKind.MARKET:
            raise ValueError("market_benchmark must have kind=MARKET")
        if self.sector_benchmark is not None and self.sector_benchmark.kind != BenchmarkKind.SECTOR:
            raise ValueError("sector_benchmark must have kind=SECTOR")
        return self


class RelativePerformanceWindow(ContractModel):
    bars: int = Field(ge=2)
    status: DataStatus
    stock_return_pct: Decimal | None = None
    benchmark_return_pct: Decimal | None = None
    relative_return_pct: Decimal | None = None
    reason: str | None = None


class RelativePivot(ContractModel):
    pivot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    kind: RelativePivotKind
    origin_index: int = Field(ge=0)
    confirmation_index: int = Field(ge=0)
    origin_at: datetime
    confirmed_at: datetime
    ratio: Decimal = Field(gt=0)


class RelativeBreak(ContractModel):
    event_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    direction: RelativeBreakDirection
    pivot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    pivot_ratio: Decimal = Field(gt=0)
    close_ratio: Decimal = Field(gt=0)
    confirmed_at: datetime
    decision_eligible: Literal[False] = False


class RelativeDivergence(ContractModel):
    divergence_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    kind: RelativeDivergenceKind
    structure_layer: Literal["EXTERNAL", "INTERNAL"]
    previous_swing_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    current_swing_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    previous_price: Decimal = Field(gt=0)
    current_price: Decimal = Field(gt=0)
    previous_ratio: Decimal = Field(gt=0)
    current_ratio: Decimal = Field(gt=0)
    confirmed_at: datetime
    decision_eligible: Literal[False] = False


class DevelopingRelativePulse(ContractModel):
    observed_at: datetime
    completion_ratio: CompletionRatio | None = None
    raw_ratio: Decimal = Field(gt=0)
    normalized_index: Decimal = Field(gt=0)
    decision_eligible: Literal[False] = False
    message: str = "Developing stock and benchmark candles are preview-only and cannot confirm relative strength."


class RelativeStrengthPoint(ContractModel):
    date: date
    value: Decimal = Field(gt=0)


class TimeframeRelativeStrength(ContractModel):
    timeframe: MarketTimeframe
    status: DataStatus
    coverage_tier: RelativeStrengthCoverage | None = None
    stock_candles: int = Field(ge=0)
    benchmark_candles: int = Field(ge=0)
    aligned_candles: int = Field(ge=0)
    confirmed_through: datetime | None = None
    current_ratio: Decimal | None = Field(default=None, gt=0)
    normalized_index: Decimal | None = Field(default=None, gt=0)
    daily_line: tuple[RelativeStrengthPoint, ...] = ()
    performance: tuple[RelativePerformanceWindow, ...] = ()
    direction: RelativeDirection | None = None
    momentum: RelativeMomentum | None = None
    state: RelativeState | None = None
    pullback_state: PullbackRelativeState = PullbackRelativeState.UNAVAILABLE
    latest_high: RelativePivot | None = None
    latest_low: RelativePivot | None = None
    latest_break: RelativeBreak | None = None
    divergences: tuple[RelativeDivergence, ...] = ()
    developing_pulse: DevelopingRelativePulse | None = None
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


class BenchmarkRelativeStrength(ContractModel):
    kind: BenchmarkKind
    benchmark_snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    benchmark_instrument_id: str = Field(min_length=1, max_length=256)
    benchmark_symbol: str = Field(min_length=1, max_length=128)
    status: SnapshotStatus
    timeframes: tuple[TimeframeRelativeStrength, ...]
    quality_flags: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_timeframe_order(self) -> BenchmarkRelativeStrength:
        if tuple(item.timeframe for item in self.timeframes) != TIMEFRAME_ORDER:
            raise ValueError("relative-strength output must use canonical timeframe order")
        return self


class RelativeStrengthReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = RELATIVE_STRENGTH_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    structure_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: SnapshotStatus
    market: BenchmarkRelativeStrength
    sector: BenchmarkRelativeStrength | None = None
    quality_flags: tuple[str, ...] = ()
    trade_authorization: Literal[False] = False


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _return(start: float, end: float) -> float:
    return end / start - 1.0


def relative_return_pct(start_ratio: float, end_ratio: float) -> float:
    """Percentage change in the same stock/benchmark close ratio used by the RS line."""
    return _return(start_ratio, end_ratio) * 100


def _window(
    stock: list[CanonicalCandle],
    benchmark: list[CanonicalCandle],
    ratios: list[float],
    bars: int,
) -> RelativePerformanceWindow:
    if len(ratios) < bars + 1:
        return RelativePerformanceWindow(
            bars=bars,
            status=DataStatus.INSUFFICIENT_DATA,
            reason=f"requires {bars + 1} aligned confirmed candles",
        )
    stock_return = _return(float(stock[-1 - bars].close), float(stock[-1].close))
    benchmark_return = _return(float(benchmark[-1 - bars].close), float(benchmark[-1].close))
    relative_return = relative_return_pct(ratios[-1 - bars], ratios[-1])
    return RelativePerformanceWindow(
        bars=bars,
        status=DataStatus.READY,
        stock_return_pct=rounded(stock_return * 100),
        benchmark_return_pct=rounded(benchmark_return * 100),
        relative_return_pct=rounded(relative_return),
    )


def _pivots(
    timeframe: MarketTimeframe,
    ratios: list[float],
    ends: list[datetime],
    config: RelativeStrengthConfig,
) -> list[RelativePivot]:
    result: list[RelativePivot] = []
    left = config.pivot_left_bars
    right = config.pivot_right_bars
    for index in range(left, len(ratios) - right):
        left_values = ratios[index - left : index]
        right_values = ratios[index + 1 : index + right + 1]
        kind = None
        if ratios[index] > max(left_values) and ratios[index] >= max(right_values):
            kind = RelativePivotKind.HIGH
        elif ratios[index] < min(left_values) and ratios[index] <= min(right_values):
            kind = RelativePivotKind.LOW
        if kind is None:
            continue
        result.append(
            RelativePivot(
                pivot_id=_stable_id(
                    RELATIVE_STRENGTH_ENGINE_VERSION,
                    timeframe,
                    kind,
                    ends[index].isoformat(),
                    rounded(ratios[index]),
                ),
                kind=kind,
                origin_index=index,
                confirmation_index=index + right,
                origin_at=ends[index],
                confirmed_at=ends[index + right],
                ratio=rounded(ratios[index]),
            )
        )
    return result


def _latest_break(
    timeframe: MarketTimeframe,
    ratios: list[float],
    ends: list[datetime],
    pivots: list[RelativePivot],
    config: RelativeStrengthConfig,
) -> RelativeBreak | None:
    events: list[RelativeBreak] = []
    boundary = float(config.breakout_boundary)
    for pivot in pivots:
        for index in range(pivot.confirmation_index + 1, len(ratios)):
            crossed = (
                ratios[index] > float(pivot.ratio) * (1.0 + boundary)
                if pivot.kind == RelativePivotKind.HIGH
                else ratios[index] < float(pivot.ratio) * (1.0 - boundary)
            )
            if not crossed:
                continue
            direction = RelativeBreakDirection.UP if pivot.kind == RelativePivotKind.HIGH else RelativeBreakDirection.DOWN
            events.append(
                RelativeBreak(
                    event_id=_stable_id(
                        RELATIVE_STRENGTH_ENGINE_VERSION,
                        timeframe,
                        direction,
                        pivot.pivot_id,
                        ends[index].isoformat(),
                    ),
                    direction=direction,
                    pivot_id=pivot.pivot_id,
                    pivot_ratio=pivot.ratio,
                    close_ratio=rounded(ratios[index]),
                    confirmed_at=ends[index],
                )
            )
            break
    return max(events, key=lambda item: (item.confirmed_at, item.event_id), default=None)


def _divergences(
    structure,
    ratio_by_stock_id: dict[str, float],
) -> tuple[RelativeDivergence, ...]:
    result: list[RelativeDivergence] = []
    for layer_name, layer in (("EXTERNAL", structure.external), ("INTERNAL", structure.internal)):
        if layer is None:
            continue
        candidates: tuple[tuple[SwingPoint | None, SwingPoint | None, RelativeDivergenceKind], ...] = (
            (layer.previous_low, layer.latest_low, RelativeDivergenceKind.BULLISH),
            (layer.previous_high, layer.latest_high, RelativeDivergenceKind.BEARISH),
        )
        for previous, current, kind in candidates:
            if previous is None or current is None:
                continue
            previous_ratio = ratio_by_stock_id.get(previous.origin_candle_id)
            current_ratio = ratio_by_stock_id.get(current.origin_candle_id)
            if previous_ratio is None or current_ratio is None:
                continue
            price_diverges = current.price < previous.price if kind == RelativeDivergenceKind.BULLISH else current.price > previous.price
            ratio_diverges = current_ratio > previous_ratio if kind == RelativeDivergenceKind.BULLISH else current_ratio < previous_ratio
            if not (price_diverges and ratio_diverges):
                continue
            result.append(
                RelativeDivergence(
                    divergence_id=_stable_id(
                        RELATIVE_STRENGTH_ENGINE_VERSION,
                        layer_name,
                        kind,
                        previous.swing_id,
                        current.swing_id,
                    ),
                    kind=kind,
                    structure_layer=layer_name,
                    previous_swing_id=previous.swing_id,
                    current_swing_id=current.swing_id,
                    previous_price=previous.price,
                    current_price=current.price,
                    previous_ratio=rounded(previous_ratio),
                    current_ratio=rounded(current_ratio),
                    confirmed_at=current.confirmed_at,
                )
            )
    unique = {item.divergence_id: item for item in result}
    return tuple(sorted(unique.values(), key=lambda item: (item.confirmed_at, item.divergence_id)))


def _developing_pulse(
    stock_frame: TimeframeSnapshot,
    benchmark_frame: TimeframeSnapshot,
    anchor_ratio: float,
) -> DevelopingRelativePulse | None:
    stock = stock_frame.developing_candle
    benchmark = benchmark_frame.developing_candle
    if stock is None or benchmark is None or stock.end_at != benchmark.end_at:
        return None
    ratio = float(stock.close) / float(benchmark.close)
    completion_values = [item for item in (stock.completion_ratio, benchmark.completion_ratio) if item is not None]
    completion = min(completion_values) if completion_values else None
    return DevelopingRelativePulse(
        observed_at=max(stock.observed_at, benchmark.observed_at),
        completion_ratio=completion,
        raw_ratio=rounded(ratio),
        normalized_index=rounded(ratio / anchor_ratio * 100),
    )


def analyze_timeframe_relative_strength(
    stock_frame: TimeframeSnapshot,
    benchmark_frame: TimeframeSnapshot,
    structure=None,
    config: RelativeStrengthConfig = DEFAULT_RELATIVE_STRENGTH_CONFIG,
) -> TimeframeRelativeStrength:
    if stock_frame.timeframe != benchmark_frame.timeframe:
        raise ValueError("stock and benchmark timeframe must match")
    base = {
        "timeframe": stock_frame.timeframe,
        "stock_candles": len(stock_frame.confirmed_candles),
        "benchmark_candles": len(benchmark_frame.confirmed_candles),
    }
    if stock_frame.status != DataStatus.READY:
        return TimeframeRelativeStrength(**base, status=stock_frame.status, aligned_candles=0, reason=stock_frame.reason or "stock timeframe unavailable")
    if benchmark_frame.status != DataStatus.READY:
        return TimeframeRelativeStrength(**base, status=benchmark_frame.status, aligned_candles=0, reason=benchmark_frame.reason or "benchmark timeframe unavailable")
    assert stock_frame.source is not None and benchmark_frame.source is not None
    if stock_frame.source.adjustment_mode != benchmark_frame.source.adjustment_mode:
        return TimeframeRelativeStrength(
            **base,
            status=DataStatus.INVALID,
            aligned_candles=0,
            reason="stock and benchmark adjustment modes must match",
            quality_flags=(
                f"stock_adjustment:{stock_frame.source.adjustment_mode.value}",
                f"benchmark_adjustment:{benchmark_frame.source.adjustment_mode.value}",
            ),
        )
    # Reported daily/weekly/monthly closes may finalize at different clock times
    # for CAS cash stocks and benchmarks. Match the trading period, never shift
    # an intraday bar or use an unconfirmed benchmark.
    def alignment_key(candle):
        if stock_frame.timeframe in {MarketTimeframe.DAILY, MarketTimeframe.WEEKLY, MarketTimeframe.MONTHLY}:
            return candle.end_at.date()
        return candle.end_at
    benchmark_by_end = {alignment_key(candle): candle for candle in benchmark_frame.confirmed_candles}
    aligned = [(candle, benchmark_by_end[alignment_key(candle)]) for candle in stock_frame.confirmed_candles if alignment_key(candle) in benchmark_by_end]
    minimum = config.short_window + 1
    if len(aligned) < minimum:
        return TimeframeRelativeStrength(
            **base,
            status=DataStatus.INSUFFICIENT_DATA,
            aligned_candles=len(aligned),
            confirmed_through=aligned[-1][0].end_at if aligned else None,
            reason=f"requires at least {minimum} exactly aligned confirmed candles",
            quality_flags=(f"unaligned_stock_candles:{len(stock_frame.confirmed_candles) - len(aligned)}",),
        )
    stock = [item[0] for item in aligned]
    benchmark = [item[1] for item in aligned]
    ratios = [float(left.close) / float(right.close) for left, right in aligned]
    ends = [item.end_at for item in stock]
    windows = tuple(
        _window(stock, benchmark, ratios, bars)
        for bars in (config.short_window, config.medium_window, config.long_window)
    )
    available = {item.bars: float(item.relative_return_pct) / 100 for item in windows if item.status == DataStatus.READY and item.relative_return_pct is not None}
    direction_value = available.get(config.medium_window, available[config.short_window])
    boundary = float(config.direction_boundary)
    direction = RelativeDirection.OUTPERFORMING if direction_value > boundary else RelativeDirection.UNDERPERFORMING if direction_value < -boundary else RelativeDirection.MATCHING
    momentum = RelativeMomentum.UNAVAILABLE
    if len(ratios) >= config.short_window * 2 + 1:
        recent = _return(ratios[-1 - config.short_window], ratios[-1])
        prior = _return(ratios[-1 - config.short_window * 2], ratios[-1 - config.short_window])
        delta = recent - prior
        momentum_boundary = float(config.momentum_boundary)
        momentum = RelativeMomentum.IMPROVING if delta > momentum_boundary else RelativeMomentum.FADING if delta < -momentum_boundary else RelativeMomentum.STABLE
    if direction == RelativeDirection.MATCHING:
        state = RelativeState.MATCHING_BENCHMARK
    elif direction == RelativeDirection.OUTPERFORMING and momentum == RelativeMomentum.UNAVAILABLE:
        state = RelativeState.OUTPERFORMING_MOMENTUM_UNAVAILABLE
    elif direction == RelativeDirection.UNDERPERFORMING and momentum == RelativeMomentum.UNAVAILABLE:
        state = RelativeState.UNDERPERFORMING_MOMENTUM_UNAVAILABLE
    elif direction == RelativeDirection.OUTPERFORMING:
        state = RelativeState.LEADING_BUT_FADING if momentum == RelativeMomentum.FADING else RelativeState.LEADING_AND_IMPROVING
    else:
        state = RelativeState.LAGGING_BUT_IMPROVING if momentum == RelativeMomentum.IMPROVING else RelativeState.LAGGING_AND_WEAKENING
    stock_short_return = _return(float(stock[-1 - config.short_window].close), float(stock[-1].close))
    relative_short_return = available[config.short_window]
    pullback = PullbackRelativeState.NOT_IN_PULLBACK
    if stock_short_return <= 0:
        pullback = PullbackRelativeState.HOLDING_RELATIVE_STRENGTH if relative_short_return >= 0 else PullbackRelativeState.LOSING_RELATIVE_STRENGTH
    pivots = _pivots(stock_frame.timeframe, ratios, ends, config)
    highs = [item for item in pivots if item.kind == RelativePivotKind.HIGH]
    lows = [item for item in pivots if item.kind == RelativePivotKind.LOW]
    ratio_by_stock_id = {left.candle_id: ratio for left, ratio in zip(stock, ratios)}
    flags: list[str] = []
    unaligned_stock = len(stock_frame.confirmed_candles) - len(aligned)
    unaligned_benchmark = len(benchmark_frame.confirmed_candles) - len(aligned)
    if unaligned_stock:
        flags.append(f"unaligned_stock_candles:{unaligned_stock}")
    if unaligned_benchmark:
        flags.append(f"unaligned_benchmark_candles:{unaligned_benchmark}")
    coverage = RelativeStrengthCoverage.FULL if len(aligned) >= config.long_window + 1 else RelativeStrengthCoverage.PROVISIONAL
    if coverage == RelativeStrengthCoverage.PROVISIONAL:
        flags.append("provisional_relative_strength_history")
    if stock_frame.source.adjustment_mode == AdjustmentMode.UNKNOWN:
        flags.append("adjustment_mode_unknown")
    daily_line = ()
    if stock_frame.timeframe == MarketTimeframe.DAILY:
        if stock[-1] != stock_frame.confirmed_candles[-1] or benchmark[-1] != benchmark_frame.confirmed_candles[-1]:
            flags.append("latest_daily_closes_unaligned")
        else:
            daily_line = tuple(
                RelativeStrengthPoint(date=candle.trading_date, value=rounded(ratio / ratios[0] * 100))
                for candle, ratio in zip(stock, ratios)
            )
    return TimeframeRelativeStrength(
        **base,
        status=DataStatus.READY,
        coverage_tier=coverage,
        aligned_candles=len(aligned),
        confirmed_through=ends[-1],
        current_ratio=rounded(ratios[-1]),
        normalized_index=rounded(ratios[-1] / ratios[0] * 100),
        daily_line=daily_line,
        performance=windows,
        direction=direction,
        momentum=momentum,
        state=state,
        pullback_state=pullback,
        latest_high=highs[-1] if highs else None,
        latest_low=lows[-1] if lows else None,
        latest_break=_latest_break(stock_frame.timeframe, ratios, ends, pivots, config),
        divergences=_divergences(structure, ratio_by_stock_id) if structure is not None else (),
        developing_pulse=_developing_pulse(stock_frame, benchmark_frame, ratios[0]),
        quality_flags=tuple(flags),
    )


def _benchmark_report(
    target: CanonicalMarketSnapshot,
    benchmark: BenchmarkSnapshot,
    structure: MarketStructureReport,
    config: RelativeStrengthConfig,
) -> BenchmarkRelativeStrength:
    if benchmark.snapshot.instrument.instrument_id == target.instrument.instrument_id:
        raise ValueError("a security cannot be its own relative-strength benchmark")
    if benchmark.snapshot.market_timezone != target.market_timezone:
        raise ValueError("stock and benchmark market timezones must match")
    structures = {item.timeframe: item for item in structure.timeframes}
    timeframes = tuple(
        analyze_timeframe_relative_strength(stock_frame, benchmark_frame, structures[stock_frame.timeframe], config)
        for stock_frame, benchmark_frame in zip(target.timeframes, benchmark.snapshot.timeframes)
    )
    ready = sum(item.status == DataStatus.READY for item in timeframes)
    status = SnapshotStatus.COMPLETE if ready == len(TIMEFRAME_ORDER) else SnapshotStatus.PARTIAL if ready else SnapshotStatus.UNAVAILABLE
    flags: list[str] = []
    if status != SnapshotStatus.COMPLETE:
        flags.append(f"relative_strength_timeframe_coverage:{ready}/{len(TIMEFRAME_ORDER)}")
    return BenchmarkRelativeStrength(
        kind=benchmark.kind,
        benchmark_snapshot_id=benchmark.snapshot.snapshot_id,
        benchmark_instrument_id=benchmark.snapshot.instrument.instrument_id,
        benchmark_symbol=benchmark.snapshot.instrument.trading_symbol,
        status=status,
        timeframes=timeframes,
        quality_flags=tuple(flags),
    )


def analyze_relative_strength(
    snapshot: CanonicalMarketSnapshot,
    market_benchmark: BenchmarkSnapshot,
    sector_benchmark: BenchmarkSnapshot | None = None,
    config: RelativeStrengthConfig = DEFAULT_RELATIVE_STRENGTH_CONFIG,
    structure: MarketStructureReport | None = None,
) -> RelativeStrengthReport:
    if market_benchmark.kind != BenchmarkKind.MARKET:
        raise ValueError("market_benchmark must have kind=MARKET")
    if sector_benchmark is not None and sector_benchmark.kind != BenchmarkKind.SECTOR:
        raise ValueError("sector_benchmark must have kind=SECTOR")
    structure = structure or analyze_market_structure(snapshot)
    if structure.snapshot_id != snapshot.snapshot_id:
        raise ValueError("structure report must belong to the supplied target snapshot")
    market = _benchmark_report(snapshot, market_benchmark, structure, config)
    sector = None if sector_benchmark is None else _benchmark_report(snapshot, sector_benchmark, structure, config)
    ready_market = sum(item.status == DataStatus.READY for item in market.timeframes)
    status = SnapshotStatus.COMPLETE if ready_market == len(TIMEFRAME_ORDER) else SnapshotStatus.PARTIAL if ready_market else SnapshotStatus.UNAVAILABLE
    flags: list[str] = []
    if sector is None:
        flags.append("sector_benchmark:unavailable")
    elif sector.status != SnapshotStatus.COMPLETE:
        flags.append(f"sector_benchmark:{sector.status.value.lower()}")
    sector_identity = "no-sector" if sector_benchmark is None else sector_benchmark.snapshot.snapshot_id
    return RelativeStrengthReport(
        report_id=_stable_id(
            RELATIVE_STRENGTH_ENGINE_VERSION,
            snapshot.snapshot_id,
            structure.report_id,
            market_benchmark.snapshot.snapshot_id,
            sector_identity,
        ),
        snapshot_id=snapshot.snapshot_id,
        structure_report_id=structure.report_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        status=status,
        market=market,
        sector=sector,
        quality_flags=tuple(flags),
    )
