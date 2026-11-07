from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from zoneinfo import ZoneInfo

from pydantic import Field

from app.domains.research_v2.calendar import ExchangeCalendar
from app.domains.research_v2.contracts import (
    CandleState,
    CanonicalCandle,
    ContractModel,
    MarketTimeframe,
    _is_aware,
)
from app.domains.research_v2.normalizers.upstox import normalize_upstox_candle_row
from app.domains.market_data.equity_sessions import CashSession, EquitySessionPolicy

IST = ZoneInfo("Asia/Kolkata")
NSE_OPEN = time(9, 15)
NSE_CLOSE = time(15, 30)


class LivePulseStatus(StrEnum):
    DEVELOPING = "DEVELOPING"
    MARKET_CLOSED = "MARKET_CLOSED"
    UNAVAILABLE = "UNAVAILABLE"


class LivePeriodMetadata(ContractModel):
    calendar_start_date: date
    calendar_end_date: date
    actual_first_session: date | None = None
    actual_latest_session: date | None = None
    expected_close_at: datetime | None = None


class LiveCandleView(ContractModel):
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int | None = None
    state: CandleState
    calendar_start_date: date
    calendar_end_date: date


class LiveCandleResponse(ContractModel):
    schema_version: str = "research-v2.live-candle.v1"
    symbol: str = Field(min_length=1, max_length=64)
    timeframe: MarketTimeframe
    status: LivePulseStatus
    as_of: datetime
    source: str | None = None
    period: LivePeriodMetadata | None = None
    developing_candle: LiveCandleView | None = None
    quality_flags: tuple[str, ...] = ()
    message: str


def _clamped_ratio(start_at: datetime, end_at: datetime, observed_at: datetime) -> Decimal:
    elapsed = Decimal(str((observed_at - start_at).total_seconds()))
    total = Decimal(str((end_at - start_at).total_seconds()))
    if total <= 0:
        return Decimal("0")
    return max(Decimal("0"), min(Decimal("1"), elapsed / total))


def _provider_date(row: Sequence[object]) -> date:
    value = datetime.fromisoformat(str(row[0]))
    if not _is_aware(value):
        raise ValueError("Upstox candle timestamp must include a timezone")
    return value.astimezone(IST).date()


def _view(
    candle: CanonicalCandle,
    *,
    calendar_start_date: date,
    calendar_end_date: date,
) -> LiveCandleView:
    return LiveCandleView(
        time=candle.end_at,
        open=float(candle.open),
        high=float(candle.high),
        low=float(candle.low),
        close=float(candle.close),
        volume=candle.volume,
        state=candle.state,
        calendar_start_date=calendar_start_date,
        calendar_end_date=calendar_end_date,
    )


def _intraday_period(
    timeframe: MarketTimeframe,
    provider_timestamp: datetime,
    session: CashSession,
) -> tuple[datetime, datetime]:
    opened_at = provider_timestamp.astimezone(IST)
    if timeframe == MarketTimeframe.FIFTEEN_MINUTES:
        return opened_at, min(opened_at + timedelta(minutes=15), session.continuous_close)
    if timeframe == MarketTimeframe.HOURLY:
        return opened_at, min(opened_at + timedelta(hours=1), session.continuous_close)
    if timeframe == MarketTimeframe.DAILY:
        return (
            session.opens_at,
            session.daily_final_at,
        )
    raise ValueError("intraday period supports 15m, 1H, and D only")


