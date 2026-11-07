from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest
import app.api.chart_intelligence as chart_api
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, settings as app_settings
from app.domains.chart_intelligence.advanced import analyze_advanced_input
from app.domains.chart_intelligence.contracts import (
    AdjustmentMode,
    CandleSeries,
    CanonicalCandle,
    FrozenAnalysisInput,
    InstrumentRef,
    MarketDataRequest,
    ProviderKind,
    ReportStatus,
    SeriesStatus,
    Timeframe,
    TIMEFRAME_ORDER,
    TradeAction,
    TrendState,
)
from app.domains.chart_intelligence.engine import analyze_frozen_input
from app.domains.chart_intelligence.providers import (
    DataGateway,
    TIMEFRAME_PROVIDER_POLICY,
    build_config_snapshot,
)
from app.domains.chart_intelligence.rules import PROVIDER_POLICY_VERSION, TREND_WINDOWS
from app.domains.chart_intelligence.snapshot import assemble_frozen_snapshot
from app.integrations.market_data.upstox import (
    HttpUpstoxCandleClient,
    MappingInstrumentKeyResolver,
    SettingsAccessTokenSource,
    UpstoxAdapterUnavailable,
    UpstoxChartIntelligenceAdapter,
    UpstoxObservationBatch,
)
from app.main import app
from app.domains.market_data.equity_sessions import EquitySessionPolicy, Membership

NON_CAS_POLICY = EquitySessionPolicy(lambda symbol, day: Membership(False, "fixture_non_cas"))

AS_OF = datetime(2026, 8, 31, 18, 0, tzinfo=UTC)
INSTRUMENT = InstrumentRef(instrument_id="NSE_EQ:RELIANCE", symbol="RELIANCE")


def _candles(timeframe: Timeframe, count: int) -> tuple[CanonicalCandle, ...]:
    start = AS_OF - timedelta(days=count + 5)
    wave = (Decimal("0"), Decimal("2"), Decimal("4"), Decimal("2"), Decimal("0"), Decimal("-2"), Decimal("-4"), Decimal("-2"))
    output = []
    for index in range(count):
        close = Decimal("100") + Decimal(index) * Decimal("0.45") + wave[index % len(wave)]
        closed_at = start + timedelta(days=index)
        intraday = timeframe in {Timeframe.HOURLY, Timeframe.FIFTEEN_MINUTES}
        output.append(
            CanonicalCandle(
                timeframe=timeframe,
                ts=closed_at - timedelta(hours=1) if intraday else None,
                trading_date=None if intraday else date.fromisoformat(closed_at.date().isoformat()),
                closed_at=closed_at,
                open=close - Decimal("0.25"),
                high=close + Decimal("1"),
                low=close - Decimal("1"),
                close=close,
                volume=1_000 + index,
                is_closed=True,
            )
        )
    return tuple(output)


def _ready_series(timeframe: Timeframe, provider: ProviderKind | None = None) -> CandleSeries:
    resolved_provider = provider or TIMEFRAME_PROVIDER_POLICY[timeframe][0].provider
    candles = _candles(timeframe, TREND_WINDOWS[timeframe].minimum_bars + 8)
    return CandleSeries(
        timeframe=timeframe,
        status=SeriesStatus.READY,
        provider=resolved_provider,
        provider_symbol="NSE_EQ|RELIANCE",
        retrieved_at=AS_OF,
        latest_closed_at=candles[-1].closed_at,
        adjustment_mode=AdjustmentMode.RAW,
        candles=candles,
    )


def _frozen_input(*, unavailable: set[Timeframe] | None = None) -> FrozenAnalysisInput:
    unavailable = unavailable or set()
    return FrozenAnalysisInput(
        instrument=INSTRUMENT,
        as_of=AS_OF,
        provider_policy_version=PROVIDER_POLICY_VERSION,
        series=tuple(
            CandleSeries(timeframe=tf, status=SeriesStatus.UNAVAILABLE, reason="fixture_unavailable")
            if tf in unavailable
            else _ready_series(tf)
            for tf in TIMEFRAME_ORDER
        ),
    )


