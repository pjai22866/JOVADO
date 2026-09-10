from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from typing import Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from app.domains.research_v2.calendar import ExchangeCalendar
from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CanonicalMarketSnapshot,
    ContractModel,
    DataStatus,
    _is_aware,
)
from app.domains.research_v2.versions import CORPORATE_EVENT_ENGINE_VERSION


class OfficialEventSource(StrEnum):
    NSE = "NSE"
    BSE = "BSE"
    SEBI = "SEBI"


OFFICIAL_SOURCE_HOSTS: dict[OfficialEventSource, frozenset[str]] = {
    OfficialEventSource.NSE: frozenset(
        {
            "nseindia.com",
            "www.nseindia.com",
            "nsearchives.nseindia.com",
            "archives.nseindia.com",
        }
    ),
    OfficialEventSource.BSE: frozenset(
        {"bseindia.com", "www.bseindia.com", "api.bseindia.com"}
    ),
    OfficialEventSource.SEBI: frozenset({"sebi.gov.in", "www.sebi.gov.in"}),
}


class CorporateEventKind(StrEnum):
    FINANCIAL_RESULTS = "FINANCIAL_RESULTS"
    BOARD_MEETING = "BOARD_MEETING"
    DIVIDEND = "DIVIDEND"
    STOCK_SPLIT = "STOCK_SPLIT"
    BONUS_ISSUE = "BONUS_ISSUE"
    SHARE_CONSOLIDATION = "SHARE_CONSOLIDATION"
    RIGHTS_ISSUE = "RIGHTS_ISSUE"
    BUYBACK = "BUYBACK"
    FUNDRAISING = "FUNDRAISING"
    MERGER_DEMERGER = "MERGER_DEMERGER"
    SYMBOL_OR_IDENTITY_CHANGE = "SYMBOL_OR_IDENTITY_CHANGE"
    SUSPENSION_OR_RELISTING = "SUSPENSION_OR_RELISTING"
    DELISTING = "DELISTING"
    REGULATORY_ACTION = "REGULATORY_ACTION"
    DEFAULT_OR_INSOLVENCY = "DEFAULT_OR_INSOLVENCY"
    MANAGEMENT_CHANGE = "MANAGEMENT_CHANGE"
    OTHER_MATERIAL_DISCLOSURE = "OTHER_MATERIAL_DISCLOSURE"


class CorporateEventState(StrEnum):
    ANNOUNCED = "ANNOUNCED"
    SCHEDULED = "SCHEDULED"
    EFFECTIVE = "EFFECTIVE"
    CANCELLED = "CANCELLED"


class EventImpactKind(StrEnum):
    PRICE_REBASE = "PRICE_REBASE"
    CASH_DISTRIBUTION = "CASH_DISTRIBUTION"
    SCHEDULED_VOLATILITY = "SCHEDULED_VOLATILITY"
    CAPITAL_STRUCTURE = "CAPITAL_STRUCTURE"
    IDENTITY_OR_LISTING = "IDENTITY_OR_LISTING"
    MATERIAL_INFORMATION = "MATERIAL_INFORMATION"


class EventWindow(StrEnum):
    TODAY = "TODAY"
    UPCOMING_1_TO_2_SESSIONS = "UPCOMING_1_TO_2_SESSIONS"
    UPCOMING_3_TO_5_SESSIONS = "UPCOMING_3_TO_5_SESSIONS"
    FUTURE = "FUTURE"
    RECENT_1_TO_3_SESSIONS = "RECENT_1_TO_3_SESSIONS"
    HISTORICAL = "HISTORICAL"
    DATE_UNKNOWN = "DATE_UNKNOWN"
    CANCELLED = "CANCELLED"


class EventAwarenessState(StrEnum):
    EVENT_TODAY = "EVENT_TODAY"
    EVENT_UPCOMING = "EVENT_UPCOMING"
    POST_EVENT_REVIEW = "POST_EVENT_REVIEW"
    EVENT_SCHEDULED_LATER = "EVENT_SCHEDULED_LATER"
    NO_KNOWN_EVENT = "NO_KNOWN_EVENT"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"


class PriceComparability(StrEnum):
    COMPARABLE = "COMPARABLE"
    PROVIDER_ADJUSTED_DECLARED = "PROVIDER_ADJUSTED_DECLARED"
    REBASE_REQUIRED = "REBASE_REQUIRED"
    MANUAL_RECONCILIATION_REQUIRED = "MANUAL_RECONCILIATION_REQUIRED"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    DATE_UNKNOWN = "DATE_UNKNOWN"


