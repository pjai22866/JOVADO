from datetime import date
from app.services.home_closing import closing_projection, closing_options

DAY=date(2026,10,27)
PREVIOUS=date(2026,10,26)

def index(name, change, day=DAY, previous=PREVIOUS):
    return dict(name=name,category='Sector' if name!='Nifty 50' else 'Broad',as_of=day,
                previous_session=previous,change_pct=change,price=100,status='EOD')

def test_closing_excludes_missing_prices_and_rejects_mismatched_sector_dates():
    rows=[dict(symbol='A',close=100,volume=200000,change_pct=2,open=98,previous_close=97),
          dict(symbol='B',close=90,volume=10000,change_pct=-1),
          dict(symbol='NEW',close=12,volume=1000,change_pct=None)]
    result=closing_projection(DAY,PREVIOUS,rows,
        [index('Nifty 50',1),index('IT',3),index('Old sector',5,date(2026,10,26)),
         index('Bad baseline',3,previous=date(2026,10,23))],
        [dict(index_name='IT',symbol='A')])
    assert result['mode']=='CLOSING' and not result['is_market_open']
    assert (result['advances'],result['declines'],result['unchanged'])==(1,1,0)
    assert result['covered']==2 and result['universe']==3
    assert [r['index_name'] for r in result['sectors']['all']]==['IT']
    assert result['sectors']['all'][0]['relative_move_pct']==2
    assert result['stocks'][0]['vs_nifty_pp']==1
    assert result['stocks'][0]['above_vwap'] is None
    assert result['members']['IT']==['A']


def test_mismatched_benchmark_baseline_does_not_create_relative_performance():
    result=closing_projection(DAY,PREVIOUS,[dict(symbol='A',close=10,change_pct=1)],
        [index('Nifty 50',1,previous=date(2026,10,23)),index('IT',2)],[])
    assert result['stocks'][0]['vs_nifty_pp'] is None
    assert not result['sectors']['all']


def test_closing_chain_nearest_historical_expiry_and_missing_leg_guard():
    def leg(side,oi,expiry=DAY):
        return dict(symbol='NIFTY',strike=25000,option_type=side,oi=oi,close=12,expiry=expiry)
    rows=[leg('CE',100),leg('PE',150),leg('CE',1000,date(2026,11,3)),leg('PE',1000,date(2026,11,3))]
    result=closing_options(DAY,rows)
    assert result[0]['expiry']==str(DAY) and result[0]['pcr']==1.5
    assert result[0]['status']=='EOD' and result[0]['as_of']==str(DAY)
    assert 'iv' not in result[0]['chain'][0]['call']
    partial=closing_options(DAY,[leg('CE',100)])[0]
    assert partial['pcr'] is None and partial['paired_strikes']==0
    assert partial['chain'][0]['put']=={}
    assert closing_options(DAY,[leg('CE',100),leg('CE',200),leg('PE',100)])==[]


def test_closing_date_tracks_actual_close_and_weekends():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.services.home_closing import expected_closing_session
    zone=ZoneInfo('Asia/Kolkata')
    assert expected_closing_session(datetime(2026,10,27,15,31,tzinfo=zone))==DAY
    assert expected_closing_session(datetime(2026,10,27,9,0,tzinfo=zone))==PREVIOUS
    assert expected_closing_session(datetime(2026,10,25,20,0,tzinfo=zone))==date(2026,10,23)
