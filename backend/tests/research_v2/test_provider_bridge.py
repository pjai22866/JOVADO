from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.api.research_v2_live import (
    get_research_snapshot_service,
    get_supplemental_research_service,
)
from app.domains.chart_intelligence.contracts import (
    AdjustmentMode as SourceAdjustmentMode,
    CandleSeries,
    CanonicalCandle as SourceCandle,
    FrozenAnalysisInput,
    InstrumentRef,
    ProviderKind as SourceProviderKind,
    SeriesStatus,
    Timeframe as SourceTimeframe,
    TIMEFRAME_ORDER as SOURCE_TIMEFRAME_ORDER,
)
from app.domains.research_v2.contracts import DataStatus, MarketTimeframe, ProviderKind
from app.domains.research_v2.delivery_volume import DeliverySeries
from app.domains.research_v2.fno_context import FnoEligibility, FnoRawSeries
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.domains.research_v2.orchestrator import MarketSessionState
from app.integrations.market_data.research_v2_bridge import (
    AcquiredResearchSnapshot,
    convert_raw_acquisition_snapshot,
    market_session_state,
)
from app.integrations.market_data.research_v2_supplemental import (
    AcquiredSupplementalContext,
    CompanyFacts,
    SupplementalSourceStatus,
    _build_seasonality,
)
from app.main import app

IST = ZoneInfo("Asia/Kolkata")
AS_OF = datetime(2026, 9, 8, 16, 0, tzinfo=IST)
INSTRUMENT_KEY = "NSE_EQ|INE848E01016"


def _source_candle(timeframe: SourceTimeframe, trading_date: date) -> SourceCandle:
    intraday = timeframe in {
        SourceTimeframe.HOURLY,
        SourceTimeframe.FIFTEEN_MINUTES,
    }
    opened_at = datetime.combine(trading_date, time(9, 15), tzinfo=IST)
    duration = (
        timedelta(minutes=15)
        if timeframe == SourceTimeframe.FIFTEEN_MINUTES
        else timedelta(hours=1)
        if timeframe == SourceTimeframe.HOURLY
        else timedelta(hours=6, minutes=15)
    )
    return SourceCandle(
        timeframe=timeframe,
        ts=opened_at if intraday else None,
        trading_date=None if intraday else trading_date,
        closed_at=opened_at + duration,
        open=Decimal("100"),
        high=Decimal("102"),
        low=Decimal("99"),
        close=Decimal("101"),
        volume=100_000,
        open_interest=0,
        is_closed=True,
    )


def _series(timeframe: SourceTimeframe, candles=()) -> CandleSeries:
    if not candles:
        return CandleSeries(
            timeframe=timeframe,
            status=SeriesStatus.UNAVAILABLE,
            reason="not used by the clean-room bridge",
        )
    return CandleSeries(
        timeframe=timeframe,
        status=SeriesStatus.READY,
        provider=SourceProviderKind.UPSTOX,
        provider_symbol=INSTRUMENT_KEY,
        retrieved_at=AS_OF,
        latest_closed_at=candles[-1].closed_at,
        adjustment_mode=SourceAdjustmentMode.RAW,
        candles=tuple(candles),
    )


def _frozen_source() -> FrozenAnalysisInput:
    daily_dates = (
        date(2026, 8, 31),
        date(2026, 9, 1),
        date(2026, 9, 2),
        date(2026, 9, 3),
        date(2026, 9, 4),
        date(2026, 9, 7),
        date(2026, 9, 8),
    )
    values = {
        SourceTimeframe.MONTHLY: _series(SourceTimeframe.MONTHLY),
        SourceTimeframe.WEEKLY: _series(SourceTimeframe.WEEKLY),
        SourceTimeframe.DAILY: _series(
            SourceTimeframe.DAILY,
            tuple(_source_candle(SourceTimeframe.DAILY, value) for value in daily_dates),
        ),
        SourceTimeframe.HOURLY: _series(
            SourceTimeframe.HOURLY,
            (_source_candle(SourceTimeframe.HOURLY, date(2026, 9, 8)),),
        ),
        SourceTimeframe.FIFTEEN_MINUTES: _series(
            SourceTimeframe.FIFTEEN_MINUTES,
            (_source_candle(SourceTimeframe.FIFTEEN_MINUTES, date(2026, 9, 8)),),
        ),
    }
    return FrozenAnalysisInput(
        instrument=InstrumentRef(
            instrument_id=INSTRUMENT_KEY,
            symbol="RADHIKAJWE",
        ),
        as_of=AS_OF,
        provider_policy_version="raw-provider-fixture-v1",
        series=tuple(values[timeframe] for timeframe in SOURCE_TIMEFRAME_ORDER),
    )