def test_intraday_candle_requires_timezone_aware_timestamp():
    with pytest.raises(ValidationError, match="timezone-aware ts"):
        CanonicalCandle(
            timeframe=Timeframe.FIFTEEN_MINUTES,
            ts=datetime(2026, 1, 1, 9, 15),
            closed_at=datetime(2026, 1, 1, 9, 30, tzinfo=UTC),
            open=Decimal("100"),
            high=Decimal("101"),
            low=Decimal("99"),
            close=Decimal("100.5"),
            is_closed=True,
        )


def test_analysis_series_rejects_open_candles():
    candle = _candles(Timeframe.DAILY, 1)[0].model_copy(update={"is_closed": False})
    with pytest.raises(ValidationError, match="closed candles only"):
        CandleSeries(
            timeframe=Timeframe.DAILY,
            status=SeriesStatus.READY,
            provider=ProviderKind.QUANTORA_DB,
            retrieved_at=AS_OF,
            latest_closed_at=candle.closed_at,
            candles=(candle,),
        )


def test_frozen_input_requires_all_five_timeframes():
    with pytest.raises(ValidationError, match="M, W, D, 1H, and 15m"):
        FrozenAnalysisInput(
            instrument=INSTRUMENT,
            as_of=AS_OF,
            provider_policy_version=PROVIDER_POLICY_VERSION,
            series=(_ready_series(Timeframe.DAILY),),
        )


def test_provider_policy_is_upstox_first_intraday_and_db_first_daily_plus():
    assert TIMEFRAME_PROVIDER_POLICY[Timeframe.FIFTEEN_MINUTES][0].provider == ProviderKind.UPSTOX
    assert TIMEFRAME_PROVIDER_POLICY[Timeframe.HOURLY][0].provider == ProviderKind.UPSTOX
    for timeframe in (Timeframe.DAILY, Timeframe.WEEKLY, Timeframe.MONTHLY):
        assert TIMEFRAME_PROVIDER_POLICY[timeframe][0].provider == ProviderKind.QUANTORA_DB
        assert TIMEFRAME_PROVIDER_POLICY[timeframe][-1].provider == ProviderKind.YAHOO


def test_advanced_trade_map_waits_when_confirmation_inputs_are_missing():
    report = analyze_advanced_input(_frozen_input(), include_smart_legacy=False)

    assert report["trade_map"]["action"] == "WAIT"
    assert report["trade_map"]["status"] == "PARTIAL"
    assert report["trade_map"]["direction"] is None
    assert report["trade_map"]["entry"] is None
    assert report["trade_map"]["stop"] is None
    assert report["trade_map"]["targets"] == []
    assert "nse_delivery" in report["trade_map"]["missing_confirmation"]
    assert report["smart_legacy"]["status"] == "not_run"


@dataclass
class FakeAdapter:
    provider: ProviderKind
    series: CandleSeries

    def fetch_closed_series(self, request: MarketDataRequest) -> CandleSeries:
        return self.series


def test_gateway_records_primary_failure_before_verified_fallback():
    timeframe = Timeframe.FIFTEEN_MINUTES
    gateway = DataGateway(
        {
            ProviderKind.UPSTOX: FakeAdapter(
                provider=ProviderKind.UPSTOX,
                series=CandleSeries(
                    timeframe=timeframe,
                    status=SeriesStatus.UNAVAILABLE,
                    reason="fixture_not_configured",
                ),
            ),
            ProviderKind.QUANTORA_DB: FakeAdapter(
                provider=ProviderKind.QUANTORA_DB,
                series=_ready_series(timeframe, ProviderKind.QUANTORA_DB),
            ),
        }
    )
    result = gateway.fetch_closed_series(
        MarketDataRequest(
            instrument=INSTRUMENT,
            timeframe=timeframe,
            as_of=AS_OF,
            minimum_bars=TREND_WINDOWS[timeframe].minimum_bars,
        )
    )

    assert result.series.provider == ProviderKind.QUANTORA_DB
    assert [attempt.provider for attempt in result.attempts] == [
        ProviderKind.UPSTOX,
        ProviderKind.QUANTORA_DB,
    ]
    assert result.attempts[0].status == SeriesStatus.UNAVAILABLE
    assert result.attempts[1].status == SeriesStatus.READY


