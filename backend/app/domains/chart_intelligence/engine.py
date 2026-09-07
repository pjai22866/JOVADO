from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from app.domains.chart_intelligence.contracts import (
    AnalysisReport,
    CandleSeries,
    CanonicalCandle,
    EvidenceItem,
    EvidenceStatus,
    FrozenAnalysisInput,
    LineageRecord,
    ReportStatus,
    SeriesStatus,
    StructureAssessment,
    StructureState,
    SwingPoint,
    Timeframe,
    TimeframeAnalysis,
    TIMEFRAME_ORDER,
    TradeAction,
    TradeMap,
    TrendAssessment,
    TrendState,
)
from app.domains.chart_intelligence.rules import (
    ENGINE_VERSION,
    RULE_VERSION,
    SWING_WIDTH,
    TREND_WINDOWS,
)


def input_fingerprint(value: FrozenAnalysisInput) -> str:
    canonical = json.dumps(
        value.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(canonical).hexdigest()}"


def _average(values: list[Decimal]) -> Decimal:
    return sum(values, start=Decimal("0")) / Decimal(len(values))


def _trend(series: CandleSeries) -> TrendAssessment:
    config = TREND_WINDOWS[series.timeframe]
    closes = [candle.close for candle in series.candles]
    if len(closes) < config.minimum_bars:
        return TrendAssessment(
            state=TrendState.INSUFFICIENT,
            basis=f"Need {config.minimum_bars} closed bars; received {len(closes)}.",
        )

    short_average = _average(closes[-config.short :])
    long_average = _average(closes[-config.long :])
    previous_short = _average(closes[-config.short - config.slope_lag : -config.slope_lag])
    short_slope = short_average - previous_short
    last_close = closes[-1]

    if last_close > short_average > long_average and short_slope > 0:
        state = TrendState.BULLISH
        basis = "Close is above both averages and the short average is rising."
    elif last_close < short_average < long_average and short_slope < 0:
        state = TrendState.BEARISH
        basis = "Close is below both averages and the short average is falling."
    else:
        state = TrendState.SIDEWAYS
        basis = "Close, average alignment, and short-average slope do not agree."

    return TrendAssessment(
        state=state,
        basis=basis,
        last_close=last_close,
        short_average=short_average,
        long_average=long_average,
        short_slope=short_slope,
    )


def _pivot_highs(candles: tuple[CanonicalCandle, ...]) -> list[SwingPoint]:
    output: list[SwingPoint] = []
    for index in range(SWING_WIDTH, len(candles) - SWING_WIDTH):
        candidate = candles[index]
        neighbors = candles[index - SWING_WIDTH : index] + candles[index + 1 : index + SWING_WIDTH + 1]
        if all(candidate.high > other.high for other in neighbors):
            output.append(SwingPoint(price=candidate.high, closed_at=candidate.closed_at))
    return output


def _pivot_lows(candles: tuple[CanonicalCandle, ...]) -> list[SwingPoint]:
    output: list[SwingPoint] = []
    for index in range(SWING_WIDTH, len(candles) - SWING_WIDTH):
        candidate = candles[index]
        neighbors = candles[index - SWING_WIDTH : index] + candles[index + 1 : index + SWING_WIDTH + 1]
        if all(candidate.low < other.low for other in neighbors):
            output.append(SwingPoint(price=candidate.low, closed_at=candidate.closed_at))
    return output


def _structure(series: CandleSeries) -> StructureAssessment:
    highs = _pivot_highs(series.candles)
    lows = _pivot_lows(series.candles)
    if len(highs) < 2 or len(lows) < 2:
        return StructureAssessment(
            state=StructureState.INSUFFICIENT,
            basis="Need two confirmed pivot highs and two confirmed pivot lows.",
            latest_swing_high=highs[-1] if highs else None,
            latest_swing_low=lows[-1] if lows else None,
        )

    previous_high, latest_high = highs[-2:]
    previous_low, latest_low = lows[-2:]
    if latest_high.price > previous_high.price and latest_low.price > previous_low.price:
        state = StructureState.BULLISH
        basis = "Latest confirmed swing high and swing low are both higher."
    elif latest_high.price < previous_high.price and latest_low.price < previous_low.price:
        state = StructureState.BEARISH
        basis = "Latest confirmed swing high and swing low are both lower."
    else:
        state = StructureState.MIXED
        basis = "Confirmed high/low progression is mixed; no directional structure claim."

    return StructureAssessment(
        state=state,
        basis=basis,
        latest_swing_high=latest_high,
        previous_swing_high=previous_high,
        latest_swing_low=latest_low,
        previous_swing_low=previous_low,
    )


