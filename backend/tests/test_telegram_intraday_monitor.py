from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from app.services import telegram_intraday_monitor as monitor


NOW = datetime(2026, 10, 22, 10, 0, tzinfo=monitor.INDIA_TIME)


@pytest.mark.parametrize('age,valid', [(0, True), (120, True), (121, False), (-6, False)])
def test_quote_requires_provider_freshness(age, valid):
    quote = dict(last_price=101, prev_close=100, quote_time=(NOW-timedelta(seconds=age)).isoformat())
    assert monitor.fresh_quote(quote, NOW) is valid


@pytest.mark.parametrize('price', [None, 0, -1, float('nan'), float('inf')])
def test_quote_rejects_invalid_values(price):
    assert not monitor.fresh_quote(dict(last_price=price, prev_close=100, quote_time=NOW.isoformat()), NOW)


def test_missing_and_previous_day_not_live():
    assert not monitor.fresh_quote(None, NOW)
    assert not monitor.fresh_quote(dict(last_price=100, prev_close=99, quote_time=(NOW-timedelta(days=1)).isoformat()), NOW)


@pytest.mark.parametrize('relative,label', [(.35,'LEADING'), (-.35,'WEAK'), (.34,'INLINE'),(-.34,'INLINE')])
def test_relative_boundaries(relative, label):
    assert monitor.relative_state(relative) == label


def test_two_distinct_checks_and_input_unchanged():
    initial = {}
    rows = [dict(name='Nifty IT', label='LEADING')]
    state, changed = monitor.observe(initial, rows, NOW)
    assert initial == {} and changed == []
    state, changed = monitor.observe(state, rows, NOW+timedelta(seconds=30))
    assert changed == []
    state, changed = monitor.observe(state, rows, NOW+timedelta(minutes=5))
    assert changed == ['Nifty IT']


def test_gaps_and_missing_quotes_are_not_confirmation():
    rows = [dict(name='Nifty IT', label='LEADING')]
    state, _ = monitor.observe({}, rows, NOW)
    state, _ = monitor.observe(state, [], NOW+timedelta(minutes=5))
    state, changed = monitor.observe(state, rows, NOW+timedelta(minutes=10))
    assert changed == [] and not state['confirmed']


def test_neutral_initial_is_quiet_but_loss_of_edge_notifies():
    rows = [dict(name='Nifty IT', label='INLINE')]
    state, _ = monitor.observe({}, rows, NOW)
    state, changed = monitor.observe(state, rows, NOW+timedelta(minutes=5))
    assert changed == []
    state['confirmed']['Nifty IT'] = 'LEADING'
    _, changed = monitor.observe(state, rows, NOW+timedelta(minutes=10))
    assert changed == ['Nifty IT']


def test_failed_delivery_retries_same_key_and_advances_only_on_success(monkeypatch):
    send = Mock(side_effect=[dict(sent=1, skipped=0, failed=1), dict(sent=1, skipped=1, failed=0)])
    monkeypatch.setattr(monitor, '_deliver_event', send)
    state = {}
    monitor.queue_event(state, scope='live:day', category='ROTATION', signature='a', message='Frozen text', now=NOW)
    assert not monitor.deliver_pending(None, 'token', None, state, NOW)
    assert 'last_signature' not in state
    assert monitor.deliver_pending(None, 'token', None, state, NOW+timedelta(minutes=5))
    assert state['last_signature'] == 'a' and 'pending' not in state
    assert send.call_args_list[0].kwargs == send.call_args_list[1].kwargs


def test_expired_delivery_never_sent(monkeypatch):
    send = Mock()
    monkeypatch.setattr(monitor, '_deliver_event', send)
    state = {}
    monitor.queue_event(state, scope='day', category='ROTATION', signature='a', message='old', now=NOW)
    assert not monitor.deliver_pending(None, '', None, state, NOW+timedelta(minutes=11))
    send.assert_not_called()


def test_closed_market_does_not_fetch(monkeypatch):
    fetch = Mock()
    monkeypatch.setattr(monitor, 'fetch_quotes', fetch)
    assert monitor.live_snapshot(None, NOW.replace(hour=18))['status'] == 'CLOSED'
    fetch.assert_not_called()


