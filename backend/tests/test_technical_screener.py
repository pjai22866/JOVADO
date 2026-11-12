from datetime import date, timedelta
import math
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.db.models.prices import Price
from app.db.models.nse_symbols import NseSymbol
from app.db.models.index_constituents import IndexMeta, IndexConstituent
from app.api.technical_screener import delivery_results, screen_sma, screen_universe
from app.domains.technical_screener.sma import SMA_PERIODS, evaluate_sma


def evaluate(values, condition='cross_above', period=5, **kwargs):
    return evaluate_sma(values, condition=condition, period=period, **kwargs)


def test_approved_periods_and_exact_sma_65():
    assert SMA_PERIODS == (5, 10, 15, 20, 50, 65, 100, 200)
    result = evaluate(list(range(1, 66)), condition='above', period=65)
    assert result['rhs'] == 33
    assert result['status'] == 'MATCH'
    for period in (25, 30, 40):
        with pytest.raises(ValueError): evaluate([100] * 201, period=period)


def test_position_and_fresh_cross_are_different():
    assert evaluate([90, 100, 100, 100, 110, 120], 'above')['status'] == 'MATCH'
    assert evaluate([90, 100, 100, 100, 110, 120], 'cross_above')['status'] == 'NO_MATCH'
    crossed = evaluate([100, 100, 100, 100, 90, 110])
    assert crossed['status'] == 'MATCH'
    assert crossed['previous_lhs'] <= crossed['previous_rhs']
    assert crossed['lhs'] > crossed['rhs']
    assert evaluate([100, 100, 100, 100, 110, 90], 'cross_below')['status'] == 'MATCH'
    assert evaluate([100] * 6)['status'] == 'NO_MATCH'


def test_cross_uses_previous_sma_and_never_rounds_before_comparison():
    assert evaluate([100, 100, 100, 100, 100, 100.00001])['status'] == 'MATCH'
    # Today's SMA must not be substituted for yesterday's reference.
    result = evaluate([100, 100, 100, 100, 90, 95])
    assert result['previous_rhs'] == 98
    assert result['status'] == 'NO_MATCH'


def test_nearness_is_directional_and_configurable():
    values = [100] * 4 + [101]
    assert evaluate(values, 'near_above', proximity_pct=1)['status'] == 'MATCH'
    assert evaluate(values, 'near_above', proximity_pct=0.5)['status'] == 'NO_MATCH'
    assert evaluate(values, 'near_below')['status'] == 'NO_MATCH'
    assert evaluate([100] * 5, 'near_above')['status'] == 'NO_MATCH'
    assert evaluate([100] * 4 + [99], 'near_below')['status'] == 'MATCH'


def test_short_and_long_sma_crossover():
    values = [100] * 5 + [90] * 5 + [140]
    assert evaluate(values, 'ma_cross_above', period=5, long_period=10)['status'] == 'MATCH'
    assert evaluate([100] * 5 + [110] * 5 + [60], 'ma_cross_below', period=5, long_period=10)['status'] == 'MATCH'
    with pytest.raises(ValueError): evaluate(values, 'ma_cross_above', period=20, long_period=10)


@pytest.mark.parametrize('bad', [None, math.nan, math.inf, 0, -1])
def test_invalid_required_closes_are_missing_data(bad):
    assert evaluate([100] * 5 + [bad])['status'] == 'DATA_REQUIRED'


def test_enough_bars_required_and_old_invalid_values_outside_window_ignored():
    assert evaluate([100] * 5)['status'] == 'DATA_REQUIRED'
    assert evaluate([None] + [100] * 5 + [110])['status'] == 'MATCH'


@pytest.fixture
def db():
    engine = create_engine('sqlite://')
    @event.listens_for(engine, 'connect')
    def attach(connection, _): connection.execute("ATTACH DATABASE ':memory:' AS india")
    for table in (NseSymbol.__table__, Price.__table__, IndexMeta.__table__, IndexConstituent.__table__):
        table.create(engine)
    with Session(engine) as session:
        start = date(2026, 1, 1)
        for symbol in ('INDEXED', 'OUTSIDE', 'GAPPED', 'NEW'):
            session.add(NseSymbol(symbol=symbol, name=f'{symbol} company', series='EQ', listed=start))
        session.add(IndexMeta(index_name='Example index'))
        session.add(IndexMeta(index_name='Missing membership'))
        session.add(IndexConstituent(index_name='Example index', symbol='INDEXED'))
        for symbol in ('INDEXED', 'OUTSIDE', 'GAPPED'):
            for i, close in enumerate([100, 100, 100, 100, 90, 110]):
                if symbol == 'GAPPED' and i == 4: continue
                session.add(Price(symbol=symbol, date=start + timedelta(days=i), close=close))
        session.commit()
        yield session


