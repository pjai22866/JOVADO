from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.domains.research_v2.calendar import ExchangeCalendar, ExchangeSession
from app.domains.research_v2.contracts import (
    AdjustmentMode,
    DataStatus,
    TIMEFRAME_ORDER,
)
from app.domains.research_v2.corporate_events import (
    AnalysisImpact,
    CorporateEventKind,
    CorporateEventObservation,
    CorporateEventSeries,
    CorporateEventState,
    EventAwarenessState,
    EventWindow,
    OfficialEventSource,
    OfficialFilingReference,
    PriceComparability,
    analyze_corporate_events,
)
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.main import app
from tests.research_v2.helpers import AS_OF, INSTRUMENT, snapshot


IST = ZoneInfo("Asia/Kolkata")


def _snapshot(adjustment: AdjustmentMode = AdjustmentMode.RAW):
    canonical = snapshot({timeframe: [100.0] * 40 for timeframe in TIMEFRAME_ORDER})
    if adjustment == AdjustmentMode.RAW:
        return canonical
    frames = tuple(
        item.model_copy(
            update={
                "source": item.source.model_copy(
                    update={"adjustment_mode": adjustment}
                )
                if item.source is not None
                else None
            }
        )
        for item in canonical.timeframes
    )
    return build_canonical_snapshot(
        instrument=canonical.instrument,
        as_of=canonical.as_of,
        exchange_session_date=canonical.exchange_session_date,
        timeframes=frames,
    )


def _calendar() -> ExchangeCalendar:
    holidays = {date(2026, 9, 14)}
    sessions = []
    cursor = date(2026, 9, 1)
    while cursor <= date(2026, 9, 30):
        if cursor.weekday() < 5 and cursor not in holidays:
            sessions.append(
                ExchangeSession(
                    trading_date=cursor,
                    opens_at=datetime.combine(cursor, time(9, 15), IST),
                    closes_at=datetime.combine(cursor, time(15, 30), IST),
                )
            )
        cursor += timedelta(days=1)
    return ExchangeCalendar(
        schedule_version="test-nse-sep-2026",
        source="official NSE fixture",
        source_refs=("https://www.nseindia.com/resources/exchange-communication-holidays",),
        coverage_start=date(2026, 9, 1),
        coverage_end=date(2026, 9, 30),
        sessions=tuple(sessions),
    )


def _filing(
    event_id: str,
    *,
    source: OfficialEventSource = OfficialEventSource.NSE,
    url: str = "https://www.nseindia.com/companies-listing/corporate-filings-application",
    announced: datetime | None = None,
) -> OfficialFilingReference:
    announcement_at = announced or AS_OF - timedelta(days=10)
    return OfficialFilingReference(
        source=source,
        filing_id=f"filing-{event_id}",
        source_url=url,
        title=f"Official filing for {event_id}",
        announcement_at=announcement_at,
        captured_at=max(AS_OF, announcement_at),
    )


def _event(
    event_id: str,
    kind: CorporateEventKind,
    *,
    state: CorporateEventState = CorporateEventState.SCHEDULED,
    meeting_date: date | None = None,
    ex_date: date | None = None,
    effective_date: date | None = None,
    announced: datetime | None = None,
    ratio: tuple[int, int] | None = None,
    cash: float | None = None,
) -> CorporateEventObservation:
    return CorporateEventObservation(
        event_id=event_id,
        kind=kind,
        state=state,
        filing=_filing(event_id, announced=announced),
        meeting_date=meeting_date,
        ex_date=ex_date,
        effective_date=effective_date,
        ratio_numerator=None if ratio is None else Decimal(ratio[0]),
        ratio_denominator=None if ratio is None else Decimal(ratio[1]),
        cash_amount_per_share=None if cash is None else Decimal(str(cash)),
        currency=None if cash is None else "INR",
    )


def _series(events=(), **updates) -> CorporateEventSeries:
    values = tuple(sorted(events, key=lambda item: (item.filing.announcement_at, item.event_id)))
    payload = dict(
        instrument_id=INSTRUMENT.instrument_id,
        status=DataStatus.READY,
        retrieved_at=AS_OF,
        events=values,
    )
    payload.update(updates)
    return CorporateEventSeries(**payload)


def test_unapproved_news_or_social_domain_is_rejected() -> None:
    with pytest.raises(ValueError, match="not approved"):
        _filing("bad", url="https://example-news.com/story")


def test_official_source_must_match_its_domain() -> None:
    with pytest.raises(ValueError, match="not approved"):
        _filing(
            "mismatch",
            source=OfficialEventSource.SEBI,
            url="https://www.nseindia.com/companies-listing/corporate-filings-application",
        )