def test_bridge_uses_raw_daily_candles_and_withholds_open_week_and_month() -> None:
    calendar = build_nse_capital_market_calendar(2026)
    snapshot = convert_raw_acquisition_snapshot(
        _frozen_source(),
        instrument_key=INSTRUMENT_KEY,
        calendar=calendar,
    )
    frames = {frame.timeframe: frame for frame in snapshot.timeframes}

    assert snapshot.instrument.instrument_id == INSTRUMENT_KEY
    assert snapshot.instrument.trading_symbol == "RADHIKAJWE"
    assert snapshot.exchange_session_date == date(2026, 9, 8)
    assert len(frames[MarketTimeframe.DAILY].confirmed_candles) == 7
    assert len(frames[MarketTimeframe.WEEKLY].confirmed_candles) == 1
    assert frames[MarketTimeframe.WEEKLY].confirmed_candles[0].trading_date == date(2026, 8, 31)
    assert len(frames[MarketTimeframe.MONTHLY].confirmed_candles) == 1
    assert frames[MarketTimeframe.MONTHLY].confirmed_candles[0].trading_date == date(2026, 8, 31)
    assert "derived_from_confirmed_daily" in frames[MarketTimeframe.WEEKLY].quality_flags
    assert market_session_state(AS_OF, calendar) == MarketSessionState.CLOSED


def test_bridge_excludes_a_calendar_period_with_an_internal_session_gap() -> None:
    frozen = _frozen_source()
    daily = next(
        series for series in frozen.series if series.timeframe == SourceTimeframe.DAILY
    )
    filtered = tuple(
        candle
        for candle in daily.candles
        if candle.trading_date != date(2026, 9, 3)
    )
    replacement = CandleSeries(
        timeframe=SourceTimeframe.DAILY,
        status=SeriesStatus.READY,
        provider=SourceProviderKind.UPSTOX,
        provider_symbol=INSTRUMENT_KEY,
        retrieved_at=AS_OF,
        latest_closed_at=filtered[-1].closed_at,
        adjustment_mode=SourceAdjustmentMode.RAW,
        candles=filtered,
    )
    frozen_with_gap = FrozenAnalysisInput(
        instrument=frozen.instrument,
        as_of=frozen.as_of,
        provider_policy_version=frozen.provider_policy_version,
        series=tuple(
            replacement if item.timeframe == SourceTimeframe.DAILY else item
            for item in frozen.series
        ),
    )

    snapshot = convert_raw_acquisition_snapshot(
        frozen_with_gap,
        instrument_key=INSTRUMENT_KEY,
        calendar=build_nse_capital_market_calendar(2026),
    )
    weekly = next(
        frame for frame in snapshot.timeframes if frame.timeframe == MarketTimeframe.WEEKLY
    )

    assert weekly.confirmed_candles == ()
    assert "incomplete_exchange_periods_excluded:1" in weekly.quality_flags


class FakeResearchSnapshotService:
    def __init__(self, acquisition: AcquiredResearchSnapshot):
        self.acquisition = acquisition

    def acquire(self, **_kwargs) -> AcquiredResearchSnapshot:
        return self.acquisition


