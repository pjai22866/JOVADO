from datetime import date, datetime, timezone

from app.services.home_feed_health import annotate_snapshot, quote_health

NOW = datetime(2026,10,25,7,tzinfo=timezone.utc)

def row(**extra):
    return dict(price=100,status='LAST_SESSION',as_of='2026-10-23T10:30:00Z',**extra)

def test_nse_weekend_valid_close_is_green_but_not_live():
    result=quote_health(row(),NOW,family='india')
    assert result['colour']=='GREEN'
    assert 'not a live' in result['detail']

def test_eod_date_object_and_iso_session_label_are_supported():
    for stamp in (date(2026,10,23),'2026-10-23'):
        result=quote_health({'price':100,'status':'EOD','as_of':stamp},NOW,family='india')
        assert result['colour']=='GREEN'

def test_old_data_review_pending_yellow_and_missing_red():
    assert quote_health({**row(),'as_of':'2026-10-22T10:00:00Z'},NOW,family='india')['colour']=='YELLOW'
    assert quote_health({'status':'PENDING','price':None},NOW)['colour']=='YELLOW'
    for price in (None,0,float('nan'),float('inf'),'invalid'):
        assert quote_health({**row(),'price':price},NOW)['colour']=='RED'
    assert quote_health({**row(),'as_of':'2026-10-26T00:00:00Z'},NOW)['colour']=='RED'

def test_cache_or_crosscheck_failure_cannot_stay_green():
    assert quote_health(row(),NOW,family='india',cache_status='STALE')['colour']=='YELLOW'
    assert quote_health(row(reference_check={'status':'REVIEW_REFERENCE_DIFFERENCE'}),NOW,family='india')['colour']=='YELLOW'

def test_external_delayed_and_weekend_close_are_not_exchange_live():
    friday={**row(),'status':'DELAYED_SNAPSHOT','as_of':'2026-10-23T20:15:01Z'}
    assert quote_health(friday,NOW)['colour']=='GREEN'
    monday=datetime(2026,10,26,15,tzinfo=timezone.utc)
    assert quote_health(friday,monday)['colour']=='YELLOW'
    # An Asian/unknown earlier Friday print is not assumed the final close.
    assert quote_health(row(),NOW)['colour']=='YELLOW'

def test_volatility_and_all_quote_groups_are_annotated():
    snapshot=annotate_snapshot({'cache_status':'READY','india':[row()],'volatility':[{'name':'US VIX',**row()}]},NOW)
    assert snapshot['india'][0]['health']['colour']=='GREEN'
    assert snapshot['volatility'][0]['health']['colour']=='YELLOW'
    assert snapshot['health_checked_at']==NOW.isoformat()
