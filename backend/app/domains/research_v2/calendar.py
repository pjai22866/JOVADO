from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, model_validator

from app.domains.research_v2.contracts import ContractModel, MarketTimeframe, _is_aware


class SessionKind(StrEnum):
    REGULAR = "REGULAR"
    SPECIAL = "SPECIAL"


class ExchangeSession(ContractModel):
    trading_date: date
    opens_at: datetime
    closes_at: datetime
    kind: SessionKind = SessionKind.REGULAR

    @model_validator(mode="after")
    def validate_session(self) -> ExchangeSession:
        if not _is_aware(self.opens_at) or not _is_aware(self.closes_at):
            raise ValueError("session open and close must include a timezone")
        if self.closes_at <= self.opens_at:
            raise ValueError("session close must be after session open")
        return self


class PeriodWindow(ContractModel):
    timeframe: MarketTimeframe
    calendar_start_date: date
    calendar_end_date: date
    start_at: datetime
    end_at: datetime
    sessions: tuple[ExchangeSession, ...]
    pending_special_session_dates: tuple[date, ...] = ()

    @model_validator(mode="after")
    def validate_period(self) -> PeriodWindow:
        if self.timeframe not in {
            MarketTimeframe.DAILY,
            MarketTimeframe.WEEKLY,
            MarketTimeframe.MONTHLY,
        }:
            raise ValueError("session calendar periods support D, W, and M only")
        if not self.sessions:
            raise ValueError("period requires at least one exchange session")
        if self.calendar_end_date < self.calendar_start_date:
            raise ValueError("calendar period end cannot predate its start")
        if any(
            not self.calendar_start_date <= session.trading_date <= self.calendar_end_date
            for session in self.sessions
        ):
            raise ValueError("period session falls outside calendar date boundaries")
        if any(
            not self.calendar_start_date <= pending <= self.calendar_end_date
            for pending in self.pending_special_session_dates
        ):
            raise ValueError("pending special session falls outside calendar date boundaries")
        if self.start_at != self.sessions[0].opens_at:
            raise ValueError("period start must equal the first session open")
        if self.end_at != self.sessions[-1].closes_at:
            raise ValueError("period end must equal the final session close")
        return self


class ExchangeCalendar(ContractModel):
    """Explicit exchange schedule; no weekday or holiday assumptions."""

    exchange: str = Field(default="NSE", min_length=1, max_length=32)
    timezone: str = Field(default="Asia/Kolkata", min_length=1)
    schedule_version: str = Field(min_length=1)
    source: str = Field(min_length=1)
    source_refs: tuple[str, ...] = ()
    coverage_start: date
    coverage_end: date
    sessions: tuple[ExchangeSession, ...]
    pending_special_session_dates: tuple[date, ...] = ()

    @model_validator(mode="after")
    def validate_calendar(self) -> ExchangeCalendar:
        try:
            zone = ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone must be a valid IANA timezone") from exc
        if not self.sessions:
            raise ValueError("calendar requires explicit exchange sessions")
        if self.coverage_end < self.coverage_start:
            raise ValueError("calendar coverage_end cannot predate coverage_start")
        dates = tuple(session.trading_date for session in self.sessions)
        if dates != tuple(sorted(dates)) or len(dates) != len(set(dates)):
            raise ValueError("sessions must be unique and sorted by trading_date")
        for session in self.sessions:
            if not self.coverage_start <= session.trading_date <= self.coverage_end:
                raise ValueError("exchange session falls outside calendar coverage")
            if session.opens_at.astimezone(zone).date() != session.trading_date:
                raise ValueError("session open must fall on trading_date in market timezone")
            if session.closes_at.astimezone(zone).date() != session.trading_date:
                raise ValueError("session close must fall on trading_date in market timezone")
        if tuple(sorted(self.pending_special_session_dates)) != self.pending_special_session_dates:
            raise ValueError("pending special-session dates must be sorted")
        if len(set(self.pending_special_session_dates)) != len(self.pending_special_session_dates):
            raise ValueError("pending special-session dates must be unique")
        if any(
            not self.coverage_start <= pending <= self.coverage_end
            for pending in self.pending_special_session_dates
        ):
            raise ValueError("pending special-session date falls outside calendar coverage")
        if set(dates).intersection(self.pending_special_session_dates):
            raise ValueError("a finalized session cannot also remain pending")
        return self

    def _require_coverage(self, start: date, end: date) -> None:
        if self.coverage_start > start or self.coverage_end < end:
            raise ValueError(
                f"calendar coverage {self.coverage_start}..{self.coverage_end} "
                f"does not contain required period {start}..{end}"
            )

    def period_window(self, timeframe: MarketTimeframe, anchor_date: date) -> PeriodWindow:
        if timeframe == MarketTimeframe.DAILY:
            period_start = period_end = anchor_date
            matching = tuple(s for s in self.sessions if s.trading_date == anchor_date)
        elif timeframe == MarketTimeframe.WEEKLY:
            period_start = anchor_date - timedelta(days=anchor_date.weekday())
            period_end = period_start + timedelta(days=6)
            matching = tuple(
                s for s in self.sessions if period_start <= s.trading_date <= period_end
            )
        elif timeframe == MarketTimeframe.MONTHLY:
            period_start = anchor_date.replace(day=1)
            period_end = anchor_date.replace(day=monthrange(anchor_date.year, anchor_date.month)[1])
            matching = tuple(
                s
                for s in self.sessions
                if period_start <= s.trading_date <= period_end
            )
        else:
            raise ValueError("period_window supports D, W, and M only")
        self._require_coverage(period_start, period_end)
        if not matching:
            raise ValueError(f"calendar has no {timeframe} sessions for {anchor_date}")
        return PeriodWindow(
            timeframe=timeframe,
            calendar_start_date=period_start,
            calendar_end_date=period_end,
            start_at=matching[0].opens_at,
            end_at=matching[-1].closes_at,
            sessions=matching,
            pending_special_session_dates=tuple(
                pending
                for pending in self.pending_special_session_dates
                if period_start <= pending <= period_end
            ),
        )

    def session_for(self, trading_date: date) -> ExchangeSession | None:
        return next(
            (session for session in self.sessions if session.trading_date == trading_date),
            None,
        )

    def is_open_at(self, observed_at: datetime) -> bool:
        if not _is_aware(observed_at):
            raise ValueError("observed_at must include a timezone")
        local_date = observed_at.astimezone(ZoneInfo(self.timezone)).date()
        session = self.session_for(local_date)
        return bool(session and session.opens_at <= observed_at <= session.closes_at)

    def completion_ratio(self, period: PeriodWindow, observed_at: datetime) -> Decimal:
        if not _is_aware(observed_at):
            raise ValueError("observed_at must include a timezone")
        total_seconds = sum(
            Decimal(str((session.closes_at - session.opens_at).total_seconds()))
            for session in period.sessions
        )
        elapsed_seconds = Decimal("0")
        for session in period.sessions:
            if observed_at <= session.opens_at:
                continue
            elapsed_end = min(observed_at, session.closes_at)
            elapsed_seconds += Decimal(str((elapsed_end - session.opens_at).total_seconds()))
        if total_seconds == 0:
            return Decimal("0")
        ratio = min(Decimal("1"), max(Decimal("0"), elapsed_seconds / total_seconds))
        return ratio.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)

    @staticmethod
    def sessions_elapsed(period: PeriodWindow, observed_at: datetime) -> int:
        if not _is_aware(observed_at):
            raise ValueError("observed_at must include a timezone")
        return sum(session.opens_at <= observed_at for session in period.sessions)