def test_report_is_deterministic_immutable_and_foundation_only():
    frozen = _frozen_input()
    first = analyze_frozen_input(frozen)
    second = analyze_frozen_input(frozen)

    assert first == second
    assert first.run_id == second.run_id
    assert first.input_fingerprint == second.input_fingerprint
    assert first.report_status == ReportStatus.COMPLETE
    assert first.trade_map.action == TradeAction.WAIT
    assert first.trade_map.entry is None
    assert first.trade_map.stop_or_invalidation is None
    assert first.trade_map.targets == ()
    assert len(first.timeframes) == 5
    assert len(first.evidence) == 15
    assert next(item for item in first.timeframes if item.timeframe == Timeframe.DAILY).trend.state == TrendState.BULLISH
    with pytest.raises(ValidationError, match="frozen"):
        first.model_validate({**first.model_dump(), "report_status": "partial"}).report_status = ReportStatus.COMPLETE


def test_missing_daily_data_blocks_action_instead_of_inventing_signal():
    report = analyze_frozen_input(_frozen_input(unavailable={Timeframe.DAILY}))

    assert report.report_status == ReportStatus.UNAVAILABLE
    assert report.trade_map.action == TradeAction.UNAVAILABLE
    assert "Daily" in report.trade_map.reason
    assert any(item.startswith("D: unavailable") for item in report.warnings)


def test_config_snapshot_never_claims_live_analysis():
    config = build_config_snapshot(upstox_configured=False, database_configured=True)

    assert config.live_analysis_enabled is False
    assert config.provider_calls_performed is False
    assert config.timeframes[0].timeframe == Timeframe.MONTHLY


def test_config_endpoint_is_read_only_and_reports_no_provider_calls(monkeypatch):
    monkeypatch.setattr(app_settings, "upstox_access_token", None)
    response = TestClient(app).get("/api/v1/chart-intelligence/config")

    assert response.status_code == 200
    payload = response.json()
    assert payload["live_analysis_enabled"] is False
    assert payload["provider_calls_performed"] is False
    assert [item["timeframe"] for item in payload["timeframes"]] == ["M", "W", "D", "1H", "15m"]


def test_analyze_endpoint_accepts_only_the_explicit_frozen_bundle():
    response = TestClient(app).post(
        "/api/v1/chart-intelligence/analyze",
        json=_frozen_input().model_dump(mode="json"),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["report_status"] == "complete"
    assert payload["trade_map"]["action"] == "WAIT"
    assert payload["trade_map"]["entry"] is None
    assert payload["trade_map"]["stop_or_invalidation"] is None
    assert payload["trade_map"]["targets"] == []
    assert len(payload["evidence"]) == 15


def test_manual_upstox_token_is_masked_and_never_required_by_domain_models():
    configured = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://fixture",
        upstox_access_token="fixture-secret-token",
    )

    assert SettingsAccessTokenSource(configured).get_access_token() == "fixture-secret-token"
    assert "fixture-secret-token" not in repr(configured)


def test_config_endpoint_reports_manual_token_without_exposing_it(monkeypatch):
    monkeypatch.setattr(app_settings, "upstox_access_token", SecretStr("fixture-never-return"))

    response = TestClient(app).get("/api/v1/chart-intelligence/config")

    assert response.status_code == 200
    assert response.json()["providers"][0]["connection_state"] == "configured_unverified"
    assert response.json()["live_analysis_enabled"] is True
    assert "fixture-never-return" not in response.text