class FakeSupplementalResearchService:
    def acquire(self, *, snapshot) -> AcquiredSupplementalContext:
        delivery = DeliverySeries(
            instrument_id=snapshot.instrument.instrument_id,
            status=DataStatus.UNAVAILABLE,
            retrieved_at=snapshot.as_of,
            reason="fixture has no delivery rows",
        )
        derivatives = FnoRawSeries(
            underlying_instrument_id=snapshot.instrument.instrument_id,
            eligibility=FnoEligibility.NOT_ELIGIBLE,
            status=DataStatus.UNAVAILABLE,
            provider=ProviderKind.NSE,
            retrieved_at=snapshot.as_of,
            reason="fixture symbol is not F&O eligible",
        )
        company = CompanyFacts(
            status=DataStatus.READY,
            provider=ProviderKind.YAHOO,
            provider_symbol="RADHIKAJWE.NS",
            retrieved_at=snapshot.as_of,
            name="Radhika Jeweltech Limited",
            sector="Consumer Cyclical",
            industry="Luxury Goods",
        )
        sources = (
            SupplementalSourceStatus(
                name="COMPANY_FACTS",
                status=DataStatus.READY,
                provider=ProviderKind.YAHOO,
                retrieved_at=snapshot.as_of,
                source_detail="test fixture",
            ),
        )
        return AcquiredSupplementalContext(
            company=company,
            delivery=delivery,
            seasonality=_build_seasonality(snapshot),
            derivatives=derivatives,
            sources=sources,
        )


def test_symbol_report_endpoint_keeps_live_quote_separate_and_setup_locked() -> None:
    calendar = build_nse_capital_market_calendar(2026)
    snapshot = convert_raw_acquisition_snapshot(
        _frozen_source(),
        instrument_key=INSTRUMENT_KEY,
        calendar=calendar,
    )
    acquisition = AcquiredResearchSnapshot(
        snapshot=snapshot,
        market_session_state=MarketSessionState.CLOSED,
        acquisitions=(),
    )
    app.dependency_overrides[get_research_snapshot_service] = lambda: FakeResearchSnapshotService(
        acquisition
    )
    app.dependency_overrides[get_supplemental_research_service] = FakeSupplementalResearchService
    try:
        response = TestClient(app).post(
            "/api/v1/research-v2/symbol-report",
            json={"symbol": "RADHIKAJWE"},
        )
    finally:
        app.dependency_overrides.pop(get_research_snapshot_service, None)
        app.dependency_overrides.pop(get_supplemental_research_service, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["report"]["symbol"] == "RADHIKAJWE"
    assert payload["supplemental"]["company"]["sector"] == "Consumer Cyclical"
    assert payload["report"]["reports"]["fno_context"]["eligibility"] == "NOT_ELIGIBLE"
    assert payload["report"]["trade_setup"]["state"] in {
        "UNAVAILABLE",
        "WATCH",
        "ARMED",
        "TRIGGER_PENDING",
        "ENTRY_READY",
        "BLOCKED",
        "INVALIDATED",
        "EXPIRED",
    }
    assert payload["confirmed_candle_analysis_only"] is True
    assert payload["live_quote_included"] is False
    assert [chart["timeframe"] for chart in payload["charts"]] == ["M", "W", "D", "1H", "15m"]
    daily_chart = next(chart for chart in payload["charts"] if chart["timeframe"] == "D")
    assert daily_chart["available"] is True
    assert daily_chart["bars"][-1]["state"] in {"CONFIRMED", "DEVELOPING"}
    assert set(daily_chart["bars"][-1]) == {"date", "open", "high", "low", "close", "volume", "state"}


def test_symbol_report_can_omit_chart_projection_for_compact_research_summary() -> None:
    calendar = build_nse_capital_market_calendar(2026)
    snapshot = convert_raw_acquisition_snapshot(
        _frozen_source(),
        instrument_key=INSTRUMENT_KEY,
        calendar=calendar,
    )
    acquisition = AcquiredResearchSnapshot(
        snapshot=snapshot,
        market_session_state=MarketSessionState.CLOSED,
        acquisitions=(),
    )
    app.dependency_overrides[get_research_snapshot_service] = lambda: FakeResearchSnapshotService(
        acquisition
    )
    app.dependency_overrides[get_supplemental_research_service] = FakeSupplementalResearchService
    try:
        response = TestClient(app).post(
            "/api/v1/research-v2/symbol-report",
            json={"symbol": "RADHIKAJWE", "include_charts": False},
        )
    finally:
        app.dependency_overrides.pop(get_research_snapshot_service, None)
        app.dependency_overrides.pop(get_supplemental_research_service, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["charts"] == []
    assert payload["report"]["symbol"] == "RADHIKAJWE"