def build_intraday_live_response(
    *,
    symbol: str,
    instrument_key: str,
    timeframe: MarketTimeframe,
    rows: Sequence[Sequence[object]],
    observed_at: datetime,
    source: str = "upstox_intraday_candle_v3",
    session_policy: EquitySessionPolicy | None = None,
) -> LiveCandleResponse:
    """Select the one provider bar that is genuinely open at ``observed_at``."""

    if timeframe not in {
        MarketTimeframe.FIFTEEN_MINUTES,
        MarketTimeframe.HOURLY,
        MarketTimeframe.DAILY,
    }:
        raise ValueError("intraday live response supports 15m, 1H, and D only")
    if not _is_aware(observed_at):
        raise ValueError("observed_at must include a timezone")

    candidates: list[tuple[datetime, Sequence[object], datetime, datetime]] = []
    dropped_invalid = 0
    session_policy = session_policy or EquitySessionPolicy()
    session_flags: set[str] = set()
    excluded = 0
    for row in rows:
        try:
            provider_timestamp = datetime.fromisoformat(str(row[0]))
            if not _is_aware(provider_timestamp):
                raise ValueError
            session = session_policy.resolve(symbol, provider_timestamp.astimezone(IST).date(), instrument_type='index' if instrument_key.startswith('NSE_INDEX|') else 'equity')
            session_flags.update(session.flags)
            if timeframe != MarketTimeframe.DAILY and session.classify(provider_timestamp) != 'CONTINUOUS':
                excluded += 1
                continue
            start_at, end_at = _intraday_period(timeframe, provider_timestamp, session)
        except (IndexError, TypeError, ValueError):
            dropped_invalid += 1
            continue
        if start_at <= observed_at.astimezone(IST) < end_at:
            candidates.append((start_at, row, start_at, end_at))

    flags = ["visual_preview_only", "excluded_from_confirmed_decisions"]
    flags.extend(sorted(session_flags))
    if excluded:
        flags.append(f'excluded_non_continuous_rows:{excluded}')
    if dropped_invalid:
        flags.append(f"dropped_invalid_rows:{dropped_invalid}")
    if not candidates:
        return LiveCandleResponse(
            symbol=symbol,
            timeframe=timeframe,
            status=LivePulseStatus.MARKET_CLOSED,
            as_of=observed_at,
            source=source,
            quality_flags=tuple(flags),
            message="No open provider candle exists at this time; the chart remains on confirmed history.",
        )

    _, row, start_at, end_at = max(candidates, key=lambda item: item[0])
    trading_date = start_at.date()
    candle = normalize_upstox_candle_row(
        row,
        instrument_key=instrument_key,
        timeframe=timeframe,
        state=CandleState.DEVELOPING,
        period_start=start_at,
        period_end=end_at,
        observed_at=observed_at,
        trading_date=trading_date,
        completion_ratio=_clamped_ratio(start_at, end_at, observed_at.astimezone(IST)),
    )
    period = LivePeriodMetadata(
        calendar_start_date=trading_date,
        calendar_end_date=trading_date,
        actual_first_session=trading_date,
        actual_latest_session=trading_date,
        expected_close_at=end_at,
    )
    return LiveCandleResponse(
        symbol=symbol,
        timeframe=timeframe,
        status=LivePulseStatus.DEVELOPING,
        as_of=observed_at,
        source=source,
        period=period,
        developing_candle=_view(
            candle,
            calendar_start_date=trading_date,
            calendar_end_date=trading_date,
        ),
        quality_flags=tuple(flags),
        message="Developing candle is live visual context and is excluded from confirmed decisions.",
    )


