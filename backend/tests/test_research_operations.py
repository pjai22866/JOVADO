from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock

from app.services import telegram_control_center as control
from app.services import research_sector_context as sector
from app.services.market_data_freshness import INDIA_TIME
from app.domains.research_v2.contracts import MarketTimeframe

NOW=datetime(2026,10,23,10,tzinfo=INDIA_TIME)


def test_schedules_are_eligible_checks_not_guaranteed_sends():
    assert '2026-10-24T09:00' in control.next_check('weekend',NOW)
    assert '2026-10-26T08:45' in control.next_check('morning',NOW.replace(hour=9)-timedelta(days=-1))
    assert '2026-10-23T21:20' in control.next_check('seasonality',NOW)
    assert control.next_check('intraday',NOW)==(NOW+timedelta(minutes=5)).isoformat()


def test_breadth_no_confirmed_candle_is_unavailable():
    snapshot=SimpleNamespace(as_of=NOW,timeframes=[])
    assert sector.completed_market_breadth(None,snapshot).status.value=='UNAVAILABLE'


def test_complete_breadth_uses_exact_endpoints_and_balanced_counts():
    candle=SimpleNamespace(end_at=NOW-timedelta(days=1))
    snapshot=SimpleNamespace(as_of=NOW,timeframes=[SimpleNamespace(timeframe=MarketTimeframe.DAILY,confirmed_candles=[candle])])
    db=Mock()
    first,second,third=Mock(),Mock(),Mock()
    first.scalar.return_value=NOW.date()-timedelta(days=2)
    second.scalars.return_value=[str(i) for i in range(50)]
    third.mappings.return_value.all.return_value=[{'close':Decimal(101 if i<30 else 99),'previous_close':Decimal(100)} for i in range(50)]
    db.execute.side_effect=[first,second,third]
    result=sector.completed_market_breadth(db,snapshot)
    assert result.status.value=='READY'
    assert result.observations[0].advances==30 and result.observations[0].declines==20


def test_partial_breadth_never_looks_like_full_nifty():
    candle=SimpleNamespace(end_at=NOW-timedelta(days=1))
    snapshot=SimpleNamespace(as_of=NOW,timeframes=[SimpleNamespace(timeframe=MarketTimeframe.DAILY,confirmed_candles=[candle])])
    db=Mock()
    first,second,third=Mock(),Mock(),Mock()
    first.scalar.return_value=NOW.date()-timedelta(days=2)
    second.scalars.return_value=[str(i) for i in range(50)]
    third.mappings.return_value.all.return_value=[{}]*49
    db.execute.side_effect=[first,second,third]
    result=sector.completed_market_breadth(db,snapshot)
    assert result.status.value=='UNAVAILABLE' and not result.observations


def test_setup_baseline_never_replays_old_watchlist_events(monkeypatch):
    from app.services import telegram_daily_review as review
    monkeypatch.setattr(review,'get_or_create_market_pulse_policy',lambda db:SimpleNamespace(enabled=True,personal_enabled=True))
    monkeypatch.setattr(review,'load_state',lambda *args:{})
    save=Mock();monkeypatch.setattr(review,'save_state',save)
    db=Mock()
    assert review.watchlist_setup_changes(db,'test',NOW)['status']=='BASELINE_ONLY'
    db.execute.assert_not_called()


def test_daily_review_waits_for_verified_master(monkeypatch):
    from app.services import telegram_daily_review as review
    monkeypatch.setattr(review,'get_or_create_market_pulse_policy',lambda db:SimpleNamespace(enabled=True))
    db=Mock();db.execute.return_value.scalar.return_value=None
    deliver=Mock();monkeypatch.setattr(review,'_deliver_event',deliver)
    assert review.daily_review(db,'test',NOW.date())['status']=='WAITING_FOR_VERIFIED_REFRESH'
    deliver.assert_not_called()


def test_portfolio_rejects_group_recipient(monkeypatch):
    import pytest
    from app.services import telegram_portfolio_review as portfolio
    monkeypatch.setattr(portfolio,'load_state',lambda *args:{})
    db=Mock();db.get.return_value=SimpleNamespace(enabled=True,recipient_type='GROUP')
    save=Mock();monkeypatch.setattr(portfolio,'save_state',save)
    with pytest.raises(ValueError): portfolio.portfolio_consent(db,'private',recipient_id='group',enabled=True)
    save.assert_not_called()


