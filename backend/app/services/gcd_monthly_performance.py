"""Recover actual delivered digest rows; incomplete recovery remains explicit."""
from datetime import date,datetime,timedelta
from calendar import monthrange
from collections import Counter
from io import StringIO
import argparse,csv,json,re
from sqlalchemy import select
from app.db.models.telegram import TelegramDelivery
from app.db.models.telegram_monitor_state import TelegramMonitorState
from app.db.models.gcd_cycle_outcome import GcdCycleOutcome
from app.services.local_reports import ROOT
from app.services.market_data_freshness import INDIA_TIME


def due_month(now):
    now=now.astimezone(INDIA_TIME);day=now.date()
    if now.hour<21 or (now.hour==21 and now.minute<15):return None
    if day.day==monthrange(day.year,day.month)[1]:return day.replace(day=1)
    if day.day<=3:return (day.replace(day=1)-timedelta(days=1)).replace(day=1)
    return None


def recover_rows(deliveries,snapshots):
    recovered={};unrecovered=[]
    # Deduplicate recipient copies of the exact same delivered event.
    events={d['event_key']:d for d in deliveries if d['status']=='SENT'}
    for key,d in sorted(events.items()):
        if d['category']=='GCD_DIGEST_ALBUM':
            stamp=key.removeprefix('gcd-digest-album:');saved=snapshots.get('gcd-digest-preview:'+stamp)
            lists=(saved or {}).get('lists')
            if not isinstance(lists,dict):unrecovered.append({'event_key':key,'reason':'Delivered album has no recoverable dated candidate snapshot'});continue
            for family in ('quick','focus'):
                for candidate in lists.get(family,[]):
                    cycle=candidate.get('cycle') or {};symbol=candidate.get('symbol');cid=cycle.get('cycle_id');anchor=cycle.get('anchor_date')
                    if not all((symbol,cid,anchor)):unrecovered.append({'event_key':key,'reason':'Snapshot row missing symbol/cycle/anchor'});continue
                    rowkey=(symbol,cid,str(anchor));row=recovered.setdefault(rowkey,{'symbol':symbol,'cycle_id':cid,'calendar_anchor':str(anchor),'direction':str(cycle.get('direction') or 'Pending'),'alert_date':stamp,'last_alert_date':stamp,'families':[]})
                    row['alert_date']=min(row['alert_date'],stamp);row['last_alert_date']=max(row['last_alert_date'],stamp)
                    if family not in row['families']:row['families'].append(family)
        elif d['category'] in ('GCD_UPCOMING','GCD_FOCUS'):
            # Never guess a cycle_id from a symbol-only legacy text.
            stamp=re.search(r'\d{4}-\d{2}-\d{2}',key)
            unrecovered.append({'event_key':key,'reason':'Legacy text delivery has no exact cycle snapshot; excluded from performance denominators','symbols':re.findall(r'•\s*([A-Z0-9&_-]+)',d.get('message_preview') or '')})
    return sorted(recovered.values(),key=lambda r:(r['alert_date'],r['symbol'],r['cycle_id'])),unrecovered


def outcome_row(row,outcome,cutoff):
    result={**row,'entry_date':None,'entry_close':None,'exit_date':None,'exit_close':None,'raw_return_pct':None,'directed_return_pct':None,'status':'Pending','stock_price_result':'Pending'}
    if not outcome:return result
    entry=outcome.get('entry_date');exit_=outcome.get('exit_date')
    if entry and entry<=cutoff:result.update(entry_date=str(entry),entry_close=float(outcome['entry_close']) if outcome.get('entry_close') is not None else None)
    if not exit_ or exit_>cutoff:
        if entry and entry<=cutoff and result['entry_close'] is not None:result['status']='In progress'
        return result
    start=result['entry_close'];end=float(outcome['exit_close']) if outcome.get('exit_close') is not None else None
    if start is None or start<=0 or end is None or end<=0:return result
    raw=(end/start-1)*100
    direction=row['direction'].upper()
    directed=raw if direction in ('BULLISH','LONG') else -raw if direction in ('BEARISH','SHORT') else None
    result.update(exit_date=str(exit_),exit_close=end,raw_return_pct=round(raw,4),directed_return_pct=round(directed,4) if directed is not None else None,status='Completed',stock_price_result='Positive' if raw>1e-10 else 'Negative' if raw< -1e-10 else 'Flat')
    return result


