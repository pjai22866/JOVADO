"""Local closing PDF worker. Dated source gates, approved renderer and shared ledger."""
from datetime import date,datetime,time,timedelta
from hashlib import sha256
from pathlib import Path
import argparse,csv,io,json,subprocess,sys
from app.services.local_reports import ROOT
from app.services.market_data_freshness import INDIA_TIME
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.domains.fno_metrics import previous_exchange_session,futures_changes

DIRECTORY=ROOT/'daily-closing'
RENDERER=Path(__file__).with_name('daily_closing_render.py')
REFERENCE=Path.home()/'Library/Application Support/JOVADO/runtime/assets/daily-closing-layout.pdf'
GREEN='#27D3A7';RED='#F2788C';AMBER='#F0BE62'

def session_gate(now):
    now=now.astimezone(INDIA_TIME)
    try:session=build_nse_capital_market_calendar(now.year).session_for(now.date())
    except ValueError:return 'CALENDAR_PENDING'
    if not session:return 'NO_TRADING_SESSION'
    if now.time()<time(20,45):return 'BEFORE_SCHEDULE'
    if now.time()>time(23,30):return 'OUTSIDE_DELIVERY_WINDOW'
    return 'READY'

def approved_renderer():
    try:
        record=json.loads((DIRECTORY/'renderer-approved.json').read_text())
        return record['renderer_sha256']==sha256(RENDERER.read_bytes()).hexdigest() and record['reference_sha256']==sha256(REFERENCE.read_bytes()).hexdigest()
    except (OSError,ValueError,KeyError):return False

def official_fno(day):
    from app.engines.data.jobs.refresh_nse_fno_reference import _archive_path,download_nse_fno_zip,parse_nse_fno_zip
    path=_archive_path(day)
    raw=path.read_bytes() if path.exists() else download_nse_fno_zip(day)
    rows=parse_nse_fno_zip(raw,day)
    if not path.exists():
        path.parent.mkdir(parents=True,exist_ok=True);temporary=path.with_suffix('.tmp');temporary.write_bytes(raw);temporary.replace(path)
    return rows

