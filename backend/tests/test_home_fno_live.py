from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.services import home_breadth, home_fno_live as service

NOW = datetime(2026, 10, 26, 5, tzinfo=timezone.utc)


def row():
    return {'symbol': 'TEST', 'instrument_key': 'NSE_FO|123', 'status': 'SNAPSHOT',
            'group': 'SHORT_COVERING', 'price': 100, 'oi': 920,
            'price_change_pct': 2, 'oi_change_pct': -8, 'quote_as_of': NOW.isoformat(),
            'as_of': '2026-10-26', 'expiry': '2026-11-24', 'previous_session': '2026-10-23',
            'same_contract_baseline': True,
            'baseline_contract': {'instrument_key': 'NSE_FO|123', 'expiry': '2026-11-24', 'date': '2026-10-23', 'close': 98, 'oi': 1000},
            'futures_volume': 200000, 'turnover_proxy_inr': 20000000, 'average_price': 98}


@pytest.fixture
def cache(monkeypatch):
    from app.services import fno_restrictions
    monkeypatch.setattr(fno_restrictions, 'restrictions_snapshot', lambda now=None: {'rows': [], 'status': 'UNKNOWN'})
    for key, value in (('_value', {'rows': [row()], 'session_date': '2026-10-26', 'checked_at': NOW.isoformat()}),
                       ('_busy', True), ('_updated', 1000.0), ('_attempted', 1000.0), ('_failure', None)):
        monkeypatch.setattr(service, key, value)
    monkeypatch.setattr(service, 'monotonic', lambda: 1001.0)
    monkeypatch.setattr(home_breadth, 'breadth_snapshot', lambda: {
        'usable': True, 'session_date': '2026-10-26', 'stock_map': {
            'TEST': {'as_of': NOW.isoformat(), 'vs_nifty_pp': 1, 'vs_sector_pp': .5}}})


def test_current_snapshot_uses_cash_relative_context_without_mutating_cache(cache):
    original = deepcopy(service._value)
    result = service.fno_live_snapshot(NOW)
    assert result['usable'] and result['status'] == 'READY'
    assert result['rows'][0]['priority']['level'] == 'REVIEW_FIRST'
    assert result['as_of'] == NOW.isoformat()
    assert result['acquisition_seconds'] == 15 and result['poll_seconds'] == 5
    assert service._value == original


def test_official_ban_downgrades_priority_without_removing_genuine_quotes(cache, monkeypatch):
    from app.services import fno_restrictions
    monkeypatch.setattr(fno_restrictions, 'restrictions_snapshot', lambda now=None: {
        'status': 'READY', 'effective_date': '2026-10-26', 'reference_date': '2026-10-23',
        'rows': [{'symbol': 'TEST', 'ban_status': 'IN_BAN', 'watch': 'IN_BAN'}]})
    before = deepcopy(service._value)
    result = service.fno_live_snapshot(NOW)
    assert result['usable'] and result['rows'][0]['price'] == 100
    assert result['rows'][0]['priority']['level'] == 'CAUTION'
    assert result['rows'][0]['restriction']['ban_status'] == 'IN_BAN'
    assert service._value == before


@pytest.mark.parametrize('now', [datetime(2026, 10, 25, 5, tzinfo=timezone.utc),
                               datetime(2026, 10, 26, 12, tzinfo=timezone.utc),
                               datetime(2026, 10, 20, 5, tzinfo=timezone.utc)])
def test_closed_weekend_and_holiday_never_retain_current_rows(cache, now):
    result = service.fno_live_snapshot(now)
    assert result['status'] == result['cache_status'] == 'CLOSED'
    assert not result['usable'] and not result['rows'] and result['as_of'] is None


@pytest.mark.parametrize('change', [
    {'quote_as_of': (NOW-timedelta(minutes=6)).isoformat()},
    {'quote_as_of': (NOW-timedelta(days=3)).isoformat()},
    {'quote_as_of': (NOW+timedelta(seconds=1)).isoformat()},
    {'status': 'LAST_SESSION'}, {'price': float('nan')}, {'price': 0}])