def build_month(db,month,as_of):
    end=month.replace(day=monthrange(month.year,month.month)[1]);cutoff=min(end,as_of)
    deliveries=[dict(r) for r in db.execute(select(TelegramDelivery.event_key,TelegramDelivery.category,TelegramDelivery.status,TelegramDelivery.message_preview).where(TelegramDelivery.status=='SENT',TelegramDelivery.category.in_(['GCD_DIGEST_ALBUM','GCD_UPCOMING','GCD_FOCUS']),TelegramDelivery.delivered_at>=datetime.combine(month,datetime.min.time(),INDIA_TIME),TelegramDelivery.delivered_at<datetime.combine(end+timedelta(days=1),datetime.min.time(),INDIA_TIME))).mappings()]
    snapshots={r.scope:r.payload for r in db.scalars(select(TelegramMonitorState).where(TelegramMonitorState.scope.like(f'gcd-digest-preview:{month:%Y-%m}-%')))}
    rows,unrecovered=recover_rows(deliveries,snapshots)
    outcomes={(r.symbol,r.cycle_id,str(r.calendar_anchor)):{k:getattr(r,k) for k in ('entry_date','exit_date','entry_close','exit_close','source_as_of','status')} for r in db.scalars(select(GcdCycleOutcome).where(GcdCycleOutcome.symbol.in_({r['symbol'] for r in rows}) if rows else False))}
    # Independently verify stored outcome closes against canonical dated NSE prices.
    from app.db.models.prices import Price
    needed_dates={o[k] for o in outcomes.values() for k in ('entry_date','exit_date') if o.get(k) and o[k]<=cutoff}
    prices={(p.symbol,p.date):float(p.close) for p in db.scalars(select(Price).where(Price.symbol.in_({r['symbol'] for r in rows}),Price.date.in_(needed_dates))) if p.close is not None} if rows and needed_dates else {}
    for (symbol,cid,anchor),outcome in outcomes.items():
        for label in ('entry','exit'):
            day=outcome.get(label+'_date');value=outcome.get(label+'_close');canonical=prices.get((symbol,day))
            if day and day<=cutoff and (canonical is None or value is None or abs(canonical-float(value))>.011):outcome[label+'_close']=None
    rows=[outcome_row(r,outcomes.get((r['symbol'],r['cycle_id'],r['calendar_anchor'])),cutoff) for r in rows]
    completed=[r for r in rows if r['status']=='Completed'];counts=Counter(r['stock_price_result'] for r in completed)
    summary={'unique_stocks':len({r['symbol'] for r in rows}),'cycles':len(rows),'completed':len(completed),'positive':counts['Positive'],'negative':counts['Negative'],'flat':counts['Flat'],'in_progress':sum(r['status']=='In progress' for r in rows),'pending':sum(r['status']=='Pending' for r in rows),'unrecovered_events':len(unrecovered)}
    gujarati=f"{month:%Y-%m}: {summary['unique_stocks']} stocks / {summary['cycles']} cycles; પૂર્ણ {summary['completed']}, positive {summary['positive']}, negative {summary['negative']}, flat {summary['flat']}; ચાલુ {summary['in_progress']}, Pending {summary['pending']}."
    return {'recovery_status':'INCOMPLETE' if unrecovered else 'COMPLETE','month':str(month),'as_of':str(cutoff),'provisional':as_of<end,'summary':summary,'gujarati_summary':gujarati,'rows':rows,'unrecovered':unrecovered,'scope':'Only successful digest deliveries. Deduplicated symbol + cycle_id + calendar anchor across Quick and Focus. Raw stock price direction is separate from direction-aligned cycle return; completed cycles only in outcome denominators.'}


