"""Read-only nearest-expiry index option summaries. No order or alert side effects."""
from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock, Thread
from time import monotonic
import httpx
from app.domains.option_metrics import option_oi_metrics
from app.db.base import SessionLocal
from app.engines.data.upstox.auth import get_active_token
from app.services.home_breadth import session_state
from app.services.home_market_sources import number

_lock=Lock()
_value=None
_attempted=0.0
_busy=False
INDEX_KEYS={'Nifty 50':'NSE_INDEX|Nifty 50','Nifty Bank':'NSE_INDEX|Nifty Bank'}


def summarise_chain(name, rows, expiry, observed):
    if not rows or any(r.get('expiry')!=expiry or r.get('underlying_key')!=INDEX_KEYS[name] for r in rows):
        raise ValueError('Incomplete or mismatched option chain')
    strikes=[number(r.get('strike_price')) for r in rows]
    if any(v is None or v<=0 for v in strikes) or len(set(strikes))!=len(strikes):
        raise ValueError('Invalid or duplicate strike')
    spot=number(rows[0].get('underlying_spot_price'))
    if not spot or spot<=0: raise ValueError('Missing spot')
    totals={}
    for side in ('call','put'):
        markets=[r.get(side+'_options',{}).get('market_data',{}) for r in rows]
        oi=[number(r.get('oi')) for r in markets]
        previous=[number(r.get('prev_oi')) for r in markets]
        if any(v is None or v<0 for v in oi): raise ValueError('Missing OI')
        totals[side+'_oi']=sum(oi)
        totals[side+'_oi_change']=sum(oi)-sum(previous) if all(v is not None and v>=0 for v in previous) else None
    if any(number(r.get('underlying_spot_price')) != spot for r in rows):
        raise ValueError('Inconsistent option-chain spot')
    oi_chain = [{'strike': r['strike_price'], **{side: {'oi': r[side+'_options']['market_data']['oi']} for side in ('call', 'put')}} for r in rows]
    metrics = option_oi_metrics(oi_chain, identity=INDEX_KEYS[name], as_of=observed.isoformat(), expiry=expiry)
    atm=min(rows,key=lambda r:abs(float(r['strike_price'])-spot))
    return {'name':name,'expiry':expiry,'observed_at':observed.isoformat(),'status':'SNAPSHOT',
        'spot':spot,**totals,**metrics,
        'chain':[{'strike':r['strike_price'], **{side:{**{key:number(r.get(side+'_options',{}).get('market_data',{}).get(key)) for key in ('ltp','oi','bid_price','ask_price')}, **{key:number(r.get(side+'_options',{}).get('option_greeks',{}).get(key)) for key in ('iv','delta','theta','gamma','vega')}} for side in ('call','put')}} for r in sorted(rows,key=lambda r:r['strike_price'])],
        'atm_strike':atm['strike_price'],
        'call_iv':number(atm.get('call_options',{}).get('option_greeks',{}).get('iv')),
        'put_iv':number(atm.get('put_options',{}).get('option_greeks',{}).get('iv')),
        'scope':'Nearest listed expiry; aggregate Put OI / Call OI across returned strikes. OI change uses provider prev_oi. IV is provider ATM CE/PE IV. Retrieval time, not an independently timestamped OI tick; no directional verdict.'}


def _collect():
    with SessionLocal() as db:
        token=get_active_token(db)
        if not token: raise ValueError('Connection unavailable')
        headers={'Authorization':f'Bearer {token.access_token}'}
    now=datetime.now(timezone.utc)
    day,_,_=session_state(now)
    result=[]
    with httpx.Client(headers=headers,timeout=12) as client:
        for name,key in INDEX_KEYS.items():
            try:
                response=client.get('https://api.upstox.com/v2/option/contract',params={'instrument_key':key})
                response.raise_for_status()
                expiries=sorted({r['expiry'] for r in response.json().get('data',[]) if r.get('expiry','')>=day})
                if not expiries: raise ValueError('No expiry')
                response=client.get('https://api.upstox.com/v2/option/chain',params={'instrument_key':key,'expiry_date':expiries[0]})
                response.raise_for_status()
                result.append(summarise_chain(name,response.json().get('data',[]),expiries[0],datetime.now(timezone.utc)))
            except Exception:
                result.append({'name':name,'status':'UNAVAILABLE','reason':'Option-chain source unavailable or incomplete. Check connection and entitlement.'})
    return {'rows':result,'checked_at':datetime.now(timezone.utc).isoformat(),'session_date':day}


def _refresh():
    global _value,_busy
    try:
        value=_collect()
    except Exception:
        value={'rows':[],'reason':'Index options unavailable; check Upstox connection.'}
    with _lock:
        _value=value
        _busy=False


def options_snapshot():
    global _busy,_attempted
    now=datetime.now(timezone.utc)
    day,opened,note=session_state(now)
    with _lock:
        if opened and not _busy and monotonic()-_attempted>=60:
            _busy=True;_attempted=monotonic()
            Thread(target=_refresh,daemon=True,name='home-options').start()
        value=deepcopy(_value or {})
        try:
            stamp=datetime.fromisoformat(value['checked_at']) if value.get('checked_at') else None
            fresh=bool(stamp and 0<=(now-stamp).total_seconds()<=90 and value.get('session_date')==day)
        except (ValueError, TypeError):
            fresh=False
        if not opened or not fresh:
            value['rows']=[]
        available=sum(row.get('status')=='SNAPSHOT' for row in value.get('rows', []))
        usable=bool(opened and fresh and available)
        status=('CLOSED' if not opened else 'READY' if available==len(INDEX_KEYS)
                else 'PARTIAL' if usable else 'UNAVAILABLE' if fresh else 'WAITING')
        reason=(note or 'Market closed; no previous option chain shown as current.' if not opened
                else None if status=='READY'
                else f'{available} of {len(INDEX_KEYS)} current option chains available.' if usable
                else value.get('reason') or 'Current option-chain source unavailable or incomplete.' if fresh
                else 'Waiting for a current option-chain snapshot.')
        value.update(usable=usable,refreshing=_busy,status=status,reason=reason)
        return value