def test_advanced_report_runs_legacy_criteria_over_frozen_candles():
    report = analyze_advanced_input(_frozen_input(), include_smart_legacy=False)

    assert report["schema_version"] == "chart-intelligence.advanced.v1"
    assert set(report["timeframes"]) == {"1m", "1w", "1d", "1h", "15m"}
    assert report["timeframes"]["1d"]["indicators"]["rsi"] is not None
    assert report["timeframes"]["1d"]["market_structure"]["status"] != "insufficient"
    assert report["top_down_summary"]["status"]
    assert report["smart_legacy"]["status"] == "not_run"
    assert report["professional_levels"]["engine_version"] == "jovado-levels-2.2.0"
    assert report["professional_levels"]["closed_candles_only"] is True
    assert report["professional_levels"]["support"]["strongest"]
    assert "execution_support_zone" in report["professional_levels"]["price_plan"]
    assert "backup_support_zone" in report["professional_levels"]["price_plan"]
    assert set(report["professional_levels"]["timeframe_trade_map"]) == {"1m", "1w", "1d", "1h", "15m"}
    assert report["market_playbook"]["engine_version"] == "jovado-market-playbook-1.2.0"
    assert report["market_playbook"]["pullback_model"]["style"] == "LONG_ONLY_HTF_SUPPORT_PULLBACK"
    assert set(report["market_playbook"]["order_block_map"]) == {"1m", "1w", "1d", "1h", "15m"}
    assert set(report["market_playbook"]["liquidity_event_map"]) == {"1m", "1w", "1d", "1h", "15m"}


def test_http_upstox_client_stops_before_transport_without_a_token():
    calls = 0

    def unexpected_request(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"data": {"candles": []}})

    configured = Settings(_env_file=None, database_url="postgresql+psycopg://fixture")
    client = HttpUpstoxCandleClient(
        SettingsAccessTokenSource(configured),
        client=httpx.Client(transport=httpx.MockTransport(unexpected_request)),
    )

    with pytest.raises(UpstoxAdapterUnavailable, match="access_token_not_configured"):
        client.fetch_historical(
            instrument_key="NSE_EQ|INE002A01018",
            timeframe=Timeframe.FIFTEEN_MINUTES,
            from_date=date(2026, 8, 1),
            to_date=date(2026, 8, 31),
        )
    assert calls == 0


def test_http_upstox_client_parses_v3_ltp_without_exposing_token():
    def quote_response(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer fixture-token"
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "NSE_EQ:INE002A01018": {
                        "last_price": 123.45,
                        "instrument_token": "NSE_EQ|INE002A01018",
                        "ltq": 12,
                        "volume": 345_678,
                        "cp": 120.0,
                    }
                },
            },
        )

    configured = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://fixture",
        upstox_access_token=SecretStr("fixture-token"),
    )
    client = HttpUpstoxCandleClient(
        SettingsAccessTokenSource(configured),
        client=httpx.Client(transport=httpx.MockTransport(quote_response)),
        clock=lambda: AS_OF,
    )

    quote = client.fetch_ltp(instrument_key="NSE_EQ|INE002A01018")

    assert quote.last_price == 123.45
    assert quote.previous_close == 120.0
    assert quote.volume == 345_678
    assert quote.retrieved_at == AS_OF


def test_live_quote_reports_token_required_without_provider_call(monkeypatch):
    monkeypatch.setattr(app_settings, "upstox_access_token", None)
    monkeypatch.setattr(chart_api, "get_active_token", lambda _db: None)

    response = TestClient(app).post("/api/v1/chart-intelligence/quote", json={"symbol": "RELIANCE"})

    assert response.status_code == 200
    assert response.json()["status"] == "TOKEN_REQUIRED"
    assert "token" in response.json()["message"].lower()


def test_chart_intelligence_prefers_fresh_oauth_token_over_manual_token(monkeypatch):
    monkeypatch.setattr(
        chart_api,
        "get_active_token",
        lambda _db: SimpleNamespace(access_token="fresh-oauth-token"),
    )
    monkeypatch.setattr(app_settings, "upstox_access_token", SecretStr("stale-manual-token"))

    source = chart_api._access_token_source(object())

    assert source.get_access_token() == "fresh-oauth-token"


@dataclass
class FakeUpstoxClient:
    batch: UpstoxObservationBatch
    intraday_batch: UpstoxObservationBatch | None = None

    def fetch_historical(self, **kwargs) -> UpstoxObservationBatch:
        return self.batch

    def fetch_intraday(self, **kwargs) -> UpstoxObservationBatch:
        return self.intraday_batch or UpstoxObservationBatch(
            rows=(),
            retrieved_at=self.batch.retrieved_at,
        )


