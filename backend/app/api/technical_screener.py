"""Read-only technical screening over stored NSE data."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models.intraday_candle import IntradayCandle
from app.db.models.nse_symbols import NseSymbol
from app.db.models.prices import Price
from app.domains.research_v2.calendar import SessionKind
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.domains.market_data.equity_sessions import EquitySessionPolicy
from app.domains.technical_screener.custom import CustomSma, evaluate_custom
from app.domains.technical_screener.delivery import (
    DELIVERY_ACTIVITY, DELIVERY_CONDITIONS, STOCKEZEE_DELIVERY_AVERAGE, evaluate_delivery, regular_delivery_dates,
)
from app.domains.technical_screener.hourly import (
    HOUR, MINUTE, hourly_close, hourly_duration, hourly_windows, read_hourly_closes, read_hourly_ohlc,
)
from app.domains.technical_screener.ohlc import OHLC_CONDITIONS, evaluate_ohlc, reference_dates, reference_sessions
from app.domains.technical_screener.patterns import (
    CANDLESTICK_CONDITIONS, DAILY_PRICE_ACTION_CONDITIONS, HOURLY_PRICE_ACTION_CONDITIONS, ORB_CARD,
    STOCKEZEE_PREVIOUS_DAY_HIGH, evaluate_opening_range,
)
from app.domains.technical_screener.rsi import RSI_CONDITIONS, RSI_HISTORY_HOURS, RSI_HISTORY_SESSIONS, evaluate_rsi, evaluate_rsi_closes, rsi_period
from app.domains.technical_screener.sma import PERIODS_BY_TIMEFRAME, SMA_CONDITIONS, SMA_PERIODS, evaluate_sma, valid_close, validate
from app.domains.technical_screener.stockezee import StockeZeeError, stockezee_reference_list
from app.domains.technical_screener.trend import TREND_CONDITIONS, TREND_HISTORY_SESSIONS, evaluate_trend
from app.domains.technical_screener.universe import stock_universe_rows

from app.domains.technical_screener.volume import VOLUME_CONDITIONS, evaluate_volume

from app.services.market_data_freshness import latest_completed_market_date

router = APIRouter(prefix='/api/technical-screener', tags=['technical-screener'])
IST = ZoneInfo('Asia/Kolkata')


@router.get('/catalog')
def catalog():
    return {
        'families': [{
            'id': 'sma', 'label': 'Simple moving average', 'periods': SMA_PERIODS,
            'periods_by_timeframe': PERIODS_BY_TIMEFRAME,
            'conditions': [{'id': key, 'label': label} for key, label in SMA_CONDITIONS],
        }, {
            'id': 'delivery', 'label': 'Delivery', 'timeframes': ['1D'],
            'conditions': [rule.card() for key, rule in DELIVERY_CONDITIONS.items()
                           if key not in {'above_20d', 'quantity_spike'}],
        }, {
            'id': 'ohlc', 'label': 'OHLC', 'timeframes': ['1D'],
            'conditions': [rule.card() for rule in OHLC_CONDITIONS.values()],
        }, {
            'id': 'price-action', 'label': 'Price Action', 'timeframes': ['1D', '1H', '1m'],
            'conditions': [*[rule.card() for rule in DAILY_PRICE_ACTION_CONDITIONS.values()], ORB_CARD],
            'hourly_conditions': [rule.card() for rule in HOURLY_PRICE_ACTION_CONDITIONS.values()],
        }, {
            'id': 'candlestick', 'label': 'Candlestick Patterns', 'timeframes': ['1D', '1H'],
            'conditions': [rule.card() for rule in CANDLESTICK_CONDITIONS.values()],
        }, {
            'id': 'trend', 'label': 'Trend Indicator', 'timeframes': ['1D'],
            'conditions': [rule.card() for rule in TREND_CONDITIONS.values()],
        }, {
            'id': 'volume', 'label': 'Volume Based', 'timeframes': ['1D'],
            'conditions': [rule.card() for rule in VOLUME_CONDITIONS.values()],
        }, {
            'id': 'oscillators', 'label': 'Overbought / Sold', 'timeframes': ['1D', '1H'],
            'conditions': [dict(id=key, title=title, group=group, description=description, period=rsi_period(key))
                           for key, (title, group, description) in RSI_CONDITIONS.items()],
        }],
        'timeframes': list(PERIODS_BY_TIMEFRAME),
        'source': 'NSE daily and Upstox hourly candles stored in JOVADO',
    }


def screen_universe(db, index_name, target_date, *, eq_only=False):
    return [symbol for symbol, _ in stock_universe_rows(db, target_date, index_name, eq_only=eq_only)]


def _daily_window(db, now, needed):
    # Bhavcopy contains final daily data. Hold today's row until the daily
    # session/auction has finished, including when an importer writes early.
    ceiling = now.date() if (now.hour, now.minute) >= (16, 0) else now.date() - timedelta(days=1)
    return list(reversed(list(db.scalars(select(Price.date)
                                        .where(Price.date <= ceiling)
                                        .distinct().order_by(Price.date.desc()).limit(needed)))))


def _read_daily_closes(db, symbols, dates):
    histories = defaultdict(dict)
    if symbols and dates:
        statement = select(Price.symbol, Price.date, Price.close).where(
            Price.symbol.in_(symbols), Price.date.between(dates[0], dates[-1]),
        )
        for symbol, day, close in db.execute(statement).yield_per(5000):
            histories[symbol][day] = close
    return histories


def screen_sma(db, *, condition, period, long_period, proximity_pct, index_name, timeframe='1D', as_of=None):
    validate(condition, period, long_period, proximity_pct, timeframe)
    longest = max(period, long_period) if condition.startswith('ma_') else period
    needed = longest + int('cross' in condition)
    settings = {
        'condition': condition, 'period': period,
        'long_period': long_period if condition.startswith('ma_') else None,
        'proximity_pct': proximity_pct if condition.startswith('near_') else None,
        'timeframe': timeframe,
    }

    def evaluate(closes):
        return evaluate_sma(closes, condition=condition, period=period, long_period=long_period,
                            proximity_pct=proximity_pct, timeframe=timeframe)

    return _screen(db, timeframe, index_name, needed, evaluate, settings, as_of)


def _screen(db, timeframe, index_name, needed, evaluate, settings, as_of=None):
    now = as_of.astimezone(IST) if as_of else datetime.now(IST)
    hourly = timeframe == '1H'
    window = hourly_windows(now, needed) if hourly else _daily_window(db, now, needed)
    universe = index_name or 'All stocks'
    if not window:
        return {
            'as_of_date': None, 'rows': [], 'universe': universe, 'status': 'NO_DATA',
            'coverage': {'total': 0, 'evaluated': 0, 'needs_data': 0, 'matches': 0},
        }
    target = window[-1]
    target_close = hourly_close(target) if hourly else None
    target_date = target.date() if hourly else target
    previous = window[-2] if len(window) > 1 else None
    previous_date = previous.date() if hourly and previous is not None else previous
    previous_time = hourly_close(previous).isoformat() if hourly and previous is not None else None
    symbols = screen_universe(db, index_name, target_date)
    details = {symbol: (name, listed, key) for symbol, name, listed, key in db.execute(
        select(NseSymbol.symbol, NseSymbol.name, NseSymbol.listed, NseSymbol.upstox_instrument_key)
        .where(NseSymbol.symbol.in_(symbols))
    )}
    histories = read_hourly_closes(db, symbols, window, now) if hourly else _read_daily_closes(db, symbols, window)
    rows = []
    unit = 'hourly' if hourly else 'daily'
    signal_time = target_close.isoformat() if target_close else None
    for symbol in symbols:
        history = histories.get(symbol, {})
        name, listed, provider_key = details[symbol]
        closes = [history.get(stamp) for stamp in window]
        result = evaluate(closes)
        if result['status'] == 'DATA_REQUIRED':
            missing = [
                hourly_close(stamp).strftime('%Y-%m-%d %H:%M IST') if hourly else str(stamp)
                for stamp, close in zip(window, closes) if valid_close(close) is None
            ]
            first_date = window[0].date() if hourly else window[0]
            if hourly and not provider_key:
                result['reason'] = 'Upstox has no verified instrument mapping for this ticker.'
            elif listed and listed > first_date:
                result['reason'] = f'Listed {listed}. This filter needs {needed} completed {unit} closes.'
            elif missing:
                more = f" (+{len(missing) - 3} more)" if len(missing) > 3 else ''
                latest = 'Latest close is unavailable. ' if valid_close(closes[-1]) is None else ''
                result['reason'] = f"{latest}Missing {unit} closes: {', '.join(missing[:3])}{more}"
        close = valid_close(history.get(target))
        previous_close = valid_close(history.get(previous))
        change = close - previous_close if close is not None and previous_close is not None else None
        rows.append({
            'symbol': symbol, 'name': name, 'as_of_date': str(target_date),
            'as_of_time': signal_time, 'close': close, 'prev_close': previous_close,
            'previous_date': str(previous_date) if previous_date else None, 'previous_time': previous_time,
            'change': change, 'change_pct': change / previous_close * 100 if change is not None else None,
            **result,
        })
    counts = {key: sum(row['status'] == key for row in rows) for key in ('MATCH', 'NO_MATCH', 'DATA_REQUIRED')}
    return {
        'as_of_date': str(target_date), 'as_of_time': signal_time,
        'as_of_duration_minutes': int(hourly_duration(target) / MINUTE) if hourly else None,
        'expected_date': None if hourly else latest_completed_market_date(now)[0],
        'checked_at': now.isoformat(), 'status': 'COMPLETE' if rows else 'NO_DATA',
        'universe': universe, 'rows': rows,
        'coverage': {
            'total': len(rows), 'evaluated': counts['MATCH'] + counts['NO_MATCH'],
            'needs_data': counts['DATA_REQUIRED'], 'matches': counts['MATCH'],
        },
        'settings': settings,
        'source': (
            'Stored Upstox hourly bars, complete minute buckets and NSE stock bulk closing minutes' if hourly
            else 'india.prices · stored NSE daily closes · no split adjustment applied here'
        ),
    }


@router.get('/sma')
def sma_results(condition: str = 'cross_above', period: int = 20, long_period: int = 200,
                proximity_pct: float = Query(1.0, gt=0, le=10), index_name: str | None = None,
                timeframe: Literal['1D', '1H'] = '1D', db: Session = Depends(get_db)):
    try:
        return screen_sma(db, condition=condition, period=period, long_period=long_period,
                          proximity_pct=proximity_pct, index_name=index_name, timeframe=timeframe)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.post('/sma/custom')
def custom_results(settings: CustomSma, db: Session = Depends(get_db)):
    def evaluate(closes):
        return evaluate_custom(closes, settings)

    try:
        return _screen(db, settings.timeframe, settings.index_name, settings.required_bars,
                       evaluate, settings.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.get('/delivery')
def delivery_results(condition: str, index_name: str | None = None, db: Session = Depends(get_db)):
    rule = DELIVERY_CONDITIONS.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown delivery condition')
    now = datetime.now(IST)
    expected, _ = latest_completed_market_date(now)
    dates = _daily_window(db, now, 21)
    if not dates:
        return {
            'as_of_date': None, 'expected_date': expected, 'rows': [],
            'coverage': {'total': 0, 'evaluated': 0, 'needs_data': 0, 'matches': 0},
        }
    target = dates[-1]
    regular_signal_session = False
    try:
        years = {day.year for day in dates}
        verified_sessions = [
            session for year in sorted(years)
            for session in build_nse_capital_market_calendar(year).sessions
            if session.trading_date <= target
        ]
        verified_dates = [session.trading_date for session in verified_sessions]
        regular_signal_session = bool(
            verified_sessions and verified_dates[-1] == target and verified_sessions[-1].kind == SessionKind.REGULAR
        )
        if target in verified_dates and len(verified_dates) >= 21:
            dates = verified_dates[-21:]
    except ValueError:
        # Preserve stored session coverage for years without a verified calendar.
        pass
    try:
        symbols = screen_universe(db, index_name, target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    names = dict(db.execute(select(NseSymbol.symbol, NseSymbol.name)).all())
    prices = defaultdict(dict)
    regular_dates = regular_delivery_dates(target)
    query = select(Price.symbol, Price.date, Price.close, Price.volume, Price.deliv_pct, Price.deliv_qty).where(
        Price.symbol.in_(symbols), Price.date.in_(set(dates) | set(regular_dates)),
    )
    for row in db.execute(query).yield_per(5000):
        prices[row.symbol][row.date] = row
    rows = []
    for symbol in symbols:
        observations = [prices[symbol].get(day) for day in dates]
        result = evaluate_delivery(
            rule, observations,
            regular_history=[prices[symbol].get(day) for day in regular_dates],
            regular_signal_session=regular_signal_session,
        )
        latest = observations[-1]
        if result['status'] == 'DATA_REQUIRED':
            if condition == 'rising_3' and not regular_signal_session:
                result['reason'] = 'The signal date is not a verified regular trading session.'
            elif latest is None or not latest.volume:
                result['reason'] = 'No traded-volume record in the stored NSE file for this session.'
            elif latest.deliv_pct is None and result['delivery_pct'] is None:
                result['reason'] = 'The stored NSE file has traded volume but no delivery percentage for this stock.'
        rows.append({'symbol': symbol, 'name': names.get(symbol), **result})
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    result = {
        'as_of_date': target, 'expected_date': expected, 'rows': rows,
        'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }
    if condition != DELIVERY_ACTIVITY:
        return result
    reference_lists = {}
    unavailable = []
    for key, label in ((STOCKEZEE_DELIVERY_AVERAGE, 'Delivery %'), ('stockezee_quantity_spike', 'Delivery Quantity')):
        try:
            reference_lists[key], _ = stockezee_reference_list(key, target)
        except StockeZeeError:
            unavailable.append(label)
    if unavailable:
        result['notice'] = f"Same-session StockeZee results unavailable for {' and '.join(unavailable)}."
    percentage_reference = set(reference_lists.get(STOCKEZEE_DELIVERY_AVERAGE, ()))
    quantity_reference = set(reference_lists.get('stockezee_quantity_spike', ()))
    return _include_delivery_references(result, percentage_reference, quantity_reference, all_stocks=not index_name)


def _include_delivery_references(result, percentage_reference, quantity_reference, *, all_stocks):
    local_rows = {row['symbol']: row.get('reason') for row in result['rows']}
    result['local_coverage'] = result['coverage'].copy()
    result = _include_stockezee_matches(result, percentage_reference | quantity_reference, all_stocks=all_stocks)
    for row in result['rows']:
        if row.get('stockezee_match'):
            symbol = row['symbol']
            row['stockezee_percentage_match'] = symbol in percentage_reference
            row['stockezee_quantity_match'] = symbol in quantity_reference
            row['outside_jovado_universe'] = symbol not in local_rows
            row['reason'] = local_rows.get(symbol, 'Outside the JOVADO scan universe.')
    return result

@router.get('/ohlc')
def ohlc_results(condition: str, index_name: str | None = None, db: Session = Depends(get_db),
                 eq_only: bool = False):
    rule = OHLC_CONDITIONS.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown OHLC condition')
    if eq_only and condition not in {'gap_up', 'gap_down'}:
        raise HTTPException(status_code=422, detail='EQ series filtering is available for Gap Up and Gap Down.')
    return _daily_ohlc_results(
        db, rule, index_name, eq_only=eq_only,
        show_candles=condition in {'bullish_reversal', 'bullish_reversal_early', 'price_volume_up'},
    )


@router.get('/candlestick')
def candlestick_results(condition: str, index_name: str | None = None, db: Session = Depends(get_db),
                        timeframe: Literal['1D', '1H'] = '1D'):
    rule = CANDLESTICK_CONDITIONS.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown candlestick pattern')
    if timeframe == '1H':
        return _hourly_ohlc_results(db, rule, index_name, show_candles=True)
    return _daily_ohlc_results(db, rule, index_name, show_candles=True)


def _include_stockezee_matches(result, reference, *, all_stocks):
    rows = {row['symbol']: row for row in result['rows']}
    for symbol in sorted(reference):
        row = rows.get(symbol)
        if row is None:
            if not all_stocks:
                continue
            row = {'symbol': symbol, 'name': None, 'close': None, 'status': 'DATA_REQUIRED'}
            rows[symbol] = row
        row['jovado_status'] = row['status']
        row['stockezee_match'] = True
        row['status'] = 'MATCH'
        row['reason'] = None
    result['rows'] = list(rows.values())
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows.values())
    result['coverage'] = {
        'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
        'matches': sum(row['status'] == 'MATCH' for row in rows.values()),
    }
    return result


@router.get('/price-action')
def price_action_results(condition: str, index_name: str | None = None,
                         opening_minutes: Literal['5', '15', '30'] = '15', db: Session = Depends(get_db),
                         timeframe: Literal['1D', '1H'] = '1D'):
    if condition == ORB_CARD['id']:
        if timeframe == '1H':
            raise HTTPException(status_code=422, detail='Opening Range Breakout uses completed one-minute candles.')
        return _opening_range_results(db, index_name, int(opening_minutes), datetime.now(IST))
    if condition == STOCKEZEE_PREVIOUS_DAY_HIGH.id and timeframe == '1D':
        return _daily_ohlc_results(db, STOCKEZEE_PREVIOUS_DAY_HIGH, index_name)
    conditions = HOURLY_PRICE_ACTION_CONDITIONS if timeframe == '1H' else DAILY_PRICE_ACTION_CONDITIONS
    rule = conditions.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown price-action condition')
    if timeframe == '1H':
        return _hourly_ohlc_results(db, rule, index_name)
    return _daily_ohlc_results(db, rule, index_name)


def _daily_ohlc_results(db, rule, index_name, *, show_candles=False, eq_only=False):
    now = datetime.now(IST)
    expected, _ = latest_completed_market_date(now)
    stored_dates = _daily_window(db, now, 2)
    if not stored_dates:
        return {
            'as_of_date': None, 'expected_date': expected, 'rows': [],
            'coverage': {'total': 0, 'evaluated': 0, 'needs_data': 0, 'matches': 0},
        }
    target = stored_dates[-1]
    try:
        prior = reference_sessions(rule, target)
        symbols = screen_universe(db, index_name, target, eq_only=eq_only)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        previous = reference_sessions(OHLC_CONDITIONS['gap_up'], target)[-1]
    except ValueError:
        previous = None
    dates = {*prior, target}
    if previous is not None:
        dates.add(previous)
    names = dict(db.execute(select(NseSymbol.symbol, NseSymbol.name)).all())
    prices = defaultdict(dict)
    query = select(Price.symbol, Price.date, Price.open, Price.high, Price.low, Price.close, Price.volume).where(
        Price.symbol.in_(symbols), Price.date.in_(dates),
    )
    for row in db.execute(query).yield_per(5000):
        prices[row.symbol][row.date] = row
    rows = []
    for symbol in symbols:
        history = prices[symbol]
        result = evaluate_ohlc(rule, history.get(target), [history.get(day) for day in prior],
                               history.get(previous))
        row = {'symbol': symbol, 'name': names.get(symbol), **result}
        if show_candles:
            candles = []
            for day in [*prior, target]:
                bar = history.get(day)
                candles.append({
                    'date': day,
                    **{field: valid_close(getattr(bar, field, None)) for field in ('open', 'high', 'low', 'close')},
                    'volume': getattr(bar, 'volume', None),
                })
            row['signal_candles'] = candles
        rows.append(row)
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': target, 'expected_date': expected, 'rows': rows,
        'reference_from': prior[0] if prior else None, 'reference_to': prior[-1] if prior else None,
        'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }


def _hourly_ohlc_results(db, rule, index_name, *, show_candles=False, as_of=None):
    now = as_of or datetime.now(IST)
    needed = max(rule.lookback + 1, 2)
    try:
        # Include one extra window in case the verified 55-minute Muhurat
        # session lies within the lookback.
        windows = [stamp for stamp in hourly_windows(now, needed + 1) if hourly_duration(stamp) == HOUR][-needed:]
        target = windows[-1] if windows else None
        symbols = screen_universe(db, index_name, target.date()) if target is not None else []
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    names = dict(db.execute(select(NseSymbol.symbol, NseSymbol.name).where(NseSymbol.symbol.in_(symbols))).all())
    histories = read_hourly_ohlc(db, symbols, windows, now)
    prior = windows[-rule.lookback - 1:-1] if rule.lookback else []
    previous = windows[-2] if len(windows) > 1 else None
    rows = []
    for symbol in symbols:
        history = histories[symbol]
        references = [None] * (rule.lookback - len(prior)) + [history.get(stamp) for stamp in prior]
        result = evaluate_ohlc(rule, history.get(target), references, history.get(previous), unit="candle")
        row = {'symbol': symbol, 'name': names.get(symbol), **result}
        if show_candles:
            row['signal_candles'] = [
                {
                    'date': hourly_close(stamp).isoformat(),
                    **{field: valid_close(getattr(history.get(stamp), field, None))
                       for field in ('open', 'high', 'low', 'close')},
                    'volume': getattr(history.get(stamp), 'volume', None),
                }
                for stamp in [*prior, target]
            ]
        rows.append(row)
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': target.date() if target is not None else None,
        'expected_date': None, 'as_of_time': hourly_close(target).isoformat() if target is not None else None,
        'reference_from': hourly_close(prior[0]).isoformat() if prior else None,
        'reference_to': hourly_close(prior[-1]).isoformat() if prior else None,
        'source': 'Upstox native 1H OHLC, complete minute buckets or two completed half-hours',
        'rows': rows, 'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }


def _opening_range_results(db, index_name, opening_minutes, now):
    try:
        calendar = build_nse_capital_market_calendar(now.year)
        if now.date() in calendar.pending_special_session_dates:
            raise ValueError("Today's NSE session timing is unverified.")
        days = [session.trading_date for session in calendar.sessions if session.trading_date <= now.date()]
        if not days:
            days = [session.trading_date for session in build_nse_capital_market_calendar(now.year - 1).sessions]
        target = days[-1]
        session = EquitySessionPolicy().resolve("", target)
        symbols = screen_universe(db, index_name, target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Allow the live collector to receive and persist the minute before
    # targeting it, and keep all stocks on the same observed minute.
    closed_through = min((now - timedelta(seconds=75)).replace(second=0, microsecond=0), session.continuous_close)
    opening = [session.opens_at + step * MINUTE for step in range(opening_minutes)]
    latest = closed_through - MINUTE
    ready = latest > opening[-1]
    history = defaultdict(dict)
    if ready:
        candle = IntradayCandle
        query = select(candle.symbol, candle.ts, candle.open, candle.high, candle.low, candle.close, candle.volume).where(
            candle.symbol.in_(symbols), candle.timeframe == "1minute", candle.source == "upstox_v3",
            candle.ts.in_([*opening, latest]), candle.fetched_at >= candle.ts + MINUTE, candle.fetched_at <= now,
        )
        for bar in db.execute(query).yield_per(5000):
            history[bar.symbol][bar.ts] = bar
    names = dict(db.execute(select(NseSymbol.symbol, NseSymbol.name).where(NseSymbol.symbol.in_(symbols))).all())
    rows = [
        {'symbol': symbol, 'name': names.get(symbol), **evaluate_opening_range(
            [history[symbol].get(stamp) for stamp in opening], history[symbol].get(latest),
        )}
        for symbol in symbols
    ]
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': target, 'expected_date': target,
        'as_of_time': closed_through.isoformat() if ready else None,
        'notice': None if ready else f"Waiting for the first close after the {opening_minutes}-minute opening range.",
        'rows': rows, 'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }

@router.get('/volume')
def volume_results(condition: str, index_name: str | None = None, db: Session = Depends(get_db)):
    rule = VOLUME_CONDITIONS.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown volume condition')
    now = datetime.now(IST)
    expected, _ = latest_completed_market_date(now)
    stored = _daily_window(db, now, 1)
    if not stored:
        return {
            'as_of_date': None, 'expected_date': expected, 'rows': [],
            'coverage': {'total': 0, 'evaluated': 0, 'needs_data': 0, 'matches': 0},
        }
    target = stored[-1]
    try:
        dates = [*reference_dates(target, rule.required_sessions - 1), target]
        symbols = screen_universe(db, index_name, target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    names = dict(db.execute(select(NseSymbol.symbol, NseSymbol.name)
                            .where(NseSymbol.symbol.in_(symbols))).all())
    prices = defaultdict(dict)
    query = select(Price.symbol, Price.date, Price.high, Price.low, Price.close, Price.volume).where(
        Price.symbol.in_(symbols), Price.date.in_(dates),
    )
    for row in db.execute(query).yield_per(5000):
        prices[row.symbol][row.date] = row
    rows = [
        {'symbol': symbol, 'name': names.get(symbol),
         **evaluate_volume(rule, [prices[symbol].get(day) for day in dates], dates)}
        for symbol in symbols
    ]
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': target, 'expected_date': expected, 'rows': rows,
        'reference_from': dates[0], 'reference_to': dates[-1],
        'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }


@router.get('/stockezee-reference')
def stockezee_reference(condition: Literal[
    'stockezee_low_delivery', 'stockezee_quantity_spike', 'stockezee_previous_day_high', 'stockezee_delivery_above_20d',
], session: date):
    try:
        symbols, source = stockezee_reference_list(condition, session)
    except StockeZeeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {'as_of_date': session, 'symbols': sorted(symbols), 'source': source}


@router.get('/trend')
def trend_results(condition: str, index_name: str | None = None, db: Session = Depends(get_db)):
    rule = TREND_CONDITIONS.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown trend condition')
    now = datetime.now(IST)
    expected, _ = latest_completed_market_date(now)
    stored = _daily_window(db, now, 1)
    if not stored:
        return {
            'as_of_date': None, 'expected_date': expected, 'rows': [],
            'coverage': {'total': 0, 'evaluated': 0, 'needs_data': 0, 'matches': 0},
        }
    target = stored[-1]
    try:
        dates = [*reference_dates(target, TREND_HISTORY_SESSIONS - 1), target]
        symbols = screen_universe(db, index_name, target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    metadata = {
        symbol: (name, listed) for symbol, name, listed in db.execute(
            select(NseSymbol.symbol, NseSymbol.name, NseSymbol.listed).where(NseSymbol.symbol.in_(symbols))
        )
    }
    prices = defaultdict(dict)
    query = select(Price.symbol, Price.date, Price.open, Price.high, Price.low, Price.close, Price.volume).where(
        Price.symbol.in_(symbols), Price.date.in_(dates),
    )
    for row in db.execute(query).yield_per(5000):
        prices[row.symbol][row.date] = row
    rows = []
    for symbol in symbols:
        name, listed = metadata.get(symbol, (None, None))
        sessions = [day for day in dates if listed is None or day >= listed]
        result = evaluate_trend(rule, [prices[symbol].get(day) for day in sessions], sessions)
        rows.append({'symbol': symbol, 'name': name, **result})
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': target, 'expected_date': expected, 'rows': rows,
        'reference_from': dates[0], 'reference_to': dates[-1],
        'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }


@router.get('/oscillators')
def rsi_results(condition: str, index_name: str | None = None, db: Session = Depends(get_db),
                timeframe: Literal['1D', '1H'] = '1D'):
    if condition not in RSI_CONDITIONS:
        raise HTTPException(status_code=422, detail='Unknown RSI condition')

    if timeframe == '1H':
        def evaluate(closes):
            return evaluate_rsi_closes(condition, closes, unit='hourly', history_required=RSI_HISTORY_HOURS)

        try:
            return _screen(db, timeframe, index_name, RSI_HISTORY_HOURS, evaluate,
                           {'condition': condition, 'timeframe': timeframe})
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    now = datetime.now(IST)
    expected, _ = latest_completed_market_date(now)
    stored = _daily_window(db, now, 1)
    if not stored:
        return {
            'as_of_date': None, 'expected_date': expected, 'rows': [],
            'coverage': {'total': 0, 'evaluated': 0, 'needs_data': 0, 'matches': 0},
        }
    target = stored[-1]
    try:
        dates = [*reference_dates(target, RSI_HISTORY_SESSIONS - 1), target]
        symbols = screen_universe(db, index_name, target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    metadata = {
        symbol: (name, listed) for symbol, name, listed in db.execute(
            select(NseSymbol.symbol, NseSymbol.name, NseSymbol.listed).where(NseSymbol.symbol.in_(symbols))
        )
    }
    closes = _read_daily_closes(db, symbols, dates)
    rows = [
        {'symbol': symbol, 'name': name, **evaluate_rsi(condition, dates, closes.get(symbol, {}), listed)}
        for symbol in symbols
        for name, listed in [metadata.get(symbol, (None, None))]
    ]
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': target, 'expected_date': expected, 'rows': rows,
        'reference_from': dates[0], 'reference_to': dates[-1],
        'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }
