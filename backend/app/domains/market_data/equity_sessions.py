"""Effective-dated NSE cash sessions. No provider calls or current-list backfill."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Callable
from functools import lru_cache
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
CAS_START = date(2026, 8, 3)
CAS_REVIEW = date(2026, 12, 7)
POLICY_VERSION = 'nse-cash-sessions-2026-jan16+oct15+oct19.v2'
SOURCE_REFS = (
    'https://www.sebi.gov.in/legal/circulars/jan-2026/introduction-of-closing-auction-session-cas-in-the-equity-cash-segment-and-certain-modifications-in-the-pre-open-auction-session_99122.html',
    'https://www.sebi.gov.in/legal/circulars/oct-2026/review-of-certain-aspects-of-the-closing-auction-session-market-timings-and-settlement-methodology-for-derivatives-contracts_105293.html',
)


@lru_cache(maxsize=4)
def _calendar(year: int):
    from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
    return build_nse_capital_market_calendar(year)


@dataclass(frozen=True)
class Membership:
    eligible: bool | None
    source: str


@dataclass(frozen=True)
class CashSession:
    opens_at: datetime
    continuous_close: datetime
    daily_final_at: datetime
    membership: Membership
    version: str = POLICY_VERSION

    @property
    def flags(self) -> tuple[str, ...]:
        flags = (f'session_policy:{self.version}', f'session_membership_source:{self.membership.source}')
        return flags + (('cas_membership_unknown_conservative_boundary',) if self.membership.eligible is None else ())

    def classify(self, opened_at: datetime) -> str:
        value = opened_at.astimezone(IST)
        if value.date() != self.opens_at.date() or value < self.opens_at:
            return 'OUTSIDE_SESSION'
        if value < self.continuous_close:
            return 'CONTINUOUS'
        if self.membership.eligible is None:
            return 'UNVERIFIED_SESSION'
        if self.membership.eligible and value < self.daily_final_at:
            return 'CLOSING_AUCTION'
        return 'POST_CONTINUOUS'


class EquitySessionPolicy:
    def __init__(self, membership: Callable[[str, date], Membership] | None = None):
        self._membership = membership or (lambda symbol, day: Membership(None, 'unavailable'))

    def resolve(self, symbol: str, day: date, *, instrument_type: str = 'equity') -> CashSession:
        # The exchange-wide calendar owns holidays and special-session timing.
        # Never substitute an ordinary session for a known unverified special day.
        if day.year < 2026:
            # Provider-observed old trading dates; no invented holiday calendar.
            if day.weekday() >= 5:
                raise ValueError('historical_special_session_timing_unverified')
            return CashSession(datetime.combine(day, time(9, 15), IST), datetime.combine(day, time(15, 30), IST), datetime.combine(day, time(15, 30), IST), Membership(False, 'pre_cas_provider_observed_date'))
        calendar = _calendar(day.year)
        if day in calendar.pending_special_session_dates:
            raise ValueError('special_session_timing_unverified')
        session = calendar.session_for(day)
        if session is None:
            raise ValueError('not_an_exchange_session')
        special = session.kind.value == 'SPECIAL'
        if special:
            from app.domains.research_v2.nse_calendar import CM_2026_MUHURAT_DATE
            if day == CM_2026_MUHURAT_DATE and instrument_type == 'equity':
                member = self._membership(symbol, day)
                if member.eligible is False:
                    return CashSession(session.opens_at, session.closes_at, session.closes_at, member)
                return CashSession(session.opens_at, datetime.combine(day, time(15, 15), IST),
                                   datetime.combine(day, time(15, 35), IST), member)
            if day >= CAS_START:
                raise ValueError('special_session_cas_timing_unverified')
            return CashSession(session.opens_at, session.closes_at, session.closes_at, Membership(False, 'verified_special_session'))
        if instrument_type != 'equity':
            # This policy is cash-equity only; no futures/options timing inference.
            return CashSession(session.opens_at, session.closes_at, session.closes_at, Membership(False, 'non_equity_calendar'))
        if day < CAS_START:
            return CashSession(session.opens_at, session.closes_at, session.closes_at, Membership(False, 'pre_cas_regime'))
        member = self._membership(symbol, day)
        continuous = time(15, 30) if day >= CAS_REVIEW or member.eligible is False else time(15, 15)
        final = (time(15, 40) if day >= CAS_REVIEW else time(15, 35)) if member.eligible is not False else time(15, 30)
        return CashSession(session.opens_at, datetime.combine(day, continuous, IST), datetime.combine(day, final, IST), member)

    def calendar(self, symbol: str, base, *, instrument_type: str = 'equity', daily_finality: bool = False):
        """Same policy for developing, confirmed and higher-period boundaries."""
        sessions = []
        pending = set(base.pending_special_session_dates)
        for original in base.sessions:
            try:
                resolved = self.resolve(symbol, original.trading_date, instrument_type=instrument_type)
            except ValueError:
                pending.add(original.trading_date)
                continue
            sessions.append(original.model_copy(update={'closes_at': resolved.daily_final_at if daily_finality else resolved.continuous_close}))
        return base.model_copy(update={'sessions': tuple(sessions), 'pending_special_session_dates': tuple(sorted(pending)), 'schedule_version': f'{base.schedule_version}+{POLICY_VERSION}:{symbol}:{"daily" if daily_finality else "continuous"}', 'source_refs': (*base.source_refs, *SOURCE_REFS)})
