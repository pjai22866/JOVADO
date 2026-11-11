"""Read confirmed NSE hourly-series closes from the existing Upstox store."""
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import case, func, or_, select

from app.db.models.intraday_candle import IntradayCandle
from app.domains.market_data.equity_sessions import EquitySessionPolicy, IST
from app.domains.technical_screener.sma import valid_close
from app.domains.research_v2.nse_calendar import CM_2026_MUHURAT_DATE, build_nse_capital_market_calendar

HOUR = timedelta(hours=1)
MINUTE = timedelta(minutes=1)
MUHURAT_DURATION = timedelta(minutes=55)
BULK_MINUTE_TIMEFRAME = "1minute_bulk"
BULK_MINUTE_SOURCE = "upstox_ohlc_v3"
NATIVE_HOURLY_SETTLE_DELAY = timedelta(minutes=2)


def hourly_duration(opened):
    # The 2026 Muhurat session has only 55 common continuous minutes.
    return MUHURAT_DURATION if opened.astimezone(IST).date() == CM_2026_MUHURAT_DATE else HOUR


def hourly_close(opened):
    return opened + hourly_duration(opened)


def hourly_windows(as_of, count):
    """Use full-hour bars plus the verified common Muhurat window."""
    local = as_of.astimezone(IST)
    # Check the current year before looking backwards, so an unknown calendar
    # cannot accidentally make an old year look like the latest session.
    build_nse_capital_market_calendar(local.year)
    policy = EquitySessionPolicy()
    windows = []
    for days_ago in range(90):
        day = local.date() - timedelta(days=days_ago)
        try:
            session = policy.resolve("", day)
        except ValueError as exc:
            if days_ago == 0 and "special_session" in str(exc):
                raise
            continue
        end = min(local, session.continuous_close)
        duration = hourly_duration(session.opens_at)
        completed = int((end - session.opens_at) // duration)
        for position in range(completed - 1, -1, -1):
            opened = session.opens_at + position * HOUR
            windows.append(opened)
            if len(windows) == count:
                return list(reversed(windows))
    return list(reversed(windows))


def read_hourly_closes(db, symbols, windows, as_of, *, minute_fallback=True, bulk_fallback=True):
    """Prefer completed provider hourly bars, then complete minute coverage.

    Stored minute history can supply any requested hour. Every minute
    must be present and observed after its close. The database aggregates
    it so a screen does not transfer all minute rows to the API process.
    The NSE stock collector can also supply the exact closing minute separately.
    """
    histories = defaultdict(dict)
    early_native = defaultdict(set)
    if not symbols or not windows:
        return histories

    fields = (IntradayCandle.symbol, IntradayCandle.ts, IntradayCandle.close, IntradayCandle.fetched_at)
    regular = [stamp for stamp in windows if hourly_duration(stamp) == HOUR]
    special = [stamp for stamp in windows if hourly_duration(stamp) != HOUR]
    regular_windows = set(regular)
    stored = select(*fields).where(
        IntradayCandle.symbol.in_(symbols),
        IntradayCandle.source == "upstox_v3",
        IntradayCandle.fetched_at <= as_of,
        or_(
            (IntradayCandle.timeframe == "60minute") & IntradayCandle.ts.in_(regular),
            (IntradayCandle.timeframe == "55minute") & IntradayCandle.ts.in_(special),
        ),
    )
    for symbol, opened, value, observed in db.execute(stored).yield_per(5000):
        close = valid_close(value)
        closed = hourly_close(opened)
        if close is not None and observed >= closed:
            histories[symbol][opened] = close
            if (
                minute_fallback and bulk_fallback and opened in regular_windows
                and observed < closed + NATIVE_HOURLY_SETTLE_DELAY
            ):
                early_native[symbol].add(opened)
    if not minute_fallback:
        return histories

    missing = [symbol for symbol in symbols if len(histories[symbol]) < len(windows)]
    missing_windows = [
        window for window in windows if any(window not in histories[symbol] for symbol in missing)
    ]

    for stamps, duration in ((regular, HOUR), (special, MUHURAT_DURATION)):
        wanted = [stamp for stamp in stamps if stamp in missing_windows]
        if not wanted:
            continue
        _aggregate_minutes(db, missing, wanted, duration, as_of, histories)
    if bulk_fallback:
        candidates = set(missing).union(early_native)
        _read_bulk_hourly_closes(db, candidates, regular, as_of, histories, early_native)
    return histories


def _read_bulk_hourly_closes(db, symbols, windows, as_of, histories, early_native):
    # These are real 1-minute OHLC records. Only the closing price of the
    # final minute of a regular hour is used by the screeners.
    by_minute = {hourly_close(opened) - MINUTE: opened for opened in windows}
    symbols = [symbol for symbol in symbols if symbol in early_native or any(
        opened not in histories[symbol] for opened in windows
    )]
    if not symbols or not by_minute:
        return
    candle = IntradayCandle
    records = select(candle.symbol, candle.ts, candle.close).where(
        candle.symbol.in_(symbols), candle.ts.in_(by_minute),
        candle.timeframe == BULK_MINUTE_TIMEFRAME, candle.source == BULK_MINUTE_SOURCE,
        candle.fetched_at >= candle.ts + MINUTE, candle.fetched_at <= as_of,
        candle.volume > 0,
    )
    for symbol, stamp, value in db.execute(records).yield_per(5000):
        close = valid_close(value)
        if close is not None:
            opened = by_minute[stamp]
            # Upstox's hourly endpoint can show the penultimate minute's
            # price briefly after the boundary, even for the right hour.
            if opened in early_native.get(symbol, ()) or opened not in histories[symbol]:
                histories[symbol][opened] = close


def _aggregate_minutes(db, symbols, windows, duration, as_of, histories):
    # Session opens can have different minute offsets on verified special days.
    minute = IntradayCandle
    hour_open = func.date_bin(HOUR, minute.ts, windows[0])
    last_minute_close = func.max(case((minute.ts == hour_open + duration - MINUTE, minute.close)))
    minutes = (
        select(minute.symbol, hour_open, last_minute_close)
        .where(
            minute.symbol.in_(symbols), minute.source == "upstox_v3",
            minute.timeframe == "1minute", minute.ts >= windows[0],
            minute.ts < windows[-1] + duration, hour_open.in_(windows),
            minute.ts < hour_open + duration,
            minute.ts == func.date_trunc("minute", minute.ts),
            minute.fetched_at >= minute.ts + MINUTE,
            minute.fetched_at <= as_of,
            minute.close > 0, minute.close < float("inf"),
        )
        .group_by(minute.symbol, hour_open)
        .having(func.count() == int(duration / MINUTE))
    )
    for symbol, opened, value in db.execute(minutes).yield_per(5000):
        close = valid_close(value)
        if close is not None:
            histories[symbol].setdefault(opened, close)
