from datetime import datetime, date, timezone, timedelta

import pandas as pd

from app.services.home_market_sources import validate_yahoo, normalise_upstox, classify_futures_quote
from app.services.home_official_news import parse_headlines, parse_bls_calendar

UTC = timezone.utc
NOW = datetime(2026, 10, 24, 12, tzinfo=UTC)


def history():
    return pd.DataFrame({"Close": [100, 102]}, index=pd.date_range("2026-10-22", periods=2, tz="America/New_York"))


def metadata():
    return {"regularMarketPrice": 102, "regularMarketTime": datetime(2026,10,23,20,tzinfo=UTC).timestamp(),
            "instrumentType":"FUTURE", "currency":"USD"}


def test_yahoo_valid_is_not_promoted_to_live_or_independent_verification():
    result = validate_yahoo("WTI", "CL=F", "USD/barrel", "FUTURE", history(), metadata(), NOW)
    assert result['status'] == 'DELAYED_SNAPSHOT'
    assert result['change_pct'] == 2
    assert result['independent_crosscheck'] is False
    assert 'rolling' in result['contract']


def test_yahoo_mismatch_wrong_currency_missing_reference_and_future_are_withheld():
    cases = [{"regularMarketPrice":111}, {"currency":"INR"}, {"regularMarketTime":None},
             {"regularMarketTime":(NOW+timedelta(minutes=1)).timestamp()}, {"instrumentType":"EQUITY"}]
    for update in cases:
        result = validate_yahoo("WTI","CL=F","USD/barrel","FUTURE",history(),{**metadata(),**update},NOW)
        assert result['status'] == 'UNAVAILABLE'
        assert result['price'] is None and result['change_pct'] is None


def raw_quote():
    return {'last_price':102,'net_change':2,'oi':1200,
            'last_trade_time':datetime(2026,10,23,10,tzinfo=UTC).isoformat(), 'timestamp':NOW.isoformat()}


def test_fresh_saturday_snapshot_does_not_make_friday_trade_live():
    result = normalise_upstox('test','key',raw_quote(),NOW)
    assert result['status'] == 'LAST_SESSION'
    assert result['as_of'].startswith('2026-10-23')
    assert result['snapshot_at'].startswith('2026-10-24')


def test_quote_missing_trade_time_or_bad_reference_is_unavailable():
    for changes in ({'last_trade_time':None},{'net_change':200},{'last_price':float('nan')}):
        assert normalise_upstox('test','key',{**raw_quote(),**changes},NOW)['status'] == 'UNAVAILABLE'


def contract():
    return {'instrument_key':'NSE_FO|123','trading_symbol':'TEST OCT FUT',
            'expiry':datetime(2026,10,27,tzinfo=UTC).timestamp()*1000}


def baseline(expiry=date(2026,10,27), day=date(2026,10,22)):
    return {'symbol':'TEST','expiry':expiry,'date':day,'close':100,'oi':1000}


def test_futures_baseline_is_same_contract_and_prior_session():
    result = classify_futures_quote('TEST',contract(),raw_quote(),[baseline()],NOW)
    assert result['group'] == 'LONG_BUILDUP'
    assert result['oi_change_pct'] == 20
    assert result['rollover_window']
    assert result['previous_session'] == '2026-10-22'
    for rows in ([baseline(expiry=date(2026,11,27))], [baseline(day=date(2026,10,23))],
                 [{**baseline(),'oi':None}], [{**baseline(),'oi':0}]):
        assert classify_futures_quote('TEST',contract(),raw_quote(),rows,NOW)['group'] == 'UNAVAILABLE'


def test_futures_does_not_bridge_missing_matching_session():
    rows=[baseline(day=date(2026,10,21)),{**baseline(),'symbol':'OTHER'}]
    assert classify_futures_quote('TEST',contract(),raw_quote(),rows,NOW)['group'] == 'UNAVAILABLE'


def test_calendar_dst_folded_lines_and_no_guessed_floating_time():
    text='''BEGIN:VCALENDAR
BEGIN:VEVENT
UID:one
SUMMARY:Jobs\n+ report
DTSTART;TZID=America/New_York:20261102T083000
END:VEVENT
BEGIN:VEVENT
UID:floating
SUMMARY:Do not guess timezone
DTSTART:20261102T083000
END:VEVENT
END:VCALENDAR'''
    events=parse_bls_calendar(text,NOW)
    assert len(events)==1
    assert events[0]['starts_at']=='2026-11-02T08:30:00-05:00'
    assert events[0]['forecast'] is None


