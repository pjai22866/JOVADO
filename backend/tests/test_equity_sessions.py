from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import hashlib
import json

import pytest
from app.domains.market_data.equity_sessions import EquitySessionPolicy, Membership
from app.domains.chart_intelligence.contracts import InstrumentRef, MarketDataRequest, Timeframe
from app.integrations.market_data.upstox import UpstoxChartIntelligenceAdapter, UpstoxObservationBatch, MappingInstrumentKeyResolver
from app.domains.research_v2.live_candles import build_intraday_live_response
from app.domains.research_v2.contracts import MarketTimeframe
from app.services.equity_session_membership import ArchivedMembershipResolver

IST = ZoneInfo('Asia/Kolkata')


def at(day, clock):
    return datetime.combine(date.fromisoformat(day), time.fromisoformat(clock), IST)


def policy(value):
    return EquitySessionPolicy(lambda symbol, day: Membership(value, f'fixture:{day}'))


@pytest.mark.parametrize('day,eligible,close,final', [
    ('2026-07-31', True, '15:30', '15:30'),
    ('2026-08-03', True, '15:15', '15:35'),
    ('2026-11-04', False, '15:30', '15:30'),
    ('2026-11-04', None, '15:15', '15:35'),
    ('2026-12-04', True, '15:15', '15:35'),
    ('2026-12-07', True, '15:30', '15:40'),
    ('2026-12-07', False, '15:30', '15:30'),
])
def test_effective_dated_regimes(day, eligible, close, final):
    session = policy(eligible).resolve('TEST', date.fromisoformat(day))
    assert session.continuous_close == at(day, close)
    assert session.daily_final_at == at(day, final)


def test_membership_change_is_resolved_for_each_observation_date():
    p = EquitySessionPolicy(lambda symbol, day: Membership(day >= date(2026, 10, 30), 'dated'))
    assert p.resolve('NEW', date(2026, 10, 29)).continuous_close.hour == 15
    assert p.resolve('NEW', date(2026, 10, 29)).continuous_close.minute == 30
    assert p.resolve('NEW', date(2026, 10, 30)).continuous_close.minute == 15


def test_holiday_and_unverified_special_sessions_do_not_become_regular_days():
    with pytest.raises(ValueError):
        policy(True).resolve('TCS', date(2026, 10, 2))
    assert policy(True).resolve('TCS', date(2026, 2, 1)).continuous_close == at('2026-02-01', '15:30')


def row(clock):
    return (at('2026-11-04', clock).isoformat(), 100, 102, 99, 101, 1000, 0)


def acquire(eligible, tf=Timeframe.FIFTEEN_MINUTES, as_of='16:00', rows=None):
    bars = tuple(rows or (row('15:00'), row('15:15')))
    observed = at('2026-11-04', as_of)
    class Client:
        def fetch_historical(self, **kwargs):
            return UpstoxObservationBatch(bars, observed)
        def fetch_intraday(self, **kwargs):
            return UpstoxObservationBatch((), observed)
    instrument = InstrumentRef(instrument_id='TCS', symbol='TCS')
    adapter = UpstoxChartIntelligenceAdapter(Client(), MappingInstrumentKeyResolver({'TCS': 'NSE_EQ|TEST'}), session_policy=policy(eligible))
    return adapter.fetch_closed_series(MarketDataRequest(instrument=instrument, timeframe=tf, as_of=observed, minimum_bars=1))


def test_cas_bar_is_preserved_as_raw_evidence_but_never_used_in_regular_history():
    series = acquire(True)
    assert len(series.candles) == 1
    assert series.candles[0].closed_at == at('2026-11-04', '15:15')
    assert series.session_observations[0].raw_row == row('15:15')
    assert series.session_observations[0].phase == 'CLOSING_AUCTION'


def test_non_cas_stock_keeps_its_last_regular_bar():
    series = acquire(False)
    assert len(series.candles) == 2
    assert series.latest_closed_at == at('2026-11-04', '15:30')
    assert not series.session_observations


def test_unknown_membership_is_not_reported_as_non_cas():
    series = acquire(None)
    assert len(series.candles) == 1
    assert series.session_observations[0].phase == 'UNVERIFIED_SESSION'
    assert 'cas_membership_unknown_conservative_boundary' in series.quality_flags