def test_render_has_explicit_sources_and_no_fake_baseline():
    snapshot = dict(status='READY', quote_as_of=NOW.isoformat(), daily_as_of='2026-10-21',
        nifty_change_pct=.2, rows=[], issues=[], morning_plan={})
    rendered = monitor.render_live(snapshot)
    assert '22-10-26 10:00:00 IST' in rendered
    assert '2026-10-21, not live institutional flow' in rendered
    assert 'no delivered morning baseline' in rendered


def test_group_command_routes_to_live():
    from app.services.telegram_gcd_queries import _request_from_update
    update = {'update_id': 1, 'message': {'text': '/live@jovado_bot', 'chat': {'id': -1, 'type': 'group'}, 'from': {'id': 7}}}
    request = _request_from_update(update)
    assert request['kind'] == 'live'


def test_mapping_empty_master_does_not_clear_existing_keys(monkeypatch):
    from app.engines.data.upstox import instruments
    monkeypatch.setattr(monitor, 'load_state', lambda *args: {})
    save = Mock()
    monkeypatch.setattr(monitor, 'save_state', save)
    monkeypatch.setattr(instruments, 'fetch_nse_cash_instruments', lambda: {})
    db = Mock()
    result = monitor.refresh_stock_mapping(db, NOW)
    assert result['status'] == 'RETRY_PENDING'
    db.execute.assert_not_called()


def test_mapping_only_once_daily(monkeypatch):
    from app.engines.data.upstox import instruments
    fetch = Mock()
    monkeypatch.setattr(instruments, 'fetch_nse_cash_instruments', fetch)
    monkeypatch.setattr(monitor, 'load_state', lambda *args: {'day':'2026-10-22'})
    monitor.refresh_stock_mapping(None, NOW)
    fetch.assert_not_called()


def test_morning_baseline_requires_sent_delivery(monkeypatch):
    monkeypatch.setattr(monitor, 'load_state', lambda *args: {})
    db = Mock()
    db.execute.return_value.scalar.return_value = None
    assert monitor.morning_plan(db, NOW.date(), NOW.date()-timedelta(days=1)) == {}
    assert db.execute.call_count == 1


def setup_pass(monkeypatch, state=None, snapshot=None):
    # monitor_once accounts for real preparation duration. Fixed NOW tests
    # at the exact 900-second cooldown boundary must not depend on CPU jitter.
    monkeypatch.setattr(monitor.time, 'monotonic', lambda: 1000.0)
    from app.services import watchlist_research_monitor
    monkeypatch.setattr(watchlist_research_monitor, 'refresh_watchlist_batch', lambda *args: {})
    from app.services import telegram_daily_review
    monkeypatch.setattr(telegram_daily_review, 'watchlist_setup_changes', lambda *args: {})
    states = {'live:2026-10-22':state or {}}
    monkeypatch.setattr(monitor, 'load_state', lambda db, scope: monitor.deepcopy(states.get(scope, {})))
    monkeypatch.setattr(monitor, 'save_state', lambda db, scope, value: states.update({scope:monitor.deepcopy(value)}))
    monkeypatch.setattr(monitor, 'refresh_stock_mapping', lambda *args: {})
    monkeypatch.setattr(monitor, 'live_snapshot', lambda *args: snapshot or {'status':'CLOSED','issues':[], 'rows':[]})
    monkeypatch.setattr(monitor, 'health_issues', lambda *args: [])
    monkeypatch.setattr(monitor, 'get_or_create_market_pulse_policy', lambda db: monitor.SimpleNamespace(enabled=True, personal_enabled=True, group_enabled=True))
    return states


def test_closed_pass_discards_live_pending(monkeypatch):
    pending = {}
    monitor.queue_event(pending, scope='live', category='LIVE', signature='old', message='old', now=NOW)
    states = setup_pass(monkeypatch, pending)
    send = Mock()
    monkeypatch.setattr(monitor, '_deliver_event', send)
    monitor.monitor_once(Mock(), 'token', NOW)
    send.assert_not_called()
    assert 'pending' not in states['live:2026-10-22']


