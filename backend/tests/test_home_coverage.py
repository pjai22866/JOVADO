from datetime import datetime,timedelta,timezone
from app.services.home_coverage import coverage_breakdown
from app.engines.data.upstox.instruments import cash_instrument_mapping
NOW=datetime(2026,10,28,7,tzinfo=timezone.utc)


def test_mapping_adds_exact_sme_and_trade_to_trade_but_rejects_ambiguous_or_debt():
    def r(symbol,key,series='EQ'):
        return {'segment':'NSE_EQ','trading_symbol':symbol,'instrument_key':'NSE_EQ|'+key,'instrument_type':series}
    rows=[r('SME','I1','SM'),r('T2T','I2','BE'),r('TRUST','I3','IV'),r('RIGHT','I4','RR'),r('BOND','I5','N0'),
          r('DUP','I6'),r('DUP','I7'),r('ALIAS','I8'),r('ALIAS2','I8'),{**r('WRONG','I9'),'isin':'I10'}]
    assert cash_instrument_mapping(rows)=={'SME':'NSE_EQ|I1','T2T':'NSE_EQ|I2','TRUST':'NSE_EQ|I3','RIGHT':'NSE_EQ|I4'}


def test_exclusion_reasons_are_exclusive_and_do_not_invent_stale_unchanged():
    def q(stamp=NOW,**kw):return {'last_price':100,'net_change':1,'last_trade_time':stamp.isoformat(),**kw}
    symbols=['current','absent','invalid','unverified','old','stale','dup1','dup2','unmapped']
    meta=[{'symbol':s,'upstox_instrument_key':None if s=='unmapped' else 'dup' if s.startswith('dup') else s} for s in symbols]
    raw={'current':q(),'invalid':q(last_price=float('nan')),'unverified':q(last_trade_time=None),
         'old':q(NOW-timedelta(days=1)),'stale':q(NOW-timedelta(minutes=6)),'dup':q()}
    result=coverage_breakdown(meta,raw,NOW)
    counts={k:v['count'] for k,v in result['groups'].items()}
    assert sum(counts.values())==len(symbols)
    assert counts=={'CURRENT':1,'UNMAPPED':1,'AMBIGUOUS_MAPPING':2,'NO_QUOTE':1,'INVALID_QUOTE':1,'UNVERIFIED_TIME':1,'PREVIOUS_SESSION':1,'STALE_TRADE':1}


def test_browser_payload_keeps_each_stock_once_without_mutating_internal_lookup(monkeypatch):
    from app.api import home
    row={'symbol':'A','price':100};snapshot={'stocks':[row],'stock_map':{'A':row},'usable':True}
    monkeypatch.setattr(home,'breadth_snapshot',lambda:snapshot)
    assert home.live()=={'stocks':[row],'usable':True}
    assert home.breadth()==home.live()
    assert snapshot['stock_map']['A'] is row