IST = ZoneInfo("Asia/Kolkata")


def _upstox_row(opened_at: datetime, close: str = "100.50") -> tuple:
    return (opened_at.isoformat(), "100.00", "102.00", "99.00", close, 1_000, 0)


def test_upstox_adapter_normalizes_sorts_and_drops_not_yet_closed_candles():
    session_day = date(2026, 8, 31)
    as_of = datetime(2026, 8, 31, 15, 20, tzinfo=IST)
    closed_rows = [
        _upstox_row(datetime.combine(session_day, time(12, 15), tzinfo=IST), "100.50"),
        _upstox_row(datetime.combine(session_day, time(13, 15), tzinfo=IST), "100.60"),
        _upstox_row(datetime.combine(session_day, time(14, 15), tzinfo=IST), "100.70"),
    ]
    future_open = _upstox_row(datetime.combine(session_day, time(15, 15), tzinfo=IST), "100.80")
    batch = UpstoxObservationBatch(
        rows=tuple(reversed((*closed_rows, future_open))),
        retrieved_at=as_of + timedelta(minutes=1),
    )
    adapter = UpstoxChartIntelligenceAdapter(
        FakeUpstoxClient(batch),
        MappingInstrumentKeyResolver({INSTRUMENT.instrument_id: "NSE_EQ|INE002A01018"}),
        session_policy=NON_CAS_POLICY,
    )

    series = adapter.fetch_closed_series(
        MarketDataRequest(
            instrument=INSTRUMENT,
            timeframe=Timeframe.HOURLY,
            as_of=as_of,
            minimum_bars=1,
        )
    )

    assert series.status == SeriesStatus.READY
    assert series.provider == ProviderKind.UPSTOX
    assert len(series.candles) == 3
    assert [candle.closed_at for candle in series.candles] == sorted(
        candle.closed_at for candle in series.candles
    )
    assert series.latest_closed_at == datetime(2026, 8, 31, 15, 15, tzinfo=IST)
    assert "dropped_not_closed_at_as_of:1" in series.quality_flags
    assert any(flag.startswith("session_policy:") for flag in series.quality_flags)


def test_final_hourly_bar_closes_at_nse_session_close_not_one_hour_later():
    session_day = date(2026, 8, 31)
    batch = UpstoxObservationBatch(
        rows=(_upstox_row(datetime.combine(session_day, time(15, 15), tzinfo=IST)),),
        retrieved_at=datetime(2026, 8, 31, 15, 31, tzinfo=IST),
    )
    adapter = UpstoxChartIntelligenceAdapter(
        FakeUpstoxClient(batch),
        MappingInstrumentKeyResolver({INSTRUMENT.instrument_id: "NSE_EQ|INE002A01018"}),
        session_policy=NON_CAS_POLICY,
    )

    series = adapter.fetch_closed_series(
        MarketDataRequest(
            instrument=INSTRUMENT,
            timeframe=Timeframe.HOURLY,
            as_of=datetime(2026, 8, 31, 15, 31, tzinfo=IST),
            minimum_bars=1,
        )
    )

    assert series.latest_closed_at == datetime(2026, 8, 31, 15, 30, tzinfo=IST)


def _daily_upstox_rows(start: date, end: date) -> tuple[tuple, ...]:
    rows = []
    current = start
    index = 0
    while current <= end:
        if current.weekday() < 5:
            close = Decimal("100") + Decimal(index) / Decimal("10")
            rows.append(
                (
                    datetime.combine(current, time(0), tzinfo=IST).isoformat(),
                    str(close - Decimal("0.25")),
                    str(close + Decimal("1")),
                    str(close - Decimal("1")),
                    str(close),
                    10_000 + index,
                    0,
                )
            )
            index += 1
        current += timedelta(days=1)
    return tuple(rows)


