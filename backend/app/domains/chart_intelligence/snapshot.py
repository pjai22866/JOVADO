from __future__ import annotations

from datetime import datetime

from app.domains.chart_intelligence.contracts import (
    ContractModel,
    FrozenAnalysisInput,
    InstrumentRef,
    MarketDataRequest,
    ProviderAttempt,
    Timeframe,
    TIMEFRAME_ORDER,
)
from app.domains.chart_intelligence.providers import DataGateway
from app.domains.chart_intelligence.rules import PROVIDER_POLICY_VERSION, TREND_WINDOWS


class TimeframeAcquisition(ContractModel):
    timeframe: Timeframe
    attempts: tuple[ProviderAttempt, ...]


class FrozenSnapshot(ContractModel):
    analysis_input: FrozenAnalysisInput
    acquisitions: tuple[TimeframeAcquisition, ...]


def assemble_frozen_snapshot(
    gateway: DataGateway,
    *,
    instrument: InstrumentRef,
    as_of: datetime,
    provider_policy_version: str = PROVIDER_POLICY_VERSION,
) -> FrozenSnapshot:
    """Acquire every timeframe against one shared as-of boundary.

    Provider calls remain inside adapters. This assembler preserves all
    attempts, including explicit unavailable states, rather than hiding a
    fallback or manufacturing an all-ready bundle.
    """

    series = []
    acquisitions = []
    for timeframe in TIMEFRAME_ORDER:
        result = gateway.fetch_closed_series(
            MarketDataRequest(
                instrument=instrument,
                timeframe=timeframe,
                as_of=as_of,
                minimum_bars=TREND_WINDOWS[timeframe].minimum_bars,
            )
        )
        series.append(result.series)
        acquisitions.append(TimeframeAcquisition(timeframe=timeframe, attempts=result.attempts))

    return FrozenSnapshot(
        analysis_input=FrozenAnalysisInput(
            instrument=instrument,
            as_of=as_of,
            provider_policy_version=provider_policy_version,
            series=tuple(series),
        ),
        acquisitions=tuple(acquisitions),
    )