def test_empty_official_ledger_means_no_known_event_not_missing_data() -> None:
    report = analyze_corporate_events(_snapshot(), _calendar(), _series())

    assert report.status == DataStatus.READY
    assert report.awareness_state == EventAwarenessState.NO_KNOWN_EVENT
    assert report.events == ()
    assert report.event_context_required is False


def test_results_in_two_sessions_are_upcoming_gap_context() -> None:
    event = _event(
        "results",
        CorporateEventKind.FINANCIAL_RESULTS,
        meeting_date=date(2026, 9, 10),
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), _series((event,)))
    item = report.events[0]

    assert report.awareness_state == EventAwarenessState.EVENT_UPCOMING
    assert report.nearest_upcoming_event_id == "results"
    assert item.sessions_from_as_of == 2
    assert item.event_window == EventWindow.UPCOMING_1_TO_2_SESSIONS
    assert item.impacts == (AnalysisImpact.GAP_RISK_CONTEXT_REQUIRED,)


def test_session_distance_uses_exchange_holiday_not_weekday_guess() -> None:
    event = _event(
        "board",
        CorporateEventKind.BOARD_MEETING,
        meeting_date=date(2026, 9, 15),
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), _series((event,)))

    assert report.events[0].sessions_from_as_of == 4
    assert report.events[0].event_window == EventWindow.UPCOMING_3_TO_5_SESSIONS


def test_event_today_and_recent_event_are_distinct() -> None:
    today = _event(
        "today",
        CorporateEventKind.FINANCIAL_RESULTS,
        meeting_date=AS_OF.date(),
    )
    recent = _event(
        "recent",
        CorporateEventKind.BOARD_MEETING,
        meeting_date=date(2026, 9, 7),
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), _series((recent, today)))

    assert report.awareness_state == EventAwarenessState.EVENT_TODAY
    assert {item.event_window for item in report.events} == {
        EventWindow.TODAY,
        EventWindow.RECENT_1_TO_3_SESSIONS,
    }


def test_unadjusted_historical_split_requires_rebase_and_recalculation() -> None:
    event = _event(
        "split",
        CorporateEventKind.STOCK_SPLIT,
        state=CorporateEventState.EFFECTIVE,
        ex_date=date(2025, 9, 8),
        ratio=(10, 1),
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), _series((event,)))
    item = report.events[0]

    assert item.price_comparability == PriceComparability.REBASE_REQUIRED
    assert AnalysisImpact.PRICE_HISTORY_REBASE_REQUIRED in item.impacts
    assert AnalysisImpact.LEVEL_COMPARABILITY_REVIEW in item.impacts
    assert AnalysisImpact.ATR_RECALCULATION_REQUIRED in item.impacts
    assert AnalysisImpact.SEASONALITY_RECALCULATION_REQUIRED in item.impacts
    assert report.rebase_required is True


def test_declared_split_adjusted_history_does_not_request_rebase() -> None:
    event = _event(
        "split",
        CorporateEventKind.STOCK_SPLIT,
        state=CorporateEventState.EFFECTIVE,
        ex_date=date(2025, 9, 8),
        ratio=(10, 1),
    )
    report = analyze_corporate_events(
        _snapshot(AdjustmentMode.SPLIT_ADJUSTED),
        _calendar(),
        _series((event,)),
    )

    assert report.events[0].price_comparability == PriceComparability.PROVIDER_ADJUSTED_DECLARED
    assert report.rebase_required is False


def test_future_split_is_scheduled_without_rewriting_current_history() -> None:
    event = _event(
        "future-split",
        CorporateEventKind.STOCK_SPLIT,
        ex_date=date(2026, 9, 25),
        ratio=(5, 1),
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), _series((event,)))
    item = report.events[0]

    assert item.price_comparability == PriceComparability.COMPARABLE
    assert item.impacts == (AnalysisImpact.FUTURE_PRICE_REBASE_SCHEDULED,)
    assert report.rebase_required is False
    assert report.awareness_state == EventAwarenessState.EVENT_SCHEDULED_LATER


def test_merger_inside_history_requires_manual_reconciliation() -> None:
    event = _event(
        "demerger",
        CorporateEventKind.MERGER_DEMERGER,
        state=CorporateEventState.EFFECTIVE,
        effective_date=date(2025, 6, 1),
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), _series((event,)))

    assert report.events[0].price_comparability == PriceComparability.MANUAL_RECONCILIATION_REQUIRED
    assert report.rebase_required is True