def build_higher_timeframe_live_response(
    *,
    symbol: str,
    instrument_key: str,
    timeframe: MarketTimeframe,
    daily_rows: Sequence[Sequence[object]],
    observed_at: datetime,
    calendar: ExchangeCalendar,
    source: str = "upstox_daily_candle_v3_aggregate",
) -> LiveCandleResponse:
    """Build a non-confirming W/M preview from observed Daily provider rows.

    This function intentionally does not promote the preview to CONFIRMED. The
    official exchange-calendar service owns final-session confirmation.
    """

    if timeframe not in {MarketTimeframe.WEEKLY, MarketTimeframe.MONTHLY}:
        raise ValueError("higher timeframe live response supports W and M only")
    if not _is_aware(observed_at):
        raise ValueError("observed_at must include a timezone")

    anchor = observed_at.astimezone(IST).date()
    period = calendar.period_window(timeframe, anchor)
    calendar_start = period.calendar_start_date
    calendar_end = period.calendar_end_date
    session_dates = {session.trading_date for session in period.sessions}
    rows_by_date: dict[date, Sequence[object]] = {}
    dropped_invalid = 0
    duplicates = 0
    for row in daily_rows:
        try:
            trading_date = _provider_date(row)
            if len(row) != 7:
                raise ValueError
        except (IndexError, TypeError, ValueError):
            dropped_invalid += 1
            continue
        if trading_date not in session_dates or trading_date > anchor:
            continue
        if trading_date in rows_by_date:
            duplicates += 1
        rows_by_date[trading_date] = row

    flags = [
        "visual_preview_only",
        "excluded_from_confirmed_decisions",
        f"exchange_calendar:{calendar.schedule_version}",
    ]
    if period.pending_special_session_dates:
        flags.append("pending_special_session_timing")
    if dropped_invalid:
        flags.append(f"dropped_invalid_rows:{dropped_invalid}")
    if duplicates:
        flags.append(f"duplicate_trading_date:{duplicates}")
    if not rows_by_date:
        return LiveCandleResponse(
            symbol=symbol,
            timeframe=timeframe,
            status=LivePulseStatus.UNAVAILABLE,
            as_of=observed_at,
            source=source,
            quality_flags=tuple(flags),
            message="No observed Daily candles are available for the current calendar period.",
        )

    ordered = [(day, rows_by_date[day]) for day in sorted(rows_by_date)]
    first_date, first = ordered[0]
    latest_date, latest = ordered[-1]
    values = [(Decimal(str(row[2])), Decimal(str(row[3]))) for _, row in ordered]
    expected_close_at = None if period.pending_special_session_dates else period.end_at
    if expected_close_at is not None and observed_at.astimezone(IST) >= expected_close_at:
        return LiveCandleResponse(
            symbol=symbol,
            timeframe=timeframe,
            status=LivePulseStatus.MARKET_CLOSED,
            as_of=observed_at,
            source=source,
            period=LivePeriodMetadata(
                calendar_start_date=calendar_start,
                calendar_end_date=calendar_end,
                actual_first_session=first_date,
                actual_latest_session=latest_date,
                expected_close_at=expected_close_at,
            ),
            quality_flags=tuple(flags),
            message="The regular period boundary has passed; confirmed history owns the closed candle.",
        )
    start_at = period.start_at
    candle_end_at = (
        datetime.combine(calendar_end, time(23, 59, 59), tzinfo=IST)
        if period.pending_special_session_dates
        else period.end_at
    )
    candle = CanonicalCandle(
        candle_id=f"UPSTOX:{instrument_key}:{timeframe}:{calendar_start.isoformat()}",
        timeframe=timeframe,
        state=CandleState.DEVELOPING,
        start_at=start_at,
        end_at=candle_end_at,
        observed_at=observed_at,
        provider_timestamp=datetime.fromisoformat(str(latest[0])),
        trading_date=calendar_start,
        open=Decimal(str(first[1])),
        high=max(high for high, _ in values),
        low=min(low for _, low in values),
        close=Decimal(str(latest[4])),
        volume=(
            sum(int(row[5]) for _, row in ordered)
            if all(row[5] is not None for _, row in ordered)
            else None
        ),
        open_interest=int(latest[6]) if latest[6] is not None else None,
        completion_ratio=(
            None
            if period.pending_special_session_dates
            else calendar.completion_ratio(period, observed_at)
        ),
    )
    period = LivePeriodMetadata(
        calendar_start_date=calendar_start,
        calendar_end_date=calendar_end,
        actual_first_session=first_date,
        actual_latest_session=latest_date,
        expected_close_at=expected_close_at,
    )
    return LiveCandleResponse(
        symbol=symbol,
        timeframe=timeframe,
        status=LivePulseStatus.DEVELOPING,
        as_of=observed_at,
        source=source,
        period=period,
        developing_candle=_view(
            candle,
            calendar_start_date=calendar_start,
            calendar_end_date=calendar_end,
        ),
        quality_flags=tuple(flags),
        message="Current higher-timeframe pulse is developing; only its confirmed anchor may drive decisions.",
    )
