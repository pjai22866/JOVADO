"""Completed-close planning windows. Percentage-point excess returns, not ratio RS."""
from collections import defaultdict
from math import isfinite
from sqlalchemy import text
from app.domains.technical_screener.ohlc import reference_dates

WINDOWS=(1,5,10,15,20)
SOURCE='NIFTY_INDICES_OFFICIAL'
BENCHMARK='Nifty 50'


def change(history,dates):
    values=[history.get(d) for d in dates]
    if not values or any(v is None or not isfinite(float(v)) or float(v)<=0 for v in values):return None
    return (float(values[-1])/float(values[0])-1)*100


def window_row(name,history,benchmark,dates):
    windows={};absolute={}
    for n in WINDOWS:
        period=dates[-n-1:]
        a=change(history,period) if len(period)==n+1 else None
        b=change(benchmark,period) if len(period)==n+1 else None
        absolute[str(n)]=a
        windows[str(n)]=a-b if a is not None and b is not None else None
    return {'name':name,'windows':windows,'returns':absolute,'needs_data':any(v is None for v in windows.values())}


def summaries(rows):
    valid=[r for r in rows if all(r['windows'].get(str(n)) is not None for n in WINDOWS)]
    def pick(predicate):return [r['name'] for r in sorted(valid,key=lambda r:-(r['windows']['5'])) if predicate(r['windows'])]
    return {
        'consistent':pick(lambda w:all(w[str(n)]>0 for n in (5,10,15,20))),
        'emerging':pick(lambda w:w['5']>0 and w['20']<=0),
        'fading':pick(lambda w:w['20']>0 and (w['5']<0 or w['1']<0)),
        'weak':pick(lambda w:all(w[str(n)]<0 for n in (5,10,15,20))),
        'counter_move':pick(lambda w:w['1']*w['5']<0),
        'evaluated':len(valid),'pending':len(rows)-len(valid),
    }


def load_planning_strength(db,as_of):
    dates=[*reference_dates(as_of,21),as_of]
    names=dict(db.execute(text('SELECT index_name,category FROM india.indices')).all())
    history=defaultdict(dict)
    for name,day,close in db.execute(text('SELECT index_name,date,value FROM india.index_value_history WHERE source=:source AND date=ANY(:dates)'),{'source':SOURCE,'dates':dates}):
        history[name][day]=close
    benchmark=history[BENCHMARK]
    indices=[{**window_row(name,history[name],benchmark,dates),'category':category} for name,category in names.items() if category=='Sector' or name in ('Nifty Midcap 100','Nifty Smallcap 100')]
    indices.sort(key=lambda r:(r['windows']['5'] is None,-(r['windows']['5'] or 0),r['name']))
    universe_date=db.execute(text("SELECT MAX(date) FROM india.fo_oi WHERE date<=:day AND instrument IN ('STF','FUTSTK')"),{'day':as_of}).scalar()
    symbols=list(db.execute(text("SELECT DISTINCT symbol FROM india.fo_oi WHERE date=:day AND expiry>=:asof AND instrument IN ('STF','FUTSTK') ORDER BY symbol"),{'day':universe_date,'asof':as_of}).scalars()) if universe_date else []
    prices=defaultdict(dict)
    if symbols:
        for symbol,day,close in db.execute(text('SELECT symbol,date,close FROM india.prices WHERE symbol=ANY(:symbols) AND date=ANY(:dates)'),{'symbols':symbols,'dates':dates}):prices[symbol][day]=close
    memberships=defaultdict(list)
    for symbol,index in db.execute(text("SELECT c.symbol,c.index_name FROM india.index_constituents c JOIN india.indices i USING(index_name) WHERE i.category='Sector' ORDER BY c.symbol,c.index_name")):
        memberships[symbol].append(index)
    stocks=[]
    for symbol in symbols:
        row=window_row(symbol,prices[symbol],benchmark,dates)
        row['sector_windows']={sector:window_row(symbol,prices[symbol],history[sector],dates)['windows'] for sector in memberships[symbol]}
        row['previous_5d']=window_row(symbol,prices[symbol],benchmark,dates[:-1])['windows']['5']
        row['rank_change']=None
        stocks.append(row)
    paired=[r for r in stocks if r['windows']['5'] is not None and r['previous_5d'] is not None]
    previous={r['name']:i for i,r in enumerate(sorted(paired,key=lambda r:(-r['previous_5d'],r['name'])),1)}
    for i,row in enumerate(sorted(paired,key=lambda r:(-r['windows']['5'],r['name'])),1):row['rank_change']=previous[row['name']]-i
    stocks.sort(key=lambda r:(r['windows']['5'] is None,-(r['windows']['5'] or 0),r['name']))
    focus=[r['name'] for r in stocks if r['windows']['5'] is not None and r['windows']['5']>0][:6]
    focus += [r['name'] for r in reversed(stocks) if r['windows']['5'] is not None and r['windows']['5']<0][:6]
    return {'as_of':as_of,'previous_session':dates[-2],'dates':dates,'indices':indices,'summary':summaries(indices),
            'stocks':stocks,'stock_summary':summaries(stocks),'focus':focus,'fno_universe_as_of':universe_date,
            'fno_eligibility_current':universe_date==as_of,'paired_rank_coverage':len(paired),
            'formula':'Index/stock return minus Nifty return over identical completed NSE sessions, in percentage points. Sector comparisons use each named constituent sector separately.',
            'rank_scope':'5D rank change vs preceding completed close, using the common eligible universe; not a change since a Telegram message.'}
