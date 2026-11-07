from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Protocol
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from app.core.config import Settings
from app.domains.chart_intelligence.contracts import (
    AdjustmentMode,
    CandleSeries,
    CanonicalCandle,
    InstrumentRef,
    MarketDataRequest,
    ProviderKind,
    SeriesStatus,
    SessionObservation,
    SessionWindowMetadata,
    Timeframe,
)
from app.domains.market_data.equity_sessions import CashSession, EquitySessionPolicy

HISTORICAL_CANDLE_URL = (
    "https://api.upstox.com/v3/historical-candle/"
    "{instrument_key}/{unit}/{interval}/{to_date}/{from_date}"
)
INTRADAY_CANDLE_URL = (
    "https://api.upstox.com/v3/historical-candle/intraday/"
    "{instrument_key}/{unit}/{interval}"
)
LTP_QUOTE_URL = "https://api.upstox.com/v3/market-quote/ltp"
FULL_QUOTE_URL = "https://api.upstox.com/v3/market-quote/quotes"

UPSTOX_HISTORICAL_SPECS: dict[Timeframe, tuple[str, str, int]] = {
    # Stay inside Upstox V3's per-request windows: <=1 month for
    # minute intervals up to 15, and <=1 quarter for hourly intervals.
    Timeframe.FIFTEEN_MINUTES: ("minutes", "15", 28),
    Timeframe.HOURLY: ("hours", "1", 80),
    # One five-year Daily request supplies D directly and is also the
    # observed-trading-day source for deterministic W/M resampling.
    Timeframe.DAILY: ("days", "1", 5 * 366),
}

INTRADAY_DURATIONS = {
    Timeframe.FIFTEEN_MINUTES: timedelta(minutes=15),
    Timeframe.HOURLY: timedelta(hours=1),
}

IST = ZoneInfo("Asia/Kolkata")
NSE_REGULAR_CLOSE = time(15, 30)


class UpstoxAdapterUnavailable(RuntimeError):
    """Expected configuration/provider unavailability with a safe reason."""


class AccessTokenSource(Protocol):
    def get_access_token(self) -> str | None: ...


class InstrumentKeyResolver(Protocol):
    def resolve(self, instrument: InstrumentRef) -> str | None: ...


class UpstoxCandleClient(Protocol):
    def fetch_historical(
        self,
        *,
        instrument_key: str,
        timeframe: Timeframe,
        from_date: date,
        to_date: date,
    ) -> UpstoxObservationBatch: ...

    def fetch_intraday(
        self,
        *,
        instrument_key: str,
        timeframe: Timeframe,
    ) -> UpstoxObservationBatch: ...


class SettingsAccessTokenSource:
    """Read a masked backend-only token without copying it into domain state."""

    def __init__(self, settings: Settings):
        self._settings = settings

    def get_access_token(self) -> str | None:
        secret = self._settings.upstox_access_token
        if secret is None:
            return None
        value = secret.get_secret_value().strip()
        return value or None


class MappingInstrumentKeyResolver:
    """Fixture/bootstrap resolver; a DB-backed resolver can implement the protocol later."""

    def __init__(self, values: Mapping[str, str]):
        self._values = dict(values)

    def resolve(self, instrument: InstrumentRef) -> str | None:
        return self._values.get(instrument.instrument_id) or self._values.get(instrument.symbol)


@dataclass(frozen=True, slots=True)
class UpstoxObservationBatch:
    rows: tuple[Sequence[Any], ...]
    retrieved_at: datetime


@dataclass(frozen=True, slots=True)
class UpstoxQuoteSnapshot:
    instrument_key: str
    last_price: float
    previous_close: float | None
    last_traded_quantity: int | None
    volume: int | None
    retrieved_at: datetime
    open: float | None = None
    high: float | None = None
    low: float | None = None
    lower_circuit: float | None = None
    upper_circuit: float | None = None
    reference_price: float | None = None
    last_trade_time: str | None = None
    session_timestamp: int | None = None


