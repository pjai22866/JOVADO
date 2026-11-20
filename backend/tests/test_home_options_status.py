from datetime import datetime, timezone, timedelta
import pytest
from app.services import home_options

@pytest.mark.parametrize('rows,status,usable', [
    ([{'status':'SNAPSHOT'},{'status':'SNAPSHOT'}], 'READY', True),
    ([{'status':'SNAPSHOT'},{'status':'UNAVAILABLE'}], 'PARTIAL', True),
    ([{'status':'UNAVAILABLE'},{'status':'UNAVAILABLE'}], 'UNAVAILABLE', False),
])
def test_status_requires_available_current_chains(monkeypatch, rows, status, usable):
    monkeypatch.setattr(home_options, 'session_state', lambda now: ('2026-11-19',True,None))
    monkeypatch.setattr(home_options, '_busy', True)
    monkeypatch.setattr(home_options, '_value', {'checked_at':datetime.now(timezone.utc).isoformat(), 'session_date':'2026-11-19','rows':rows})
    result=home_options.options_snapshot()
    assert result['status']==status
    assert result['usable'] is usable
    assert (result['reason'] is None) == (status=='READY')

@pytest.mark.parametrize('opened,stamp,status', [
    (False, datetime.now(timezone.utc).isoformat(), 'CLOSED'),
    (True, (datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat(), 'WAITING'),
    (True, 'bad-date', 'WAITING'),
])
def test_stale_closed_and_invalid_dates_hide_old_chains(monkeypatch, opened, stamp, status):
    monkeypatch.setattr(home_options,'session_state',lambda now: ('2026-11-19',opened,None))
    monkeypatch.setattr(home_options,'_busy',True)
    monkeypatch.setattr(home_options,'_value',{'checked_at':stamp,'session_date':'2026-11-19','rows':[{'status':'SNAPSHOT'}]})
    result=home_options.options_snapshot()
    assert result['rows']==[]
    assert result['usable'] is False
    assert result['status']==status