def screen(db, **kwargs):
    return screen_sma(db, condition='cross_above', period=5, long_period=200, proximity_pct=1, index_name=kwargs.get('index_name'))


def test_all_stocks_includes_non_index_and_missing_history(db):
    result = screen(db)
    assert result['coverage'] == {'total': 4, 'evaluated': 2, 'needs_data': 2, 'matches': 2}
    matches = {r['symbol'] for r in result['rows'] if r['status'] == 'MATCH'}
    assert matches == {'INDEXED', 'OUTSIDE'}
    assert {r['symbol'] for r in result['rows'] if r['status'] == 'DATA_REQUIRED'} == {'GAPPED', 'NEW'}
    assert '2026-01-05' in next(r for r in result['rows'] if r['symbol'] == 'GAPPED')['reason']


def test_index_is_optional_scope_and_empty_membership_never_falls_back(db):
    assert [r['symbol'] for r in screen(db, index_name='Example index')['rows']] == ['INDEXED']
    with pytest.raises(ValueError): screen(db, index_name='Missing membership')
    with pytest.raises(ValueError): screen(db, index_name='Unknown')


def test_result_table_previous_close_and_change_share_the_same_session(db):
    rows = {row['symbol']: row for row in screen(db)['rows']}
    assert rows['INDEXED']['prev_close'] == 90
    assert rows['INDEXED']['previous_date'] == '2026-01-05'
    assert rows['INDEXED']['change'] == 20
    assert rows['INDEXED']['change_pct'] == pytest.approx(20 / 90 * 100)
    assert rows['GAPPED']['status'] == 'DATA_REQUIRED'
    assert rows['GAPPED']['close'] == 110
    assert rows['GAPPED']['prev_close'] is None
    assert rows['GAPPED']['change_pct'] is None


def test_hourly_only_rolls_at_completed_nse_hour():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.domains.technical_screener.hourly import hourly_windows

    zone = ZoneInfo('Asia/Kolkata')
    before = datetime(2026, 11, 6, 10, 14, 59, tzinfo=zone)
    boundary = before + timedelta(seconds=1)
    assert hourly_windows(before, 1)[0] == datetime(2026, 11, 5, 14, 15, tzinfo=zone)
    assert hourly_windows(boundary, 1)[0] == datetime(2026, 11, 6, 9, 15, tzinfo=zone)
    assert hourly_windows(datetime(2026, 11, 7, 11, tzinfo=zone), 1)[0] == datetime(2026, 11, 6, 14, 15, tzinfo=zone)
    assert len(hourly_windows(boundary, 201)) == 201


def test_hourly_approved_periods_and_crossover_history():
    assert evaluate([100] * 200, timeframe='1H', period=200)['status'] == 'DATA_REQUIRED'
    assert evaluate([100] * 200 + [101], timeframe='1H', period=200)['status'] == 'MATCH'
    with pytest.raises(ValueError):
        evaluate([100] * 201, timeframe='1H', period=65)


def test_custom_applies_base_and_fresh_trigger_with_preset_comparison():
    from app.domains.technical_screener.custom import CustomSma, Operand, Rule, evaluate_custom

    base = Rule(left=Operand(kind='price'), operator='above', right=Operand(kind='sma', value=200))
    trigger = Rule(left=Operand(kind='sma', value=20), operator='cross_above', right=Operand(kind='sma', value=50))
    settings = CustomSma(timeframe='1H', base=base, trigger=trigger)
    closes = [100] * 180 + [99] * 20 + [140]
    preset = evaluate(closes, 'ma_cross_above', period=20, long_period=50, timeframe='1H')
    result = evaluate_custom(closes, settings)
    assert result['status'] == 'MATCH'
    for key in ('lhs', 'rhs', 'previous_lhs', 'previous_rhs'):
        assert result['rules'][1][key] == preset[key]
    assert evaluate_custom(closes[1:] + [141], settings)['status'] == 'NO_MATCH'


def test_custom_or_resolves_only_when_data_is_sufficient():
    from app.domains.technical_screener.custom import CustomSma, Operand, Rule, evaluate_custom

    fixed = Rule(left=Operand(kind='price'), operator='above', right=Operand(kind='fixed', value=100))
    average = Rule(left=Operand(kind='price'), operator='above', right=Operand(kind='sma', value=200))
    assert evaluate_custom([101], CustomSma(filters=[fixed, average], filter_mode='OR'))['status'] == 'MATCH'
    assert evaluate_custom([99], CustomSma(filters=[fixed, average], filter_mode='OR'))['status'] == 'DATA_REQUIRED'
    assert evaluate_custom([99], CustomSma(filters=[fixed, average], filter_mode='AND'))['status'] == 'NO_MATCH'


