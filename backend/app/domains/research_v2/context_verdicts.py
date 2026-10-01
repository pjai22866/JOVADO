"""Compact, freshness-aware readings over canonical supplemental evidence.

These verdicts are deliberately descriptive.  They translate the already
computed Delivery and F&O reports into glanceable language and compare their
direction with the canonical multi-timeframe trend.  They never authorize a
trade and never recompute provider data.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from hashlib import sha256
from typing import Literal

from pydantic import Field

from app.domains.research_v2.contracts import ContractModel, DataStatus, MarketTimeframe
from app.domains.research_v2.delivery_volume import (
    DeliveryTrend,
    DeliveryVolumeReport,
    ParticipationRead,
)
from app.domains.research_v2.fno_context import (
    FnoContextReport,
    FnoEligibility,
    FuturesPositioning,
)
from app.domains.research_v2.trend import TrendBias, TrendReport
from app.domains.research_v2.versions import CONTEXT_VERDICT_ENGINE_VERSION


class ContextDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    MIXED = "MIXED"
    UNAVAILABLE = "UNAVAILABLE"


class TrendAlignment(StrEnum):
    CONFIRMS = "CONFIRMS"
    CONTRADICTS = "CONTRADICTS"
    NEUTRAL = "NEUTRAL"
    UNAVAILABLE = "UNAVAILABLE"


class ContextVerdict(ContractModel):
    status: DataStatus
    timeframe: MarketTimeframe = MarketTimeframe.DAILY
    confirmed_through: date | None = None
    headline: str = Field(min_length=1, max_length=128)
    summary: str = Field(min_length=1, max_length=512)
    direction: ContextDirection
    trend_alignment: TrendAlignment
    trend_alignment_summary: str = Field(min_length=1, max_length=512)
    evidence: tuple[str, ...] = ()
    role: str = Field(min_length=1, max_length=256)
    trade_authorization: Literal[False] = False


class SupplementalContextVerdicts(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = CONTEXT_VERDICT_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    trend_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    delivery_report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    fno_report_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    delivery: ContextVerdict
    fno: ContextVerdict
    trade_authorization: Literal[False] = False


def _stable_id(*parts: object) -> str:
    return sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()


def _fmt(value: object | None, suffix: str = "") -> str:
    if value is None:
        return "unavailable"
    return f"{float(value):.1f}{suffix}"


def _alignment(
    direction: ContextDirection,
    trend: TrendReport,
) -> tuple[TrendAlignment, str]:
    bias = trend.multi_timeframe.bias
    if direction in {ContextDirection.NEUTRAL, ContextDirection.MIXED}:
        return (
            TrendAlignment.NEUTRAL,
            "This evidence is non-directional; use it as context beside the confirmed trend.",
        )
    if direction == ContextDirection.UNAVAILABLE or bias in {
        TrendBias.NEUTRAL,
        TrendBias.MIXED,
        TrendBias.INSUFFICIENT_DATA,
    }:
        return (
            TrendAlignment.UNAVAILABLE,
            f"A directional alignment cannot be established against the {bias.value.lower().replace('_', ' ')} trend bias.",
        )
    confirms = (
        direction == ContextDirection.BULLISH and bias == TrendBias.BULLISH
    ) or (
        direction == ContextDirection.BEARISH and bias == TrendBias.BEARISH
    )
    if confirms:
        return (
            TrendAlignment.CONFIRMS,
            f"The reading supports the canonical {bias.value.lower()} multi-timeframe bias.",
        )
    return (
        TrendAlignment.CONTRADICTS,
        f"The reading conflicts with the canonical {bias.value.lower()} multi-timeframe bias.",
    )


def _delivery_verdict(
    delivery: DeliveryVolumeReport,
    trend: TrendReport,
) -> ContextVerdict:
    context = delivery.delivery
    confirmed = context.confirmed_through.date() if context.confirmed_through else None
    if context.status not in {DataStatus.READY, DataStatus.STALE} or context.participation is None:
        reason = context.reason or "Confirmed NSE delivery evidence is unavailable."
        return ContextVerdict(
            status=context.status,
            confirmed_through=confirmed,
            headline="Delivery context unavailable",
            summary=reason,
            direction=ContextDirection.UNAVAILABLE,
            trend_alignment=TrendAlignment.UNAVAILABLE,
            trend_alignment_summary="No delivery-to-trend comparison is available.",
            role="End-of-day participation context; never an intraday entry trigger.",
        )

    mapping = {
        ParticipationRead.ACCUMULATION_EVIDENCE: (
            "Accumulation evidence",
            "Price advanced with elevated delivery and expanding confirmed volume.",
            ContextDirection.BULLISH,
        ),
        ParticipationRead.DISTRIBUTION_EVIDENCE: (
            "Distribution evidence",
            "Price declined with elevated delivery and expanding confirmed volume.",
            ContextDirection.BEARISH,
        ),
        ParticipationRead.ABSORPTION_EVIDENCE: (
            "Absorption possible",
            "Elevated delivery and volume produced limited price progress; level context must decide direction.",
            ContextDirection.NEUTRAL,
        ),
        ParticipationRead.TURNOVER_WITHOUT_DELIVERY: (
            "Turnover without delivery",
            "Volume expanded while delivery participation stayed below its own baseline.",
            ContextDirection.NEUTRAL,
        ),
        ParticipationRead.DELIVERY_WITHOUT_VOLUME_EXPANSION: (
            "Delivery elevated; volume unconfirmed",
            "Delivery participation rose without matching confirmed volume expansion.",
            ContextDirection.NEUTRAL,
        ),
        ParticipationRead.NEUTRAL: (
            "Neutral delivery participation",
            "Confirmed delivery and volume do not show a strong participation event.",
            ContextDirection.NEUTRAL,
        ),
    }
    headline, summary, direction = mapping[context.participation]
    if context.participation == ParticipationRead.NEUTRAL:
        if context.trend == DeliveryTrend.RISING:
            headline = "Delivery participation rising"
        elif context.trend == DeliveryTrend.FALLING:
            headline = "Delivery participation falling"

    alignment, alignment_summary = _alignment(direction, trend)
    evidence = [
        f"Current delivery {_fmt(context.current_delivery_pct, '%')} vs weighted baseline {_fmt(context.baseline_delivery_pct, '%')} ({_fmt(context.relative_delivery, 'x')}).",
    ]
    if context.recent_delivery_pct is not None and context.prior_delivery_pct is not None:
        evidence.append(
            f"Recent 5-session delivery {_fmt(context.recent_delivery_pct, '%')} vs prior 15-session {_fmt(context.prior_delivery_pct, '%')}: {context.trend.value.lower()}."
        )
    evidence.extend(context.evidence)
    if context.status == DataStatus.STALE:
        summary = f"Last confirmed context: {summary}"
    return ContextVerdict(
        status=context.status,
        confirmed_through=confirmed,
        headline=headline,
        summary=summary,
        direction=direction,
        trend_alignment=alignment,
        trend_alignment_summary=alignment_summary,
        evidence=tuple(evidence),
        role="End-of-day participation confirmation; price structure remains the entry authority.",
    )


def _fno_verdict(
    fno: FnoContextReport | None,
    trend: TrendReport,
) -> ContextVerdict:
    if fno is None:
        return ContextVerdict(
            status=DataStatus.UNAVAILABLE,
            headline="F&O context not provided",
            summary="No confirmed derivatives series was supplied for this report.",
            direction=ContextDirection.UNAVAILABLE,
            trend_alignment=TrendAlignment.UNAVAILABLE,
            trend_alignment_summary="No F&O-to-trend comparison is available.",
            role="Positioning context for F&O-eligible symbols only.",
        )
    if fno.eligibility == FnoEligibility.NOT_ELIGIBLE:
        return ContextVerdict(
            status=DataStatus.UNAVAILABLE,
            headline="Not in the NSE F&O universe",
            summary=fno.reason or "This stock is not currently F&O eligible.",
            direction=ContextDirection.UNAVAILABLE,
            trend_alignment=TrendAlignment.UNAVAILABLE,
            trend_alignment_summary="F&O alignment does not apply to this stock.",
            role="Positioning context for F&O-eligible symbols only.",
        )

    buildup = fno.futures.buildup
    confirmed = fno.futures.confirmed_date or fno.options.confirmed_date
    if fno.status not in {DataStatus.READY, DataStatus.STALE} or buildup.positioning == FuturesPositioning.UNAVAILABLE:
        reason = fno.reason or buildup.reason or "Confirmed F&O positioning is unavailable."
        return ContextVerdict(
            status=fno.status,
            confirmed_through=confirmed,
            headline="F&O positioning unavailable",
            summary=reason,
            direction=ContextDirection.UNAVAILABLE,
            trend_alignment=TrendAlignment.UNAVAILABLE,
            trend_alignment_summary="No F&O-to-trend comparison is available.",
            role="Confirmed positioning context; never a standalone trade signal.",
        )

    mapping = {
        FuturesPositioning.LONG_BUILDUP: (
            "Fresh long buildup",
            "Futures price and same-contract open interest both increased.",
            ContextDirection.BULLISH,
        ),
        FuturesPositioning.SHORT_BUILDUP: (
            "Fresh short buildup",
            "Futures price fell while same-contract open interest increased.",
            ContextDirection.BEARISH,
        ),
        FuturesPositioning.SHORT_COVERING: (
            "Short covering—not fresh longs",
            "Futures price rose while open interest fell; the move is exit-driven rather than new long buildup.",
            ContextDirection.BULLISH,
        ),
        FuturesPositioning.LONG_UNWINDING: (
            "Long unwinding—not fresh shorts",
            "Futures price and open interest both fell; weakness reflects long exits rather than new short buildup.",
            ContextDirection.BEARISH,
        ),
        FuturesPositioning.MIXED: (
            "Mixed futures positioning",
            "Price and OI changes did not both clear their material-change thresholds.",
            ContextDirection.MIXED,
        ),
        FuturesPositioning.NO_MATERIAL_CHANGE: (
            "No material positioning change",
            "Confirmed futures price and OI changes stayed inside the configured noise boundaries.",
            ContextDirection.NEUTRAL,
        ),
    }
    headline, summary, direction = mapping[buildup.positioning]
    alignment, alignment_summary = _alignment(direction, trend)
    evidence = list(buildup.evidence)
    if buildup.futures_price_change_pct is not None and buildup.open_interest_change_pct is not None:
        evidence.insert(
            0,
            f"Futures price {_fmt(buildup.futures_price_change_pct, '%')} and OI {_fmt(buildup.open_interest_change_pct, '%')} vs the same contract's prior session.",
        )
    if fno.futures.front_basis_pct is not None and fno.futures.front_basis_state is not None:
        evidence.append(
            f"Front-month basis {_fmt(fno.futures.front_basis_pct, '%')}: {fno.futures.front_basis_state.value.lower()}."
        )
    if fno.options.oi_pcr is not None:
        evidence.append(f"Nearest-expiry OI PCR {_fmt(fno.options.oi_pcr)}; context only, not a trigger.")
    if fno.status == DataStatus.STALE:
        summary = f"Last confirmed context: {summary}"
    return ContextVerdict(
        status=fno.status,
        confirmed_through=confirmed,
        headline=headline,
        summary=summary,
        direction=direction,
        trend_alignment=alignment,
        trend_alignment_summary=alignment_summary,
        evidence=tuple(evidence),
        role="Confirmed derivatives positioning; price structure remains the entry authority.",
    )


def build_supplemental_context_verdicts(
    trend: TrendReport,
    delivery: DeliveryVolumeReport,
    fno: FnoContextReport | None,
) -> SupplementalContextVerdicts:
    if delivery.snapshot_id != trend.snapshot_id:
        raise ValueError("delivery and trend reports must belong to the same snapshot")
    if fno is not None and fno.snapshot_id != trend.snapshot_id:
        raise ValueError("F&O and trend reports must belong to the same snapshot")
    fno_id = fno.report_id if fno is not None else None
    return SupplementalContextVerdicts(
        report_id=_stable_id(
            CONTEXT_VERDICT_ENGINE_VERSION,
            trend.report_id,
            delivery.report_id,
            fno_id or "no-fno",
        ),
        snapshot_id=trend.snapshot_id,
        trend_report_id=trend.report_id,
        delivery_report_id=delivery.report_id,
        fno_report_id=fno_id,
        instrument_id=trend.instrument_id,
        symbol=trend.symbol,
        as_of=trend.as_of,
        delivery=_delivery_verdict(delivery, trend),
        fno=_fno_verdict(fno, trend),
    )
