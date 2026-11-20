from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo
import pytest
from app.services import morning_brief_preview as previews
from app.services import morning_brief_data as data
from app.services import telegram_alerts as alerts

NOW=datetime(2026,11,20,8,55,tzinfo=ZoneInfo('Asia/Kolkata'))

def quote(provider,minutes=0,**changes):
    return dict(name='S&P',price=100,change_pct=1,provider=provider,status='DELAYED_SNAPSHOT' if provider=='YAHOO_FINANCE' else 'SNAPSHOT',as_of=(NOW-timedelta(minutes=minutes)).isoformat(),**changes)

@pytest.mark.parametrize('primary',[{},None,{'status':'UNAVAILABLE'}, {'status':'STALE','price':1}, {'price':100,'change_pct':1,'as_of':'bad'}])
def test_failed_primary_cannot_overwrite_fallback(primary):
    fallback=quote('YAHOO_FINANCE')
    assert data.select_brief_quote(primary,fallback,NOW) is fallback

def test_whole_newest_valid_provider_quote_wins():
    fallback=quote('YAHOO_FINANCE',5)
    primary=quote('UPSTOX',10)
    assert data.select_brief_quote(primary,fallback,NOW) is fallback
    primary=quote('UPSTOX')
    assert data.select_brief_quote(primary,fallback,NOW) is primary


def setup_preview(monkeypatch):
    from app.services import morning_brief_image, morning_brief_intraday_preview
    monkeypatch.setattr(morning_brief_intraday_preview,"prime_preview_feeds",lambda now:None)
    monkeypatch.setattr(morning_brief_intraday_preview,"project_preview_data",lambda db,data,now:data)
    previews._PREVIEWS.clear()
    monkeypatch.setattr(alerts,'_is_nse_market_day',lambda day:True)
    monkeypatch.setattr(alerts,'market_source_freshness',lambda now:{'fresh':True,'latest_price_date':'2026-11-19'})
    monkeypatch.setattr(alerts,'latest_market_report',lambda kind:{'status':'COMPLETED','market_date':'2026-11-19'})
    monkeypatch.setattr(data,'build_morning_brief',lambda *args:{'quotes':{'S&P':quote('YAHOO_FINANCE')}})
    monkeypatch.setattr(morning_brief_image,'render_morning_brief',lambda *args:b'exact-verified-photo')
    deliver=Mock(return_value={'sent':1,'skipped':0,'failed':0})
    monkeypatch.setattr(alerts,'_deliver_event',deliver)
    monkeypatch.setattr(alerts,'get_or_create_market_pulse_policy',lambda db:SimpleNamespace(enabled=True))
    monkeypatch.setattr(alerts,'_eligible_recipients',lambda *args:[SimpleNamespace(recipient_id='r1')])
    return deliver


def test_preview_never_sends_and_retry_uses_same_picture_and_key(monkeypatch):
    deliver=setup_preview(monkeypatch)
    result=previews.create_preview(None,now=NOW)
    deliver.assert_not_called()
    assert result['image_data_url'].startswith('data:image/png;base64,')
    db=SimpleNamespace(scalars=lambda query:['SENT'])
    for _ in range(2):
        assert previews.send_preview(db,result['preview_id'],'test-token',now=NOW)['status']=='DELIVERED'
    assert deliver.call_args_list[0].kwargs['event_key']==deliver.call_args_list[1].kwargs['event_key']
    assert deliver.call_args.kwargs['photo']==b'exact-verified-photo'
    assert 'update' in deliver.call_args.kwargs['event_key']

@pytest.mark.parametrize('minutes',[16,24*60])
def test_expired_preview_is_not_sent(monkeypatch,minutes):
    deliver=setup_preview(monkeypatch);result=previews.create_preview(None,now=NOW)
    with pytest.raises(previews.BriefPreviewError,match='expired'):
        previews.send_preview(None,result['preview_id'],'token',now=NOW+timedelta(minutes=minutes))
    deliver.assert_not_called()


def test_stale_cash_cannot_build_or_send(monkeypatch):
    deliver=setup_preview(monkeypatch)
    monkeypatch.setattr(alerts,'market_source_freshness',lambda now:{'fresh':False})
    with pytest.raises(previews.BriefPreviewError,match='pending'):
        previews.create_preview(None,now=NOW)
    deliver.assert_not_called()


def test_uncertain_delivery_requires_review(monkeypatch):
    setup_preview(monkeypatch);result=previews.create_preview(None,now=NOW)
    db=SimpleNamespace(scalars=lambda query:['UNKNOWN'])
    assert previews.send_preview(db,result['preview_id'],'token',now=NOW)['status']=='DELIVERY_REVIEW'


def test_generated_time_is_after_quote_collection(monkeypatch):
    from app.services import morning_brief_image
    setup_preview(monkeypatch)
    finished=NOW+timedelta(seconds=25)
    monkeypatch.setattr(data,'build_morning_brief',lambda *args:{'quotes':{},'generated_at':finished})
    render=Mock(return_value=b'photo')
    monkeypatch.setattr(morning_brief_image,'render_morning_brief',render)
    result=previews.create_preview(None,now=NOW)
    assert result['generated_at']==finished.isoformat()
    assert render.call_args.args[1]==finished