def test_health_private_stable_and_recovery_deduplicated(monkeypatch):
    states = setup_pass(monkeypatch)
    monkeypatch.setattr(monitor, 'health_issues', lambda *args: ['UPSTOX_LOGIN_REQUIRED'])
    send = Mock(return_value={'sent':1, 'skipped':0, 'failed':0})
    monkeypatch.setattr(monitor, '_deliver_event', send)
    monitor.monitor_once(Mock(), 'token', NOW)
    send.assert_not_called()
    monitor.monitor_once(Mock(), 'token', NOW+timedelta(minutes=5))
    assert send.call_count == 1
    assert send.call_args.args[2].personal_enabled
    assert not send.call_args.args[2].group_enabled
    monitor.monitor_once(Mock(), 'token', NOW+timedelta(minutes=10))
    assert send.call_count == 1
    monkeypatch.setattr(monitor, 'health_issues', lambda *args: [])
    monitor.monitor_once(Mock(), 'token', NOW+timedelta(minutes=15))
    monitor.monitor_once(Mock(), 'token', NOW+timedelta(minutes=20))
    assert send.call_count == 2
    assert states['health']['last_signature'] == 'HEALTHY'


def test_stable_rotation_sent_and_no_repeat(monkeypatch):
    snapshot = dict(status='READY', quote_as_of=NOW.isoformat(), daily_as_of='2026-10-21',
        nifty_change_pct=.2, rows=[dict(name='Nifty IT', label='LEADING', relative_pp=.5,change_pct=.7,stocks=[])], issues=[])
    setup_pass(monkeypatch, snapshot=snapshot)
    send = Mock(return_value={'sent':2, 'skipped':0, 'failed':0})
    monkeypatch.setattr(monitor, '_deliver_event', send)
    for minutes in [0,5,10,15,20]:
        monitor.monitor_once(Mock(), 'token', NOW+timedelta(minutes=minutes))
    assert send.call_count == 1
    assert send.call_args.kwargs['category'] == 'INTRADAY_SECTOR_ROTATION'
    album = send.call_args.kwargs['album']
    assert len(album) == 3
    assert all(page.startswith(b'\x89PNG\r\n\x1a\n') for page in album)
    assert 'Sector Rotation Alert' in send.call_args.kwargs['message']
    assert send.call_args.args[2].group_enabled


def test_health_expected_date_has_eod_grace(monkeypatch):
    calls = []
    def expected(now):
        calls.append(now)
        return NOW.date()-timedelta(days=1), None
    monkeypatch.setattr(monitor, 'latest_completed_market_date', expected)
    db = Mock()
    db.execute.return_value.scalar.side_effect = [NOW.date(),0,'COMPLETED']*2
    monitor.health_issues(db, NOW.replace(hour=19), {'issues':[]})
    monitor.health_issues(db, NOW.replace(hour=20,minute=15), {'issues':[]})
    assert calls[0].hour == 9
    assert calls[1].hour == 20


def test_equity_quote_uses_provider_isin_token_not_response_symbol(monkeypatch):
    from app.engines.data.upstox import quotes
    monkeypatch.setattr(quotes, 'get_active_token', lambda db: monitor.SimpleNamespace(access_token='test'))
    response = Mock()
    response.json.return_value = {'data':{
        'NSE_EQ:INFY':{'instrument_token':'NSE_EQ|EXACT_ISIN','last_price':110,'net_change':10,'timestamp':NOW.isoformat()},
        'NSE_INDEX:Nifty 50':{'last_price':200,'net_change':2,'timestamp':NOW.isoformat()}}}
    monkeypatch.setattr(quotes.httpx, 'get', lambda *args, **kwargs: response)
    result = quotes.fetch_quotes(None, ['NSE_EQ|EXACT_ISIN','NSE_INDEX|Nifty 50','NSE_EQ|UNKNOWN'])
    assert set(result) == {'NSE_EQ|EXACT_ISIN','NSE_INDEX|Nifty 50'}
    assert result['NSE_EQ|EXACT_ISIN']['prev_close'] == 100