def test_dividend_is_cash_context_not_price_rebase() -> None:
    event = _event(
        "dividend",
        CorporateEventKind.DIVIDEND,
        ex_date=date(2026, 9, 10),
        cash=12.5,
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), _series((event,)))

    assert report.events[0].price_comparability == PriceComparability.COMPARABLE
    assert report.events[0].impacts == (
        AnalysisImpact.CASH_ADJUSTMENT_CONTEXT_REQUIRED,
    )
    assert report.rebase_required is False


def test_symbol_change_requires_both_identities_and_reconciliation() -> None:
    with pytest.raises(ValueError, match="prior_symbol"):
        CorporateEventObservation(
            event_id="rename",
            kind=CorporateEventKind.SYMBOL_OR_IDENTITY_CHANGE,
            state=CorporateEventState.EFFECTIVE,
            filing=_filing("rename"),
            effective_date=date(2026, 9, 8),
        )

    event = CorporateEventObservation(
        event_id="rename",
        kind=CorporateEventKind.SYMBOL_OR_IDENTITY_CHANGE,
        state=CorporateEventState.EFFECTIVE,
        filing=_filing("rename"),
        effective_date=date(2026, 9, 8),
        prior_symbol="OLDNAME",
        new_symbol="NEWNAME",
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), _series((event,)))
    assert report.events[0].impacts == (
        AnalysisImpact.IDENTITY_RECONCILIATION_REQUIRED,
    )


def test_cancelled_event_does_not_create_active_event_context() -> None:
    event = _event(
        "cancelled-results",
        CorporateEventKind.FINANCIAL_RESULTS,
        state=CorporateEventState.CANCELLED,
        meeting_date=AS_OF.date(),
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), _series((event,)))

    assert report.events[0].event_window == EventWindow.CANCELLED
    assert report.awareness_state == EventAwarenessState.NO_KNOWN_EVENT
    assert report.event_context_required is False


def test_filing_known_only_after_snapshot_is_excluded() -> None:
    event = _event(
        "future-known",
        CorporateEventKind.REGULATORY_ACTION,
        effective_date=AS_OF.date(),
        announced=AS_OF + timedelta(hours=1),
    )
    filing = event.filing.model_copy(update={"captured_at": AS_OF + timedelta(hours=1)})
    event = event.model_copy(update={"filing": filing})
    series = _series((event,), retrieved_at=AS_OF + timedelta(hours=1))
    report = analyze_corporate_events(_snapshot(), _calendar(), series)

    assert report.events == ()
    assert "filings_after_snapshot_as_of_excluded" in report.quality_flags


def test_unavailable_official_ledger_stays_unavailable() -> None:
    series = CorporateEventSeries(
        instrument_id=INSTRUMENT.instrument_id,
        status=DataStatus.UNAVAILABLE,
        retrieved_at=AS_OF,
        reason="official exchange filings unavailable",
    )
    report = analyze_corporate_events(_snapshot(), _calendar(), series)

    assert report.status == DataStatus.UNAVAILABLE
    assert report.awareness_state == EventAwarenessState.DATA_UNAVAILABLE
    assert report.reason == "official exchange filings unavailable"


def test_instrument_and_exchange_identity_are_enforced() -> None:
    wrong = _series().model_copy(update={"instrument_id": "NSE_EQ|OTHER"})
    with pytest.raises(ValueError, match="instrument"):
        analyze_corporate_events(_snapshot(), _calendar(), wrong)

    calendar = _calendar().model_copy(update={"exchange": "BSE"})
    with pytest.raises(ValueError, match="calendar"):
        analyze_corporate_events(_snapshot(), calendar, _series())


def test_api_is_deterministic_and_has_no_score_confidence_or_trade_call() -> None:
    canonical = _snapshot()
    calendar = _calendar()
    event = _event(
        "results",
        CorporateEventKind.FINANCIAL_RESULTS,
        meeting_date=date(2026, 9, 10),
    )
    series = _series((event,))
    first = analyze_corporate_events(canonical, calendar, series)
    assert first == analyze_corporate_events(canonical, calendar, series)

    response = TestClient(app).post(
        "/api/v1/research-v2/corporate-events",
        json={
            "snapshot": canonical.model_dump(mode="json"),
            "exchange_calendar": calendar.model_dump(mode="json"),
            "corporate_events": series.model_dump(mode="json"),
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-corporate-events-1.0.0"
    serialized = str(payload).lower()
    assert "score" not in serialized and "confidence" not in serialized
    assert payload["trade_authorization"] is False
    assert payload["official_source_policy"] == ["NSE", "BSE", "SEBI"]


def test_clean_room_module_has_no_legacy_or_unofficial_news_import() -> None:
    source = (
        Path(__file__).parents[2] / "app/domains/research_v2/corporate_events.py"
    ).read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
    assert "yfinance" not in source