def test_current_cache_does_not_renew_old_or_invalid_quotes(cache, change):
    service._value['rows'][0].update(change)
    result = service.fno_live_snapshot(NOW)
    assert not result['usable'] and result['rows'] == []
    assert result['covered'] == 0 and result['excluded'] == 1


def test_old_session_or_expired_cache_hides_rows(cache, monkeypatch):
    service._value['session_date'] = '2026-10-23'
    assert not service.fno_live_snapshot(NOW)['rows']
    service._value['session_date'] = '2026-10-26'
    monkeypatch.setattr(service, 'monotonic', lambda: 1046)
    result = service.fno_live_snapshot(NOW)
    assert result['status'] == result['cache_status'] == 'STALE'
    assert not result['usable'] and not result['rows']


def test_missing_or_wrong_session_cash_context_does_not_promote(cache, monkeypatch):
    monkeypatch.setattr(home_breadth, 'breadth_snapshot', lambda: {
        'usable': True, 'session_date': '2026-10-23', 'stock_map': {
            'TEST': {'as_of': NOW.isoformat(), 'vs_nifty_pp': 1, 'vs_sector_pp': 1}}})
    assert service.fno_live_snapshot(NOW)['rows'][0]['priority']['level'] == 'WATCH'


def test_current_cash_and_futures_observations_must_also_be_time_aligned(cache):
    service._value['rows'][0]['quote_as_of'] = (NOW-timedelta(seconds=121)).isoformat()
    result = service.fno_live_snapshot(NOW)
    assert result['usable']
    assert result['rows'][0]['priority']['level'] == 'WATCH'


def test_baseline_and_expiry_guards_survive_live_enrichment(cache):
    service._value['rows'][0]['same_contract_baseline'] = False
    assert service.fno_live_snapshot(NOW)['rows'][0]['priority']['level'] == 'UNAVAILABLE'
    service._value['rows'][0] = row()
    service._value['rows'][0]['expiry'] = '2026-10-27'
    service._value['rows'][0]['baseline_contract']['expiry'] = '2026-10-27'
    assert service.fno_live_snapshot(NOW)['rows'][0]['priority']['level'] == 'CAUTION'


def test_tuesday_quote_with_friday_baseline_cannot_enter_a_daily_directional_group(cache):
    today = datetime(2026, 10, 27, 5, tzinfo=timezone.utc)
    service._value.update(session_date='2026-10-27', checked_at=today.isoformat())
    service._value['rows'][0].update(quote_as_of=today.isoformat(), as_of='2026-10-27')
    result = service.fno_live_snapshot(today)
    current = result['rows'][0]
    assert result['usable'] and current['price'] == 100 and current['oi'] == 920
    assert current['group'] == 'UNAVAILABLE' and current['observed_group'] == 'SHORT_COVERING'
    assert current['price_change_pct'] == 2 and current['oi_change_pct'] == -8
    assert current['previous_session'] == current['baseline_contract']['date'] == '2026-10-23'
    assert current['expected_previous_session'] == '2026-10-26'
    assert not current['classification_verified']
    assert result['classification_covered'] == 0 and result['classification_unverified'] == 1
    assert current['priority']['level'] == 'UNAVAILABLE'
    assert '2026-10-26' in current['reason'] and 'exact prior completed' in current['priority']['reasons'][0]


@pytest.mark.parametrize('field,value', [('instrument_key', 'OTHER'), ('expiry', '2026-12-29'),
                                      ('date', '2026-10-22'), ('close', 0), ('oi', None)])
def test_wrong_contract_reference_withholds_classification_even_for_recent_quotes(cache, field, value):
    service._value['rows'][0]['baseline_contract'][field] = value
    current = service.fno_live_snapshot(NOW)['rows'][0]
    assert current['group'] == 'UNAVAILABLE' and not current['classification_verified']


