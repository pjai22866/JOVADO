"""Nifty 5m -> 15m evidence and contract-aligned option snapshots."""
from datetime import datetime,timedelta
from math import isfinite
from urllib.parse import quote
import httpx
from app.services.hourly_pulse import IST,_bar_for,_combine_bars,_safe_call,INTRADAY_CANDLE_URL,_parse_candles,option_change
from app.services.home_options import summarise_chain
from app.services.home_market_sources import number

KEY='NSE_INDEX|Nifty 50';QUARTER=timedelta(minutes=15);FIVE=timedelta(minutes=5)

def finite(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v)

def capture_chain(headers,boundary,expiry=None):
    with httpx.Client(headers=headers,timeout=8) as client:
        if not expiry:
            r=client.get('https://api.upstox.com/v2/option/contract',params={'instrument_key':KEY});r.raise_for_status()
            expiries=sorted({r['expiry'] for r in r.json()['data'] if r.get('expiry','')>=boundary.date().isoformat()})
            if not expiries:raise ValueError('No listed unexpired Nifty options')
            expiry=expiries[0]
        r=client.get('https://api.upstox.com/v2/option/chain',params={'instrument_key':KEY,'expiry_date':expiry});r.raise_for_status()
        stamp=datetime.now(IST);raw=r.json()['data'];summary=summarise_chain('Nifty 50',raw,expiry,stamp)
    contracts={};strikes={}
    for row in raw:
        strike=float(row['strike_price']);strikes[str(strike)]=[number(row[s+'_options']['market_data'].get('oi')) for s in ('call','put')]
        for side in ('call','put'):
            leg=row.get(side+'_options') or {};identity=leg.get('instrument_key')
            if not identity or identity in contracts:raise ValueError('Missing/duplicate option contract')
            market=leg.get('market_data') or {};greeks=leg.get('option_greeks') or {}
            contracts[identity]={'key':identity,'strike':strike,'side':side,'expiry':expiry,
                **{k:number(market.get(k)) for k in ('ltp','volume','oi','bid_price','ask_price','bid_qty','ask_qty')},
                **{k:number(greeks.get(k)) for k in ('iv','delta','gamma','theta','vega')}}
    for c in contracts.values():
        for field in ('volume','bid_qty','ask_qty'):
            if c[field] is not None and c[field]<0:c[field]=None
        for field in ('ltp','iv','bid_price','ask_price'):
            if c[field] is not None and c[field]<=0:c[field]=None
        if c['delta'] is not None and abs(c['delta'])>1:c['delta']=None
        for field in ('gamma','vega'):
            if c[field] is not None and c[field]<0:c[field]=None
    return {k:summary[k] for k in ('spot','pcr','support_strike','resistance_strike','observed_at','expiry')} | {
        'strikes':strikes,'contracts':contracts,'max_pain':summary.get('max_pain'),
        'timestamp_scope':'Retrieval time; independent option trade/OI tick times unavailable'}


def candle_evidence(fives,quarters,opened,boundary):
    five=[];fifteen=[];at=opened
    while at<boundary:
        parts=[]
        for i in range(3):
            stamp=at+i*FIVE;bar=_bar_for(fives,stamp)
            parts.append(bar);five.append({'start':stamp.isoformat(),'bar':bar})
        bar=_combine_bars(parts);reference=_bar_for(quarters,at)
        matched=bool(bar and reference and all(abs(bar[k]-reference[k])<=.011 for k in ('open','high','low','close')))
        fifteen.append({'start':at.isoformat(),'bar':bar,'status':'MATCHED' if matched else 'DIFFERENT' if bar and reference else 'PENDING'})
        at+=QUARTER
    # At a full-hour boundary show the just-completed hour; otherwise show current developing hour.
    slots=int((boundary-opened)//QUARTER);first=((slots-1)//4)*4 if slots else 0
    selected=fifteen[first:];hour=_combine_bars([r['bar'] for r in selected])
    opening=_combine_bars([r['bar'] for r in fifteen[:1]])
    return {'five':five,'fifteen':fifteen,'hour':hour,'hour_start':(opened+first*QUARTER).isoformat(),
            'hour_slots':len(selected),'hour_complete':len(selected)==4,'opening_range':opening,
            'latest_ready':bool(fifteen and fifteen[-1]['bar'])}


def read_candles(headers,opened,boundary):
    with httpx.Client(headers=headers,timeout=8) as client:
        def read(interval):
            url=INTRADAY_CANDLE_URL.format(instrument_key=quote(KEY,safe=''),unit='minutes',interval=interval)
            return _safe_call(lambda:_parse_candles(client.get(url))) or []
        return candle_evidence(read(5),read(15),opened,boundary)


def premium_rows(current,previous):
    contracts=(current or {}).get('contracts') or {};spot=(current or {}).get('spot')
    if not contracts or not finite(spot):return []
    strikes=sorted({r['strike'] for r in contracts.values()});atm=min(strikes,key=lambda k:(abs(k-spot),k));i=strikes.index(atm)
    selected=set(strikes[max(0,i-1):min(len(strikes),i+2)])
    rows=[]
    for key,row in sorted(contracts.items(),key=lambda kv:(kv[1]['strike'],kv[1]['side'])):
        if row['strike'] not in selected:continue
        old=(previous or {}).get('contracts',{}).get(key,{})
        aligned=bool(old and old.get('expiry')==row['expiry'] and old.get('strike')==row['strike'] and old.get('side')==row['side'])
        def diff(k):return row[k]-old[k] if aligned and finite(row.get(k)) and finite(old.get(k)) else None
        valid_ltp=finite(row.get('ltp')) and row['ltp']>0
        pct=100*(row['ltp']/old['ltp']-1) if valid_ltp and aligned and finite(old.get('ltp')) and old['ltp']>0 else None
        volume=diff('volume');volume=volume if volume is not None and volume>=0 else None
        bid,ask=row.get('bid_price'),row.get('ask_price')
        spread=ask-bid if finite(bid) and finite(ask) and 0<bid<=ask else None
        rows.append({**row,'ltp':row['ltp'] if valid_ltp else None,'premium_pct':pct,'oi_change':diff('oi'),
                     'volume_interval':volume,'iv_change':diff('iv'),'spread':spread,'aligned':aligned,
                     'moneyness':'ATM' if row['strike']==atm else 'ITM' if (row['strike']<spot if row['side']=='call' else row['strike']>spot) else 'OTM'})
    return rows


def build_report(headers,opened,boundary,current,previous,prior_close=None,prior_levels=None):
    evidence=read_candles(headers,opened,boundary)
    chain=current or {};prior=previous or {}
    comparison=option_change(prior,chain) if chain and prior else None
    from app.services.oi_watch_levels import comparison
    shifts=comparison(prior,chain)
    return {'oi_level_shifts':shifts,'boundary':boundary.isoformat(),'opened':opened.isoformat(),'candles':evidence,'chain':chain,
            'option_change':comparison,'premiums':premium_rows(chain,prior),'previous_close':prior_close,
            'previous_levels':prior_levels or {},'chain_status':'CURRENT_BOUNDARY' if chain else 'PENDING',
            'previous_chain_status':'MATCHED' if comparison else 'PRIOR_MISSING_OR_EXPIRY_STRIKES_DIFFER'}