def test_duplicate_instrument_identity_is_rejected(monkeypatch):
    from app.engines.data.upstox import quotes
    monkeypatch.setattr(quotes, 'get_active_token', lambda db: monitor.SimpleNamespace(access_token='test'))
    response = Mock()
    rec = {'instrument_token':'NSE_EQ|SAME','last_price':110,'net_change':10,'timestamp':NOW.isoformat()}
    response.json.return_value = {'data':{'A':rec, 'B':rec}}
    monkeypatch.setattr(quotes.httpx, 'get', lambda *args, **kwargs: response)
    assert quotes.fetch_quotes(None,['NSE_EQ|SAME']) == {}


def test_shared_live_collector_validates_provider_times_and_sector_members(monkeypatch):
    import httpx
    value={'usable':True,'session_date':NOW.astimezone(monitor.INDIA_TIME).date().isoformat(),
        'checked_at':NOW.isoformat(),'indices':[{'name':'Nifty 50','as_of':NOW.isoformat(),'change_pct':.2}],
        'sectors':{'all':[{'index_name':'Nifty Auto','as_of':NOW.isoformat(),'change_pct':1,'relative_move_pct':.8}]},
        'stocks':[{'symbol':'X','as_of':NOW.isoformat(),'change_pct':2,'vs_nifty_pp':1.8,
            'sector_indices':['Nifty Auto'],'turnover_proxy':20000000,'price':100}]}
    monkeypatch.setattr(httpx,'get',lambda *a,**kw:Mock(json=lambda:value))
    monkeypatch.setattr(monitor,'morning_plan',lambda *a:{})
    result=monitor.shared_live_snapshot(Mock(),NOW)
    assert result['source']=='Shared desktop collector'
    assert result['rows'][0]['stocks'][0]['symbol']=='X'
    value['indices'][0]['as_of']=(NOW-timedelta(minutes=3)).isoformat()
    assert monitor.shared_live_snapshot(Mock(),NOW) is None


def test_live_watchlist_changes_never_go_to_family_and_are_deduplicated(monkeypatch):
    from app.services import live_market_history
    from types import SimpleNamespace
    value={'as_of':NOW.isoformat(),'session_date':NOW.astimezone(monitor.INDIA_TIME).date().isoformat(),
        'events':[{'symbol':'X','as_of':NOW.isoformat(),'from':'BELOW_VWAP','to':'ABOVE_VWAP','reason':'Two quotes'}]}
    monkeypatch.setattr(live_market_history,'read_state',lambda key:value)
    state={};sent=[]
    monkeypatch.setattr(monitor,'load_state',lambda *a:state)
    monkeypatch.setattr(monitor,'save_state',lambda *a:None)
    def deliver(db,token,policy,state,now):
        if state.get('pending'):
            assert policy.group_enabled is False
            sent.append(state.pop('pending'));state['last_sent']=now.timestamp();return True
        return False
    monkeypatch.setattr(monitor,'deliver_pending',deliver)
    policy=SimpleNamespace(personal_enabled=True,group_enabled=True)
    assert monitor.live_watchlist_changes(Mock(),'unused',policy,NOW)
    assert not monitor.live_watchlist_changes(Mock(),'unused',policy,NOW)
    assert len(sent)==1 and 'Above Vwap' in sent[0]['message']



def test_sector_photo_retry_keeps_the_original_key_and_image(monkeypatch):
    send = Mock(side_effect=[dict(sent=1, skipped=0, failed=1), dict(sent=1, skipped=1, failed=0)])
    monkeypatch.setattr(monitor, '_deliver_event', send)
    state = {}
    monitor.queue_event(state, scope='live:day', category='INTRADAY_SECTOR_ROTATION',
                        signature='a', message='Fallback text', now=NOW)
    state['pending'].update(caption='Sector Rotation Alert', rotation_image={
        'quote_as_of': NOW.isoformat(), 'nifty_change_pct': 0.25,
        'rows': [], 'changes': [{'name': 'Nifty IT', 'from': 'WEAK', 'to': 'INLINE'}],
    })
    assert not monitor.deliver_pending(None, 'token', None, state, NOW)
    assert monitor.deliver_pending(None, 'token', None, state, NOW+timedelta(minutes=5))
    before, after = (call.kwargs for call in send.call_args_list)
    assert before == after
    assert before['photo'].startswith(b'\x89PNG\r\n\x1a\n')
    assert before['message'] == 'Sector Rotation Alert'
