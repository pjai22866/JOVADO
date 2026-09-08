from __future__ import annotations

from datetime import date, datetime
from typing import Iterable

from app.domains.research_v2.contracts import (
    CanonicalInstrument,
    CanonicalMarketSnapshot,
    DataStatus,
    MarketTimeframe,
    SnapshotCore,
    SnapshotStatus,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
    snapshot_fingerprint,
)
from app.domains.research_v2.versions import PROVIDER_POLICY_VERSION, SNAPSHOT_SCHEMA_VERSION


def build_canonical_snapshot(
    *,
    instrument: CanonicalInstrument,
    as_of: datetime,
    exchange_session_date: date,
    timeframes: Iterable[TimeframeSnapshot],
    provider_policy_version: str = PROVIDER_POLICY_VERSION,
    market_timezone: str = "Asia/Kolkata",
) -> CanonicalMarketSnapshot:
    """Freeze all five timeframes at one shared analysis boundary.

    This builder performs no I/O and no market analysis. Provider adapters must
    normalize observations before calling it. Sorting here makes the fingerprint
    independent of provider-return order; duplicate/missing frames remain an
    explicit validation failure.
    """

    timeframe_order = {timeframe: index for index, timeframe in enumerate(TIMEFRAME_ORDER)}
    ordered = tuple(sorted(timeframes, key=lambda frame: timeframe_order[frame.timeframe]))
    ready_count = sum(frame.status == DataStatus.READY for frame in ordered)
    status = (
        SnapshotStatus.COMPLETE
        if ready_count == len(TIMEFRAME_ORDER)
        else SnapshotStatus.PARTIAL
        if ready_count > 0
        else SnapshotStatus.UNAVAILABLE
    )
    core = SnapshotCore(
        schema_version=SNAPSHOT_SCHEMA_VERSION,
        instrument=instrument,
        as_of=as_of,
        exchange_session_date=exchange_session_date,
        market_timezone=market_timezone,
        provider_policy_version=provider_policy_version,
        status=status,
        timeframes=ordered,
    )
    return CanonicalMarketSnapshot(
        **core.model_dump(),
        snapshot_id=snapshot_fingerprint(core),
    )
