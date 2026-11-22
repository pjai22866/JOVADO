"""Read-only technical screening over stored NSE data."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from math import isfinite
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
from app.domains.technical_screener.custom_daily import CustomDaily, combine_checks, rule_check
from app.domains.technical_screener.delivery import (
    DELIVERY_ACTIVITY, DELIVERY_CONDITIONS, STOCKEZEE_DELIVERY_AVERAGE, evaluate_delivery, regular_delivery_dates,
)
from app.domains.technical_screener.hourly import (
    HOUR, MINUTE, hourly_close, hourly_duration, hourly_windows, read_hourly_closes, read_hourly_ohlc,
    read_complete_minute_bars,
)
from app.domains.technical_screener.ohlc import OHLC_CONDITIONS, evaluate_ohlc, reference_dates, reference_sessions, valid_ohlc
from app.domains.technical_screener.patterns import (
    CANDLESTICK_CONDITIONS, DAILY_PRICE_ACTION_CONDITIONS, HOURLY_PRICE_ACTION_CONDITIONS, ORB_CARD,
    STOCKEZEE_PREVIOUS_DAY_HIGH, evaluate_opening_range,
)
from app.domains.technical_screener.relative_strength import RS_CARDS, screen_relative_strength
from app.domains.technical_screener.rsi import RSI_CONDITIONS, RSI_HISTORY_HOURS, RSI_HISTORY_SESSIONS, evaluate_rsi, evaluate_rsi_closes, rsi_period
from app.domains.technical_screener.sma import PERIODS_BY_TIMEFRAME, SMA_CONDITIONS, SMA_PERIODS, evaluate_sma, valid_close, validate
from app.domains.technical_screener.stockezee import (
    StockeZeeError, stockezee_candlestick_symbols, stockezee_reference_list,
)
from app.domains.technical_screener.trend import TREND_CONDITIONS, TREND_HISTORY_SESSIONS, evaluate_trend
from app.domains.technical_screener.universe import stock_universe_rows

from app.domains.technical_screener.volume import VOLUME_CONDITIONS, evaluate_volume
from app.domains.technical_screener.vwap import VWAP_CARDS, VWAP_INTERVAL, evaluate_session_vwap

from app.services.market_data_freshness import latest_completed_market_date
from app.services.opening_range_sync import OPENING_RANGE_SETTLE_DELAY, OPENING_RANGE_TIMEFRAME

router = APIRouter(prefix='/api/technical-screener', tags=['technical-screener'])
IST = ZoneInfo('Asia/Kolkata')
VOLUME_SHOCKER = {
    'id': 'volume_shocker', 'title': 'Volume Shocker', 'group': 'Intraday Volume',
    'description': 'Current traded volume at least 2× its historical average at the same time of day.',
}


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
            'id': 'relative-strength', 'label': 'Relative Strength', 'timeframes': ['1D'],
            'conditions': RS_CARDS,
        }, {
            'id': 'vwap', 'label': 'VWAP', 'timeframes': ['15m'],
            'conditions': list(VWAP_CARDS.values()),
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
            'conditions': [VOLUME_SHOCKER, *[rule.card() for rule in VOLUME_CONDITIONS.values()]],
        }, {
            'id': 'oscillators', 'label': 'Overbought / Sold', 'timeframes': ['1D', '1H'],
            'conditions': [dict(id=key, title=title, group=group, description=description, period=rsi_period(key))
                           for key, (title, group, description) in RSI_CONDITIONS.items()],
        }],
        'timeframes': list(PERIODS_BY_TIMEFRAME),
        'source': 'NSE daily and Upstox hourly candles stored in TradON',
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


@router.get('/relative-strength')
def relative_strength_results(db: Session = Depends(get_db)):
    return screen_relative_strength(db)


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
    result = _daily_delivery_results(db, condition, index_name)
    target = result['as_of_date']
    if condition != DELIVERY_ACTIVITY or target is None:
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


def _daily_delivery_results(db, condition, index_name, as_of=None):
    rule = DELIVERY_CONDITIONS.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown delivery condition')
    now = as_of or datetime.now(IST)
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
    query = select(Price.symbol, Price.date, Price.close, Price.volume, Price.deliv_pct, Price.deliv_qty, Price.series).where(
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
    return result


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
            row['reason'] = local_rows.get(symbol, 'Outside the TradON scan universe.')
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
    result = _daily_ohlc_results(db, rule, index_name, show_candles=True)
    if result['as_of_date'] is None:
        return result
    try:
        reference = stockezee_candlestick_symbols(condition, result['as_of_date'])
    except StockeZeeError as exc:
        result['notice'] = f"{exc} Showing TradON matches."
        return result
    return _include_stockezee_matches(result, reference, all_stocks=not index_name)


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
                         timeframe: Literal['1D', '1H'] = '1D', volume_shocker: bool = False):
    if condition == ORB_CARD['id']:
        if timeframe == '1H':
            raise HTTPException(status_code=422, detail='Opening Range Breakout uses completed one-minute candles.')
        return _opening_range_results(db, index_name, int(opening_minutes), datetime.now(IST),
                                      volume_shocker=volume_shocker)
    if condition == STOCKEZEE_PREVIOUS_DAY_HIGH.id and timeframe == '1D':
        return _daily_ohlc_results(db, STOCKEZEE_PREVIOUS_DAY_HIGH, index_name)
    conditions = HOURLY_PRICE_ACTION_CONDITIONS if timeframe == '1H' else DAILY_PRICE_ACTION_CONDITIONS
    rule = conditions.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown price-action condition')
    if timeframe == '1H':
        return _hourly_ohlc_results(db, rule, index_name)
    return _daily_ohlc_results(db, rule, index_name)


def _daily_ohlc_results(db, rule, index_name, *, show_candles=False, eq_only=False, as_of=None):
    now = as_of or datetime.now(IST)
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


def _latest_intraday_session(now):
    calendar = build_nse_capital_market_calendar(now.year)
    if now.date() in calendar.pending_special_session_dates:
        raise ValueError("Today's NSE session timing is unverified.")
    days = [session.trading_date for session in calendar.sessions if session.trading_date <= now.date()]
    if not days:
        days = [session.trading_date for session in build_nse_capital_market_calendar(now.year - 1).sessions]
    target = days[-1]
    session = EquitySessionPolicy().resolve("", target)
    return session


def _opening_range_results(db, index_name, opening_minutes, now, *, volume_shocker=False, restrict_symbols=None):
    try:
        session = _latest_intraday_session(now)
        target = session.opens_at.date()
        symbols = sorted(restrict_symbols) if restrict_symbols is not None else screen_universe(db, index_name, target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Allow the live collector to receive and persist the minute before
    # targeting it, and keep all stocks on the same observed minute.
    closed_through = min((now - timedelta(seconds=75)).replace(second=0, microsecond=0), session.continuous_close)
    opening = [session.opens_at + step * MINUTE for step in range(opening_minutes)]
    latest = closed_through - MINUTE
    ready = latest > opening[-1]
    history = defaultdict(dict)
    fallback = {}
    if ready:
        candle = IntradayCandle
        query = select(candle.symbol, candle.ts, candle.open, candle.high, candle.low, candle.close, candle.volume).where(
            candle.symbol.in_(symbols), candle.timeframe == "1minute", candle.source == "upstox_v3",
            candle.ts.in_([*opening, latest]), candle.fetched_at >= candle.ts + MINUTE, candle.fetched_at <= now,
        )
        for bar in db.execute(query).yield_per(5000):
            history[bar.symbol][bar.ts] = bar
        if opening_minutes == 15:
            stored = select(candle.symbol, candle.ts, candle.open, candle.high, candle.low, candle.close, candle.volume).where(
                candle.symbol.in_(symbols), candle.timeframe == OPENING_RANGE_TIMEFRAME,
                candle.source == "upstox_v3", candle.ts == opening[0],
                candle.fetched_at >= opening[-1] + MINUTE + OPENING_RANGE_SETTLE_DELAY, candle.fetched_at <= now,
                candle.volume > 0, candle.volume < float("inf"),
            )
            fallback = {bar.symbol: bar for bar in db.execute(stored).yield_per(5000)}
    names = dict(db.execute(select(NseSymbol.symbol, NseSymbol.name).where(NseSymbol.symbol.in_(symbols))).all())
    _, volume_rows = _intraday_volume_snapshot(now, target) if volume_shocker and ready else (None, {})
    rows = [
        {'symbol': symbol, 'name': names.get(symbol), **evaluate_opening_range(
            [history[symbol].get(stamp) for stamp in opening], history[symbol].get(latest),
            fallback.get(symbol),
        )}
        for symbol in symbols
    ]
    if volume_shocker:
        for row in rows:
            if row['status'] != 'MATCH':
                continue
            volume = _volume_shocker_row(volume_rows.get(row['symbol']))
            row.update({key: volume[key] for key in ('relative_volume', 'relative_volume_sessions', 'volume_as_of')})
            row.update(status=volume['status'], reason=volume['reason'])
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

@router.get('/vwap')
def vwap_results(condition: str, index_name: str | None = None, db: Session = Depends(get_db)):
    if condition not in VWAP_CARDS:
        raise HTTPException(status_code=422, detail='Unknown VWAP condition')
    now = datetime.now(IST)
    try:
        session = _latest_intraday_session(now)
        target = session.opens_at.date()
        symbols = screen_universe(db, index_name, target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    end = min(now - timedelta(seconds=75), session.continuous_close)
    count = max(0, (end - session.opens_at) // VWAP_INTERVAL)
    windows = [session.opens_at + position * VWAP_INTERVAL for position in range(count)]
    history = defaultdict(dict)
    if count >= 2 and symbols:
        candle = IntradayCandle
        native = select(candle.symbol, candle.ts, candle.open, candle.high, candle.low, candle.close, candle.volume).where(
            candle.symbol.in_(symbols), candle.ts.in_(windows), candle.timeframe == OPENING_RANGE_TIMEFRAME,
            candle.source == 'upstox_v3', candle.fetched_at <= now,
            candle.fetched_at >= candle.ts + VWAP_INTERVAL + OPENING_RANGE_SETTLE_DELAY,
            candle.volume >= 0, candle.volume < float('inf'),
        )
        for row in db.execute(native).yield_per(5000):
            if (bar := valid_ohlc(row)) is not None:
                history[row.symbol][row.ts] = bar
        missing = [symbol for symbol in symbols if len(history[symbol]) < count]
        if missing:
            read_complete_minute_bars(
                db, missing, windows, now, history, duration=VWAP_INTERVAL, allow_zero_volume=True,
            )

    names = dict(db.execute(select(NseSymbol.symbol, NseSymbol.name).where(NseSymbol.symbol.in_(symbols))).all())
    rows = [
        {'symbol': symbol, 'name': names.get(symbol), **evaluate_session_vwap(
            [history[symbol].get(stamp) for stamp in windows], cross_above=condition == 'cross_above',
        )}
        for symbol in symbols
    ]
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': target, 'expected_date': target,
        'as_of_time': (windows[-1] + VWAP_INTERVAL).isoformat() if windows else None,
        'notice': 'Waiting for two completed 15-minute candles in this session.' if count < 2 else None,
        'rows': rows, 'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }


@router.get('/volume')
def volume_results(condition: str, index_name: str | None = None, db: Session = Depends(get_db)):
    if condition == VOLUME_SHOCKER['id']:
        return _volume_shocker_results(db, index_name, datetime.now(IST))
    return _daily_volume_results(db, condition, index_name)


def _daily_volume_results(db, condition, index_name, as_of=None):
    rule = VOLUME_CONDITIONS.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown volume condition')
    now = as_of or datetime.now(IST)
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


def _intraday_volume_snapshot(now, day):
    if day != now.date():
        return None, {}
    from app.services.home_breadth import breadth_snapshot

    snapshot = breadth_snapshot()
    if not snapshot.get('usable') or not snapshot.get('is_market_open') or snapshot.get('session_date') != day.isoformat():
        return None, {}
    stocks = {}
    for row in snapshot.get('stocks', []):
        stamp = row.get('volume_as_of') or row.get('as_of')
        try:
            observed = datetime.fromisoformat(stamp)
            if not timedelta() <= now - observed <= timedelta(seconds=60):
                continue
        except (TypeError, ValueError):
            continue
        stocks[row['symbol']] = {**row, 'volume_as_of': stamp}
    return snapshot.get('as_of'), stocks


def _volume_shocker_row(stock):
    stock = stock or {}
    ratio = stock.get('relative_volume')
    usable = ratio is not None and isfinite(ratio) and ratio >= 0 and (stock.get('relative_volume_sessions') or 0) >= 5
    return {
        'close': stock.get('price'), 'volume': stock.get('volume'),
        'relative_volume': ratio if usable else None, 'relative_volume_sessions': stock.get('relative_volume_sessions'),
        'volume_as_of': stock.get('volume_as_of'),
        'status': ('MATCH' if ratio >= 2 else 'NO_MATCH') if usable else 'DATA_REQUIRED',
        'reason': None if usable else 'Current volume or five complete same-time history sessions are unavailable.',
    }


def _volume_shocker_results(db, index_name, now):
    try:
        symbols = screen_universe(db, index_name, now.date())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    names = dict(db.execute(select(NseSymbol.symbol, NseSymbol.name).where(NseSymbol.symbol.in_(symbols))).all())
    observed, stocks = _intraday_volume_snapshot(now, now.date())
    rows = [{'symbol': symbol, 'name': names.get(symbol), **_volume_shocker_row(stocks.get(symbol))}
            for symbol in symbols]
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': now.date(), 'expected_date': now.date(), 'as_of_time': observed,
        'notice': None if observed else 'Waiting for a current NSE volume snapshot.',
        'rows': rows, 'coverage': {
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
    return _daily_trend_results(db, condition, index_name)


def _daily_trend_results(db, condition, index_name, as_of=None):
    rule = TREND_CONDITIONS.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown trend condition')
    now = as_of or datetime.now(IST)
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

    return _daily_rsi_results(db, condition, index_name)


def _daily_rsi_results(db, condition, index_name, as_of=None):
    now = as_of or datetime.now(IST)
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


@router.get('/custom/daily/catalog')
def custom_daily_catalog():
    excluded = {
        'price-action': {ORB_CARD['id']},
        'volume': {VOLUME_SHOCKER['id']},
        'relative-strength': {'sector_leaders'},
    }
    additions = {
        'oscillators': [
            {'id': f'{prefix}_{bound}', 'title': f'RSI {period} {title}', 'parameter': 'rsi'}
            for prefix, period in [('rsi', 14), ('rsi_fast', 7)]
            for bound, title in [('minimum', 'at least'), ('maximum', 'at most')]
        ],
        'relative-strength': [
            {'id': 'nifty_outperformance', 'title': 'RS vs Nifty 50 above (%)', 'parameter': 'relative'},
            {'id': 'sector_outperformance', 'title': 'RS vs Sector above (%)', 'parameter': 'relative'},
        ],
    }
    return {
        'periods': SMA_PERIODS,
        'families': [
            {'id': family['id'], 'label': family['label'], 'conditions': [
                *[condition for condition in family['conditions']
                  if condition['id'] not in excluded.get(family['id'], set())],
                *additions.get(family['id'], []),
            ]}
            for family in catalog()['families'] if family['id'] != 'vwap'
        ],
    }


def _custom_daily_rule_batch(db, rule, index_name, now):
    family, condition = rule.family, rule.condition
    if family == 'sma':
        return screen_sma(db, condition=condition, period=rule.period, long_period=rule.long_period,
                          proximity_pct=rule.proximity_pct, index_name=index_name, as_of=now)
    if family == 'delivery':
        return _daily_delivery_results(db, condition, index_name, now)
    if family == 'trend':
        return _daily_trend_results(db, condition, index_name, now)
    if family == 'volume':
        return _daily_volume_results(db, condition, index_name, now)
    if family == 'oscillators':
        if rule.threshold is not None:
            condition = 'rsi_fast_above_70' if rsi_period(condition) == 7 else 'rsi_above_60'
        return _daily_rsi_results(db, condition, index_name, now)
    if family == 'relative-strength':
        return screen_relative_strength(db, now)

    rules = {'ohlc': OHLC_CONDITIONS, 'price-action': DAILY_PRICE_ACTION_CONDITIONS,
             'candlestick': CANDLESTICK_CONDITIONS}
    return _daily_ohlc_results(db, rules[family][condition], index_name, eq_only=rule.eq_only, as_of=now)


def _custom_daily_batch_key(rule):
    if rule.family == 'relative-strength':
        return (rule.family,)
    if rule.family == 'oscillators' and rule.threshold is not None:
        return rule.family, 'level', rsi_period(rule.condition)
    if rule.family == 'sma':
        return rule.family, rule.condition, rule.period, rule.long_period, rule.proximity_pct
    return rule.family, rule.condition, rule.eq_only


@router.post('/custom/daily')
def custom_daily_results(settings: CustomDaily, db: Session = Depends(get_db)):
    choices = {(family['id'], condition['id']): condition
               for family in custom_daily_catalog()['families'] for condition in family['conditions']}
    for group in settings.groups:
        for rule in group.rules:
            choice = choices.get((rule.family, rule.condition))
            if choice is None:
                raise HTTPException(422, 'Choose an available Daily screener rule.')
            parameter = choice.get('parameter')
            if bool(parameter) != (rule.threshold is not None):
                raise HTTPException(422, 'Check the threshold for the selected rule.')
            if parameter == 'rsi' and not 0 <= rule.threshold <= 100:
                raise HTTPException(422, 'RSI thresholds must be between 0 and 100.')
            if rule.eq_only and (rule.family != 'ohlc' or rule.condition not in {'gap_up', 'gap_down'}):
                raise HTTPException(422, 'EQ-only applies to OHLC gap rules.')
            if rule.family == 'sma':
                try:
                    validate(rule.condition, rule.period, rule.long_period, rule.proximity_pct)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc

    now = datetime.now(IST)
    expected, calendar_issue = latest_completed_market_date(now)
    stored = next(iter(_daily_window(db, now, 1)), None)
    if calendar_issue or expected is None or stored != expected:
        return {'as_of_date': None, 'expected_date': expected, 'latest_stored_date': stored,
                'reason': calendar_issue or 'Awaiting stored closes for the latest verified NSE session.',
                'rows': [], 'coverage': {'total': 0, 'evaluated': 0, 'needs_data': 0, 'matches': 0}}
    index_name = settings.index_name or None
    try:
        symbols = screen_universe(db, index_name, expected)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    batches = {}
    for group in settings.groups:
        for rule in group.rules:
            key = _custom_daily_batch_key(rule)
            if key in batches:
                continue
            try:
                batch = _custom_daily_rule_batch(db, rule, index_name, now)
            except HTTPException as exc:
                if exc.status_code != 422:
                    raise
                batches[key] = ({}, str(exc.detail))
                continue
            session = batch['as_of_date']
            # Sector comparisons can still be present when official Nifty 50 data is missing.
            if rule.family == 'relative-strength' and batch['expected_date'] == expected:
                session = expected
            if str(session) != str(expected):
                batches[key] = ({}, 'Rule data is unavailable for the target NSE session.')
                continue
            batches[key] = ({row['symbol']: row for row in batch['rows']}, None)

    rows = []
    for symbol in symbols:
        checks = []
        group_statuses = []
        for group in settings.groups:
            group_checks = []
            for rule in group.rules:
                records, issue = batches[_custom_daily_batch_key(rule)]
                if rule.eq_only and not issue and symbol not in records:
                    group_checks.append(['NO_MATCH', 'Stock is outside the EQ series filter.', {}])
                else:
                    group_checks.append(rule_check(rule, records.get(symbol), issue))
            checks.extend(group_checks)
            group_statuses.append(combine_checks(group.mode, [check[0] for check in group_checks]))
        rows.append({'symbol': symbol, 'status': combine_checks(settings.mode, group_statuses), 'checks': checks})

    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {'as_of_date': expected, 'expected_date': expected, 'latest_stored_date': stored, 'reason': None,
            'rows': rows, 'coverage': {'total': len(rows), 'evaluated': len(rows) - missing,
                                       'needs_data': missing, 'matches': sum(row['status'] == 'MATCH' for row in rows)}}


@router.get('/delivery-shortlist')
def delivery_shortlist(index_name: str | None = None, refresh: bool = False, db: Session = Depends(get_db)):
    from app.services.delivery_shortlist import get_delivery_shortlist
    try:
        return get_delivery_shortlist(db,index_name,refresh)
    except ValueError as exc:
        raise HTTPException(status_code=422,detail=str(exc)) from exc
