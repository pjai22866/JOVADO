from datetime import datetime,timedelta,timezone
from app.services.home_focus import build_focus
NOW=datetime(2026,10,28,7,tzinfo=timezone.utc)


def snapshot():
    return {'usable':True,'is_market_open':True,'session_date':'2026-10-28','checked_at':NOW.isoformat(),'as_of':NOW.isoformat(),
        'sectors':{'leaders':[{'index_name':'Nifty Auto','as_of':NOW.isoformat()}],'laggards':[{'index_name':'Nifty IT','as_of':NOW.isoformat()}]},
        'intelligence':{'coverage':{'stocks':3},'mode':'CURRENT','as_of':NOW.isoformat(),'lanes':{'BUYING_PRESSURE':{'count':3},'DISTRIBUTION_WATCH':{'count':1}},
        'watchlist_changes':[{'symbol':'X','as_of':NOW.isoformat()}]}}


def test_focus_uses_covered_evidence_and_rejects_expired_failed_or_closed_current():
    result=build_focus(snapshot(),NOW)
    assert 'Nifty Auto' in result['cards'][0]['lines'][0]
    assert '3 buying-side / 1 selling-side' in result['cards'][1]['lines'][0]
    assert 'X' in result['cards'][2]['lines'][0]
    for change in ({'usable':False},{'is_market_open':False},{'session_date':'2026-10-27'},{'checked_at':(NOW-timedelta(seconds=46)).isoformat()}):
        assert build_focus({**snapshot(),**change},NOW) is None


def test_stale_sector_or_participation_never_becomes_research_focus():
    s=snapshot();old=(NOW-timedelta(minutes=6)).isoformat()
    s['sectors']['leaders'][0]['as_of']=old;s['intelligence']['as_of']=old
    result=build_focus(s,NOW)
    assert 'not verified' in result['cards'][0]['lines'][0]
    assert 'incomplete' in result['cards'][1]['lines'][0]
    assert 'not ready' in result['cards'][2]['lines'][0]


def test_closing_focus_stays_dated_and_never_claims_live_pressure():
    s=snapshot();s.update(mode='CLOSING',is_market_open=False,session_date='2026-10-27',as_of='2026-10-27')
    s['intelligence'].update(mode='CLOSING',as_of='2026-10-27')
    s['sectors']['leaders'][0]['as_of']='2026-10-27'
    result=build_focus(s,NOW)
    assert result['mode']=='CLOSING'
    assert 'dated completed evidence' in result['cards'][1]['lines'][0]
    assert 'next session' in result['cards'][2]['lines'][0]