def render_month(data,path):
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,LongTable,TableStyle
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
    from reportlab.lib.pagesizes import landscape,A4
    from xml.sax.saxutils import escape
    styles=getSampleStyleSheet();small=ParagraphStyle('small',fontName='Helvetica',fontSize=6.5,leading=8,textColor=colors.HexColor('#2B2418'))
    doc=SimpleDocTemplate(str(path),pagesize=landscape(A4),leftMargin=22,rightMargin=22,topMargin=28,bottomMargin=28)
    story=[Paragraph('TradON - GCD Monthly Performance',styles['Title']),Paragraph(f"Month {data['month'][:7]} | Data through {data['as_of']}"+(' | PROVISIONAL' if data['provisional'] else ''),styles['Normal']),Spacer(1,10),Paragraph(escape('Recovery: '+data['recovery_status']+' | '+str(data['summary'])),small),Spacer(1,8),Paragraph(escape(data['scope']),small),Spacer(1,12)]
    heads=['Stock / side','Cycle / anchor','Alert dates','Entry / close','Exit / close','Stock return','Directed return','Status / result']
    def cell(v):return Paragraph(escape(str(v)),small)
    matrix=[[cell(v) for v in heads]]
    for r in data['rows']:
        matrix.append([cell(r['symbol']+' / '+r['direction']),cell(r['cycle_id']+' / '+r['calendar_anchor']),cell(r['alert_date']+' to '+r['last_alert_date']),cell(str(r['entry_date'] or 'Pending')+' / '+str(r['entry_close'] if r['entry_close'] is not None else 'Pending')),cell(str(r['exit_date'] or 'Pending')+' / '+str(r['exit_close'] if r['exit_close'] is not None else 'Pending')),cell(f"{r['raw_return_pct']:+.2f}%" if r['raw_return_pct'] is not None else 'Pending'),cell(f"{r['directed_return_pct']:+.2f}%" if r['directed_return_pct'] is not None else 'Pending'),cell(r['status']+' / '+r['stock_price_result'])])
    if not data['rows']:matrix.append([cell('No recoverable delivered cycle rows')]+[cell('Pending') for _ in heads[1:]])
    t=LongTable(matrix,colWidths=[85,150,110,90,90,70,80,80],repeatRows=1,hAlign='LEFT');t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#E6D9B8')),('BACKGROUND',(0,1),(-1,-1),colors.HexColor('#FFFAF0')),('LINEBELOW',(0,0),(-1,-1),.3,colors.HexColor('#D8CBAE')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]));story.append(t)
    if data['unrecovered']:
        story.extend([Spacer(1,14),Paragraph('Incomplete recovery - not counted as failed or losing stocks',styles['Heading2'])])
        for item in data['unrecovered']:story.append(Paragraph(escape(item['event_key']+' - '+item['reason']+' '+', '.join(item.get('symbols',[]))),small))
    def page(c,d):
        c.setFillColor(colors.HexColor('#F6F1E7'));c.rect(0,0,*landscape(A4),fill=1,stroke=0);c.setFillColor(colors.HexColor('#B8860B'));c.setFont('Helvetica',8);c.drawString(22,13,'TradON | Delivered alerts only | Open / Pending excluded from completed denominators');c.drawRightString(820,13,str(d.page))
    doc.build(story,onFirstPage=page,onLaterPages=page)


def run(month=None,preview=False):
    from app.db.base import SessionLocal
    now=datetime.now(INDIA_TIME);month=month or due_month(now)
    if month is None:return {'status':'NOT_DUE'}
    directory=ROOT/'gcd-monthly';directory.mkdir(parents=True,exist_ok=True);prefix=f"{'preview-' if preview else ''}TradON_GCD_Monthly_{month:%Y-%m}"
    path=directory/(prefix+'.pdf')
    if path.exists() and (directory/(prefix+'.json')).exists() and not preview:return {'status':'ALREADY_PREPARED','file':str(path)}
    with SessionLocal() as db:data=build_month(db,month,now.date())
    temporary=path.with_suffix('.tmp.pdf');render_month(data,temporary)
    from pypdf import PdfReader
    assert len(PdfReader(temporary).pages)>=1
    temporary.replace(path)
    (directory/(prefix+'.json')).write_text(json.dumps(data,indent=2))
    csvfile=directory/(prefix+'.csv')
    with csvfile.open('w',newline='') as stream:
        fields=list(data['rows'][0]) if data['rows'] else ['symbol','cycle_id','status'];writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(data['rows'])
    return {'status':'PREVIEW' if preview else 'PREPARED','file':str(path),'summary':data['summary'],'recovery_status':data['recovery_status']}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--preview-month',type=date.fromisoformat);args=parser.parse_args();result=run(args.preview_month,preview=bool(args.preview_month));print(json.dumps(result))
    if not args.preview_month:
        from app.db.base import SessionLocal
        from app.services.telegram_intraday_monitor import save_state
        with SessionLocal() as db:save_state(db,'worker:gcd-monthly',{'checked_at':datetime.now(INDIA_TIME).isoformat(),'result':result})