def test_portfolio_sharing_requires_unlock_session():
    from fastapi.testclient import TestClient
    from app.main import app
    client=TestClient(app)
    response=client.put('/api/scan-workspace/portfolios/example/telegram-sharing',json={'enabled':True,'recipient_id':'test'})
    assert response.status_code==401


def test_official_filings_first_run_is_baseline_only(monkeypatch):
    from app.services import telegram_official_events as events
    monkeypatch.setattr(events,'get_or_create_market_pulse_policy',lambda db:SimpleNamespace(enabled=True,personal_enabled=True))
    monkeypatch.setattr(events,'load_state',lambda *args:{})
    monkeypatch.setattr(events,'save_state',lambda *args:None)
    acquire=Mock();monkeypatch.setattr(events,'acquire_official_events',acquire)
    result=events.official_watchlist_events(Mock(),'test',NOW)
    assert result['status']=='BASELINE_ONLY'
    acquire.assert_not_called()


def test_scheduled_lock_is_released_on_exception(monkeypatch):
    import pytest
    from app.services import scheduled_worker as worker
    engine=MagicMock();connection=engine.connect.return_value.__enter__.return_value=Mock()
    connection.execute.return_value.scalar.return_value=True
    monkeypatch.setattr(worker,'engine',engine)
    monkeypatch.setattr(worker.runpy,'run_module',Mock(side_effect=RuntimeError('test')))
    with pytest.raises(RuntimeError):worker.run_job('morning')
    assert 'pg_advisory_unlock' in str(connection.execute.call_args.args[0])


def test_morning_recovery_does_not_run_after_deadline():
    from app.services.market_pulse_morning import maybe_morning_catchup
    db=Mock()
    assert maybe_morning_catchup(db,NOW)['status']=='OUTSIDE_RECOVERY_WINDOW'
    db.execute.assert_not_called()


def test_exact_private_delivery_never_fans_out(monkeypatch):
    from app.services import telegram_alerts as alerts
    receivers=[SimpleNamespace(recipient_id=k,chat_id=k) for k in ('chosen','other-person','group')]
    monkeypatch.setattr(alerts,'_eligible_recipients',lambda *args:receivers)
    client=Mock();client.send_message.return_value='test-message'
    monkeypatch.setattr(alerts,'TelegramBotClient',lambda token:client)
    db=Mock();db.scalar.return_value="claimed-delivery"
    result=alerts._deliver_event(db,'test',None,event_key='private',category='PRIVATE_PORTFOLIO_WEEKLY',message='private',recipient_ids={'chosen'})
    assert result['sent']==1
    client.send_message.assert_called_once_with('chosen','private')


def test_watchlist_batch_bounded_and_missing_daily_preserves_prior(monkeypatch):
    from app.services import watchlist_research_monitor as monitor
    from app.services import setup_monitor_store
    from app.api import research_v2_live as api
    db=Mock();db.execute.return_value.scalars.return_value.all.return_value=['AAA','BBB','CCC']
    monkeypatch.setattr(monitor,'load_state',lambda *args:{})
    monkeypatch.setattr(monitor,'save_state',lambda *args:None)
    monkeypatch.setattr(monitor,'SessionLocal',MagicMock())
    monkeypatch.setattr(api,'get_research_snapshot_service',lambda *args:None)
    monkeypatch.setattr(api,'get_supplemental_research_service',lambda *args:None)
    acquire=Mock(return_value=SimpleNamespace(report=SimpleNamespace(timeframe_coverage=[])))
    monkeypatch.setattr(api,'analyze_symbol_research',acquire)
    record=Mock();monkeypatch.setattr(setup_monitor_store,'record_observation',record)
    result=monitor.refresh_watchlist_batch(db,NOW)
    assert len(result['batch'])==2 and acquire.call_count==2
    assert result['failed']==['AAA','BBB']
    record.assert_not_called()
