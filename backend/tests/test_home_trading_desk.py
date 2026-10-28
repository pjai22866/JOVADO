from datetime import datetime, timezone
import pytest
from app.services.home_movement import movement_view
from app.services.home_options import summarise_chain
from app.services.home_india_events import parse_events
NOW=datetime(2026,10,27,6,tzinfo=timezone.utc)

def test_movement_requires_real_near_interval_reference():
    history=[{'IT':{'price':100,'as_of':'2026-10-27T05:55:00+00:00'}}]
    current=[{'index_name':'IT','price':102,'as_of':NOW.isoformat()}]
    result=movement_view(history,[],current)['sectors'][0]
    assert result['move_5m']==2 and result['move_15m'] is None
    current[0]['as_of']='2026-10-27T06:02:00+00:00'
    assert movement_view(history,[],current)['sectors'][0]['move_5m'] is None

def chain():
    return [{'expiry':'2026-10-27','underlying_key':'NSE_INDEX|Nifty 50','underlying_spot_price':100,'strike_price':100,
        'call_options':{'market_data':{'oi':20,'prev_oi':10},'option_greeks':{'iv':12}},
        'put_options':{'market_data':{'oi':30,'prev_oi':40},'option_greeks':{'iv':13}}}]

def test_option_aggregation_and_missing_baseline():
    result=summarise_chain('Nifty 50',chain(),'2026-10-27',NOW)
    assert result['pcr']==1.5 and result['call_oi_change']==10 and result['put_oi_change']==-10
    rows=chain();del rows[0]['call_options']['market_data']['prev_oi']
    assert summarise_chain('Nifty 50',rows,'2026-10-27',NOW)['call_oi_change'] is None

@pytest.mark.parametrize('mutation',['expiry','duplicate','missing_oi'])
def test_invalid_chains_are_not_summarised(mutation):
    rows=chain()
    if mutation=='expiry':rows[0]['expiry']='2026-11-03'
    elif mutation=='duplicate':rows+=chain()
    else:rows[0]['call_options']['market_data']['oi']=None
    with pytest.raises(ValueError):summarise_chain('Nifty 50',rows,'2026-10-27',NOW)

def test_company_event_dates_do_not_invent_time_and_skip_old():
    rows=[{'symbol':'A','purpose':'Results','date':'28-Oct-2026'},{'symbol':'B','purpose':'Results','date':'26-Oct-2026'}]
    result=parse_events(rows,'meeting',NOW)
    assert len(result)==1 and result[0]['date']=='2026-10-28'
    assert result[0]['published_at'] is None and not result[0]['time_known']

def test_announcement_external_links_are_not_trusted():
    row={'symbol':'A','desc':'Results','an_dt':'27-Oct-2026 10:00:00','attchmntFile':'javascript:bad()'}
    assert parse_events([row],'announcement',NOW)[0]['url'].startswith('https://www.nseindia.com/')

def test_volume_requires_minimum_history_and_never_uses_daily_volume():
    from app.services.home_relative_volume import volume_ratio
    assert volume_ratio(200,[100]*4) is None
    assert volume_ratio(200,[100]*5)==2
    assert volume_ratio(None,[100]*5) is None
    assert volume_ratio(200,[0]*20) is None

def test_rbi_local_time_is_explicit_and_foreign_naive_time_rejected():
    from app.services.home_official_news import parse_headlines
    xml='<rss><channel><item><title>Release</title><link>https://rbi.org.in/release</link><pubDate>Tue, 27 Oct 2026 10:00:00</pubDate></item></channel></rss>'
    rows=parse_headlines(xml,'RBI',NOW)
    assert len(rows)==1 and 'interpreted as IST' in rows[0]['time_basis']
    assert parse_headlines(xml,'Fed',NOW)==[]