@pytest.mark.parametrize('group', ['MIXED', 'NO_MATERIAL_CHANGE'])
def test_neutral_groups_require_the_same_verified_previous_session(cache, group):
    service._value['rows'][0]['group'] = group
    assert service.fno_live_snapshot(NOW)['rows'][0]['group'] == group
    service._value['rows'][0]['previous_session'] = '2026-10-22'
    assert service.fno_live_snapshot(NOW)['rows'][0]['group'] == 'UNAVAILABLE'


def test_unverified_calendar_cannot_supply_a_daily_classification(cache, monkeypatch):
    monkeypatch.setattr(service, 'latest_completed_market_date', lambda now: (None, 'Unverified calendar'))
    current = service.fno_live_snapshot(NOW)['rows'][0]
    assert current['group'] == 'UNAVAILABLE'
    assert 'verified NSE calendar' in current['reason']


def test_single_flight_and_failure_backoff(cache, monkeypatch):
    starts = []

    class Thread:
        def __init__(self, **kwargs):
            pass

        def start(self):
            starts.append(1)

    monkeypatch.setattr(service, 'Thread', Thread)
    monkeypatch.setattr(service, '_busy', False)
    monkeypatch.setattr(service, '_attempted', 0)
    service.fno_live_snapshot(NOW)
    service.fno_live_snapshot(NOW)
    service._busy = False
    service.fno_live_snapshot(NOW)
    assert starts == [1]


def test_failed_refresh_clears_current_eligibility_and_never_leaks_credentials(cache, monkeypatch):
    def fail():
        raise ValueError('Bearer secret-token')

    monkeypatch.setattr(service, '_collect', fail)
    service._refresh()
    result = service.fno_live_snapshot(NOW)
    assert not result['usable'] and not result['rows']
    assert 'secret-token' not in str(result)
    assert 'acquisition failed' in result['reason']


def test_warming_has_no_completed_session_fallback(cache, monkeypatch):
    monkeypatch.setattr(service, '_value', None)
    monkeypatch.setattr(service, '_updated', 0)
    result = service.fno_live_snapshot(NOW)
    assert result['status'] == result['cache_status'] == 'WARMING'
    assert not result['rows'] and not result['usable']


def test_endpoint_is_registered_without_calling_external_providers():
    from app.api.home import router
    assert any(route.path == '/api/home/fno-live' for route in router.routes)


@pytest.fixture
def reference_recovery(monkeypatch):
    monkeypatch.setattr(service, '_reference_attempts', {})
    monkeypatch.setattr(service, '_reference_completed_session', None)
    monkeypatch.setattr(service, '_reference_last_result', {})
    monkeypatch.setattr(service, 'monotonic', lambda: 1000.0)
    monkeypatch.setattr(service, '_reference_coverage', lambda expected: (0, 213))


def test_current_exact_reference_does_not_download(reference_recovery, monkeypatch):
    monkeypatch.setattr(service, '_reference_coverage', lambda expected: (213, 213))
    monkeypatch.setattr(service, 'refresh_nse_fno_reference', lambda expected: pytest.fail('Current reference must not download'))
    result = service._recover_reference(NOW)
    assert result['status'] == 'CURRENT' and result['reference_symbols'] == 213
    assert service._reference_attempts == {}


def test_partial_expected_date_triggers_recovery_not_just_max_date(reference_recovery, monkeypatch):
    calls = []
    monkeypatch.setattr(service, '_reference_coverage', lambda expected: (150, 213))
    monkeypatch.setattr(service, 'refresh_nse_fno_reference', lambda expected: calls.append(expected) or {
        'status': 'COMPLETED', 'accepted_rows': 40976, 'stock_futures_symbols': 213})
    result = service._recover_reference(NOW)
    assert result['status'] == 'COMPLETED'
    assert result['minimum_reference_symbols'] == 171 and result['reference_symbols'] == 213
    assert calls == [datetime(2026, 10, 23).date()]