def _evidence_status_for_trend(state: TrendState) -> EvidenceStatus:
    if state == TrendState.BULLISH:
        return EvidenceStatus.PASS
    if state in {TrendState.BEARISH, TrendState.SIDEWAYS}:
        return EvidenceStatus.FAIL
    return EvidenceStatus.UNKNOWN


def _evidence_status_for_structure(state: StructureState) -> EvidenceStatus:
    if state == StructureState.BULLISH:
        return EvidenceStatus.PASS
    if state == StructureState.BEARISH:
        return EvidenceStatus.FAIL
    return EvidenceStatus.UNKNOWN


def _analyze_timeframe(series: CandleSeries) -> tuple[TimeframeAnalysis, tuple[EvidenceItem, ...]]:
    config = TREND_WINDOWS[series.timeframe]
    enough_bars = len(series.candles) >= config.minimum_bars
    effective_status = series.status if series.status != SeriesStatus.READY or enough_bars else SeriesStatus.INVALID
    prefix = series.timeframe.value

    if effective_status != SeriesStatus.READY:
        reason = series.reason or (
            f"Need {config.minimum_bars} closed bars; received {len(series.candles)}."
            if not enough_bars
            else f"Series state is {effective_status.value}."
        )
        trend = TrendAssessment(state=TrendState.INSUFFICIENT, basis=reason)
        structure = StructureAssessment(state=StructureState.INSUFFICIENT, basis=reason)
        evidence = (
            EvidenceItem(
                evidence_id=f"{prefix}.data.closed-series",
                timeframe=series.timeframe,
                category="data_gate",
                status=EvidenceStatus.UNKNOWN,
                summary=reason,
                values={"closed_bars": len(series.candles), "minimum_bars": config.minimum_bars},
            ),
            EvidenceItem(
                evidence_id=f"{prefix}.trend.average-alignment",
                timeframe=series.timeframe,
                category="trend",
                status=EvidenceStatus.UNKNOWN,
                summary="Trend was not calculated because the data gate did not pass.",
            ),
            EvidenceItem(
                evidence_id=f"{prefix}.structure.confirmed-pivots",
                timeframe=series.timeframe,
                category="structure",
                status=EvidenceStatus.UNKNOWN,
                summary="Structure was not calculated because the data gate did not pass.",
            ),
        )
    else:
        trend = _trend(series)
        structure = _structure(series)
        evidence = (
            EvidenceItem(
                evidence_id=f"{prefix}.data.closed-series",
                timeframe=series.timeframe,
                category="data_gate",
                status=EvidenceStatus.PASS,
                summary=f"Validated {len(series.candles)} unique, ordered, closed candles.",
                values={"closed_bars": len(series.candles), "minimum_bars": config.minimum_bars},
            ),
            EvidenceItem(
                evidence_id=f"{prefix}.trend.average-alignment",
                timeframe=series.timeframe,
                category="trend",
                status=_evidence_status_for_trend(trend.state),
                summary=trend.basis,
                values={
                    "state": trend.state.value,
                    "short_window": config.short,
                    "long_window": config.long,
                    "slope_lag": config.slope_lag,
                },
            ),
            EvidenceItem(
                evidence_id=f"{prefix}.structure.confirmed-pivots",
                timeframe=series.timeframe,
                category="structure",
                status=_evidence_status_for_structure(structure.state),
                summary=structure.basis,
                values={"state": structure.state.value, "pivot_width": SWING_WIDTH},
            ),
        )

    return (
        TimeframeAnalysis(
            timeframe=series.timeframe,
            data_status=effective_status,
            candle_count=len(series.candles),
            latest_closed_at=series.latest_closed_at,
            trend=trend,
            structure=structure,
            evidence_ids=tuple(item.evidence_id for item in evidence),
        ),
        evidence,
    )


