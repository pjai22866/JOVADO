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


def read_hourly_closes(db, symbols, windows, as_of, *, minute_fallback=True):
    """Prefer completed provider hourly bars, then complete minute coverage.

    Stored minute history can supply any requested hour. Every minute
    must be present and observed after its close. The database aggregates
    it so a screen does not transfer all minute rows to the API process.
    """
    histories = defaultdict(dict)
    if not symbols or not windows:
        return histories

    fields = (IntradayCandle.symbol, IntradayCandle.ts, IntradayCandle.close, IntradayCandle.fetched_at)
    regular = [stamp for stamp in windows if hourly_duration(stamp) == HOUR]
    special = [stamp for stamp in windows if hourly_duration(stamp) != HOUR]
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
        if close is not None and observed >= hourly_close(opened):
            histories[symbol][opened] = close
    if not minute_fallback:
        return histories

    missing = [symbol for symbol in symbols if len(histories[symbol]) < len(windows)]
    if not missing:
        return histories
    missing_windows = [
        window for window in windows if any(window not in histories[symbol] for symbol in missing)
    ]

    for stamps, duration in ((regular, HOUR), (special, MUHURAT_DURATION)):
        wanted = [stamp for stamp in stamps if stamp in missing_windows]
        if not wanted:
            continue
        _aggregate_minutes(db, missing, wanted, duration, as_of, histories)
    return histories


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