def source_data(db,day,now):
    from app.services.home_overview import read_overview
    from app.engines.data.jobs.refresh_nse_eod_prices import _archive_root,_download_csv,_archive_verified_raw
    from app.engines.data.jobs.backfill_delivery_series import verified_series_rows
    from app.services.delivery_shortlist import get_delivery_shortlist
    from app.domains.option_metrics import eod_option_snapshot
    from app.db.models.prices import Price
    from sqlalchemy import select
    home=json.loads(json.dumps(read_overview(db),default=str));closing=home.get('closing') or {}
    if not closing.get('usable') or closing.get('session_date')!=str(day):raise ValueError('Core Home cash closing data pending for '+str(day))
    path=_archive_root()/f'nse-full-bhavcopy-{day}.csv';raw=path.read_text() if path.exists() else _download_csv(day)
    cash=verified_series_rows(raw,day)
    if len(cash)<1000:raise ValueError('Official cash archive coverage is incomplete')
    by_symbol={r.symbol:r for r in cash if r.series=='EQ'}
    checked=0
    for r in closing.get('stocks',[]):
        official=by_symbol.get(r['symbol'])
        if official is not None and r.get('close') is not None:
            if abs(float(official.close)-float(r['close']))>.011:raise ValueError('Home / official cash close mismatch: '+r['symbol'])
            checked+=1
    if checked<100:raise ValueError('Too few Home / official cash comparisons')
    if not path.exists():_archive_verified_raw(day,raw)
    previous=previous_exchange_session(day)
    indices={r['name']:r for r in home.get('indices',[]) if r.get('as_of')==str(day)}
    for name in ('Nifty 50','Nifty Bank'):
        if name not in indices:raise ValueError(name+' closing reference pending')
    selected=[(name,indices[name]['price'],indices[name]['change_pct']) for name in ('Nifty 50','Nifty Bank')]
    flows=[r for r in home.get('fii_dii',[]) if r['date']<=str(day)][:5];today=next((r for r in flows if r['date']==str(day)),None)
    def money(v):return f'{float(v):+,.2f} cr' if v is not None else 'Pending'
    def tone(v):return GREEN if v is not None and float(v)>0 else RED if v is not None else AMBER
    sectors=[(r['index_name'],r['change_pct'],r['relative_move_pct']) for r in closing.get('sectors',{}).get('all',[]) if r.get('as_of')==str(day)]
    if len(sectors)>17:raise ValueError('Sector table exceeds approved 17-row layout; layout expansion needs review')
    data={'session':str(day),'home':{'indices':selected,'sectors':sectors},'candles':{},'tiles':[],
      'day_read':f"Nifty {selected[0][2]:+.2f}% | Bank Nifty {selected[1][2]:+.2f}% | Cash breadth {closing['advances']} up / {closing['declines']} down",
      'breadth_note':f"Cash breadth: {closing['covered']:,} comparable stocks | {closing['unchanged']} unchanged | {closing['universe']:,} stored universe",
      'flows':[(label,money(today.get(key) if today else None),tone(today.get(key) if today else None)) for label,key in [('FII cash today','fii_net'),('DII cash today','dii_net')]],
      'flow_note':f'{day} | stored NSE provisional cash report' if today else 'Current institutional cash report Pending',
      'five_dates':'5 cash reports: '+', '.join(r['date'][5:] for r in flows),
      'five_labels':[],'delivery':[],'volume':[],'trends':[], 'fno_groups':{},'fno_verified':False,'option_rows':{'CE':[],'PE':[]},'option_expiry':'Pending',
      'option_note':'Current closing option archive Pending','levels':['Pending']*5,
      'ban':[('Next-session ban','Pending'),('Near ban / MWPL','Pending'),('Restriction report','Pending')],
      'bulk_extremes':[('Bulk buy','Pending'),('Bulk sell','Pending'),('52-week high','Pending'),('52-week low','Pending')]}
    history=[];cursor=day
    for _ in range(5):history.append(cursor);cursor=previous_exchange_session(cursor)
    history.reverse();data['five_labels']=[d.strftime('%a %d') for d in history]
    data['flows'] += [('FII cash - last 5 reports',money(sum(float(r['fii_net']) for r in flows)) if len(flows)==5 else 'Pending',GREEN),('FII index futures','Pending',AMBER)]
    for name,close,move in selected:data['tiles'].append((name+' close',f'{close:,.2f}',f'{move:+.2f}%',tone(move)))
    vix=next((v for k,v in indices.items() if k.lower()=='india vix'),None);data['tiles'].append(('India VIX',f"{vix['price']:.2f}" if vix else 'Pending',str(day),AMBER))
    data['tiles'].append(('Advance / decline',f"{closing['advances']} / {closing['declines']}",'Comparable cash stocks',AMBER))
    for label,key in [('FII cash','fii_net'),('DII cash','dii_net')]:data['tiles'].append((label,money(today.get(key) if today else None),'Net provisional cash',tone(today.get(key) if today else None)))
    # Optional official OHLC; no invented candle if the source cannot be validated.
    issues=[]
    try:
        import httpx
        path=DIRECTORY/f'index-original-{day}.csv'
        if path.exists():rawindex=path.read_text()
        else:
            response=httpx.get(f'https://nsearchives.nseindia.com/content/indices/ind_close_all_{day:%d%m%Y}.csv',timeout=20,follow_redirects=True);response.raise_for_status();rawindex=response.text
        records=list(csv.DictReader(io.StringIO(rawindex)));valid={}
        for row in records:
            r={k.strip().lower().replace(' ',''):v.strip() for k,v in row.items()}
            if datetime.strptime(r['indexdate'],'%d-%m-%Y').date()!=day:raise ValueError('Official index archive date mismatch')
            if r['indexname'] in ('Nifty 50','Nifty Bank'):
                values={k:float(r[v]) for k,v in [('open','openindexvalue'),('high','highindexvalue'),('low','lowindexvalue'),('close','closingindexvalue')]}
                if abs(values['close']-indices[r['indexname']]['price'])>.011:raise ValueError('Official index / Home mismatch')
                valid[r['indexname']]=values
        data['candles']=valid
        if not path.exists() and len(valid)==2:path.write_text(rawindex)
    except Exception as exc:issues.append('Index OHLC: '+type(exc).__name__)
    shortlist=get_delivery_shortlist(db,refresh=True,now=now)
    eligible=[r for r in shortlist['rows'] if r.get('as_of')==str(day) and r.get('data_status')=='READY' and r.get('quantity_ratio') is not None and r.get('volume_ratio') is not None and r.get('delivery_pct') is not None and r.get('change_pct') is not None]
    def project(r):return dict(symbol=r['symbol'],pct=r['delivery_pct'],dq=r['quantity_ratio'],vol=r['volume_ratio'],price=r['change_pct'])
    data['delivery']=[project(r) for r in sorted(eligible,key=lambda r:-r['quantity_ratio'])[:7]]
    data['volume']=[project(r) for r in sorted(eligible,key=lambda r:-r['volume_ratio'])[:6]]
    dates=[history[-3],history[-2],day];before=previous_exchange_session(dates[0]);hist={}
    for r in db.scalars(select(Price).where(Price.date.in_([before,*dates]),Price.symbol.in_([r['symbol'] for r in eligible]))):hist.setdefault(r.symbol,{})[r.date]=r
    trends=[]
    for symbol,days in hist.items():
        if not all(d in days and days[d].series=='EQ' and days[d].close and days[d].deliv_pct is not None for d in [before,*dates]):continue
        p=[float(days[d].deliv_pct) for d in dates]
        if p[0]<p[1]<p[2]:trends.append(dict(symbol=symbol,p2=p[0],p1=p[1],pct=p[2],price=(float(days[day].close)/float(days[before].close)-1)*100,volume=days[day].volume or 0))
    data['trends']=sorted(trends,key=lambda r:-r['volume'])[:6];data['trend_header']='Delivery: '+' / '.join(d.strftime('%d %b') for d in dates)
    try:
        current=official_fno(day);prior=official_fno(previous);data['fno_verified']=True;old={(r['symbol'],r['instrument'],r['expiry'],r['strike'],r['option_type']):r for r in prior};nearest={}
        for r in current:
            if r['instrument']!='STF':continue
            if r['symbol'] not in nearest or r['expiry']<nearest[r['symbol']]['expiry']:nearest[r['symbol']]=r
        for symbol,r in nearest.items():
            p=old.get((symbol,r['instrument'],r['expiry'],None,'XX'))
            if not p:continue
            change=futures_changes(r['close'],p['close'],r['oi'],p['oi']);name={'LONG_BUILDUP':'Long buildup','SHORT_BUILDUP':'Short buildup','SHORT_COVERING':'Short covering','LONG_UNWINDING':'Long unwinding'}.get(change['group'])
            if name:data['fno_groups'].setdefault(name,[]).append((abs(change['oi_change_pct']),f"{symbol} {change['price_change_pct']:+.1f}% OI {change['oi_change_pct']:+.1f}%"))
        data['fno_groups']={k:[v[1] for v in sorted(rows,reverse=True)[:2]] for k,rows in data['fno_groups'].items()}
        option=eod_option_snapshot(day,[r for r in current if r['symbol']=='NIFTY' and r['instrument']=='IDO'],symbol='NIFTY')
        if option:
            data['option_expiry']=option['expiry'];data['levels']=[str(option.get(k) or 'Pending') for k in ('resistance_strike','max_pain','support_strike')]+['Pending',str(option.get('pcr') or 'Pending')+' / '+(f"{vix['price']:.2f}" if vix else 'Pending')]
            for code,side in [('CE','call'),('PE','put')]:
                legs=[r for r in current if r['symbol']=='NIFTY' and r['instrument']=='IDO' and str(r['expiry'])==option['expiry'] and r['option_type']==code]
                data['option_rows'][code]=[(f"{float(r['strike']):,.0f}",f"{r['oi']:,}",f"{r['chg_oi']:+,}") for r in sorted(legs,key=lambda r:-r['oi'])[:3]]
            data['option_note']=f'{day} | nearest expiry | top 3 OI strikes'
        bank=eod_option_snapshot(day,[r for r in current if r['symbol']=='BANKNIFTY' and r['instrument']=='IDO'],symbol='BANKNIFTY')
        if bank and bank.get('resistance_strike') and bank.get('support_strike'):data['levels'][3]=f"R {bank['resistance_strike']:,.0f} / S {bank['support_strike']:,.0f}"
        fno_note=f'F&O archive {day}; same-contract previous {previous}'
    except Exception as exc:fno_note='Current F&O archive Pending ('+type(exc).__name__+')';issues.append(fno_note)
    candidate=day+timedelta(days=1)
    for _ in range(14):
        if build_nse_capital_market_calendar(candidate.year).session_for(candidate):break
        candidate+=timedelta(days=1)
    # Reuse the same dated restriction/deals/52-week sources as the Morning Brief.
    try:
        from app.services.fno_restrictions import restrictions_snapshot
        restriction=restrictions_snapshot(datetime.combine(candidate,time(9),INDIA_TIME),refresh=False)
        if restriction.get('effective_date')==str(candidate) and restriction.get('reference_date')==str(day) and restriction.get('status')=='READY':
            banned=[r['symbol'] for r in restriction['rows'] if r.get('ban_status')=='IN_BAN']
            near=[r['symbol'] for r in restriction['rows'] if r.get('watch')=='NEAR_ENTRY']
            data['ban']=[('In ban for '+candidate.strftime('%d %b'),', '.join(banned) or 'None'),('Near entry',', '.join(near) or 'None'),('MWPL report',str(day))]
    except Exception as exc:issues.append('Restrictions: '+type(exc).__name__)
    try:
        from app.engines.research.nse_deals import get_official_nse_deals
        from app.services.morning_brief_data import _deal_date,_52_week_snapshot
        deals=[r for r in get_official_nse_deals()['deals'] if _deal_date(r.get('trade_date'))==day]
        for i,side in enumerate(('BUY','SELL')):
            matching=[r for r in deals if str(r.get('side') or r.get('buy_sell') or '').upper() in (side,side[0])]
            matching.sort(key=lambda r:-(r.get('quantity') or 0)*(r.get('price') or 0))
            if matching:data['bulk_extremes'][i]=(f'Bulk {side.lower()} - top value',matching[0]['symbol'])
        extremes=_52_week_snapshot(candidate,day,set(by_symbol))
        if extremes:
            data['bulk_extremes'][2]=('52-week high',str(len(extremes['highs']))+' stocks')
            data['bulk_extremes'][3]=('52-week low',str(len(extremes['lows']))+' stocks')
    except Exception as exc:issues.append('Deals / 52-week: '+type(exc).__name__)
    data['next_session']='Next session: '+candidate.strftime('%d %b %Y')
    data['feed_note']=f'Cash / sectors: {day}. '+fno_note+'. OHLC '+('verified' if len(data['candles'])==2 else 'Pending')+'.'
    data['verification_note']=f'Official NSE cash: {checked} Home closes cross-checked. T2T excluded from delivery ranking.'
    data['coverage_note']=data['feed_note']+' Delivery: top 7 quantity / top 6 volume, normal READY stocks only. Morning-pick outcomes, closing 30-minute bars, results, circuits, deals, 52-week and sector flows remain Pending until verified dated evidence is available.'
    data['source_issues']=issues
    return data