def test_upstox_daily_series_excludes_current_not_yet_closed_session():
    as_of = datetime(2026, 9, 4, 14, 0, tzinfo=IST)
    batch = UpstoxObservationBatch(
        rows=_daily_upstox_rows(date(2026, 9, 1), date(2026, 9, 4)),
        retrieved_at=as_of + timedelta(minutes=1),
    )
    adapter = UpstoxChartIntelligenceAdapter(
        FakeUpstoxClient(batch),
        MappingInstrumentKeyResolver({INSTRUMENT.instrument_id: "NSE_EQ|INE002A01018"}),
        session_policy=NON_CAS_POLICY,
    )

    series = adapter.fetch_closed_series(
        MarketDataRequest(
            instrument=INSTRUMENT,
            timeframe=Timeframe.DAILY,
            as_of=as_of,
            minimum_bars=1,
        )
    )

    assert series.status == SeriesStatus.READY
    assert series.adjustment_mode == AdjustmentMode.UNKNOWN
    assert series.candles[-1].trading_date == date(2026, 9, 3)
    assert "dropped_not_closed_at_as_of:1" in series.quality_flags
    assert "upstox_daily_adjustment_unverified" in series.quality_flags


def test_upstox_adapter_merges_current_session_after_market_close():
    as_of = datetime(2026, 9, 4, 16, 0, tzinfo=IST)
    historical = UpstoxObservationBatch(
        rows=_daily_upstox_rows(date(2026, 9, 1), date(2026, 9, 3)),
        retrieved_at=as_of,
    )
    current = UpstoxObservationBatch(
        rows=_daily_upstox_rows(date(2026, 9, 4), date(2026, 9, 4)),
        retrieved_at=as_of + timedelta(seconds=1),
    )
    adapter = UpstoxChartIntelligenceAdapter(
        FakeUpstoxClient(historical, current),
        MappingInstrumentKeyResolver({INSTRUMENT.instrument_id: "NSE_EQ|INE002A01018"}),
        session_policy=NON_CAS_POLICY,
    )

    series = adapter.fetch_closed_series(
        MarketDataRequest(
            instrument=INSTRUMENT,
            timeframe=Timeframe.DAILY,
            as_of=as_of,
            minimum_bars=1,
        )
    )

    assert series.candles[-1].trading_date == date(2026, 9, 4)
    assert series.latest_closed_at == datetime(2026, 9, 4, 15, 30, tzinfo=IST)
    assert "current_session_intraday_merged" in series.quality_flags


def test_upstox_monthly_series_is_derived_from_daily_and_excludes_current_month():
    as_of = datetime(2026, 8, 14, 16, 0, tzinfo=IST)
    batch = UpstoxObservationBatch(
        rows=tuple(reversed(_daily_upstox_rows(date(2026, 5, 1), date(2026, 8, 14)))),
        retrieved_at=as_of + timedelta(minutes=1),
    )
    adapter = UpstoxChartIntelligenceAdapter(
        FakeUpstoxClient(batch),
        MappingInstrumentKeyResolver({INSTRUMENT.instrument_id: "NSE_EQ|INE002A01018"}),
        session_policy=NON_CAS_POLICY,
    )

    series = adapter.fetch_closed_series(
        MarketDataRequest(
            instrument=INSTRUMENT,
            timeframe=Timeframe.MONTHLY,
            as_of=as_of,
            minimum_bars=1,
        )
    )

    assert series.status == SeriesStatus.READY
    assert [candle.timeframe for candle in series.candles] == [Timeframe.MONTHLY] * 3
    assert [candle.trading_date.month for candle in series.candles] == [5, 6, 7]
    assert "derived_from_upstox_daily" in series.quality_flags
    assert "current_period_excluded" in series.quality_flags


