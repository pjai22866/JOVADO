"""Read-only technical screening over stored NSE data."""
from collections import defaultdict
from datetime import datetime, timedelta
import re
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models.index_constituents import IndexConstituent, IndexMeta
from app.db.models.nse_symbols import NseSymbol
from app.db.models.prices import Price
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.domains.technical_screener.custom import CustomSma, evaluate_custom
from app.domains.technical_screener.delivery import DELIVERY_CONDITIONS, evaluate_delivery
from app.domains.technical_screener.hourly import MINUTE, hourly_close, hourly_duration, hourly_windows, read_hourly_closes
from app.domains.technical_screener.ohlc import OHLC_CONDITIONS, evaluate_ohlc, reference_sessions
from app.domains.technical_screener.sma import PERIODS_BY_TIMEFRAME, SMA_CONDITIONS, SMA_PERIODS, evaluate_sma, valid_close, validate

from app.services.market_data_freshness import latest_completed_market_date

router = APIRouter(prefix='/api/technical-screener', tags=['technical-screener'])
IST = ZoneInfo('Asia/Kolkata')
# NSE uses EQ/BE/BZ for both shares and ETFs. The cash mapping identifies
# fund units by their non-company ISIN even when the series is shared.
STOCK_SERIES = ('EQ', 'BE', 'BZ', 'SM', 'ST', 'SZ')
RIGHTS_SUFFIX = re.compile(r'-RE[0-9]*$')


@router.get('/catalog')
def catalog():
    return {
        'families': [{
            'id': 'sma', 'label': 'Simple moving average', 'periods': SMA_PERIODS,
            'periods_by_timeframe': PERIODS_BY_TIMEFRAME,
            'conditions': [{'id': key, 'label': label} for key, label in SMA_CONDITIONS],
        }, {
            'id': 'delivery', 'label': 'Delivery', 'timeframes': ['1D'],
            'conditions': [rule.card() for rule in DELIVERY_CONDITIONS.values()],
        }, {
            'id': 'ohlc', 'label': 'OHLC', 'timeframes': ['1D'],
            'conditions': [rule.card() for rule in OHLC_CONDITIONS.values()],
        }],
        'timeframes': list(PERIODS_BY_TIMEFRAME),
        'source': 'NSE daily and Upstox hourly candles stored in JOVADO',
    }


def screen_universe(db, index_name, target_date):
    stocks = select(NseSymbol.symbol, NseSymbol.upstox_instrument_key).where(
        NseSymbol.series.in_(STOCK_SERIES),
        NseSymbol.listed.is_(None) | (NseSymbol.listed <= target_date),
        NseSymbol.retired_on.is_(None) | (NseSymbol.retired_on > target_date),
        NseSymbol.upstox_instrument_key.startswith('NSE_EQ|INE', autoescape=True)
        | (NseSymbol.upstox_instrument_key.is_(None) & NseSymbol.listed.is_not(None)),
    )
    if index_name:
        if db.get(IndexMeta, index_name) is None:
            raise ValueError('Unknown index universe')
        members = select(IndexConstituent.symbol).where(IndexConstituent.index_name == index_name)
        if db.scalar(members.limit(1)) is None:
            raise ValueError('Constituents are unavailable for this index; choose another universe')
        stocks = stocks.where(NseSymbol.symbol.in_(members))

    # A dated NSE listing can be used without a broker key. Rights
    # entitlements can share the BE series with trade-to-trade stocks.
    return [
        symbol for symbol, key in db.execute(stocks.order_by(NseSymbol.symbol))
        if key is not None or not RIGHTS_SUFFIX.search(symbol)
    ]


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
            'Stored Upstox hourly bars and complete minute buckets' if hourly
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
    try:
        years = {day.year for day in dates}
        verified_dates = [
            session.trading_date for year in sorted(years)
            for session in build_nse_capital_market_calendar(year).sessions
            if session.trading_date <= target
        ]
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
    query = select(Price.symbol, Price.date, Price.close, Price.volume, Price.deliv_pct).where(
        Price.symbol.in_(symbols), Price.date.in_(dates),
    )
    for row in db.execute(query).yield_per(5000):
        prices[row.symbol][row.date] = row
    rows = []
    for symbol in symbols:
        observations = [prices[symbol].get(day) for day in dates]
        result = evaluate_delivery(rule, observations)
        latest = observations[-1]
        if result['status'] == 'DATA_REQUIRED':
            if latest is None or not latest.volume:
                result['reason'] = 'No traded-volume record in the stored NSE file for this session.'
            elif latest.deliv_pct is None and result['delivery_pct'] is None:
                result['reason'] = 'The stored NSE file has traded volume but no delivery percentage for this stock.'
        rows.append({'symbol': symbol, 'name': names.get(symbol), **result})
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': target, 'expected_date': expected, 'rows': rows,
        'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }

@router.get('/ohlc')
def ohlc_results(condition: str, index_name: str | None = None, db: Session = Depends(get_db)):
    rule = OHLC_CONDITIONS.get(condition)
    if rule is None:
        raise HTTPException(status_code=422, detail='Unknown OHLC condition')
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
        symbols = screen_universe(db, index_name, target)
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
    rows = [
        {'symbol': symbol, 'name': names.get(symbol),
         **evaluate_ohlc(rule, prices[symbol].get(target), [prices[symbol].get(day) for day in prior],
                         prices[symbol].get(previous))}
        for symbol in symbols
    ]
    missing = sum(row['status'] == 'DATA_REQUIRED' for row in rows)
    return {
        'as_of_date': target, 'expected_date': expected, 'rows': rows,
        'reference_from': prior[0] if prior else None, 'reference_to': prior[-1] if prior else None,
        'coverage': {
            'total': len(rows), 'evaluated': len(rows) - missing, 'needs_data': missing,
            'matches': sum(row['status'] == 'MATCH' for row in rows),
        },
    }
