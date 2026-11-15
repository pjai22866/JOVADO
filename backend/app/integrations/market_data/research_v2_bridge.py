"""Raw-market-data bridge into the clean-room Research v2 snapshot.

This module reuses the proven provider acquisition boundary only.  It never
imports or executes inherited trend, verdict, level, setup, or scoring logic.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum
from typing import Mapping
from zoneinfo import ZoneInfo

from pydantic import Field

from app.domains.chart_intelligence.contracts import (
    AdjustmentMode as SourceAdjustmentMode,
    CandleSeries,
    FrozenAnalysisInput,
    ProviderKind as SourceProviderKind,
    SeriesStatus,
    SessionWindowMetadata,
    Timeframe as SourceTimeframe,
)
from app.domains.chart_intelligence.providers import DataGateway
from app.domains.chart_intelligence.snapshot import FrozenSnapshot, assemble_frozen_snapshot
from app.domains.research_v2.calendar import ExchangeCalendar
from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CandleState,
    CanonicalCandle,
    CanonicalInstrument,
    CanonicalMarketSnapshot,
    ContractModel,
    DataStatus,
    MarketDataSource,
    MarketTimeframe,
    ProviderInstrumentRef,
    ProviderKind,
    TIMEFRAME_ORDER,
    TimeframeSnapshot,
)
from app.domains.research_v2.orchestrator import MarketSessionState
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.integrations.market_data.upstox import (
    MappingInstrumentKeyResolver,
    UpstoxCandleClient,
    UpstoxChartIntelligenceAdapter,
)

IST = ZoneInfo("Asia/Kolkata")
NSE_OPEN = time(9, 15)


class AcquisitionRole(StrEnum):
    PRIMARY = "PRIMARY"
    SECONDARY = "SECONDARY"
    FALLBACK = "FALLBACK"
    ENRICHMENT = "ENRICHMENT"


class ProviderAcquisitionAttempt(ContractModel):
    provider: ProviderKind
    role: AcquisitionRole
    status: DataStatus
    reason: str = Field(min_length=1, max_length=512)


class ResearchTimeframeAcquisition(ContractModel):
    timeframe: MarketTimeframe
    attempts: tuple[ProviderAcquisitionAttempt, ...]


class AcquiredResearchSnapshot(ContractModel):
    snapshot: CanonicalMarketSnapshot
    market_session_state: MarketSessionState
    acquisitions: tuple[ResearchTimeframeAcquisition, ...]
    session_window: SessionWindowMetadata | None = None
    expected_daily_session: date | None = None


_TIMEFRAME_MAP = {
    SourceTimeframe.MONTHLY: MarketTimeframe.MONTHLY,
    SourceTimeframe.WEEKLY: MarketTimeframe.WEEKLY,
    SourceTimeframe.DAILY: MarketTimeframe.DAILY,
    SourceTimeframe.HOURLY: MarketTimeframe.HOURLY,
    SourceTimeframe.FIFTEEN_MINUTES: MarketTimeframe.FIFTEEN_MINUTES,
}
_PROVIDER_MAP = {
    SourceProviderKind.UPSTOX: ProviderKind.UPSTOX,
    SourceProviderKind.QUANTORA_DB: ProviderKind.POSTGRESQL,
    SourceProviderKind.NSE: ProviderKind.NSE,
    SourceProviderKind.YAHOO: ProviderKind.YAHOO,
}
_ADJUSTMENT_MAP = {
    SourceAdjustmentMode.RAW: AdjustmentMode.RAW,
    SourceAdjustmentMode.SPLIT_ADJUSTED: AdjustmentMode.SPLIT_ADJUSTED,
    SourceAdjustmentMode.TOTAL_RETURN: AdjustmentMode.TOTAL_RETURN,
    SourceAdjustmentMode.UNKNOWN: AdjustmentMode.UNKNOWN,
}
_STATUS_MAP = {
    SeriesStatus.READY: DataStatus.READY,
    SeriesStatus.STALE: DataStatus.STALE,
    SeriesStatus.UNAVAILABLE: DataStatus.UNAVAILABLE,
    SeriesStatus.INVALID: DataStatus.INVALID,
}


def _source(series: CandleSeries) -> MarketDataSource | None:
    if series.provider is None or series.retrieved_at is None:
        return None
    return MarketDataSource(
        provider=_PROVIDER_MAP[series.provider],
        provider_instrument_key=series.provider_symbol or "provider-symbol-unavailable",
        retrieved_at=series.retrieved_at,
        adjustment_mode=_ADJUSTMENT_MAP[series.adjustment_mode],
    )


def _observed_at(series: CandleSeries, as_of: datetime, closed_at: datetime) -> datetime:
    retrieved_at = series.retrieved_at or as_of
    return max(closed_at, min(retrieved_at, as_of))


def _confirmed_candle(
    *,
    series: CandleSeries,
    index: int,
    instrument_id: str,
    as_of: datetime,
) -> CanonicalCandle:
    candle = series.candles[index]
    timeframe = _TIMEFRAME_MAP[candle.timeframe]
    if timeframe in {MarketTimeframe.HOURLY, MarketTimeframe.FIFTEEN_MINUTES}:
        assert candle.ts is not None
        start_at = candle.ts
        trading_date = candle.ts.astimezone(IST).date()
    else:
        assert candle.trading_date is not None
        trading_date = candle.trading_date
        start_at = datetime.combine(trading_date, NSE_OPEN, tzinfo=IST)
        if timeframe == MarketTimeframe.WEEKLY:
            start_at = datetime.combine(
                date.fromordinal(trading_date.toordinal() - trading_date.weekday()),
                NSE_OPEN,
                tzinfo=IST,
            )
        elif timeframe == MarketTimeframe.MONTHLY:
            start_at = datetime.combine(trading_date.replace(day=1), NSE_OPEN, tzinfo=IST)
    return CanonicalCandle(
        candle_id=(
            f"bridge:{instrument_id}:{timeframe.value}:"
            f"{start_at.isoformat()}:{candle.closed_at.isoformat()}"
        ),
        timeframe=timeframe,
        state=CandleState.CONFIRMED,
        start_at=start_at,
        end_at=candle.closed_at,
        observed_at=_observed_at(series, as_of, candle.closed_at),
        provider_timestamp=candle.ts,
        trading_date=trading_date,
        open=candle.open,
        high=candle.high,
        low=candle.low,
        close=candle.close,
        volume=candle.volume,
        open_interest=candle.open_interest,
        completion_ratio=Decimal("1"),
    )


def _direct_frame(
    series: CandleSeries,
    *,
    instrument_id: str,
    as_of: datetime,
) -> TimeframeSnapshot:
    timeframe = _TIMEFRAME_MAP[series.timeframe]
    source = _source(series)
    candles = tuple(
        _confirmed_candle(
            series=series,
            index=index,
            instrument_id=instrument_id,
            as_of=as_of,
        )
        for index in range(len(series.candles))
    )
    status = _STATUS_MAP[series.status]
    reason = series.reason
    if status == DataStatus.READY and not candles:
        status = DataStatus.UNAVAILABLE
        reason = "provider series contained no confirmed candles"
    if status != DataStatus.READY and reason is None:
        reason = f"provider series status is {series.status.value}"
    return TimeframeSnapshot(
        timeframe=timeframe,
        status=status,
        source=source,
        confirmed_candles=candles,
        confirmed_through=candles[-1].end_at if candles else None,
        quality_flags=("raw_provider_acquisition_bridge", *series.quality_flags),
        reason=reason,
    )


def _period_key(value: date, timeframe: MarketTimeframe) -> tuple[int, int]:
    if timeframe == MarketTimeframe.WEEKLY:
        iso = value.isocalendar()
        return iso.year, iso.week
    return value.year, value.month


def _period_is_confirmed(
    *,
    timeframe: MarketTimeframe,
    key: tuple[int, int],
    as_of: datetime,
    calendar: ExchangeCalendar | None,
) -> bool:
    local_date = as_of.astimezone(IST).date()
    if key != _period_key(local_date, timeframe):
        return True
    if calendar is None:
        return False
    period = calendar.period_window(timeframe, local_date)
    return not period.pending_special_session_dates and as_of >= period.end_at


def _higher_frame_from_daily(
    *,
    timeframe: MarketTimeframe,
    daily_frame: TimeframeSnapshot,
    as_of: datetime,
    calendar: ExchangeCalendar | None,
) -> TimeframeSnapshot:
    groups: dict[tuple[int, int], list[CanonicalCandle]] = defaultdict(list)
    for candle in daily_frame.confirmed_candles:
        groups[_period_key(candle.trading_date, timeframe)].append(candle)

    output: list[CanonicalCandle] = []
    incomplete_periods = 0
    initial_partial_periods = 0
    outside_calendar_coverage = False
    first_available_date = (
        daily_frame.confirmed_candles[0].trading_date
        if daily_frame.confirmed_candles
        else None
    )
    for key in sorted(groups):
        if not _period_is_confirmed(
            timeframe=timeframe,
            key=key,
            as_of=as_of,
            calendar=calendar,
        ):
            continue
        constituents = groups[key]
        if calendar is not None:
            anchor = constituents[-1].trading_date
            try:
                period = calendar.period_window(timeframe, anchor)
            except ValueError:
                outside_calendar_coverage = True
            else:
                observed_dates = tuple(item.trading_date for item in constituents)
                expected_dates = tuple(item.trading_date for item in period.sessions)
                if observed_dates != expected_dates:
                    is_initial_partial = (
                        first_available_date is not None
                        and observed_dates[0] == first_available_date
                        and observed_dates
                        == tuple(
                            item
                            for item in expected_dates
                            if item >= first_available_date
                        )
                    )
                    if is_initial_partial:
                        initial_partial_periods += 1
                    else:
                        incomplete_periods += 1
                        continue
        first = constituents[0]
        last = constituents[-1]
        output.append(
            CanonicalCandle(
                candle_id=f"daily-derived:{first.candle_id}:{timeframe.value}",
                timeframe=timeframe,
                state=CandleState.CONFIRMED,
                start_at=first.start_at,
                end_at=last.end_at,
                observed_at=max(item.observed_at for item in constituents),
                trading_date=first.trading_date,
                open=first.open,
                high=max(item.high for item in constituents),
                low=min(item.low for item in constituents),
                close=last.close,
                volume=(
                    sum(item.volume for item in constituents if item.volume is not None)
                    if all(item.volume is not None for item in constituents)
                    else None
                ),
                open_interest=last.open_interest,
                completion_ratio=Decimal("1"),
            )
        )

    flags = [
        "raw_provider_acquisition_bridge",
        "derived_from_confirmed_daily",
        *daily_frame.quality_flags,
    ]
    if calendar is None:
        flags.append("current_period_withheld_without_verified_calendar")
    else:
        flags.append(f"exchange_calendar:{calendar.schedule_version}")
    if initial_partial_periods:
        flags.append(f"initial_listing_periods_partial:{initial_partial_periods}")
    if incomplete_periods:
        flags.append(f"incomplete_exchange_periods_excluded:{incomplete_periods}")
    if outside_calendar_coverage:
        flags.append("historical_exchange_calendar_coverage_unavailable")
    status = DataStatus.READY if output else DataStatus.INSUFFICIENT_DATA
    reason = None if output else "no completed higher-timeframe candle is available"
    return TimeframeSnapshot(
        timeframe=timeframe,
        status=status,
        source=daily_frame.source,
        confirmed_candles=tuple(output),
        confirmed_through=output[-1].end_at if output else None,
        quality_flags=tuple(dict.fromkeys(flags)),
        reason=reason,
    )


def _session_date(as_of: datetime, calendar: ExchangeCalendar | None, daily: TimeframeSnapshot) -> date:
    if calendar is not None:
        sessions = tuple(session for session in calendar.sessions if session.opens_at <= as_of)
        if sessions:
            return sessions[-1].trading_date
    if daily.confirmed_candles:
        return daily.confirmed_candles[-1].trading_date
    return as_of.astimezone(IST).date()


def market_session_state(
    as_of: datetime,
    calendar: ExchangeCalendar | None,
) -> MarketSessionState:
    if calendar is None:
        return MarketSessionState.UNKNOWN
    local = as_of.astimezone(IST)
    session = calendar.session_for(local.date())
    if session is None:
        return MarketSessionState.HOLIDAY
    if local < session.opens_at:
        return MarketSessionState.PRE_OPEN
    if local <= session.closes_at:
        return MarketSessionState.OPEN
    return MarketSessionState.CLOSED


def convert_raw_acquisition_snapshot(
    frozen: FrozenAnalysisInput,
    *,
    instrument_key: str,
    calendar: ExchangeCalendar | None,
) -> CanonicalMarketSnapshot:
    """Convert acquired candle facts without executing inherited analysis logic."""

    by_timeframe = {series.timeframe: series for series in frozen.series}
    daily = _direct_frame(
        by_timeframe[SourceTimeframe.DAILY],
        instrument_id=instrument_key,
        as_of=frozen.as_of,
    )
    frames: Mapping[MarketTimeframe, TimeframeSnapshot] = {
        MarketTimeframe.MONTHLY: _higher_frame_from_daily(
            timeframe=MarketTimeframe.MONTHLY,
            daily_frame=daily,
            as_of=frozen.as_of,
            calendar=calendar,
        ),
        MarketTimeframe.WEEKLY: _higher_frame_from_daily(
            timeframe=MarketTimeframe.WEEKLY,
            daily_frame=daily,
            as_of=frozen.as_of,
            calendar=calendar,
        ),
        MarketTimeframe.DAILY: daily,
        MarketTimeframe.HOURLY: _direct_frame(
            by_timeframe[SourceTimeframe.HOURLY],
            instrument_id=instrument_key,
            as_of=frozen.as_of,
        ),
        MarketTimeframe.FIFTEEN_MINUTES: _direct_frame(
            by_timeframe[SourceTimeframe.FIFTEEN_MINUTES],
            instrument_id=instrument_key,
            as_of=frozen.as_of,
        ),
    }
    return build_canonical_snapshot(
        instrument=CanonicalInstrument(
            instrument_id=instrument_key,
            exchange=frozen.instrument.exchange,
            segment="NSE_EQ",
            trading_symbol=frozen.instrument.symbol,
            provider_refs=(
                ProviderInstrumentRef(
                    provider=ProviderKind.UPSTOX,
                    instrument_key=instrument_key,
                    trading_symbol=frozen.instrument.symbol,
                ),
            ),
        ),
        as_of=frozen.as_of,
        exchange_session_date=_session_date(frozen.as_of, calendar, daily),
        timeframes=tuple(frames[timeframe] for timeframe in TIMEFRAME_ORDER),
    )


def _acquisitions(frozen: FrozenSnapshot) -> tuple[ResearchTimeframeAcquisition, ...]:
    return tuple(
        ResearchTimeframeAcquisition(
            timeframe=_TIMEFRAME_MAP[item.timeframe],
            attempts=tuple(
                ProviderAcquisitionAttempt(
                    provider=_PROVIDER_MAP[attempt.provider],
                    role=AcquisitionRole(attempt.role.value.upper()),
                    status=_STATUS_MAP[attempt.status],
                    reason=attempt.reason,
                )
                for attempt in item.attempts
            ),
        )
        for item in frozen.acquisitions
    )


class UpstoxResearchSnapshotService:
    """Acquire closed candle facts and convert them to Research v2 contracts."""

    def __init__(self, client: UpstoxCandleClient, instruments: Mapping[str, str], *, session_policy=None):
        self._client = client
        self._instruments = {symbol.upper(): key for symbol, key in instruments.items()}
        if session_policy is None:
            from app.services.equity_session_membership import archived_session_policy
            session_policy = archived_session_policy()
        self._session_policy = session_policy

    def acquire(
        self,
        *,
        symbol: str,
        as_of: datetime,
        calendar: ExchangeCalendar | None,
    ) -> AcquiredResearchSnapshot:
        normalized_symbol = symbol.strip().upper()
        instrument_key = self._instruments.get(normalized_symbol)
        if instrument_key is None:
            raise KeyError(normalized_symbol)
        from app.domains.chart_intelligence.contracts import InstrumentRef

        source_instrument = InstrumentRef(
            instrument_id=instrument_key,
            symbol=normalized_symbol,
            exchange="NSE",
            instrument_type="index" if instrument_key.startswith("NSE_INDEX|") else "equity",
        )
        adapter = UpstoxChartIntelligenceAdapter(
            self._client,
            MappingInstrumentKeyResolver({instrument_key: instrument_key}),
            session_policy=self._session_policy,
        )
        frozen = assemble_frozen_snapshot(
            DataGateway({SourceProviderKind.UPSTOX: adapter}),
            instrument=source_instrument,
            as_of=as_of,
        )
        daily_calendar = self._session_policy.calendar(normalized_symbol, calendar, daily_finality=True, instrument_type=source_instrument.instrument_type) if calendar is not None else None
        continuous_calendar = self._session_policy.calendar(normalized_symbol, calendar, instrument_type=source_instrument.instrument_type) if calendar is not None else None
        expected_daily_session = next(
            (session.trading_date for session in reversed(daily_calendar.sessions) if session.closes_at <= as_of),
            None,
        ) if daily_calendar is not None else None
        return AcquiredResearchSnapshot(
            snapshot=convert_raw_acquisition_snapshot(
                frozen.analysis_input,
                instrument_key=instrument_key,
                calendar=daily_calendar,
            ),
            market_session_state=market_session_state(as_of, continuous_calendar),
            acquisitions=_acquisitions(frozen),
            expected_daily_session=expected_daily_session,
            session_window=next((s.session_window for s in frozen.analysis_input.series if s.timeframe == SourceTimeframe.FIFTEEN_MINUTES), None),
        )