def test_last_hour_is_clipped_at_the_instrument_session_close():
    series = acquire(True, Timeframe.HOURLY, rows=(row('14:15'), row('15:15')))
    assert len(series.candles) == 1
    assert series.latest_closed_at == at('2026-11-04', '15:15')


def test_daily_bar_waits_for_auction_finality():
    assert not acquire(True, Timeframe.DAILY, '15:31', (row('00:00'),)).candles
    assert acquire(True, Timeframe.DAILY, '15:36', (row('00:00'),)).latest_closed_at == at('2026-11-04', '15:35')


def test_live_preview_does_not_show_an_auction_row_as_regular_developing_candle():
    live = build_intraday_live_response(symbol='TCS', instrument_key='NSE_EQ|TEST', timeframe=MarketTimeframe.FIFTEEN_MINUTES,
        rows=(row('15:15'),), observed_at=at('2026-11-04', '15:20'), session_policy=policy(True))
    assert live.developing_candle is None
    assert 'excluded_non_continuous_rows:1' in live.quality_flags
    regular = build_intraday_live_response(symbol='OTHER', instrument_key='NSE_EQ|TEST', timeframe=MarketTimeframe.FIFTEEN_MINUTES,
        rows=(row('15:15'),), observed_at=at('2026-11-04', '15:20'), session_policy=policy(False))
    assert regular.developing_candle is not None


def test_exact_date_snapshot_never_leaks_into_past_or_future_and_corruption_is_unknown(tmp_path):
    day = date(2026, 11, 4)
    members = sorted(['TCS', *[f'STOCK{i}' for i in range(100)]])
    body = {'date': str(day), 'source': 'upstox_nse_bod', 'symbols': members, 'sha256': hashlib.sha256('\n'.join(members).encode()).hexdigest()}
    dest = tmp_path / f'bod-membership-{day}.json'
    dest.write_text(json.dumps(body))
    r = ArchivedMembershipResolver(bod_root=tmp_path, nse_roots=())
    assert r('TCS', day).eligible is True
    assert r('OTHER', day).eligible is False
    assert r('TCS', day - timedelta(days=1)).eligible is None
    assert r('TCS', day + timedelta(days=1)).eligible is None
    body['symbols'].append('BAD')
    dest.write_text(json.dumps(body))
    assert ArchivedMembershipResolver(bod_root=tmp_path, nse_roots=())('TCS', day).eligible is None


def test_managed_runtime_reads_dated_project_archive_without_copying_today(monkeypatch, tmp_path):
    project = tmp_path / 'project'
    backend = project / 'backend'
    backend.mkdir(parents=True)
    archive = project / 'data/equity-sessions'
    archive.mkdir(parents=True)
    monkeypatch.setenv('JOVADO_CONFIG_ENV_FILE', str(backend / '.env'))
    monkeypatch.setenv('JOVADO_SESSION_ARCHIVE_DIR', str(tmp_path / 'runtime-empty'))
    members = sorted(['TCS'] + [f'TEST{i:03}' for i in range(100)])
    day = date(2026,11,4)
    payload = {'date':str(day),'source':'upstox_nse_bod','symbols':members,'sha256':hashlib.sha256('\n'.join(members).encode()).hexdigest()}
    (archive / f'bod-membership-{day}.json').write_text(json.dumps(payload))
    resolver = ArchivedMembershipResolver(nse_roots=())
    assert resolver('TCS',day).eligible is True
    assert resolver('IRCON',day).eligible is False
    assert resolver('TCS',day-timedelta(days=1)).eligible is None
    # Explicit fixture/archive roots stay isolated.
    assert ArchivedMembershipResolver(bod_root=tmp_path/'explicit-empty',nse_roots=())('TCS',day).eligible is None

def test_muhurat_uses_distinct_cas_and_non_cas_close():
    day = date(2026, 11, 8)
    cas = policy(True).resolve('TCS', day)
    other = policy(False).resolve('TCS', day)
    assert cas.opens_at == other.opens_at == at('2026-11-08', '14:20')
    assert cas.continuous_close == at('2026-11-08', '15:15')
    assert cas.daily_final_at == at('2026-11-08', '15:35')
    assert other.continuous_close == at('2026-11-08', '15:30')
