"""Completed NSE-session delivery/price/volume/OBV review queue.

A read-only consumer of the existing delivery, SMA and OBV engines. This is
not an intraday scanner, a probability score or an order instruction.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
import logging
from math import isfinite
from threading import Lock
import time

import pandas as pd
from sqlalchemy import case, func, select, text

from app.db.models.prices import Price
from app.db.models.nse_symbols import NseSymbol
from app.db.models.index_constituents import IndexMeta, IndexConstituent
from app.domains.research_v2.calendar import SessionKind
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.domains.technical_screener.delivery import HIGH_VOLUME, regular_delivery_dates, regular_delivery_metrics
from app.domains.technical_screener.sma import evaluate_sma
from app.domains.technical_screener.universe import stock_universe_rows
from app.engines.indicators.obv import obv
from app.engines.smart_engine.analyzers import OBVDivergenceDetector
from app.services.market_data_freshness import INDIA_TIME, latest_completed_market_date

logger = logging.getLogger(__name__)
VERSION = 'delivery-shortlist-2.0'
LABELS = {'BULLISH':'Bullish confirmation','BEARISH':'Bearish pressure','EARLY_WATCH':'Early watch','MIXED_PENDING':'Mixed / Pending'}
_CACHE = {}
_LOCK = Lock()
TTL = 300


def number(value, digits=2):
    if value is None:
        return None
    value = float(value)
    return (round(value,digits) if digits is not None else value) if isfinite(value) else None


def check(key, label, passed, detail):
    return {'key':key,'label':label,'status':'PENDING' if passed is None else 'PASS' if passed else 'FAIL','detail':detail}


def classify(facts):
    """Classify facts only; unevaluated inputs never become failed checks."""
    qty = facts.get('quantity_ratio')
    volume = facts.get('volume_ratio')
    divergence = facts.get('divergence')
    trend = facts.get('obv_trend')
    bullish_price = facts.get('bullish_price')
    bearish_price = facts.get('bearish_price')
    activity = None if qty is None else qty >= float(HIGH_VOLUME)
    volume_ok = None if volume is None else volume >= float(HIGH_VOLUME)
    bullish = [
        check('price','Daily price',bullish_price,'Up close above SMA20 and SMA50, with SMA20 above SMA50.'),
        check('quantity','Delivery quantity',activity,'At least 1.5× the prior 20 regular-session quantity average.'),
        check('volume','Traded volume',volume_ok,'At least 1.5× the prior 20 regular-session volume average.'),
        check('obv','OBV direction',None if trend is None else trend=='RISING','Shared 20-session OBV direction must be rising.'),
        check('divergence','No opposing divergence',None if divergence is None else divergence!='BEARISH','No confirmed bearish pivot-based price/OBV divergence.'),
    ]
    bearish = [
        check('price','Daily price',bearish_price,'Down close below SMA20 and SMA50, with SMA20 below SMA50.'),
        *bullish[1:3],
        check('obv','OBV direction',None if trend is None else trend=='FALLING','Shared 20-session OBV direction must be falling.'),
        check('divergence','No opposing divergence',None if divergence is None else divergence!='BULLISH','No confirmed bullish pivot-based price/OBV divergence.'),
    ]
    category,direction = 'MIXED_PENDING','NEUTRAL'
    status = facts.get('data_status','READY')
    reasons = list(facts.get('reasons',[]))
    if status == 'READY' and any(item['status']=='PENDING' for item in [*bullish,*bearish]):
        status='PENDING'
        reasons.append('One or more required dated inputs are missing; the stock was not evaluated as a non-match.')
    if status == 'READY':
        if all(item['status']=='PASS' for item in bullish):
            category,direction='BULLISH','BULLISH'
        elif all(item['status']=='PASS' for item in bearish):
            category,direction='BEARISH','BEARISH'
        elif divergence == 'BULLISH' and bullish_price is False:
            category,direction='EARLY_WATCH','BULLISH'
            reasons.append('Bullish OBV divergence; bullish price confirmation is still missing. Activity checks may also remain unmet.')
        elif divergence == 'BEARISH' and bearish_price is False:
            category,direction='EARLY_WATCH','BEARISH'
            reasons.append('Bearish OBV divergence; bearish price confirmation is still missing. Activity checks may also remain unmet.')
        else:
            direction='BULLISH' if bullish_price else 'BEARISH' if bearish_price else 'NEUTRAL'
            reasons.append('Inputs are available but do not give one consistent confirmation.')
    checks = bearish if direction=='BEARISH' else bullish
    return {**facts,'category':category,'label':LABELS[category],'direction':direction,'data_status':status,
            'reasons':reasons,'bullish_checks':bullish,'bearish_checks':bearish,
            'matched_checks':[item['label'] for item in checks if item['status']=='PASS'],
            'remaining_checks':[item['label'] for item in checks if item['status']!='PASS']}


def evaluate_stock(symbol, name, history, target, price_dates):
    """Keep price windows and regular delivery windows dated and distinct."""
    facts={'symbol':symbol,'name':name,'as_of':None,'close':None,'change_pct':None,
           'sma20':None,'sma50':None,'daily_structure':None,'bullish_price':None,'bearish_price':None,
           'quantity_ratio':None,'volume_ratio':None,'delivery_pct':None,
           'delivery_quantity':None,'quantity_source':None,'weighted_20d_pct':None,
           'turnover_cr':None,'average_turnover_cr':None,'obv_trend':None,
           'divergence':None,'divergence_note':None,'series':None,'regime':'UNKNOWN',
           'data_status':'PENDING','reasons':[]}
    if not history:
        facts['reasons']=['No stored price record for this stock in the required completed-session window.']
        return classify(facts)
    by_date={row.date:row for row in history}
    latest=history[-1]
    facts['as_of']=latest.date.isoformat()
    facts['close']=number(latest.close)
    facts['series']=latest.series
    if latest.date!=target:
        facts['data_status']='STALE'
        facts['reasons']=['The stock has no price record for the selected completed NSE session.']
        return classify(facts)
    prior_dates=regular_delivery_dates(target)[-20:]
    metrics=regular_delivery_metrics(latest,[by_date.get(day) for day in prior_dates])
    facts.update(quantity_ratio=number(metrics['regular_quantity_ratio'],None),volume_ratio=number(metrics['regular_volume_ratio'],None),
                 delivery_pct=number(latest.deliv_pct),delivery_quantity=number(metrics['session_delivery_quantity'],0),
                 quantity_source=metrics['session_delivery_quantity_source'],weighted_20d_pct=number(metrics['weighted_delivery_20']),
                 regime=metrics['delivery_regime'])
    if latest.close is not None and latest.volume is not None:
        facts['turnover_cr']=number(float(latest.close)*latest.volume/1e7)
    if metrics['delivery_regime']=='T2T':
        facts['data_status']='NOT_APPLICABLE'
        facts['reasons']=['T2T mandatory delivery is kept separate from this directional shortlist. Quantity and volume facts remain visible when published.']
    elif metrics['delivery_regime']=='UNKNOWN':
        facts['reasons']=['The dated NSE settlement series is unavailable; no normal/T2T classification is inferred.']
    elif not metrics['regime_comparable']:
        facts['reasons']=['Settlement series changed or dated T2T coverage is incomplete. A comparable prior-20D baseline is pending.']
    else:
        facts['data_status']='READY'
    slots=[by_date.get(day) for day in price_dates[-50:]]
    closes=[row.close if row is not None else None for row in slots]
    ma20=evaluate_sma(closes,condition='above',period=20)
    ma50=evaluate_sma(closes,condition='above',period=50)
    facts['sma20']=number(ma20.get('rhs'))
    facts['sma50']=number(ma50.get('rhs'))
    if ma20['status']!='DATA_REQUIRED' and ma50['status']!='DATA_REQUIRED' and latest.close is not None:
        close=float(latest.close);avg20=ma20['rhs'];avg50=ma50['rhs']
        facts['daily_structure']='BULLISH' if close>avg20>avg50 else 'BEARISH' if close<avg20<avg50 else 'MIXED'
    if len(slots)>=2 and slots[-2] is not None and slots[-2].close and latest.close:
        facts['change_pct']=number((float(latest.close)/float(slots[-2].close)-1)*100,None)
    if ma20['status']!='DATA_REQUIRED' and ma50['status']!='DATA_REQUIRED' and facts['change_pct'] is not None:
        close=float(latest.close);avg20=ma20['rhs'];avg50=ma50['rhs']
        facts['bullish_price']=close>avg20>avg50 and facts['change_pct']>0
        facts['bearish_price']=close<avg20<avg50 and facts['change_pct']<0
    recent=[by_date.get(day) for day in price_dates[-35:]]
    valid=lambda row: row is not None and all(number(getattr(row,key)) is not None and float(getattr(row,key))>0 for key in ('open','high','low','close')) and row.volume is not None and row.volume>=0 and row.high>=max(row.open,row.close,row.low) and row.low<=min(row.open,row.close,row.high)
    if len(recent)==35 and all(valid(row) for row in recent):
        frame=pd.DataFrame([{key:float(getattr(row,key)) for key in ('open','high','low','close','volume')} for row in recent])
        series=obv(frame.tail(21).reset_index(drop=True))
        delta=float(series.iloc[-1]-series.iloc[0])
        facts['obv_trend']='RISING' if delta>0 else 'FALLING' if delta<0 else 'FLAT'
        pivot=OBVDivergenceDetector.detect(frame)
        facts['divergence']=pivot['divergence']
        facts['divergence_note']=pivot['description'] or 'Pivot-based divergence scan completed; no divergence detected.'
    turnover_rows=[by_date.get(day) for day in prior_dates]
    if len(turnover_rows)==20 and all(row is not None and row.close and row.volume is not None for row in turnover_rows):
        facts['average_turnover_cr']=number(sum(float(row.close)*row.volume for row in turnover_rows)/20/1e7)
    return classify(facts)


def get_delivery_shortlist(db, index_name=None, refresh=False, now=None):
    current=now or datetime.now(INDIA_TIME)
    expected,note=latest_completed_market_date(current)
    base={'engine_version':VERSION,'generated_at':current.isoformat(),'expected_session':str(expected) if expected else None,
          'universe':index_name or 'All NSE stocks','labels':LABELS,
          'scope':'Completed NSE cash session only. Delivery is not live institutional flow. No order or entry instruction.',
          'rules':{'continuity':'Four disjoint five-session quantity blocks, confirmed by weighted delivery share; descriptive rules, no inferred buyer identity.','activity_minimum':float(HIGH_VOLUME),'price':'Daily close + SMA20/SMA50 alignment','obv':'Shared 20-session direction and 30-bar pivot divergence','delivery_baseline':'Fixed prior 20 regular NSE sessions, excluding the signal session.'}}
    if expected is None or note:
        return {**base,'status':'PENDING','as_of':None,'message':note or 'Verified completed NSE session unavailable.','rows':[],'counts':{},'coverage':{}}
    target=db.scalar(select(func.max(Price.date)).where(Price.date<=expected))
    if target is None:
        return {**base,'status':'PENDING','as_of':None,'message':'No completed NSE price session is stored.','rows':[],'counts':{},'coverage':{}}
    key=(target,index_name)
    cached=_CACHE.get(key)
    if not refresh and cached and time.monotonic()-cached[0]<TTL:
        return {**cached[1],'expected_session':str(expected),'status':'READY' if target==expected else 'STALE'}
    with _LOCK:
        cached=_CACHE.get(key)
        if not refresh and cached and time.monotonic()-cached[0]<TTL:
            return {**cached[1],'expected_session':str(expected),'status':'READY' if target==expected else 'STALE'}
        sessions=[s for year in {target.year,target.year-1} for s in _sessions(year) if s.trading_date<=target]
        price_dates=sorted(s.trading_date for s in sessions)[-50:]
        universe=stock_universe_rows(db,target,index_name)
        symbols=[symbol for symbol,_ in universe]
        names=dict(db.execute(select(NseSymbol.symbol,NseSymbol.name)).all())
        histories=defaultdict(list)
        if symbols and price_dates:
            query=select(Price.symbol,Price.date,Price.open,Price.high,Price.low,Price.close,Price.volume,Price.deliv_pct,Price.deliv_qty,Price.series).where(Price.symbol.in_(symbols),Price.date>=price_dates[0],Price.date<=target).order_by(Price.symbol,Price.date)
            for row in db.execute(query).yield_per(5000):
                histories[row.symbol].append(row)
        from app.services.delivery_continuity import continuity, review_category
        from app.db.models.sectors import Sector
        from app.db.models.monthly_returns import MonthlyReturn
        from app.db.models.verdict_cache import VerdictCache
        weekly={}
        for item in db.execute(select(VerdictCache.symbol,VerdictCache.full_result).where(VerdictCache.as_of_date==target)):
            value=(item[1] or {}).get('weekly_analysis') or {}
            if value.get('weekly_trend'):
                weekly[item[0]]=value['weekly_trend']
        sectors=dict(db.execute(select(Sector.symbol,Sector.sector)).all())
        seasonal={}
        for item in db.execute(select(MonthlyReturn.symbol,func.avg(MonthlyReturn.ret_pct),func.count(MonthlyReturn.ret_pct),func.sum(case((MonthlyReturn.ret_pct>0,1),else_=0)),func.max(MonthlyReturn.year)).where(MonthlyReturn.month==target.month,MonthlyReturn.year<target.year,MonthlyReturn.ret_pct.is_not(None)).group_by(MonthlyReturn.symbol)):
            seasonal[item[0]]={'month':target.month,'average_return':number(item[1]),'years':item[2],'win_rate':number(item[3]/item[2]*100),'last_year':item[4],'status':'READY' if item[2]>=3 else 'INSUFFICIENT_HISTORY'}
        rows=[]
        regular=any(s.trading_date==target and s.kind==SessionKind.REGULAR for s in sessions)
        for symbol in symbols:
            try:
                row=evaluate_stock(symbol,names.get(symbol),histories[symbol],target,price_dates)
                if not regular:
                    row=classify({**row,'data_status':'PENDING','reasons':['This is not a verified regular NSE session; shortened-session activity is not treated as normal confirmation.']})
            except Exception:
                logger.exception('Delivery shortlist could not evaluate %s',symbol)
                row=classify({'symbol':symbol,'name':names.get(symbol),'as_of':None,'data_status':'PENDING','reasons':['Stored inputs could not be evaluated; review data coverage.']})
            evidence=continuity(histories[symbol],target,price_dates)
            row.update(evidence)
            row['weekly_trend']=weekly.get(symbol)
            row['weekly_as_of']=str(target) if symbol in weekly else None
            row['sector']=sectors.get(symbol) or 'Unclassified'
            row['seasonality']=seasonal.get(symbol,{'month':target.month,'status':'PENDING','years':0})
            row['review_category']=review_category(row)
            rows.append(row)
        rows.sort(key=lambda row:(list(LABELS).index(row['category']),-(row.get('quantity_ratio') or 0),-(row.get('volume_ratio') or 0),row['symbol']))
        counts={key:sum(row['review_category']==key for row in rows) for key in ('BULLISH','BEARISH','EARLY_WATCH','MIXED','PENDING','STALE','NOT_APPLICABLE')}
        coverage={'total':len(rows),'evaluated':sum(row['data_status']=='READY' for row in rows),'pending':sum(row['data_status']=='PENDING' for row in rows),'stale':sum(row['data_status']=='STALE' for row in rows),'not_applicable':sum(row['data_status']=='NOT_APPLICABLE' for row in rows)}
        universes=list(db.scalars(select(IndexMeta.index_name).where(IndexMeta.index_name.in_(select(IndexConstituent.index_name).distinct())).order_by(IndexMeta.index_name)))
        radar=[]
        for sector in sorted({r['sector'] for r in rows}):
            members=[r for r in rows if r['sector']==sector]
            evaluated=[r for r in members if r['continuity']['label']!='PENDING' and r['data_status']=='READY']
            strong=sum(r['continuity']['label']=='SUSTAINED_IMPROVEMENT' for r in evaluated)
            radar.append({'sector':sector,'total':len(members),'evaluated':len(evaluated),'sustained':strong,'pending':len(members)-len(evaluated)})
        radar.sort(key=lambda r:(-r['sustained'],-r['evaluated'],r['sector']))
        from app.services.delivery_rotation import sector_rotation
        from app.services.delivery_radar_delivery import OUTPUT
        import json
        previous_file=OUTPUT/'last-delivered.json'
        try:previous=json.loads(previous_file.read_text()) if previous_file.exists() else None
        except (OSError,ValueError):
            logger.warning('Delivery rotation baseline unavailable; keeping current stock calculations')
            previous=None
        if previous and previous.get('session')==str(target):
            previous={'session':previous.get('previous_session'),'sectors':previous.get('previous_sectors',[])} if previous.get('previous_session') else None
        rotation=sector_rotation(radar,previous if previous and previous.get('session','')<str(target) else None)
        payload={**base,'delivery_rotation':rotation,'sector_radar':radar,'universes':universes,'status':'READY' if target==expected else 'STALE','as_of':target.isoformat(),'rows':rows,'counts':counts,'coverage':coverage,
                 'message':'Stage filters and click Run filters. Review continuity, data coverage and chart.' if target==expected else 'Latest available completed-session reference. A newer NSE session is still pending.'}
        _CACHE[key]=(time.monotonic(),payload)
        # Bound cached universe/date variants in the desktop process.
        if len(_CACHE)>12:
            del _CACHE[min(_CACHE,key=lambda item:_CACHE[item][0])]
        return payload


def _sessions(year):
    try:
        return build_nse_capital_market_calendar(year).sessions
    except ValueError:
        return ()