def test_muhurat_joins_hourly_series_at_common_continuous_close():
    from datetime import datetime
    from app.domains.technical_screener.hourly import IST, hourly_close, hourly_windows

    close = datetime(2026, 11, 8, 15, 15, tzinfo=IST)
    before = hourly_windows(close - timedelta(seconds=1), 1)[0]
    latest = hourly_windows(close, 1)[0]
    assert before.date().isoformat() == '2026-11-06'
    assert latest == datetime(2026, 11, 8, 14, 20, tzinfo=IST)
    assert hourly_close(latest) == close
    assert hourly_windows(close + timedelta(hours=1), 2) == [before, latest]


def test_sync_needs_complete_muhurat_minutes_and_waits_for_close():
    from datetime import datetime
    from app.domains.technical_screener.hourly import IST
    from app.services.sma_hourly_sync import confirmed_muhurat_bar

    start = datetime(2026, 11, 8, 14, 20, tzinfo=IST)
    close = start + timedelta(minutes=55)
    minutes = [
        dict(ts=start + timedelta(minutes=i), open=100+i, high=102+i,
             low=99+i, close=101+i, volume=10)
        for i in range(56)
    ]
    assert confirmed_muhurat_bar(minutes, start, close - timedelta(seconds=1)) is None
    assert confirmed_muhurat_bar(minutes[1:], start, close) is None
    assert confirmed_muhurat_bar(minutes, start, close) == {
        "ts": start, "open": 100, "high": 156, "low": 99, "close": 155, "volume": 550,
    }


def test_hourly_sync_prioritises_missing_current_candles_and_skips_stored():
    from datetime import datetime
    from app.domains.technical_screener.hourly import IST, hourly_windows
    from app.services.sma_hourly_sync import plan_requests

    now = datetime(2026, 11, 9, 11, 16, tzinfo=IST)
    old, first, second = hourly_windows(now, 3)
    stocks = [('READY', 'a', None), ('GAP', 'b', None)]
    available = {'READY': {old: 1, first: 1, second: 1}, 'GAP': {first: 1}}
    tasks = plan_requests([old, first, second], available, stocks, {}, now)
    assert [(job[2], job[4], job[6]) for job in tasks] == [
        ('GAP', 'intraday', [second]), ('GAP', 'muhurat', [old]),
    ]
    attempts = {('GAP', 'intraday'): (second, now)}
    assert [job[4] for job in plan_requests([old, first, second], available, stocks, attempts, now)] == ['muhurat']

def test_sma_and_delivery_use_stock_only_universes(db):
    day = date(2026, 1, 6)
    instruments = [
        NseSymbol(symbol='NIFTYBEES', series='EQ', upstox_instrument_key='NSE_EQ|INF204KB14I2'),
        NseSymbol(symbol='SBIETFCON', series='EQ'),
        NseSymbol(symbol='JETFREIGHT', series='SM', upstox_instrument_key='NSE_EQ|INE982V01025'),
        NseSymbol(symbol='REIT', series='RR', upstox_instrument_key='NSE_EQ|INE000000001'),
        NseSymbol(symbol='CORP-RE1', series='BE', listed=day),
        NseSymbol(symbol='MAPRIGHT', series='BE', upstox_instrument_key='NSE_EQ|IN9000000001', listed=day),
    ]
    db.add_all(instruments)
    db.add(IndexMeta(index_name='Funds only'))
    db.add(IndexConstituent(index_name='Funds only', symbol='NIFTYBEES'))
    for item in instruments:
        db.add(IndexConstituent(index_name='Example index', symbol=item.symbol))
        db.add(Price(symbol=item.symbol, date=day, close=110, volume=100, deliv_pct=75))
    db.commit()

    assert screen_universe(db, 'Example index', day) == ['INDEXED', 'JETFREIGHT']
    assert screen_universe(db, 'Funds only', day) == []
    stocks = {'INDEXED', 'OUTSIDE', 'GAPPED', 'NEW', 'JETFREIGHT'}
    assert {row['symbol'] for row in screen(db)['rows']} == stocks
    assert {row['symbol'] for row in delivery_results('high_delivery', db=db)['rows']} == stocks
    assert {row['symbol'] for row in delivery_results('high_delivery', 'Example index', db)['rows']} == {'INDEXED', 'JETFREIGHT'}


