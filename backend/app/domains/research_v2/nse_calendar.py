from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import Field

from app.domains.research_v2.calendar import ExchangeCalendar, ExchangeSession, SessionKind
from app.domains.research_v2.contracts import ContractModel

IST = ZoneInfo("Asia/Kolkata")
REGULAR_OPEN = time(9, 15)
REGULAR_CLOSE = time(15, 30)

CM_2026_HOLIDAY_CIRCULAR = "https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf"
CM_2026_ELECTION_ADDENDUM = "https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf"
CM_2026_BUDGET_SESSION = "https://nsearchives.nseindia.com/content/circulars/CMTR72349.pdf"
CM_2026_MUHURAT_DATE = date(2026, 11, 8)
CM_2026_MUHURAT = "https://nsearchives.nseindia.com/content/circulars/CMTR76941.pdf"
NSE_HOLIDAY_PAGE = "https://www.nseindia.com/resources/exchange-communication-holidays"


class CalendarHoliday(ContractModel):
    trading_date: date
    description: str = Field(min_length=1)
    source_ref: str = Field(min_length=1)


class SpecialSessionNotice(ContractModel):
    trading_date: date
    description: str = Field(min_length=1)
    source_ref: str = Field(min_length=1)
    opens_at: time | None = None
    closes_at: time | None = None


class NseCalendarManifest(ContractModel):
    exchange: str = "NSE"
    segment: str = "CAPITAL_MARKET"
    year: int
    schedule_version: str
    verified_on: date
    holidays: tuple[CalendarHoliday, ...]
    special_sessions: tuple[SpecialSessionNotice, ...]
    pending_special_sessions: tuple[SpecialSessionNotice, ...] = ()
    source_refs: tuple[str, ...]


_BASE_2026 = (
    (date(2026, 1, 26), "Republic Day"),
    (date(2026, 3, 3), "Holi"),
    (date(2026, 3, 26), "Shri Ram Navami"),
    (date(2026, 3, 31), "Shri Mahavir Jayanti"),
    (date(2026, 4, 3), "Good Friday"),
    (date(2026, 4, 14), "Dr. Babasaheb Ambedkar Jayanti"),
    (date(2026, 5, 1), "Maharashtra Day"),
    (date(2026, 5, 28), "Bakri Id"),
    (date(2026, 6, 26), "Muharram"),
    (date(2026, 9, 14), "Ganesh Chaturthi"),
    (date(2026, 10, 2), "Mahatma Gandhi Jayanti"),
    (date(2026, 10, 20), "Dussehra"),
    (date(2026, 11, 10), "Diwali-Balipratipada"),
    (date(2026, 11, 24), "Prakash Gurpurb Sri Guru Nanak Dev"),
    (date(2026, 12, 25), "Christmas"),
)


_ELECTION_HOLIDAY_2026 = CalendarHoliday(
    trading_date=date(2026, 1, 15),
    description="Municipal Corporation Election in Maharashtra",
    source_ref=CM_2026_ELECTION_ADDENDUM,
)


NSE_CM_2026 = NseCalendarManifest(
    year=2026,
    schedule_version="NSE-CM-2026-CMTR71775+72260+72349+76941@2026-11-07",
    verified_on=date(2026, 11, 7),
    holidays=tuple(
        sorted(
            (
                *(
                    CalendarHoliday(
                        trading_date=holiday_date,
                        description=description,
                        source_ref=CM_2026_HOLIDAY_CIRCULAR,
                    )
                    for holiday_date, description in _BASE_2026
                ),
                _ELECTION_HOLIDAY_2026,
            ),
            key=lambda holiday: holiday.trading_date,
        )
    ),
    special_sessions=(
        SpecialSessionNotice(
            trading_date=date(2026, 2, 1),
            description="Union Budget live trading session",
            source_ref=CM_2026_BUDGET_SESSION,
            opens_at=REGULAR_OPEN,
            closes_at=REGULAR_CLOSE,
        ),
        SpecialSessionNotice(
            trading_date=CM_2026_MUHURAT_DATE,
            description="Diwali Muhurat trading, exchange-wide continuous envelope",
            source_ref=CM_2026_MUHURAT,
            opens_at=time(14, 20),
            closes_at=time(15, 30),
        ),
    ),
    source_refs=(
        CM_2026_HOLIDAY_CIRCULAR,
        CM_2026_ELECTION_ADDENDUM,
        CM_2026_BUDGET_SESSION,
        CM_2026_MUHURAT,
        NSE_HOLIDAY_PAGE,
    ),
)


def nse_capital_market_manifest(year: int) -> NseCalendarManifest:
    if year != 2026:
        raise ValueError(f"verified NSE Capital Market calendar is unavailable for {year}")
    return NSE_CM_2026


def build_nse_capital_market_calendar(year: int) -> ExchangeCalendar:
    """Build explicit NSE equity sessions from versioned official notices.

    Weekday generation is valid here because NSE's published rule is trading on
    weekdays except exchange-declared holidays. Official special sessions are
    then added explicitly, including weekend sessions.
    """

    manifest = nse_capital_market_manifest(year)
    holiday_dates = {holiday.trading_date for holiday in manifest.holidays}
    special_by_date = {
        notice.trading_date: notice
        for notice in manifest.special_sessions
        if notice.opens_at is not None and notice.closes_at is not None
    }
    start = date(year, 1, 1)
    end = date(year, 12, 31)
    sessions: list[ExchangeSession] = []
    cursor = start
    while cursor <= end:
        special = special_by_date.get(cursor)
        if special is not None:
            sessions.append(
                ExchangeSession(
                    trading_date=cursor,
                    opens_at=datetime.combine(cursor, special.opens_at, tzinfo=IST),
                    closes_at=datetime.combine(cursor, special.closes_at, tzinfo=IST),
                    kind=SessionKind.SPECIAL,
                )
            )
        elif cursor.weekday() < 5 and cursor not in holiday_dates:
            sessions.append(
                ExchangeSession(
                    trading_date=cursor,
                    opens_at=datetime.combine(cursor, REGULAR_OPEN, tzinfo=IST),
                    closes_at=datetime.combine(cursor, REGULAR_CLOSE, tzinfo=IST),
                )
            )
        cursor += timedelta(days=1)

    return ExchangeCalendar(
        exchange="NSE",
        timezone="Asia/Kolkata",
        schedule_version=manifest.schedule_version,
        source="NSE Capital Market circulars",
        source_refs=manifest.source_refs,
        coverage_start=start,
        coverage_end=end,
        sessions=tuple(sessions),
        pending_special_session_dates=tuple(
            notice.trading_date for notice in manifest.pending_special_sessions
        ),
    )
