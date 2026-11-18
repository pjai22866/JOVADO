"""Fresh, date-bound sector research; daily delivery is never labelled live.

One short worker pass every five minutes. Existing Telegram policy/recipient
controls and delivery deduplication are reused. No orders or price targets.
The CLI is read-only unless --send is explicitly supplied by the local worker.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
import logging
import math
import time
from types import SimpleNamespace

from sqlalchemy import text

from app.core.config import settings
from app.db.base import SessionLocal, engine
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.engines.data.upstox.candles import NotConnectedError
from app.engines.data.upstox.quotes import fetch_quotes, quote_timestamp
from app.services.home_radar import opportunity_radar
from app.services.market_data_freshness import INDIA_TIME, latest_completed_market_date
from app.services.telegram_alerts import _deliver_event, get_or_create_market_pulse_policy

CHECK_SECONDS = 300
COOLDOWN_SECONDS = 900
CONFIRMATIONS = 2
RELATIVE_THRESHOLD_PP = 0.35  # Same leading/lagging boundary as the Indices radar.
LOCK_ID = 71840223
SECTOR_STOCK_LIMIT = 6
log = logging.getLogger(__name__)


def session_at(now: datetime):
    local = now.astimezone(INDIA_TIME)
    try:
        return build_nse_capital_market_calendar(local.year).session_for(local.date())
    except ValueError:
        return None  # Unknown calendar is not permission to manufacture a live session.


def fresh_quote(quote: dict | None, now: datetime) -> bool:
    if not quote:
        return False
    stamp = quote_timestamp(quote.get("quote_time"))
    try:
        price, previous = float(quote["last_price"]), float(quote["prev_close"])
    except (KeyError, TypeError, ValueError):
        return False
    return bool(stamp and stamp.astimezone(INDIA_TIME).date() == now.astimezone(INDIA_TIME).date()
        and -5 <= (now-stamp).total_seconds() <= 120
        and math.isfinite(price) and math.isfinite(previous) and price>0 and previous>0)


def change_pct(quote: dict) -> float:
    return (float(quote["last_price"])/float(quote["prev_close"])-1)*100


def relative_state(value: float) -> str:
    return "LEADING" if value>=RELATIVE_THRESHOLD_PP else "WEAK" if value<=-RELATIVE_THRESHOLD_PP else "INLINE"


def load_state(db, scope: str) -> dict:
    return deepcopy(db.execute(text("SELECT payload FROM india.telegram_monitor_state WHERE scope=:scope"), {"scope":scope}).scalar() or {})


def save_state(db, scope: str, payload: dict) -> None:
    db.execute(text('''INSERT INTO india.telegram_monitor_state(scope,payload,updated_at)
        VALUES(:scope,CAST(:payload AS jsonb),CURRENT_TIMESTAMP)
        ON CONFLICT(scope) DO UPDATE SET payload=EXCLUDED.payload,updated_at=EXCLUDED.updated_at'''),
        {"scope":scope,"payload":json.dumps(payload,default=str)})
    db.commit()


def refresh_stock_mapping(db, now: datetime) -> dict:
    """Refresh the shared symbol-key reference once per day, not per quote."""
    state = load_state(db, 'instrument-map')
    day = str(now.astimezone(INDIA_TIME).date())
    if state.get('day') == day:
        return state
    if now.timestamp()-state.get('attempted_at', 0)<COOLDOWN_SECONDS:
        return state
    state['attempted_at'] = now.timestamp()
    try:
        from app.engines.data.upstox.instruments import fetch_nse_cash_instruments
        mapping = fetch_nse_cash_instruments()
        if len(mapping)<1000:
            raise ValueError('Incomplete provider master')
    except Exception:
        state['status'] = 'RETRY_PENDING'
        save_state(db, 'instrument-map', state)
        return state
    symbols = db.execute(text('SELECT symbol FROM india.nse_symbols')).scalars().all()
    # Unmatched symbols are explicitly cleared; no obsolete identity survives.
    db.execute(text('UPDATE india.nse_symbols SET upstox_instrument_key=:key WHERE symbol=:symbol'),
        [{'symbol':symbol, 'key':mapping.get(symbol)} for symbol in symbols])
    state.update(day=day, status='READY', matched=sum(symbol in mapping for symbol in symbols))
    save_state(db, 'instrument-map', state)
    return state


def morning_plan(db, today, as_of) -> dict:
    """Only refer to an actual delivered morning message, never an assumed one."""
    scope = f"morning:{today}"
    cached = load_state(db,scope)
    if cached:
        return cached
    sent = db.execute(text('''SELECT 1 FROM india.telegram_deliveries WHERE event_key IN (:key,:brief)
        AND category='MARKET_PULSE_MAP' AND status='SENT' LIMIT 1'''),
        {"key":f"market-pulse-morning:{today}:1", "brief":f"market-pulse-morning:{today}:brief"}).scalar()
    if not sent or as_of is None:
        return {}
    report = db.execute(text('''SELECT payload FROM india.market_reports WHERE report_kind='DAILY'
        AND market_date=:day AND status IN ('COMPLETED','PARTIAL')'''), {"day":as_of}).scalar()
    if not report:
        return {}
    return {"as_of":str(as_of),"labels":{
        **{row['index_name']:'LEADING' for row in report.get('primary_leaders',[])[:3]},
        **{row['index_name']:'WEAK' for row in report.get('primary_laggards',[])[:3]}}}


def stock_pool(db, names: list[str], as_of) -> list[dict]:
    if not names or as_of is None:
        return []
    return [dict(row) for row in db.execute(text('''
        WITH history AS (
          SELECT symbol,close,volume,ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY date DESC) rn
          FROM india.prices WHERE date<=:day AND symbol IN
            (SELECT symbol FROM india.index_constituents WHERE index_name=ANY(:names))
        ), turnover AS (
          SELECT symbol,AVG(close*volume) average_turnover FROM history WHERE rn<=20 GROUP BY symbol HAVING COUNT(*)=20
        ), ranked AS (
          SELECT ic.index_name,ic.symbol,n.upstox_instrument_key,
            ROW_NUMBER() OVER(PARTITION BY ic.index_name ORDER BY t.average_turnover DESC,ic.symbol) rank
          FROM india.index_constituents ic JOIN turnover t USING(symbol)
          JOIN india.nse_symbols n USING(symbol)
          JOIN india.prices p ON p.symbol=ic.symbol AND p.date=:day
          WHERE ic.index_name=ANY(:names) AND n.upstox_instrument_key IS NOT NULL
            AND t.average_turnover>=10000000 AND p.close>=20
        ) SELECT * FROM ranked WHERE rank<=8 ORDER BY index_name,rank'''),
        {"day":as_of,"names":names}).mappings()]


def shared_live_snapshot(db, now: datetime):
    """Use the desktop collector when present; an absent/stale API falls back.

    Local-only fixed endpoint. Every provider timestamp is revalidated here;
    a recent HTTP response alone cannot make a quote current.
    """
    import httpx
    try:
        value=httpx.get('http://127.0.0.1:8021/api/home/live',timeout=2).json()
        checked=quote_timestamp(value.get('checked_at'))
        if not value.get('usable') or not checked or not 0<=(now-checked).total_seconds()<=45:return None
        if value.get('session_date')!=now.astimezone(INDIA_TIME).date().isoformat():return None
        indices=value.get('indices',[])
        nifty=next((r for r in indices if r.get('name')=='Nifty 50'),{})
        stamp=quote_timestamp(nifty.get('as_of'))
        if not stamp or not 0<=(now-stamp).total_seconds()<=120 or nifty.get('change_pct') is None:return None
        as_of,_=latest_completed_market_date(now)
        plan=morning_plan(db,now.astimezone(INDIA_TIME).date(),as_of)
        rows=[]
        movement = {r['name']:r for r in (value.get('movement') or {}).get('sectors',[])}
        for sector in (value.get('sectors') or {}).get('all',[]):
            at=quote_timestamp(sector.get('as_of'))
            if not at or not 0<=(now-at).total_seconds()<=120 or abs((at-stamp).total_seconds())>60:continue
            relative=sector.get('relative_move_pct')
            if relative is None:relative=sector.get('vs_nifty_pp')
            if relative is None:continue
            label=relative_state(relative)
            members=[]
            for stock in value.get('stocks',[]):
                if sector['index_name'] not in stock.get('sector_indices',[]):continue
                ts=quote_timestamp(stock.get('as_of'));rel=stock.get('vs_nifty_pp')
                if not ts or not 0<=(now-ts).total_seconds()<=120 or abs((ts-stamp).total_seconds())>60:continue
                if rel is None or (stock.get('turnover_proxy') or 0)<10000000 or (stock.get('price') or 0)<20:continue
                if label=='LEADING' and rel<=0 or label=='WEAK' and rel>=0:continue
                members.append({'symbol':stock['symbol'],'change_pct':stock['change_pct'],'relative_pp':rel,
                                'above_vwap':stock.get('above_vwap'),'relative_volume':stock.get('relative_volume')})
            rows.append({'name':sector['index_name'],'change_pct':sector['change_pct'],'relative_pp':relative,
                'label':label,'quote_time':at.isoformat(),'morning':plan.get('labels',{}).get(sector['index_name']),
                'stocks':sorted(members,key=lambda r:r['relative_pp'],reverse=label=='LEADING')[:SECTOR_STOCK_LIMIT],
                'move_15m':movement.get(sector['index_name'],{}).get('move_15m'),
                'advances':sector.get('advances'),'declines':sector.get('declines')})
        if not rows:return None
        return {'status':'READY','checked_at':now.isoformat(),'quote_as_of':stamp.isoformat(),
            'daily_as_of':str(as_of),'nifty_change_pct':nifty['change_pct'],'rows':rows,'issues':[],
            'morning_plan':plan,'source':'Shared desktop collector','breadth':{k:value.get(k) for k in ('covered','advances','declines')},
            'radar':opportunity_radar(value['stocks']) if value.get('covered') and value.get('stocks') else None,
            '_radar_stocks':value.get('stocks') if value.get('covered') else None}
    except Exception:return None


def live_snapshot(db, now: datetime) -> dict:
    started = time.monotonic()
    local = now.astimezone(INDIA_TIME)
    session = session_at(now)
    if session is None or not session.opens_at <= local < session.closes_at:
        return {"status":"CLOSED","checked_at":local.isoformat(),"rows":[],"issues":[]}
    shared=shared_live_snapshot(db,now)
    if shared is not None:return shared
    indices = [dict(row) for row in db.execute(text('''SELECT index_name,upstox_instrument_key FROM india.indices
        WHERE category='Sector' OR index_name='Nifty 50' ORDER BY index_name''')).mappings()]
    benchmark_meta = next((row for row in indices if row['index_name']=='Nifty 50'),{})
    try:
        quotes = fetch_quotes(db,[row['upstox_instrument_key'] for row in indices if row['upstox_instrument_key']])
    except NotConnectedError:
        return {"status":"UNAVAILABLE","checked_at":local.isoformat(),"rows":[],"issues":["UPSTOX_LOGIN_REQUIRED"]}
    except Exception:
        return {"status":"UNAVAILABLE","checked_at":local.isoformat(),"rows":[],"issues":["LIVE_QUOTE_FETCH_FAILED"]}
    nifty = quotes.get(benchmark_meta.get('upstox_instrument_key'))
    observed_at = now + timedelta(seconds=time.monotonic()-started)
    if not fresh_quote(nifty,observed_at):
        return {"status":"UNAVAILABLE","checked_at":local.isoformat(),"rows":[],"issues":["NIFTY_QUOTE_STALE_OR_UNVERIFIED"]}
    as_of,_ = latest_completed_market_date(now)
    plan = morning_plan(db,local.date(),as_of)
    rows,issues = [],[]
    for meta in indices:
        if meta['index_name']=='Nifty 50':
            continue
        quote = quotes.get(meta['upstox_instrument_key'])
        if not fresh_quote(quote,observed_at) or abs((quote_timestamp(quote['quote_time'])-quote_timestamp(nifty['quote_time'])).total_seconds())>60:
            issues.append(f"UNVERIFIED_SECTOR:{meta['index_name']}");continue
        relative = change_pct(quote)-change_pct(nifty)
        rows.append({"name":meta['index_name'],"change_pct":round(change_pct(quote),2),"relative_pp":round(relative,2),
            "label":relative_state(relative),"quote_time":quote['quote_time'],"morning":plan.get('labels',{}).get(meta['index_name']),"stocks":[]})
    selected = sorted([row for row in rows if row['label']=='LEADING'],key=lambda row:-row['relative_pp'])[:3]
    selected += sorted([row for row in rows if row['label']=='WEAK'],key=lambda row:row['relative_pp'])[:3]
    pool = stock_pool(db,[row['name'] for row in selected],as_of)
    try:
        stock_quotes = fetch_quotes(db,sorted({row['upstox_instrument_key'] for row in pool})) if pool else {}
    except Exception:
        stock_quotes={};issues.append('LIVE_STOCK_QUOTES_UNAVAILABLE')
    observed_at = now + timedelta(seconds=time.monotonic()-started)
    if not fresh_quote(nifty, observed_at):
        return {'status':'UNAVAILABLE','checked_at':observed_at.isoformat(),'rows':[],
            'issues':['NIFTY_QUOTE_STALE_OR_UNVERIFIED']}
    for sector in selected:
        stocks=[]
        for item in pool:
            if item['index_name']!=sector['name']:
                continue
            quote=stock_quotes.get(item['upstox_instrument_key'])
            if not fresh_quote(quote,observed_at) or abs((quote_timestamp(quote['quote_time'])-quote_timestamp(nifty['quote_time'])).total_seconds())>60:
                continue
            relative=change_pct(quote)-change_pct(nifty)
            if (sector['label']=='LEADING' and relative<=0) or (sector['label']=='WEAK' and relative>=0):
                continue
            stocks.append({'symbol':item['symbol'],'change_pct':round(change_pct(quote),2),'relative_pp':round(relative,2)})
        sector['stocks']=sorted(stocks,key=lambda row:row['relative_pp'],reverse=sector['label']=='LEADING')[:SECTOR_STOCK_LIMIT]
    return {'status':'READY' if rows else 'UNAVAILABLE','checked_at':local.isoformat(),'quote_as_of':nifty['quote_time'],
        'daily_as_of':str(as_of),'nifty_change_pct':round(change_pct(nifty),2),'rows':rows,'issues':issues,'morning_plan':plan}


def observe(state: dict, rows: list[dict], now: datetime) -> tuple[dict,list[str]]:
    """Two distinct five-minute buckets; repeated retries are not confirmation."""
    state=deepcopy(state)
    bucket=int(now.timestamp())//CHECK_SECONDS
    observations=state.setdefault('observations',{})
    confirmed=state.setdefault('confirmed',{})
    changed=[]
    for row in rows:
        old=observations.get(row['name'],{})
        if old.get('bucket')==bucket:
            continue
        count=old.get('count',0)+1 if old.get('label')==row['label'] and bucket-old.get('bucket',0)==1 else 1
        observations[row['name']]={'label':row['label'],'count':count,'bucket':bucket}
        if count>=CONFIRMATIONS and confirmed.get(row['name'])!=row['label']:
            previous=confirmed.get(row['name'])
            confirmed[row['name']]=row['label']
            if row['label']!='INLINE' or previous is not None:
                changed.append(row['name'])
    return state,changed


def render_live(snapshot: dict, *, changed: list[str] | None = None) -> str:
    if snapshot['status']!='READY':
        reason='NSE session is closed.' if snapshot['status']=='CLOSED' else 'Fresh, aligned Upstox quotes are unavailable. Check the Upstox login/data feed.'
        return f"📡 TradON • Live Sector Watch\nChecked: {snapshot['checked_at']}\n\n{reason}\nNo old prices are presented as live."
    stamp=quote_timestamp(snapshot['quote_as_of']).astimezone(INDIA_TIME)
    lines=[f"📡 TradON • Sector Rotation\n🕒 Quotes as of: {stamp:%d-%m-%y %H:%M:%S} IST",
        f"Nifty 50: {snapshot['nifty_change_pct']:+.2f}%\nvs Nifty figures below are percentage points (pp)."]
    for label,title in [('LEADING','🟢 LEADING NIFTY'),('WEAK','🔴 WEAK VS NIFTY')]:
        rows=sorted([row for row in snapshot['rows'] if row['label']==label],key=lambda row:row['relative_pp'],reverse=label=='LEADING')[:3]
        lines.append('\n'+title)
        if not rows: lines.append('No confirmed quote-side match.')
        for row in rows:
            lines.append(f"• {row['name']} {row['change_pct']:+.2f}% · vs Nifty {row['relative_pp']:+.2f}pp")
            if row.get('morning'):
                lines.append('  '+('✅ Morning plan holding' if row['morning']==label else '⚠️ Against the morning plan'))
            lines.append('  '+(' · '.join(f"{stock['symbol']} {stock['change_pct']:+.2f}%" for stock in row['stocks'][:2]) or 'Live stock confirmation unavailable'))
    if changed:
        neutral=[row['name'] for row in snapshot['rows'] if row['name'] in changed and row['label']=='INLINE']
        if neutral: lines.append('\n🟡 Lost relative edge: '+', '.join(neutral))
    if not snapshot.get('morning_plan'):
        lines.append('\nMorning-plan follow-through unavailable: no delivered morning baseline was verified.')
    if snapshot.get('issues'): lines.append(f"Coverage caution: {len(snapshot['issues'])} feed checks are unverified; omitted, not guessed.")
    lines.append(f"\nDelivery/OBV and liquidity reference: completed data as of {snapshot['daily_as_of']}, not live institutional flow.\nResearch watch only — relative strength is not a buy/sell instruction.")
    return '\n'.join(lines)


def health_issues(db, now: datetime, live: dict) -> list[str]:
    """Light local checks; missing published delivery/short IPO history is not an outage."""
    local=now.astimezone(INDIA_TIME)
    grace=local.replace(hour=20,minute=15,second=0,microsecond=0)
    expected,_=latest_completed_market_date(now if local>=grace else local.replace(hour=9,minute=0))
    latest=db.execute(text('SELECT MAX(date) FROM india.prices')).scalar()
    issues=[]
    if expected and (not latest or latest<expected): issues.append('DAILY_DATA_STALE')
    if expected:
        missing=db.execute(text('''SELECT COUNT(*) FROM india.indices i WHERE i.category<>'F&O'
            AND NOT EXISTS(SELECT 1 FROM india.index_value_history h WHERE h.index_name=i.index_name
                AND h.source='NIFTY_INDICES_OFFICIAL' AND h.date>=:day)'''),{'day':expected}).scalar()
        if missing: issues.append('INDEX_HISTORY_DELAYED')
    run=db.execute(text("SELECT status FROM india.market_refresh_runs WHERE pipeline_key='daily_market_refresh' ORDER BY started_at DESC LIMIT 1")).scalar()
    if run=='FAILED': issues.append('DAILY_REFRESH_FAILED')
    issues.extend(live.get('issues',[]))
    return sorted(set(issues))


def deliver_pending(db, token, policy, state: dict, now: datetime) -> bool:
    pending=state.get('pending')
    if not pending: return False
    if now.timestamp()-pending['created']>600:
        state.pop('pending');return False
    photo = None
    album = ()
    if pending.get('rotation_image') is not None:
        from app.services.sector_rotation_image import render_rotation_album, render_sector_rotation

        try:
            image = pending['rotation_image']
            if 'price_action' in image:
                album = render_rotation_album(image)
            else:
                photo = render_sector_rotation(image)
        except (KeyError, TypeError, ValueError, OSError):
            log.exception('Sector rotation image failed to render; using the saved text alert')
    message = pending.get('caption', pending['message']) if photo or album else pending['message']
    heading, separator, body = message.partition('\n')
    message = heading.replace('JOVADO', 'TradON') + separator + body
    result=_deliver_event(db,token,policy,event_key=pending['key'],category=pending['category'],message=message,
                          **({'album':album} if album else {'photo':photo} if photo else {}))
    if not result['failed'] and result['sent']+result['skipped']>0:
        if comparison := (pending.get('rotation_image') or {}).get('comparison'):
            state['last_rotation'] = comparison
        state['last_sent']=now.timestamp();state['last_signature']=pending['signature'];state.pop('pending')
        return True
    return False


def queue_event(state, *, scope, category, signature, message, now):
    seq=state.get('sequence',0)+1;state['sequence']=seq
    state['pending']={'key':f'{scope}:{seq}','category':category,'signature':signature,'message':message,'created':now.timestamp()}


def live_watchlist_changes(db,token,policy,now):
    """Confirmed collector changes: personal only, deduplicated and rate limited."""
    from app.services.live_market_history import read_state
    try:value=read_state('watchlist-live')
    except Exception:return False
    stamp=quote_timestamp(value.get('as_of'))
    if value.get('session_date')!=now.astimezone(INDIA_TIME).date().isoformat() or not stamp or not 0<=(now-stamp).total_seconds()<=120:return False
    scope=f'watchlist-live:{value["session_date"]}'
    state=load_state(db,scope);seen=set(state.get('seen',[]))
    events=[]
    for r in value.get('events',[]):
        at=quote_timestamp(r.get('as_of'));key=f'{r.get("symbol")}:{r.get("as_of")}:{r.get("to")}'
        if at and 0<=(now-at).total_seconds()<=600 and key not in seen:events.append((key,r))
    personal=SimpleNamespace(personal_enabled=policy.personal_enabled,group_enabled=False)
    sent=deliver_pending(db,token,personal,state,now)
    if events and not state.get('pending') and now.timestamp()-state.get('last_sent',0)>=COOLDOWN_SECONDS:
        lines=['👁 TradON • Watchlist pressure changes',f'Checked: {now.astimezone(INDIA_TIME):%d-%m-%y %H:%M} IST']
        for key,row in events[:10]:
            at=quote_timestamp(row['as_of']).astimezone(INDIA_TIME)
            lines.append(f"• {row['symbol']} · {row['from'].replace('_',' ').title()} → {row['to'].replace('_',' ').title()} · {at:%H:%M}\n  {row.get('reason','')}")
        lines.append('Two distinct quote observations confirmed each change. Dated delivery evidence is separate; review the live chart.')
        signature=hashlib.sha256('|'.join(k for k,r in events[:10]).encode()).hexdigest()
        queue_event(state,scope=scope,category='WATCHLIST_LIVE_PRESSURE',signature=signature,message='\n'.join(lines),now=now)
        state['seen']=(state.get('seen',[])+[k for k,r in events[:10]])[-100:]
        save_state(db,scope,state)
        sent=deliver_pending(db,token,personal,state,now) or sent
    save_state(db,scope,state)
    return sent


def _attach_stock_opening_range(db, sectors, snapshot, now):
    """Reuse the ORB screener against only the stocks shown in this alert."""
    from app.api.technical_screener import _opening_range_results

    symbols = {stock['symbol'] for sector in sectors for stock in sector.get('stocks',[])}
    if not symbols:
        return
    quote_time = quote_timestamp(snapshot.get('quote_as_of'))
    if not quote_time:
        return
    try:
        with db.begin_nested():
            results = _opening_range_results(db,None,15,now,restrict_symbols=symbols)
    except Exception:
        log.warning('Opening range checks unavailable for sector alert',exc_info=True)
        return
    end = quote_timestamp(results.get('as_of_time'))
    if not end or results.get('as_of_date') != quote_time.astimezone(INDIA_TIME).date():
        return
    if not -60 <= (quote_time-end).total_seconds() <= 180:
        return
    directions = {r['symbol']:r['direction'] for r in results['rows'] if r['status']=='MATCH'}
    for sector in sectors:
        for stock in sector.get('stocks',[]):
            if direction := directions.get(stock['symbol']):
                stock['opening_range'] = direction


def _rotation_comparison(state, snapshot, session):
    """Save lightweight observed snapshots in elapsed session-hour buckets."""
    stamp = quote_timestamp(snapshot["quote_as_of"]).astimezone(INDIA_TIME)
    ranked = sorted(snapshot["rows"], key=lambda row: (-row["relative_pp"], row["name"]))
    comparison = {"as_of": stamp.isoformat(), "sectors": {
        row["name"]: {"pp": row["relative_pp"], "rank": position, "label": row["label"]}
        for position, row in enumerate(ranked, 1)
    }}
    bucket = (stamp - session.opens_at) // timedelta(hours=1)
    history = state.setdefault("rotation_checkpoints", {})
    if bucket >= 0:
        history.setdefault(str(bucket), comparison)
    checkpoints = [item for item in history.values() if item["as_of"] < comparison["as_of"]]
    return comparison, sorted(checkpoints, key=lambda item: item["as_of"])[-2:] + [comparison]


def _attach_rotation_context(db, image, radar_stocks):
    symbols = {row["symbol"] for sector in image["rows"] for row in sector.get("stocks", [])}
    if symbols and (day := image.get("daily_as_of")) and day != "None":
        evidence = {r["symbol"]: dict(r) for r in db.execute(text("""
            SELECT symbol, deliv_state AS delivery, obv_trend AS obv
            FROM india.scan_hub_symbol_context
            WHERE date=CAST(:day AS date) AND symbol=ANY(:symbols)
        """), {"day": day, "symbols": sorted(symbols)}).mappings()}
        for sector in image["rows"]:
            for stock in sector.get("stocks", []):
                if stock["symbol"] in evidence:
                    stock["completed_flow"] = evidence[stock["symbol"]]
    if not radar_stocks:
        return
    members = set(db.execute(text("""
        SELECT DISTINCT symbol FROM india.index_constituents WHERE index_name='Nifty 50'
    """)).scalars())
    quote_time = quote_timestamp(image["quote_as_of"])
    current = [row for row in radar_stocks if row["symbol"] in members and
               isinstance(row.get("change_pct"), (int, float)) and math.isfinite(row["change_pct"])
               and (stamp := quote_timestamp(row.get("as_of"))) and
               quote_time - timedelta(seconds=60) <= stamp <= quote_time + timedelta(seconds=60)]
    gainers = sorted((r for r in current if r["change_pct"] > 0), key=lambda r: -r["change_pct"])
    losers = sorted((r for r in current if r["change_pct"] < 0), key=lambda r: r["change_pct"])
    image["member_movers"] = {
        "gainers": [{k: r[k] for k in ("symbol", "change_pct")} for r in gainers[:3]],
        "losers": [{k: r[k] for k in ("symbol", "change_pct")} for r in losers[:3]],
        "covered": len(current),
    }


def _enrich_rotation_image(db, image, radar_stocks, session, now):
    from app.services.sector_rotation_price_action import collect_price_action, fno_membership, rotation_radar

    try:
        with db.begin_nested():
            _attach_rotation_context(db, image, radar_stocks)
    except Exception:
        log.warning("Completed flow or Nifty member context unavailable for sector alert", exc_info=True)

    image["price_action"] = {}
    try:
        with db.begin_nested():
            image["price_action"] = collect_price_action(db, image["rows"], image, session, now)
    except Exception:
        log.warning("Closed-candle checks unavailable for sector alert", exc_info=True)

    image["radar_sma"] = {"checked": 0}
    try:
        with db.begin_nested():
            radar, coverage = rotation_radar(db, radar_stocks or [], session.trading_date)
        image.update(radar=radar, radar_sma=coverage)
    except Exception:
        image["radar"] = None
        log.warning("20D Radar baseline unavailable for sector alert", exc_info=True)

    symbols = {stock["symbol"] for row in image["rows"] for stock in row.get("stocks", [])}
    symbols.update(stock["symbol"] for item in (image["radar"] or {}).values() for stock in item["rows"])
    try:
        image["fno_membership"] = fno_membership(symbols, session.trading_date)
    except Exception:
        log.warning("F&O badge membership unavailable for sector alert", exc_info=True)


def monitor_once(db, token: str, now: datetime) -> dict:
    policy=get_or_create_market_pulse_policy(db)
    if not policy.enabled or not token: return {'status':'DISABLED'}
    local=now.astimezone(INDIA_TIME)
    if not 8*60+30 <= local.hour*60+local.minute <= 21*60:
        return {'status':'OUTSIDE_MONITOR_HOURS'}
    scope=f'live:{local.date()}';state=load_state(db,scope)
    if now.timestamp()-state.get('last_check',0)<CHECK_SECONDS:
        return {'status':'NOT_DUE'}
    state['last_check']=now.timestamp()
    preparation_started=time.monotonic()
    refresh_stock_mapping(db, now)
    from app.services.market_pulse_morning import maybe_morning_catchup
    maybe_morning_catchup(db,now)
    now=now+timedelta(seconds=time.monotonic()-preparation_started)
    local=now.astimezone(INDIA_TIME)
    snapshot=live_snapshot(db,now)
    radar_stocks = snapshot.pop('_radar_stocks', None)
    if snapshot.get('morning_plan'):
        save_state(db,f'morning:{local.date()}',snapshot['morning_plan'])
    if snapshot['status'] != 'READY':
        # A failed feed or closed session must never retry a live notification.
        if state.get('pending'):
            image_data = state['pending'].get('rotation_image') or {}
            restore = {r['name']:r.get('from') for r in image_data.get('changes',[])}
            restore.update(state.get('transition_from',{}))
            state['transition_from'] = restore
            state['changed'] = sorted(set(state.get('changed', [])) | set(restore) | {
                name for name, label in state.get('confirmed', {}).items() if label != 'INLINE'})
        state.pop('pending', None)
    sent=deliver_pending(db,token,policy,state,now) if snapshot['status']=='READY' else False
    session=session_at(now)
    if snapshot['status']=='READY' and session and local>=session.opens_at+timedelta(minutes=15):
        comparison, checkpoints = _rotation_comparison(state, snapshot, session)
        previous = state.get('confirmed',{})
        state,changed=observe(state,snapshot['rows'],now)
        transitions = state.setdefault('transition_from',{})
        for name in changed:
            transitions.setdefault(name,previous.get(name))
        # Persist unreported transitions through cooldown, rather than lose them.
        waiting=set(state.get('changed',[]))|set(changed)
        state['changed']=sorted(waiting)
        fresh_rows=[row for row in snapshot['rows'] if state['confirmed'].get(row['name'])==row['label']]
        signature=hashlib.sha256(json.dumps({row['name']:row['label'] for row in fresh_rows},sort_keys=True).encode()).hexdigest()
        if waiting and not state.get('pending') and now.timestamp()-state.get('last_sent',0)>=COOLDOWN_SECONDS and signature!=state.get('last_signature'):
            from app.services.sector_rotation_image import rotation_sectors

            eligible = {r['name']:r for r in fresh_rows}
            confirmed = [{'name':name,'from':transitions.get(name),'to':eligible[name]['label']}
                         for name in sorted(waiting) if name in eligible]
            if confirmed:
                message=render_live({**snapshot,'rows':fresh_rows},changed=[r['name'] for r in confirmed])
                queue_event(state,scope=scope,category='INTRADAY_SECTOR_ROTATION',signature=signature,message=message,now=now)
                shown = deepcopy(rotation_sectors(fresh_rows))
                _attach_stock_opening_range(db, shown, snapshot, now)
                image = {**snapshot,'rows':shown,'changes':confirmed,
                    'comparison':comparison,'checkpoints':checkpoints,'previous_rotation':state.get('last_rotation'),
                    'against_morning_plan':[r['name'] for r in fresh_rows if r.get('morning') and r['label'] in ('LEADING','WEAK') and r['label'] != r['morning']]}
                _enrich_rotation_image(db, image, radar_stocks, session, now)
                state['pending']['rotation_image'] = image
                quote_time = quote_timestamp(snapshot['quote_as_of']).astimezone(INDIA_TIME)
                state['pending']['caption'] = f"TradON · Sector Rotation Alert\nQuotes as of {quote_time:%d %b %Y · %H:%M:%S} IST"
                reported = {r['name'] for r in confirmed}
                state['changed'] = sorted(waiting - reported)
                state['transition_from'] = {k:v for k,v in transitions.items() if k not in reported}
                save_state(db,scope,state)  # Freeze the payload/key before any recipient receives it.
                sent=deliver_pending(db,token,policy,state,now) or sent
    save_state(db,scope,state)
    # Operational and watchlist details stay personal, never in the family group.
    personal=SimpleNamespace(personal_enabled=policy.personal_enabled,group_enabled=False)
    health=load_state(db,'health');issues=health_issues(db,now,snapshot)
    health_signature='|'.join(issues) or 'HEALTHY'
    if health.get('observed_signature') == health_signature:
        health['observed_count'] = health.get('observed_count', 0) + 1
    else:
        health['observed_signature'], health['observed_count'] = health_signature, 1
    if health.get('pending', {}).get('signature', health_signature) != health_signature:
        health.pop('pending', None)
    health_sent=deliver_pending(db,token,personal,health,now)
    if health['observed_count']>=2 and now.timestamp()-health.get('last_sent',0)>=COOLDOWN_SECONDS and health_signature!=health.get('last_signature') and (issues or health.get('last_signature')) and not health.get('pending'):
        message=f"{'⚠️' if issues else '✅'} TradON • Data Health\nChecked: {local:%d-%m-%y %H:%M} IST\n"+('\n'.join(issues) if issues else 'Previously reported feed/data issues have recovered.')+'\nStale or unverified values are not fresh trading confirmation.'
        queue_event(health,scope='data-health',category='DATA_HEALTH_CHANGE',signature=health_signature,message=message,now=now)
        save_state(db,'health',health)
        health_sent=deliver_pending(db,token,personal,health,now) or health_sent
    save_state(db,'health',health)
    if snapshot["status"]=="READY" and radar_stocks and session:
        try:
            from app.services.stock_price_action_alert import run_stock_price_action

            run_stock_price_action(db,token,policy,snapshot,radar_stocks,session,now)
        except Exception:
            db.rollback()
            log.exception("Stock Price Action alert unavailable for this worker pass")
    # Deliver fresh sector evidence before slower stock research acquisition.
    if snapshot['status']=='READY':
        from app.services.watchlist_research_monitor import refresh_watchlist_batch
        refresh_watchlist_batch(db,now)
    # Reuse the existing once-per-completed-day private watchlist dispatcher.
    watchlist={'status':'WAITING_FOR_DAILY_REFRESH'}
    if local.hour>=20:
        completed,_=latest_completed_market_date(now)
        run=db.execute(text("SELECT status FROM india.market_refresh_runs WHERE pipeline_key='daily_market_refresh' AND market_date=:day ORDER BY started_at DESC LIMIT 1"),{'day':completed}).scalar()
        if run=='COMPLETED':
            from app.services.telegram_research_workflow import watchlist_changes
            watchlist=watchlist_changes(db,token,completed)
            from app.services.telegram_daily_review import daily_review
            daily_review(db,token,completed)
            from app.services.telegram_official_events import official_watchlist_events
            official_watchlist_events(db,token,now)
    return {'status':'READY','live_status':snapshot['status'],'rotation_sent':sent,'health_sent':health_sent,'watchlist':watchlist}


def run(*, send: bool = False) -> dict:
    now=datetime.now(INDIA_TIME)
    token=settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else ''
    with engine.connect() as lock:
        if not lock.execute(text('SELECT pg_try_advisory_lock(:key)'),{'key':LOCK_ID}).scalar():
            return {'status':'ALREADY_RUNNING'}
        try:
            with SessionLocal() as db:
                if send: return monitor_once(db,token,now)
                snapshot=live_snapshot(db,now)
                snapshot.pop('_radar_stocks', None)
                db.rollback()
                return {'status':'DRY_RUN','snapshot':snapshot,'message':render_live(snapshot),'telegram_sent':False}
        finally:
            lock.execute(text('SELECT pg_advisory_unlock(:key)'),{'key':LOCK_ID})


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--send',action='store_true')
    print(json.dumps(run(send=parser.parse_args().send),default=str))