def test_old_ticker_remains_available_for_historical_screens(db):
    db.add(NseSymbol(symbol='OLD', series='EQ', listed=date(2026, 1, 1), retired_on=date(2026, 1, 5)))
    db.commit()
    assert 'OLD' in screen_universe(db, None, date(2026, 1, 4))
    assert 'OLD' not in screen_universe(db, None, date(2026, 1, 5))
def test_bulk_hourly_capture_accepts_only_the_closed_traded_minute():
    from datetime import datetime, timedelta
    from decimal import Decimal

    from app.domains.technical_screener.hourly import IST
    from app.services.bulk_hourly_close_sync import confirmed_minutes

    expected = datetime(2026, 11, 11, 10, 14, tzinfo=IST)
    observed = expected + timedelta(minutes=1, seconds=5)
    minute = dict(ts=int(expected.timestamp() * 1000), open=10, high=11, low=9, close=10.25, volume=15)
    variants = {
        "valid": minute,
        "stale": {**minute, "ts": minute["ts"] - 60_000},
        "live": {**minute, "ts": minute["ts"] + 60_000},
        "empty": {**minute, "volume": 0},
        "invalid": {**minute, "close": 13},
        "nan": {**minute, "close": "NaN"},
        "unmapped": minute,
    }
    keys = {key: key.upper() for key in variants if key != "unmapped"}
    payload = {
        f"symbol:{key}": {"instrument_token": key, "prev_ohlc": values, "live_ohlc": minute}
        for key, values in variants.items()
    }
    rows = confirmed_minutes(payload, keys, expected, observed)
    assert [(row["symbol"], row["close"]) for row in rows] == [("VALID", Decimal("10.25"))]
    assert not confirmed_minutes(payload, keys, expected, expected)


def test_bulk_hourly_fallback_preserves_native_and_full_minute_closes():
    from collections import namedtuple
    from datetime import datetime, timedelta
    from decimal import Decimal

    from app.domains.technical_screener.hourly import IST, read_hourly_closes

    opened = datetime(2026, 11, 11, 9, 15, tzinfo=IST)
    observed = opened + timedelta(hours=1, minutes=3)
    final_minute = opened + timedelta(minutes=59)
    middle = opened + timedelta(minutes=30)
    Bar = namedtuple("Bar", "symbol ts open high low close volume")

    def bar(symbol, stamp, *values):
        return Bar(symbol, stamp, *map(Decimal, values))

    class Rows(list):
        def yield_per(self, _):
            return self

    class Db:
        responses = iter((
            Rows([("NATIVE", opened, 100, observed), ("EARLY", opened, 99, observed - timedelta(minutes=2))]),
            Rows([("COMPLETE", opened, 101)]),
            Rows([("NATIVE", final_minute, 102), ("COMPLETE", final_minute, 103),
                  ("BULK", final_minute, 104), ("EARLY", final_minute, 105)]),
            Rows([
                bar("PAIR", opened, 100, 105, 99, 103, 1000),
                bar("PAIR", middle, 103, 107, 102, 106, 2000),
                bar("MISSING", middle, 103, 107, 102, 106, 2000),
            ]),
            Rows([]),
        ))

        def execute(self, _):
            return next(self.responses)

    symbols = ["NATIVE", "COMPLETE", "BULK", "EARLY", "PAIR", "MISSING"]
    histories = read_hourly_closes(Db(), symbols, [opened], observed)
    assert histories == {
        "NATIVE": {opened: 100}, "COMPLETE": {opened: 101}, "BULK": {opened: 104},
        "EARLY": {opened: 105}, "PAIR": {opened: 106}, "MISSING": {},
    }


def test_bulk_hourly_collects_multiple_batches_when_one_fails(monkeypatch):
    from datetime import datetime, timedelta
    from threading import Event

    import httpx

    from app.services import bulk_hourly_close_sync as sync

    expected = datetime.now(sync.IST) - timedelta(minutes=1)
    keys = {f"key{index}": f"STOCK{index}" for index in range(112)}
    monkeypatch.setattr(sync, "WAVE_PAUSE_SECONDS", 0)

    def respond(request):
        group = request.url.params["instrument_key"].split(",")
        assert len(group) <= 50
        if "key50" in group:
            return httpx.Response(503)
        minute = dict(ts=expected.isoformat(), open=10, high=11, low=9, close=10, volume=5)
        return httpx.Response(200, json={"data": {
            key: dict(instrument_token=key, prev_ohlc=minute) for key in group
        }})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        records, halted = sync.collect_batches(client, {}, keys, expected, Event())
    assert not halted
    assert {row["symbol"] for row in records} == {keys[key] for key in keys if not 50 <= int(key[3:]) < 100}