def run(send=False,preview_day=None):
    from app.db.base import SessionLocal
    now=datetime.now(INDIA_TIME);day=preview_day or now.date()
    if send and preview_day:raise ValueError('A historical preview cannot be delivered')
    if not preview_day:
        gate=session_gate(now)
        if gate!='READY':return {'status':gate,'sent':0}
        if not approved_renderer():return {'status':'LAYOUT_PENDING','sent':0}
    DIRECTORY.mkdir(parents=True,exist_ok=True)
    prefix=('preview-' if preview_day else '')+f'TradON_Daily_Closing_{day:%d%b%Y}_navy'
    path=DIRECTORY/(prefix+'.pdf');source=DIRECTORY/(prefix+'.json');manifest=DIRECTORY/(prefix+'.manifest.json')
    with SessionLocal() as db:
        if preview_day:observation=datetime.combine(day,time(21),INDIA_TIME)
        else:observation=now
        if path.exists() and not preview_day:
            try:record=json.loads(manifest.read_text())
            except (OSError,ValueError):return {'status':'PREPARED_DOCUMENT_REVIEW','sent':0}
            if record.get('renderer_sha256')!=sha256(RENDERER.read_bytes()).hexdigest() or record.get('pdf_sha256')!=sha256(path.read_bytes()).hexdigest() or record.get('session')!=str(day):return {'status':'PREPARED_DOCUMENT_REVIEW','sent':0}
        if not path.exists() or preview_day:
            try:data=source_data(db,day,observation)
            except Exception as exc:return {'status':'CORE_DATA_PENDING','session':str(day),'reason':str(exc),'sent':0}
            source.write_text(json.dumps(data,indent=2));temporary=path.with_suffix('.tmp.pdf')
            subprocess.run([sys.executable,str(RENDERER),str(source),str(temporary)],check=True,capture_output=True,text=True,timeout=60)
            from pypdf import PdfReader
            pdf=PdfReader(temporary);assert len(pdf.pages)==3
            assert all(f'{day.day} {day:%b %Y}' in p.extract_text() for p in pdf.pages)
            temporary.replace(path)
            manifest.write_text(json.dumps({'renderer_sha256':sha256(RENDERER.read_bytes()).hexdigest(),'pdf_sha256':sha256(path.read_bytes()).hexdigest(),'session':str(day)}))
        if not send:return {'status':'PREVIEW' if preview_day else 'READY','file':str(path),'sent':0}
        from app.core.config import settings
        from app.services.telegram_alerts import _deliver_event,get_or_create_market_pulse_policy
        policy=get_or_create_market_pulse_policy(db)
        if not policy.enabled:return {'status':'POLICY_DISABLED','sent':0}
        token=settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
        if not token:return {'status':'TOKEN_NOT_CONFIGURED','sent':0}
        from app.db.models.telegram import TelegramDelivery
        from sqlalchemy import select
        if db.scalar(select(TelegramDelivery.event_key).where(TelegramDelivery.event_key==f'daily-closing-pdf:{day}',TelegramDelivery.status.in_(['UNKNOWN','SENDING'])).limit(1)):return {'status':'DELIVERY_REVIEW','sent':0}
        result=_deliver_event(db,token,policy,event_key=f'daily-closing-pdf:{day}',category='DAILY_CLOSING_PDF',message=f'TradON | Daily Closing Report\nCompleted NSE session: {day:%d-%m-%Y}\nApproved navy layout. Individually dated feeds; unverified details Pending. Research context only.',document=(path.name,path.read_bytes()))
        return {'status':'DELIVERY_CHECKED','session':str(day),**result}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--send',action='store_true');parser.add_argument('--preview-session',type=date.fromisoformat);args=parser.parse_args()
    result=run(args.send,args.preview_session);print(json.dumps(result))
    if not args.preview_session:
        from app.db.base import SessionLocal
        from app.services.telegram_intraday_monitor import save_state
        with SessionLocal() as db:save_state(db,'worker:daily-closing',{'checked_at':datetime.now(INDIA_TIME).isoformat(),'result':result})