def test_absolute_minimum_also_repairs_small_partial_reference(reference_recovery, monkeypatch):
    calls = []
    monkeypatch.setattr(service, '_reference_coverage', lambda expected: (90, 100))
    monkeypatch.setattr(service, 'refresh_nse_fno_reference', lambda expected: calls.append(expected) or {'status': 'UNAVAILABLE'})
    assert service._recover_reference(NOW)['minimum_reference_symbols'] == 100
    assert len(calls) == 1


def test_failed_recovery_is_throttled_and_cannot_leak_exception(reference_recovery, monkeypatch):
    calls = []
    def failed(expected):
        calls.append(expected)
        raise ValueError('Bearer secret-token')
    monkeypatch.setattr(service, 'refresh_nse_fno_reference', failed)
    first = service._recover_reference(NOW)
    assert first['status'] == 'UNAVAILABLE' and 'secret-token' not in str(first)
    monkeypatch.setattr(service, 'monotonic', lambda: 1015.0)
    second = service._recover_reference(NOW)
    assert second['status'] == 'BACKOFF' and second['retry_after_seconds'] == 885
    assert len(calls) == 1
    monkeypatch.setattr(service, 'monotonic', lambda: 1900.0)
    assert service._recover_reference(NOW)['status'] == 'UNAVAILABLE'
    assert len(calls) == 2


def test_successful_native_import_latches_only_that_completed_session(reference_recovery, monkeypatch):
    calls = []
    monkeypatch.setattr(service, 'refresh_nse_fno_reference', lambda expected: calls.append(expected) or {
        'status': 'COMPLETED', 'accepted_rows': 40976, 'stock_futures_symbols': 213})
    first = service._recover_reference(NOW)
    monkeypatch.setattr(service, 'monotonic', lambda: 5000.0)
    assert service._recover_reference(NOW) == first and len(calls) == 1
    following = datetime(2026, 10, 27, 5, tzinfo=timezone.utc)
    assert service._recover_reference(following)['expected_previous_session'] == '2026-10-26'
    assert len(calls) == 2


def test_unverified_calendar_does_not_initiate_recovery(reference_recovery, monkeypatch):
    monkeypatch.setattr(service, 'latest_completed_market_date', lambda now: (None, 'No verified calendar'))
    monkeypatch.setattr(service, 'refresh_nse_fno_reference', lambda expected: pytest.fail('Unverified date cannot download'))
    assert service._recover_reference(NOW)['status'] == 'UNAVAILABLE'


def test_recovery_precedes_background_quotes_and_failure_keeps_quote_read(reference_recovery, monkeypatch):
    events = []
    class DB:
        def __enter__(self): return self
        def __exit__(self, *args): pass
    class Token:
        access_token = 'test-token'
    monkeypatch.setattr(service, 'SessionLocal', DB)
    monkeypatch.setattr(service, 'get_active_token', lambda db: Token())
    monkeypatch.setattr(service, '_recover_reference', lambda now: events.append('recover') or {'status': 'UNAVAILABLE'})
    monkeypatch.setattr(service, '_collect_stock_futures', lambda headers, now: events.append('quotes') or [row()])
    result = service._collect()
    assert events == ['recover', 'quotes']
    assert result['rows'] and result['reference_recovery']['status'] == 'UNAVAILABLE'


def test_no_broker_connection_does_not_download_or_start_recovery(reference_recovery, monkeypatch):
    class DB:
        def __enter__(self): return self
        def __exit__(self, *args): pass
    monkeypatch.setattr(service, 'SessionLocal', DB)
    monkeypatch.setattr(service, 'get_active_token', lambda db: None)
    monkeypatch.setattr(service, '_recover_reference', lambda now: pytest.fail('No connected broker means no on-demand catch-up'))
    with pytest.raises(ValueError, match='connection unavailable'):
        service._collect()