def test_upstox_weekly_series_includes_friday_close_when_run_on_sunday():
    as_of = datetime(2026, 9, 6, 10, 0, tzinfo=IST)
    batch = UpstoxObservationBatch(
        rows=tuple(reversed(_daily_upstox_rows(date(2026, 8, 24), date(2026, 9, 4)))),
        retrieved_at=as_of,
    )
    adapter = UpstoxChartIntelligenceAdapter(
        FakeUpstoxClient(batch),
        MappingInstrumentKeyResolver({INSTRUMENT.instrument_id: "NSE_EQ|INE002A01018"}),
        session_policy=NON_CAS_POLICY,
    )

    series = adapter.fetch_closed_series(
        MarketDataRequest(
            instrument=INSTRUMENT,
            timeframe=Timeframe.WEEKLY,
            as_of=as_of,
            minimum_bars=1,
        )
    )

    assert series.status == SeriesStatus.READY
    assert series.candles[-1].trading_date == date(2026, 9, 4)
    assert series.latest_closed_at == datetime(2026, 9, 4, 15, 30, tzinfo=IST)
    assert "current_period_excluded" not in series.quality_flags


def test_upstox_weekly_series_keeps_current_week_unconfirmed_before_friday_close():
    as_of = datetime(2026, 9, 11, 15, 29, tzinfo=IST)
    batch = UpstoxObservationBatch(
        rows=tuple(reversed(_daily_upstox_rows(date(2026, 8, 24), date(2026, 9, 11)))),
        retrieved_at=as_of,
    )
    adapter = UpstoxChartIntelligenceAdapter(
        FakeUpstoxClient(batch),
        MappingInstrumentKeyResolver({INSTRUMENT.instrument_id: "NSE_EQ|INE002A01018"}),
        session_policy=NON_CAS_POLICY,
    )

    series = adapter.fetch_closed_series(
        MarketDataRequest(
            instrument=INSTRUMENT,
            timeframe=Timeframe.WEEKLY,
            as_of=as_of,
            minimum_bars=1,
        )
    )

    assert series.candles[-1].trading_date == date(2026, 9, 4)
    assert "current_period_excluded" in series.quality_flags


def test_upstox_monthly_series_includes_month_after_final_weekday_close():
    as_of = datetime(2026, 5, 31, 10, 0, tzinfo=IST)
    batch = UpstoxObservationBatch(
        rows=tuple(reversed(_daily_upstox_rows(date(2026, 3, 1), date(2026, 5, 29)))),
        retrieved_at=as_of,
    )
    adapter = UpstoxChartIntelligenceAdapter(
        FakeUpstoxClient(batch),
        MappingInstrumentKeyResolver({INSTRUMENT.instrument_id: "NSE_EQ|INE002A01018"}),
        session_policy=NON_CAS_POLICY,
    )

    series = adapter.fetch_closed_series(
        MarketDataRequest(
            instrument=INSTRUMENT,
            timeframe=Timeframe.MONTHLY,
            as_of=as_of,
            minimum_bars=1,
        )
    )

    assert series.candles[-1].trading_date == date(2026, 5, 29)
    assert series.latest_closed_at == datetime(2026, 5, 29, 15, 30, tzinfo=IST)
    assert "current_period_excluded" not in series.quality_flags


def test_report_surfaces_unknown_adjustment_and_quality_lineage_as_warnings():
    original = _frozen_input()
    series = tuple(
        item.model_copy(
            update={
                "adjustment_mode": AdjustmentMode.UNKNOWN,
                "quality_flags": ("fixture_quality_warning",),
            }
        )
        if item.timeframe == Timeframe.DAILY
        else item
        for item in original.series
    )
    report = analyze_frozen_input(original.model_copy(update={"series": series}))

    assert "D: adjustment_mode_unknown" in report.warnings
    assert "D: quality:fixture_quality_warning" in report.warnings


def test_frozen_snapshot_preserves_all_provider_attempts_and_shared_as_of():
    snapshot = assemble_frozen_snapshot(
        DataGateway({}),
        instrument=INSTRUMENT,
        as_of=AS_OF,
    )

    assert snapshot.analysis_input.as_of == AS_OF
    assert [item.timeframe for item in snapshot.analysis_input.series] == list(TIMEFRAME_ORDER)
    assert all(item.status == SeriesStatus.UNAVAILABLE for item in snapshot.analysis_input.series)
    assert [item.timeframe for item in snapshot.acquisitions] == list(TIMEFRAME_ORDER)
    assert len(snapshot.acquisitions[0].attempts) == 4
    assert len(snapshot.acquisitions[-1].attempts) == 3