class AnalysisImpact(StrEnum):
    PRICE_HISTORY_REBASE_REQUIRED = "PRICE_HISTORY_REBASE_REQUIRED"
    LEVEL_COMPARABILITY_REVIEW = "LEVEL_COMPARABILITY_REVIEW"
    ATR_RECALCULATION_REQUIRED = "ATR_RECALCULATION_REQUIRED"
    SEASONALITY_RECALCULATION_REQUIRED = "SEASONALITY_RECALCULATION_REQUIRED"
    FUTURE_PRICE_REBASE_SCHEDULED = "FUTURE_PRICE_REBASE_SCHEDULED"
    CASH_ADJUSTMENT_CONTEXT_REQUIRED = "CASH_ADJUSTMENT_CONTEXT_REQUIRED"
    GAP_RISK_CONTEXT_REQUIRED = "GAP_RISK_CONTEXT_REQUIRED"
    CAPITAL_STRUCTURE_CONTEXT_REQUIRED = "CAPITAL_STRUCTURE_CONTEXT_REQUIRED"
    IDENTITY_RECONCILIATION_REQUIRED = "IDENTITY_RECONCILIATION_REQUIRED"
    TRADING_AVAILABILITY_CONTEXT_REQUIRED = "TRADING_AVAILABILITY_CONTEXT_REQUIRED"
    MATERIAL_DISCLOSURE_REVIEW = "MATERIAL_DISCLOSURE_REVIEW"


class CorporateEventConfig(ContractModel):
    urgent_upcoming_sessions: int = Field(default=2, ge=1, le=10)
    upcoming_sessions: int = Field(default=5, ge=2, le=20)
    recent_review_sessions: int = Field(default=3, ge=1, le=10)

    @model_validator(mode="after")
    def validate_windows(self) -> CorporateEventConfig:
        if self.urgent_upcoming_sessions >= self.upcoming_sessions:
            raise ValueError("urgent upcoming window must be shorter than upcoming window")
        return self


DEFAULT_CORPORATE_EVENT_CONFIG = CorporateEventConfig()


class OfficialFilingReference(ContractModel):
    source: OfficialEventSource
    filing_id: str = Field(min_length=1, max_length=256)
    source_url: str = Field(min_length=1, max_length=2048)
    title: str = Field(min_length=1, max_length=1000)
    announcement_at: datetime
    captured_at: datetime

    @field_validator("source_url")
    @classmethod
    def require_official_https_url(cls, value: str, info) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("official filing URL must use HTTPS")
        source = info.data.get("source")
        if source is not None and parsed.hostname.lower() not in OFFICIAL_SOURCE_HOSTS[source]:
            raise ValueError(f"source URL host is not approved for {source}")
        return value

    @model_validator(mode="after")
    def validate_times(self) -> OfficialFilingReference:
        if not _is_aware(self.announcement_at) or not _is_aware(self.captured_at):
            raise ValueError("filing timestamps must include a timezone")
        if self.captured_at < self.announcement_at:
            raise ValueError("captured_at cannot predate announcement_at")
        return self