class HttpUpstoxCandleClient:
    """Credential-safe HTTP boundary; constructed explicitly and never called at import time."""

    def __init__(
        self,
        token_source: AccessTokenSource,
        *,
        client: httpx.Client | None = None,
        clock: Callable[[], datetime] | None = None,
    ):
        self._token_source = token_source
        self._client = client or httpx.Client(timeout=30.0)
        self._clock = clock or (lambda: datetime.now(tz=UTC))
        self._request_cache: dict[str, UpstoxObservationBatch] = {}

    def fetch_ltp(self, *, instrument_key: str, full: bool = False) -> UpstoxQuoteSnapshot:
        token = self._token_source.get_access_token()
        if token is None:
            raise UpstoxAdapterUnavailable("access_token_not_configured")
        try:
            response = self._client.get(
                FULL_QUOTE_URL if full else LTP_QUOTE_URL,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                params={"instrument_key": instrument_key},
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            reason = "upstox_quote_token_invalid" if status in {401, 403} else f"upstox_quote_http_{status}"
            raise UpstoxAdapterUnavailable(reason) from exc
        except httpx.HTTPError as exc:
            raise UpstoxAdapterUnavailable("upstox_quote_transport_error") from exc

        try:
            data = response.json()["data"]
            record = data.get(instrument_key.replace("|", ":", 1))
            if record is None:
                record = next(item for item in data.values() if item.get("instrument_token") == instrument_key)
            last_price = float(record["last_price"])
        except (KeyError, StopIteration, TypeError, ValueError) as exc:
            raise UpstoxAdapterUnavailable("upstox_quote_payload_invalid") from exc

        return UpstoxQuoteSnapshot(
            instrument_key=instrument_key,
            last_price=last_price,
            previous_close=float(record.get("prev_close_price", record.get("cp"))) if record.get("prev_close_price", record.get("cp")) is not None else None,
            last_traded_quantity=int(record["ltq"]) if record.get("ltq") is not None else None,
            volume=int(record["volume"]) if record.get("volume") is not None else None,
            retrieved_at=self._clock(),
            open=(record.get("ohlc") or {}).get("open"),
            high=(record.get("ohlc") or {}).get("high"),
            low=(record.get("ohlc") or {}).get("low"),
            lower_circuit=record.get("lower_circuit_limit"),
            upper_circuit=record.get("upper_circuit_limit"),
            reference_price=record.get("reference_price"),
            last_trade_time=record.get("last_trade_time"),
            session_timestamp=(record.get("ohlc") or {}).get("ts"),
        )

    def fetch_historical(
        self,
        *,
        instrument_key: str,
        timeframe: Timeframe,
        from_date: date,
        to_date: date,
    ) -> UpstoxObservationBatch:
        spec = UPSTOX_HISTORICAL_SPECS.get(timeframe)
        if spec is None:
            raise UpstoxAdapterUnavailable("timeframe_not_enabled_pending_daily_plus_semantics")
        token = self._token_source.get_access_token()
        if token is None:
            raise UpstoxAdapterUnavailable("access_token_not_configured")

        unit, interval, _ = spec
        url = HISTORICAL_CANDLE_URL.format(
            instrument_key=quote(instrument_key, safe=""),
            unit=unit,
            interval=interval,
            to_date=to_date.isoformat(),
            from_date=from_date.isoformat(),
        )
        return self._fetch(url)

    def fetch_intraday(
        self,
        *,
        instrument_key: str,
        timeframe: Timeframe,
    ) -> UpstoxObservationBatch:
        spec = UPSTOX_HISTORICAL_SPECS.get(timeframe)
        if spec is None:
            raise UpstoxAdapterUnavailable("timeframe_not_enabled_pending_daily_plus_semantics")
        unit, interval, _ = spec
        url = INTRADAY_CANDLE_URL.format(
            instrument_key=quote(instrument_key, safe=""),
            unit=unit,
            interval=interval,
        )
        return self._fetch(url)

    def _fetch(self, url: str) -> UpstoxObservationBatch:
        cached = self._request_cache.get(url)
        if cached is not None:
            return cached
        token = self._token_source.get_access_token()
        if token is None:
            raise UpstoxAdapterUnavailable("access_token_not_configured")
        try:
            response = self._client.get(
                url,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise UpstoxAdapterUnavailable(f"upstox_http_{exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise UpstoxAdapterUnavailable("upstox_transport_error") from exc

        try:
            rows = response.json()["data"]["candles"]
            if not isinstance(rows, list):
                raise TypeError("candles must be a list")
        except (KeyError, TypeError, ValueError) as exc:
            raise UpstoxAdapterUnavailable("upstox_payload_invalid") from exc

        retrieved_at = self._clock()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise RuntimeError("Upstox client clock must return a timezone-aware datetime")
        batch = UpstoxObservationBatch(rows=tuple(tuple(row) for row in rows), retrieved_at=retrieved_at)
        self._request_cache[url] = batch
        return batch


class UpstoxChartIntelligenceAdapter:
    provider = ProviderKind.UPSTOX

    def __init__(self, client: UpstoxCandleClient, resolver: InstrumentKeyResolver, *, session_policy: EquitySessionPolicy | None = None):
        self._client = client
        self._resolver = resolver
        if session_policy is None:
            from app.services.equity_session_membership import archived_session_policy
            session_policy = archived_session_policy()
        self._session_policy = session_policy

    def fetch_closed_series(self, request: MarketDataRequest) -> CandleSeries:
        if request.instrument.exchange.upper() != "NSE":
            return CandleSeries(
                timeframe=request.timeframe,
                status=SeriesStatus.UNAVAILABLE,
                reason="upstox_adapter_currently_supports_nse_only",
            )
        source_timeframe = (
            Timeframe.DAILY
            if request.timeframe in {Timeframe.DAILY, Timeframe.WEEKLY, Timeframe.MONTHLY}
            else request.timeframe
        )
        spec = UPSTOX_HISTORICAL_SPECS.get(source_timeframe)
        if spec is None:
            return CandleSeries(
                timeframe=request.timeframe,
                status=SeriesStatus.UNAVAILABLE,
                reason="timeframe_not_enabled_pending_daily_plus_semantics",
            )
        instrument_key = self._resolver.resolve(request.instrument)
        if instrument_key is None:
            return CandleSeries(
                timeframe=request.timeframe,
                status=SeriesStatus.UNAVAILABLE,
                reason="upstox_instrument_key_unavailable",
            )

        _, _, lookback_days = spec
        as_of_date = request.as_of.astimezone(IST).date()
        try:
            batch = self._client.fetch_historical(
                instrument_key=instrument_key,
                timeframe=source_timeframe,
                from_date=as_of_date - timedelta(days=lookback_days),
                to_date=as_of_date,
            )
        except UpstoxAdapterUnavailable as exc:
            return CandleSeries(
                timeframe=request.timeframe,
                status=SeriesStatus.UNAVAILABLE,
                provider_symbol=instrument_key,
                reason=str(exc),
            )

        current_session_flags: tuple[str, ...] = ()
        if batch.retrieved_at.astimezone(IST).date() == as_of_date:
            try:
                current_batch = self._client.fetch_intraday(
                    instrument_key=instrument_key,
                    timeframe=source_timeframe,
                )
            except UpstoxAdapterUnavailable as exc:
                current_session_flags = (f"current_session_intraday_unavailable:{exc}",)
            else:
                batch = UpstoxObservationBatch(
                    rows=batch.rows + current_batch.rows,
                    retrieved_at=max(batch.retrieved_at, current_batch.retrieved_at),
                )
                current_session_flags = ("current_session_intraday_merged",)

        if source_timeframe == Timeframe.DAILY:
            return _daily_plus_series(
                request=request,
                batch=batch,
                instrument_key=instrument_key,
                additional_quality_flags=current_session_flags,
                session_policy=self._session_policy,
            )

        duration = INTRADAY_DURATIONS[request.timeframe]
        candles_by_close: dict[datetime, CanonicalCandle] = {}
        dropped_invalid = 0
        dropped_open = 0
        duplicates = 0
        session_observations = []
        session_flags: set[str] = set()
        for row in batch.rows:
            try:
                opened_at = datetime.fromisoformat(str(row[0]))
                if opened_at.tzinfo is None:
                    raise ValueError('timezone required')
                day = opened_at.astimezone(IST).date()
                try:
                    session = self._session_policy.resolve(request.instrument.symbol, day, instrument_type=request.instrument.instrument_type)
                except ValueError as exc:
                    session_flags.add(str(exc))
                    session_observations.append(SessionObservation(provider_timestamp=opened_at, phase='UNVERIFIED_SESSION', raw_row=tuple(row)))
                    continue
                session_flags.update(session.flags)
                phase = session.classify(opened_at)
                if phase != 'CONTINUOUS':
                    session_observations.append(SessionObservation(provider_timestamp=opened_at, phase=phase, raw_row=tuple(row)))
                    continue
                candle = _normalize_intraday_row(request.timeframe, row, duration, session=session)
            except (IndexError, TypeError, ValueError):
                dropped_invalid += 1
                continue
            if candle.closed_at > request.as_of:
                dropped_open += 1
                continue
            if candle.closed_at in candles_by_close:
                duplicates += 1
            candles_by_close[candle.closed_at] = candle

        candles = tuple(candles_by_close[key] for key in sorted(candles_by_close))
        quality_flags = tuple(
            flag
            for count, flag in (
                (dropped_invalid, f"dropped_invalid_rows:{dropped_invalid}"),
                (dropped_open, f"dropped_not_closed_at_as_of:{dropped_open}"),
                (duplicates, f"duplicate_closed_at:{duplicates}"),
            )
            if count
        )
        quality_flags += current_session_flags + tuple(sorted(session_flags))
        if session_observations:
            quality_flags += (f'excluded_non_continuous_rows:{len(session_observations)}',)
        if not candles:
            return CandleSeries(
                timeframe=request.timeframe,
                status=SeriesStatus.UNAVAILABLE,
                provider=ProviderKind.UPSTOX,
                provider_symbol=instrument_key,
                retrieved_at=batch.retrieved_at,
                adjustment_mode=AdjustmentMode.RAW,
                quality_flags=quality_flags,
                reason="no_valid_closed_candles_at_as_of",
                session_observations=tuple(session_observations),
                session_window=_session_window(self._session_policy, request),
            )

        return CandleSeries(
            timeframe=request.timeframe,
            status=SeriesStatus.READY,
            provider=ProviderKind.UPSTOX,
            provider_symbol=instrument_key,
            retrieved_at=batch.retrieved_at,
            latest_closed_at=candles[-1].closed_at,
            adjustment_mode=AdjustmentMode.RAW,
            candles=candles,
            quality_flags=quality_flags,
            session_observations=tuple(session_observations),
            session_window=_session_window(self._session_policy, request),
        )


def _session_window(policy: EquitySessionPolicy, request: MarketDataRequest) -> SessionWindowMetadata | None:
    day = request.as_of.astimezone(IST).date()
    try:
        session = policy.resolve(request.instrument.symbol, day, instrument_type=request.instrument.instrument_type)
    except ValueError:
        return None
    return SessionWindowMetadata(trading_date=day, opens_at=session.opens_at, continuous_close=session.continuous_close,
        daily_final_at=session.daily_final_at, cas_eligible=session.membership.eligible, policy_version=session.version, membership_source=session.membership.source)


def _normalize_intraday_row(
    timeframe: Timeframe,
    row: Sequence[Any],
    duration: timedelta,
    *,
    session: CashSession,
) -> CanonicalCandle:
    opened_at = datetime.fromisoformat(str(row[0]))
    if opened_at.tzinfo is None or opened_at.utcoffset() is None:
        raise ValueError("Upstox candle timestamp must include a timezone")
    if session.classify(opened_at) != 'CONTINUOUS':
        raise ValueError("Upstox candle timestamp is outside the regular NSE session")
    offset = opened_at - session.opens_at
    if offset.total_seconds() % duration.total_seconds() != 0:
        raise ValueError('Upstox candle is not aligned to the session interval')
    closed_at = min(opened_at + duration, session.continuous_close)
    open_interest = int(row[6]) if len(row) > 6 and row[6] is not None else None
    return CanonicalCandle(
        timeframe=timeframe,
        ts=opened_at,
        closed_at=closed_at,
        open=Decimal(str(row[1])),
        high=Decimal(str(row[2])),
        low=Decimal(str(row[3])),
        close=Decimal(str(row[4])),
        volume=int(row[5]) if row[5] is not None else None,
        open_interest=open_interest,
        is_closed=True,
    )


def _daily_plus_series(
    *,
    request: MarketDataRequest,
    batch: UpstoxObservationBatch,
    instrument_key: str,
    additional_quality_flags: tuple[str, ...] = (),
    session_policy: EquitySessionPolicy,
) -> CandleSeries:
    daily_by_date: dict[date, CanonicalCandle] = {}
    dropped_invalid = 0
    dropped_open = 0
    duplicates = 0
    session_flags: set[str] = set()
    for row in batch.rows:
        try:
            candle = _normalize_daily_row(row)
            session = session_policy.resolve(request.instrument.symbol, candle.trading_date, instrument_type=request.instrument.instrument_type)
            session_flags.update(session.flags)
            candle = candle.model_copy(update={'closed_at': session.daily_final_at})
        except (IndexError, TypeError, ValueError):
            dropped_invalid += 1
            continue
        if candle.closed_at > request.as_of:
            dropped_open += 1
            continue
        if candle.trading_date in daily_by_date:
            duplicates += 1
        daily_by_date[candle.trading_date] = candle

    daily = tuple(daily_by_date[key] for key in sorted(daily_by_date))
    current_period_excluded = False
    if request.timeframe == Timeframe.DAILY:
        candles = daily
    else:
        try:
            close_boundary = _current_period_close_boundary(request.as_of, request.timeframe, session_policy=session_policy, instrument=request.instrument)
        except ValueError:
            close_boundary = datetime.max.replace(tzinfo=UTC)
            session_flags.add('current_period_session_timing_unverified')
        candles, current_period_excluded = _resample_completed_periods(
            daily,
            target=request.timeframe,
            as_of=request.as_of,
            close_boundary=close_boundary,
        )

    quality_flags = ["upstox_daily_adjustment_unverified", *additional_quality_flags, *sorted(session_flags)]
    if request.timeframe != Timeframe.DAILY:
        quality_flags.append("derived_from_upstox_daily")
    if current_period_excluded:
        quality_flags.append("current_period_excluded")
    if dropped_invalid:
        quality_flags.append(f"dropped_invalid_rows:{dropped_invalid}")
    if dropped_open:
        quality_flags.append(f"dropped_not_closed_at_as_of:{dropped_open}")
    if duplicates:
        quality_flags.append(f"duplicate_trading_date:{duplicates}")

    if not candles:
        return CandleSeries(
            timeframe=request.timeframe,
            status=SeriesStatus.UNAVAILABLE,
            provider=ProviderKind.UPSTOX,
            provider_symbol=instrument_key,
            retrieved_at=batch.retrieved_at,
            adjustment_mode=AdjustmentMode.UNKNOWN,
            quality_flags=tuple(quality_flags),
            reason="no_valid_completed_daily_plus_candles_at_as_of",
        )

    return CandleSeries(
        timeframe=request.timeframe,
        status=SeriesStatus.READY,
        provider=ProviderKind.UPSTOX,
        provider_symbol=instrument_key,
        retrieved_at=batch.retrieved_at,
        latest_closed_at=candles[-1].closed_at,
        adjustment_mode=AdjustmentMode.UNKNOWN,
        candles=candles,
        quality_flags=tuple(quality_flags),
        session_window=_session_window(session_policy, request),
    )


def _normalize_daily_row(row: Sequence[Any]) -> CanonicalCandle:
    provider_ts = datetime.fromisoformat(str(row[0]))
    if provider_ts.tzinfo is None or provider_ts.utcoffset() is None:
        raise ValueError("Upstox daily timestamp must include a timezone")
    trading_date = provider_ts.astimezone(IST).date()
    closed_at = datetime.combine(trading_date, NSE_REGULAR_CLOSE, tzinfo=IST)
    return CanonicalCandle(
        timeframe=Timeframe.DAILY,
        trading_date=trading_date,
        closed_at=closed_at,
        open=Decimal(str(row[1])),
        high=Decimal(str(row[2])),
        low=Decimal(str(row[3])),
        close=Decimal(str(row[4])),
        volume=int(row[5]) if row[5] is not None else None,
        open_interest=int(row[6]) if len(row) > 6 and row[6] is not None else None,
        is_closed=True,
    )


def _period_key(value: date, timeframe: Timeframe) -> tuple[int, int]:
    if timeframe == Timeframe.WEEKLY:
        iso = value.isocalendar()
        return iso.year, iso.week
    if timeframe == Timeframe.MONTHLY:
        return value.year, value.month
    raise ValueError("Only Weekly and Monthly resampling is supported")


def _current_period_close_boundary(as_of: datetime, timeframe: Timeframe, *, session_policy: EquitySessionPolicy | None = None, instrument: InstrumentRef | None = None) -> datetime:
    """Return the regular-session boundary that confirms the current W/M candle.

    Weekly candles become final after Friday's NSE close. Monthly candles become
    final after the final Monday-Friday session boundary of the calendar month.
    A missing row on that boundary (for example, an exchange holiday) does not
    manufacture data; it only allows the last observed daily candle to become
    the period close once no regular session remains.
    """
    local_date = as_of.astimezone(IST).date()
    if timeframe == Timeframe.WEEKLY:
        boundary_date = local_date + timedelta(days=4 - local_date.weekday())
    elif timeframe == Timeframe.MONTHLY:
        boundary_date = date(local_date.year, local_date.month, monthrange(local_date.year, local_date.month)[1])
        while boundary_date.weekday() > 4:
            boundary_date -= timedelta(days=1)
    else:
        raise ValueError("Only Weekly and Monthly close boundaries are supported")
    if session_policy is not None and instrument is not None:
        from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
        calendar = build_nse_capital_market_calendar(boundary_date.year)
        first = local_date - timedelta(days=local_date.weekday()) if timeframe == Timeframe.WEEKLY else local_date.replace(day=1)
        candidates = [s.trading_date for s in calendar.sessions if first <= s.trading_date <= boundary_date]
        if any(first <= d <= boundary_date for d in calendar.pending_special_session_dates) or not candidates:
            raise ValueError('period_session_boundary_unverified')
        return session_policy.resolve(instrument.symbol, candidates[-1], instrument_type=instrument.instrument_type).daily_final_at
    return datetime.combine(boundary_date, NSE_REGULAR_CLOSE, tzinfo=IST)


def _resample_completed_periods(
    daily: tuple[CanonicalCandle, ...],
    *,
    target: Timeframe,
    as_of: datetime,
    close_boundary: datetime | None = None,
) -> tuple[tuple[CanonicalCandle, ...], bool]:
    groups: dict[tuple[int, int], list[CanonicalCandle]] = {}
    for candle in daily:
        groups.setdefault(_period_key(candle.trading_date, target), []).append(candle)

    current_key = _period_key(as_of.astimezone(IST).date(), target)
    current_period_is_closed = as_of.astimezone(IST) >= (close_boundary or _current_period_close_boundary(as_of, target))
    current_period_excluded = current_key in groups and not current_period_is_closed
    output = []
    for key in sorted(groups):
        if key == current_key and not current_period_is_closed:
            continue
        period = groups[key]
        first = period[0]
        last = period[-1]
        volumes = [candle.volume for candle in period]
        output.append(
            CanonicalCandle(
                timeframe=target,
                trading_date=last.trading_date,
                closed_at=last.closed_at,
                open=first.open,
                high=max(candle.high for candle in period),
                low=min(candle.low for candle in period),
                close=last.close,
                volume=sum(volumes) if all(value is not None for value in volumes) else None,
                is_closed=True,
            )
        )
    return tuple(output), current_period_excluded