def test_news_requires_official_url_aware_date_and_recent_publication():
    content='''<rss><channel><item><title>Release</title><link>https://www.federalreserve.gov/newsevents/test.htm</link><pubDate>Fri, 23 Oct 2026 14:00:00 GMT</pubDate></item>
    <item><title>Untrusted</title><link>https://federalreserve.gov.evil.example/test</link><pubDate>Fri, 23 Oct 2026 14:00:00 GMT</pubDate></item></channel></rss>'''
    assert len(parse_headlines(content,'Fed',NOW))==1


def test_source_poll_is_single_flight_with_failed_attempt_backoff(monkeypatch):
    from app.services import home_market_sources as source
    starts=[]
    class Thread:
        def __init__(self,**kwargs): pass
        def start(self): starts.append(1)
    monkeypatch.setattr(source,'Thread',Thread)
    monkeypatch.setattr(source,'_busy',False)
    monkeypatch.setattr(source,'_snapshot',None)
    monkeypatch.setattr(source,'_updated',0)
    monkeypatch.setattr(source,'_attempted',0)
    monkeypatch.setattr(source,'monotonic',lambda:1000)
    assert source.market_snapshot()['cache_status']=='WARMING'
    source.market_snapshot()
    assert starts==[1]
    source._busy=False
    source.market_snapshot()
    assert starts==[1]


def test_scanner_context_uses_each_symbols_actual_candle_date(monkeypatch):
    from app.engines.data.jobs import compute_scan_hub_context as job
    monkeypatch.setattr(job,'get_latest_matched_symbols',lambda:(date(2026,10,23),{'TEST'}))
    monkeypatch.setattr(job,'_bulk_load_price_rows',lambda symbols:{'TEST':[(date(2026,10,22),100,110,90,1000,40)]})
    monkeypatch.setattr(job,'_bulk_load_seasonality',lambda symbols:{})
    monkeypatch.setattr(job,'_bulk_load_sectors',lambda symbols:{})
    monkeypatch.setattr(job,'compute_symbol_snapshot',lambda rows:dict.fromkeys(
        ('ltp','chg_pct','rsi','obv_trend','divergence','deliv_pct','deliv_avg_20d','deliv_state'),1))
    result=job.compute_scan_hub_context()
    assert result['alerts'][0]['data_as_of']==date(2026,10,22)


def test_ecb_reference_is_a_dated_cross_rate_not_live_fx():
    from app.services.home_market_sources import ecb_fx_reference
    content='<root><Cube time="2026-10-23"><Cube currency="USD" rate="1.12"/><Cube currency="INR" rate="106.4"/></Cube></root>'
    r=ecb_fx_reference(content,NOW)
    assert r['usdinr']==95
    assert r['date']=='2026-10-23'
    assert 'time differs' in r['scope']


def test_foreign_index_history_uses_its_own_currency():
    result=validate_yahoo('Hang Seng','^HSI','Index points','INDEX',history(),
        {**metadata(),'instrumentType':'INDEX','currency':'HKD'},NOW,expected_currency='HKD')
    assert result['status']=='DELAYED_SNAPSHOT'


def test_matching_global_history_has_separate_provenance(monkeypatch):
    from app.services import home_market_sources as source
    monkeypatch.setattr(source,'_cash_index_history',lambda name:{'price':100,'as_of':'2026-10-23T20:00:00Z','series':[99,100]})
    rows=[{'name':'DOW JONES','price':100,'as_of':'2026-10-23T19:59:00Z','series':[]}]
    source.attach_global_history(rows)
    assert rows[0]['series']==[99,100]
    assert 'Yahoo' in rows[0]['history_provider']
    assert 'separate source' in rows[0]['history_status']


def test_global_history_does_not_mix_different_dates_or_instruments(monkeypatch):
    from app.services import home_market_sources as source
    monkeypatch.setattr(source,'_cash_index_history',lambda name:{'price':100,'as_of':'2026-10-22T20:00:00Z','series':[99,100]})
    rows=[{'name':'DOW JONES','price':100,'as_of':'2026-10-23T19:59:00Z','series':[]},
          {'name':'GIFT NIFTY','price':23000,'as_of':'2026-10-23T19:59:00Z','series':[]}]
    source.attach_global_history(rows)
    assert all(not r['series'] for r in rows)
    assert 'withheld' in rows[0]['history_status']