class CorporateEventObservation(ContractModel):
    event_id: str = Field(min_length=1, max_length=256)
    kind: CorporateEventKind
    state: CorporateEventState
    filing: OfficialFilingReference
    meeting_date: date | None = None
    ex_date: date | None = None
    record_date: date | None = None
    effective_date: date | None = None
    ratio_numerator: Decimal | None = Field(default=None, gt=0)
    ratio_denominator: Decimal | None = Field(default=None, gt=0)
    cash_amount_per_share: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    prior_symbol: str | None = Field(default=None, max_length=128)
    new_symbol: str | None = Field(default=None, max_length=128)
    notes: tuple[str, ...] = ()

    @field_validator("currency", "prior_symbol", "new_symbol")
    @classmethod
    def normalize_uppercase(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else value

    @model_validator(mode="after")
    def validate_terms(self) -> CorporateEventObservation:
        if (self.ratio_numerator is None) != (self.ratio_denominator is None):
            raise ValueError("corporate-action ratio requires numerator and denominator")
        if self.cash_amount_per_share is not None and self.currency is None:
            raise ValueError("cash amount requires currency")
        if self.kind == CorporateEventKind.SYMBOL_OR_IDENTITY_CHANGE:
            if self.prior_symbol is None or self.new_symbol is None:
                raise ValueError("symbol change requires prior_symbol and new_symbol")
            if self.prior_symbol == self.new_symbol:
                raise ValueError("prior and new symbols must differ")
        return self


class CorporateEventSeries(ContractModel):
    instrument_id: str = Field(min_length=1, max_length=256)
    status: DataStatus
    retrieved_at: datetime
    events: tuple[CorporateEventObservation, ...] = ()
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None

    @model_validator(mode="after")
    def validate_series(self) -> CorporateEventSeries:
        if not _is_aware(self.retrieved_at):
            raise ValueError("retrieved_at must include a timezone")
        identifiers = tuple(item.event_id for item in self.events)
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("corporate event IDs must be unique")
        order = tuple((item.filing.announcement_at, item.event_id) for item in self.events)
        if order != tuple(sorted(order)):
            raise ValueError("corporate events must be sorted by announcement time and event ID")
        if self.status == DataStatus.READY:
            if self.reason is not None:
                raise ValueError("READY corporate event data cannot carry a reason")
        elif self.reason is None:
            raise ValueError("non-READY corporate event data requires a reason")
        return self


class CorporateEventRequest(ContractModel):
    snapshot: CanonicalMarketSnapshot
    exchange_calendar: ExchangeCalendar
    corporate_events: CorporateEventSeries


class AdjustmentAudit(ContractModel):
    declared_modes: tuple[AdjustmentMode, ...]
    mixed_modes: bool
    all_price_rebase_adjusted: bool
    quality_flags: tuple[str, ...] = ()


class CorporateEventAssessment(ContractModel):
    event_id: str
    kind: CorporateEventKind
    state: CorporateEventState
    impact_kind: EventImpactKind
    title: str
    source: OfficialEventSource
    source_url: str
    announcement_at: datetime
    relevant_date: date | None = None
    event_window: EventWindow
    sessions_from_as_of: int | None = None
    price_comparability: PriceComparability
    impacts: tuple[AnalysisImpact, ...] = ()
    terms_complete: bool
    evidence: tuple[str, ...] = ()
    decision_eligible: Literal[False] = False


class CorporateEventReport(ContractModel):
    report_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = CORPORATE_EVENT_ENGINE_VERSION
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    instrument_id: str = Field(min_length=1, max_length=256)
    symbol: str = Field(min_length=1, max_length=128)
    as_of: datetime
    status: DataStatus
    awareness_state: EventAwarenessState
    official_source_policy: tuple[OfficialEventSource, ...] = (
        OfficialEventSource.NSE,
        OfficialEventSource.BSE,
        OfficialEventSource.SEBI,
    )
    adjustment_audit: AdjustmentAudit
    nearest_upcoming_event_id: str | None = None
    events: tuple[CorporateEventAssessment, ...] = ()
    rebase_required: bool = False
    event_context_required: bool = False
    quality_flags: tuple[str, ...] = ()
    reason: str | None = None
    trade_authorization: Literal[False] = False


def _impact_kind(kind: CorporateEventKind) -> EventImpactKind:
    if kind in {
        CorporateEventKind.STOCK_SPLIT,
        CorporateEventKind.BONUS_ISSUE,
        CorporateEventKind.SHARE_CONSOLIDATION,
        CorporateEventKind.MERGER_DEMERGER,
    }:
        return EventImpactKind.PRICE_REBASE
    if kind == CorporateEventKind.DIVIDEND:
        return EventImpactKind.CASH_DISTRIBUTION
    if kind in {CorporateEventKind.FINANCIAL_RESULTS, CorporateEventKind.BOARD_MEETING}:
        return EventImpactKind.SCHEDULED_VOLATILITY
    if kind in {
        CorporateEventKind.RIGHTS_ISSUE,
        CorporateEventKind.BUYBACK,
        CorporateEventKind.FUNDRAISING,
    }:
        return EventImpactKind.CAPITAL_STRUCTURE
    if kind in {
        CorporateEventKind.SYMBOL_OR_IDENTITY_CHANGE,
        CorporateEventKind.SUSPENSION_OR_RELISTING,
        CorporateEventKind.DELISTING,
    }:
        return EventImpactKind.IDENTITY_OR_LISTING
    return EventImpactKind.MATERIAL_INFORMATION


def _relevant_date(event: CorporateEventObservation) -> date | None:
    if event.kind in {CorporateEventKind.FINANCIAL_RESULTS, CorporateEventKind.BOARD_MEETING}:
        return event.meeting_date or event.effective_date
    if event.kind in {
        CorporateEventKind.DIVIDEND,
        CorporateEventKind.STOCK_SPLIT,
        CorporateEventKind.BONUS_ISSUE,
        CorporateEventKind.SHARE_CONSOLIDATION,
        CorporateEventKind.RIGHTS_ISSUE,
        CorporateEventKind.BUYBACK,
    }:
        return event.ex_date or event.effective_date or event.record_date
    return event.effective_date or event.meeting_date or event.ex_date or event.record_date or event.filing.announcement_at.date()


def _sessions_between(calendar: ExchangeCalendar, anchor: date, event_date: date) -> int | None:
    if not (
        calendar.coverage_start <= anchor <= calendar.coverage_end
        and calendar.coverage_start <= event_date <= calendar.coverage_end
    ):
        return None
    if event_date == anchor:
        return 0
    if event_date > anchor:
        return sum(anchor < item.trading_date <= event_date for item in calendar.sessions)
    return -sum(event_date <= item.trading_date < anchor for item in calendar.sessions)


def _window(
    state: CorporateEventState,
    sessions: int | None,
    event_date: date | None,
    as_of_date: date,
    config: CorporateEventConfig,
) -> EventWindow:
    if state == CorporateEventState.CANCELLED:
        return EventWindow.CANCELLED
    if event_date is None or sessions is None:
        return EventWindow.DATE_UNKNOWN
    if event_date == as_of_date:
        return EventWindow.TODAY
    if sessions > 0:
        if sessions <= config.urgent_upcoming_sessions:
            return EventWindow.UPCOMING_1_TO_2_SESSIONS
        if sessions <= config.upcoming_sessions:
            return EventWindow.UPCOMING_3_TO_5_SESSIONS
        return EventWindow.FUTURE
    if abs(sessions) <= config.recent_review_sessions:
        return EventWindow.RECENT_1_TO_3_SESSIONS
    return EventWindow.HISTORICAL


def _adjustment_audit(snapshot: CanonicalMarketSnapshot) -> AdjustmentAudit:
    modes = tuple(
        dict.fromkeys(
            frame.source.adjustment_mode
            for frame in snapshot.timeframes
            if frame.source is not None
        )
    )
    mixed = len(modes) > 1
    adjusted = bool(modes) and not mixed and modes[0] in {
        AdjustmentMode.SPLIT_ADJUSTED,
        AdjustmentMode.TOTAL_RETURN,
    }
    flags = []
    if mixed:
        flags.append("mixed_adjustment_modes_across_timeframes")
    if not modes or AdjustmentMode.UNKNOWN in modes:
        flags.append("price_adjustment_mode_unknown")
    return AdjustmentAudit(
        declared_modes=modes,
        mixed_modes=mixed,
        all_price_rebase_adjusted=adjusted,
        quality_flags=tuple(flags),
    )


def _terms_complete(event: CorporateEventObservation) -> bool:
    if event.kind in {
        CorporateEventKind.STOCK_SPLIT,
        CorporateEventKind.BONUS_ISSUE,
        CorporateEventKind.SHARE_CONSOLIDATION,
        CorporateEventKind.RIGHTS_ISSUE,
    }:
        return event.ratio_numerator is not None
    if event.kind == CorporateEventKind.DIVIDEND:
        return event.cash_amount_per_share is not None
    return True


def _assessment(
    event: CorporateEventObservation,
    snapshot: CanonicalMarketSnapshot,
    calendar: ExchangeCalendar,
    adjustment: AdjustmentAudit,
    history_start: date | None,
    config: CorporateEventConfig,
) -> CorporateEventAssessment:
    event_date = _relevant_date(event)
    as_of_date = snapshot.as_of.astimezone(ZoneInfo(snapshot.market_timezone)).date()
    sessions = None if event_date is None else _sessions_between(calendar, as_of_date, event_date)
    window = _window(event.state, sessions, event_date, as_of_date, config)
    impact_kind = _impact_kind(event.kind)
    impacts: list[AnalysisImpact] = []
    evidence = [
        f"official source={event.filing.source}",
        f"filing={event.filing.filing_id}",
    ]
    if sessions is not None:
        evidence.append(f"sessions_from_as_of={sessions}")
    if not _terms_complete(event):
        evidence.append("structured corporate-action terms are incomplete")

    comparability = PriceComparability.NOT_APPLICABLE
    is_cancelled = event.state == CorporateEventState.CANCELLED
    within_history = (
        event_date is not None
        and history_start is not None
        and history_start <= event_date <= as_of_date
    )
    if not is_cancelled and impact_kind == EventImpactKind.PRICE_REBASE:
        if event_date is None:
            comparability = PriceComparability.DATE_UNKNOWN
        elif event.kind == CorporateEventKind.MERGER_DEMERGER and within_history:
            comparability = PriceComparability.MANUAL_RECONCILIATION_REQUIRED
            impacts.extend(
                (
                    AnalysisImpact.PRICE_HISTORY_REBASE_REQUIRED,
                    AnalysisImpact.LEVEL_COMPARABILITY_REVIEW,
                    AnalysisImpact.SEASONALITY_RECALCULATION_REQUIRED,
                )
            )
        elif event_date > as_of_date:
            comparability = PriceComparability.COMPARABLE
            impacts.append(AnalysisImpact.FUTURE_PRICE_REBASE_SCHEDULED)
        elif within_history and adjustment.all_price_rebase_adjusted:
            comparability = PriceComparability.PROVIDER_ADJUSTED_DECLARED
        elif within_history:
            comparability = PriceComparability.REBASE_REQUIRED
            impacts.extend(
                (
                    AnalysisImpact.PRICE_HISTORY_REBASE_REQUIRED,
                    AnalysisImpact.LEVEL_COMPARABILITY_REVIEW,
                    AnalysisImpact.ATR_RECALCULATION_REQUIRED,
                    AnalysisImpact.SEASONALITY_RECALCULATION_REQUIRED,
                )
            )
        else:
            comparability = PriceComparability.COMPARABLE
    elif not is_cancelled and impact_kind == EventImpactKind.CASH_DISTRIBUTION:
        comparability = PriceComparability.COMPARABLE
        impacts.append(AnalysisImpact.CASH_ADJUSTMENT_CONTEXT_REQUIRED)
    elif not is_cancelled and impact_kind == EventImpactKind.SCHEDULED_VOLATILITY:
        impacts.append(AnalysisImpact.GAP_RISK_CONTEXT_REQUIRED)
    elif not is_cancelled and impact_kind == EventImpactKind.CAPITAL_STRUCTURE:
        impacts.extend(
            (
                AnalysisImpact.CAPITAL_STRUCTURE_CONTEXT_REQUIRED,
                AnalysisImpact.GAP_RISK_CONTEXT_REQUIRED,
            )
        )
    elif not is_cancelled and impact_kind == EventImpactKind.IDENTITY_OR_LISTING:
        if event.kind == CorporateEventKind.SYMBOL_OR_IDENTITY_CHANGE:
            impacts.append(AnalysisImpact.IDENTITY_RECONCILIATION_REQUIRED)
        else:
            impacts.append(AnalysisImpact.TRADING_AVAILABILITY_CONTEXT_REQUIRED)
    elif not is_cancelled:
        impacts.append(AnalysisImpact.MATERIAL_DISCLOSURE_REVIEW)

    return CorporateEventAssessment(
        event_id=event.event_id,
        kind=event.kind,
        state=event.state,
        impact_kind=impact_kind,
        title=event.filing.title,
        source=event.filing.source,
        source_url=event.filing.source_url,
        announcement_at=event.filing.announcement_at,
        relevant_date=event_date,
        event_window=window,
        sessions_from_as_of=sessions,
        price_comparability=comparability,
        impacts=tuple(dict.fromkeys(impacts)),
        terms_complete=_terms_complete(event),
        evidence=tuple(evidence),
    )


def _awareness(assessments: tuple[CorporateEventAssessment, ...]) -> EventAwarenessState:
    active = [item for item in assessments if item.event_window != EventWindow.CANCELLED]
    if any(item.event_window == EventWindow.TODAY for item in active):
        return EventAwarenessState.EVENT_TODAY
    if any(
        item.event_window
        in {EventWindow.UPCOMING_1_TO_2_SESSIONS, EventWindow.UPCOMING_3_TO_5_SESSIONS}
        for item in active
    ):
        return EventAwarenessState.EVENT_UPCOMING
    if any(item.event_window == EventWindow.RECENT_1_TO_3_SESSIONS for item in active):
        return EventAwarenessState.POST_EVENT_REVIEW
    if any(item.event_window == EventWindow.FUTURE for item in active):
        return EventAwarenessState.EVENT_SCHEDULED_LATER
    return EventAwarenessState.NO_KNOWN_EVENT


def analyze_corporate_events(
    snapshot: CanonicalMarketSnapshot,
    exchange_calendar: ExchangeCalendar,
    corporate_events: CorporateEventSeries,
    config: CorporateEventConfig = DEFAULT_CORPORATE_EVENT_CONFIG,
) -> CorporateEventReport:
    if corporate_events.instrument_id != snapshot.instrument.instrument_id:
        raise ValueError("corporate events must match the canonical snapshot instrument")
    if exchange_calendar.exchange != snapshot.instrument.exchange:
        raise ValueError("exchange calendar must match the snapshot instrument exchange")
    if exchange_calendar.timezone != snapshot.market_timezone:
        raise ValueError("exchange calendar timezone must match snapshot market timezone")
    adjustment = _adjustment_audit(snapshot)
    report_id = sha256(
        f"{CORPORATE_EVENT_ENGINE_VERSION}:{snapshot.snapshot_id}:"
        f"{exchange_calendar.schedule_version}:{corporate_events.model_dump_json()}:"
        f"{config.model_dump_json()}".encode("utf-8")
    ).hexdigest()
    base = dict(
        report_id=report_id,
        snapshot_id=snapshot.snapshot_id,
        instrument_id=snapshot.instrument.instrument_id,
        symbol=snapshot.instrument.trading_symbol,
        as_of=snapshot.as_of,
        adjustment_audit=adjustment,
    )
    if corporate_events.status != DataStatus.READY:
        return CorporateEventReport(
            **base,
            status=corporate_events.status,
            awareness_state=EventAwarenessState.DATA_UNAVAILABLE,
            quality_flags=tuple(
                dict.fromkeys((*corporate_events.quality_flags, *adjustment.quality_flags))
            ),
            reason=corporate_events.reason,
        )
    history_dates = [
        candle.trading_date
        for frame in snapshot.timeframes
        for candle in frame.confirmed_candles
    ]
    history_start = min(history_dates) if history_dates else None
    visible_events = tuple(
        event
        for event in corporate_events.events
        if event.filing.announcement_at <= snapshot.as_of
    )
    assessments = tuple(
        _assessment(event, snapshot, exchange_calendar, adjustment, history_start, config)
        for event in visible_events
    )
    future = [
        item
        for item in assessments
        if item.sessions_from_as_of is not None
        and item.sessions_from_as_of >= 0
        and item.event_window != EventWindow.CANCELLED
    ]
    nearest = min(future, key=lambda item: (item.sessions_from_as_of or 0, item.event_id), default=None)
    flags = list(corporate_events.quality_flags)
    flags.extend(adjustment.quality_flags)
    if len(visible_events) != len(corporate_events.events):
        flags.append("filings_after_snapshot_as_of_excluded")
    if any(item.event_window == EventWindow.DATE_UNKNOWN for item in assessments):
        flags.append("event_date_or_calendar_coverage_unavailable")
    rebase_required = any(
        item.price_comparability
        in {
            PriceComparability.REBASE_REQUIRED,
            PriceComparability.MANUAL_RECONCILIATION_REQUIRED,
        }
        for item in assessments
    )
    event_context_required = any(
        item.event_window
        in {
            EventWindow.TODAY,
            EventWindow.UPCOMING_1_TO_2_SESSIONS,
            EventWindow.UPCOMING_3_TO_5_SESSIONS,
            EventWindow.RECENT_1_TO_3_SESSIONS,
        }
        and item.event_window != EventWindow.CANCELLED
        for item in assessments
    )
    return CorporateEventReport(
        **base,
        status=DataStatus.READY,
        awareness_state=_awareness(assessments),
        nearest_upcoming_event_id=None if nearest is None else nearest.event_id,
        events=assessments,
        rebase_required=rebase_required,
        event_context_required=event_context_required,
        quality_flags=tuple(dict.fromkeys(flags)),
    )