def analyze_frozen_input(value: FrozenAnalysisInput) -> AnalysisReport:
    """Build a deterministic foundation report from frozen closed-candle inputs.

    This slice intentionally emits no entry, stop, target, or live trading call.
    """

    fingerprint = input_fingerprint(value)
    by_timeframe = {item.timeframe: item for item in value.series}
    timeframe_results: list[TimeframeAnalysis] = []
    evidence: list[EvidenceItem] = []

    for timeframe in TIMEFRAME_ORDER:
        result, result_evidence = _analyze_timeframe(by_timeframe[timeframe])
        timeframe_results.append(result)
        evidence.extend(result_evidence)

    result_by_timeframe = {item.timeframe: item for item in timeframe_results}
    daily_ready = result_by_timeframe[Timeframe.DAILY].data_status == SeriesStatus.READY
    all_ready = all(item.data_status == SeriesStatus.READY for item in timeframe_results)
    if not daily_ready:
        report_status = ReportStatus.UNAVAILABLE
        action = TradeAction.UNAVAILABLE
        action_reason = "Primary Daily closed-candle data did not pass the data gate."
    elif all_ready:
        report_status = ReportStatus.COMPLETE
        action = TradeAction.WAIT
        action_reason = "Trend/structure foundation is complete; entry rules are not enabled in this slice."
    else:
        report_status = ReportStatus.PARTIAL
        action = TradeAction.WAIT
        action_reason = "Daily data is valid, but one or more context timeframes are unavailable or invalid."

    warnings = [
        "FOUNDATION_ONLY: no live signal, entry, stop, target, or position size is produced.",
    ]
    warnings.extend(
        f"{item.timeframe.value}: {item.data_status.value}"
        for item in timeframe_results
        if item.data_status != SeriesStatus.READY
    )
    warnings.extend(
        f"{series.timeframe.value}: adjustment_mode_unknown"
        for series in value.series
        if series.status == SeriesStatus.READY and series.adjustment_mode.value == "unknown"
    )
    warnings.extend(
        f"{series.timeframe.value}: quality:{flag}"
        for series in value.series
        for flag in series.quality_flags
    )

    lineage = tuple(
        LineageRecord(
            timeframe=item.timeframe,
            provider=by_timeframe[item.timeframe].provider,
            provider_symbol=by_timeframe[item.timeframe].provider_symbol,
            data_status=item.data_status,
            retrieved_at=by_timeframe[item.timeframe].retrieved_at,
            latest_closed_at=by_timeframe[item.timeframe].latest_closed_at,
            adjustment_mode=by_timeframe[item.timeframe].adjustment_mode,
            candle_count=item.candle_count,
            quality_flags=by_timeframe[item.timeframe].quality_flags,
        )
        for item in timeframe_results
    )

    run_id = uuid5(NAMESPACE_URL, f"jovado:{fingerprint}:{ENGINE_VERSION}:{RULE_VERSION}")
    return AnalysisReport(
        run_id=run_id,
        report_status=report_status,
        instrument=value.instrument,
        analysis_as_of=value.as_of,
        generated_at=value.as_of,
        input_fingerprint=fingerprint,
        engine_version=ENGINE_VERSION,
        rule_version=RULE_VERSION,
        provider_policy_version=value.provider_policy_version,
        timeframes=tuple(timeframe_results),
        trade_map=TradeMap(
            action=action,
            reason=action_reason,
            required_next_conditions=(
                "Verify provider precedence and freshness against captured market sessions.",
                "Implement contextual levels, confirmation, invalidation, targets, and risk gates.",
            ),
        ),
        evidence=tuple(evidence),
        lineage=lineage,
        warnings=tuple(warnings),
    )
