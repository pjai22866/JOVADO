"""Dated close-to-close observation of a frozen, delivered monthly shortlist.

Not a portfolio or a simulated trade. Raw close returns are not adjusted for
corporate actions, dividends, fees or trading execution.
"""
from datetime import date,timedelta
from calendar import monthrange
from io import BytesIO
from uuid import uuid4
from pathlib import Path
import json
from sqlalchemy import select,text
from sqlalchemy.dialects.postgresql import insert
from app.services.monthly_seasonality_plan import finite


def calendar_dates(start,end):
    from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
    return sorted(s.trading_date for year in range(start.year,end.year+1) for s in build_nse_capital_market_calendar(year).sessions if start<=s.trading_date<=end)


def movement(start,close,side):
    start=finite(start);close=finite(close)
    if start is None or close is None or start<=0 or close<=0:return {'status':'PENDING','return_pct':None,'direction_return_pct':None,'outcome':'PENDING'}
    value=(close/start-1)*100
    directional=value if side=='BULLISH' else -value if side=='BEARISH' else None
    return {'status':'READY','return_pct':value,'direction_return_pct':directional,'outcome':'FAVORABLE' if directional is not None and directional>0 else 'UNFAVORABLE' if directional is not None and directional<0 else 'FLAT' if directional==0 else 'MIXED'}


def tracking_dates(target,as_of):
    if as_of<target:return None
    month_end=target.replace(day=monthrange(target.year,target.month)[1])
    prior=calendar_dates(target-timedelta(days=25),target-timedelta(days=1))
    sessions=calendar_dates(target,month_end)
    observed=[d for d in sessions if d<=as_of]
    if not prior or not observed:return None
    end=observed[-1];final=end==sessions[-1]
    week_end=end+timedelta(days=6-end.weekday())
    week=[] if final else calendar_dates(end-timedelta(days=end.weekday()),week_end)
    weekly=bool(week and end==week[-1])
    return {'baseline_date':prior[-1],'as_of':end,'final':final,'weekly':weekly}


def snapshot(db,report,as_of):
    target=date.fromisoformat(report['target']);dates=tracking_dates(target,as_of)
    if dates is None:return None
    selected=report.get('tracking_universe') or []
    if not selected:return None
    symbols=[r['symbol'] for r in selected];days=[dates['baseline_date'],dates['as_of']]
    raw={(r['symbol'],r['date']):dict(r) for r in db.execute(text('SELECT symbol,date,close,series FROM india.prices WHERE symbol=ANY(:symbols) AND date=ANY(:days)'),{'symbols':symbols,'days':days}).mappings()}
    rows=[]
    original={r['symbol']:r for r in report.get('rows',[])}
    for chosen in selected:
        source=original.get(chosen['symbol'],{})
        chosen={**chosen,'historical_consistency':chosen.get('historical_consistency',source.get('directional_consistency')),'historical_median':chosen.get('historical_median',source.get('median_return')),'historical_average':chosen.get('historical_average',source.get('avg_return')),'historical_years':chosen.get('historical_years',source.get('years'))}
        baseline=raw.get((chosen['symbol'],days[0]),{});current=raw.get((chosen['symbol'],days[1]),{})
        result=movement(baseline.get('close'),current.get('close'),chosen['seasonal_side'])
        rows.append({**chosen,**result,'baseline_close':finite(baseline.get('close')),'close':finite(current.get('close')),'series':current.get('series') or 'Pending'})
    return {'target':str(target),'as_of':str(dates['as_of']),'baseline_date':str(dates['baseline_date']),'selection_as_of':report['as_of'],'selection_version':report['version'],'report_phases':report.get('report_phase','legacy'),'selection_window':report.get('selection_window'),'final':dates['final'],'weekly':dates['weekly'],'status':'READY' if all(r['status']=='READY' for r in rows) else 'PENDING','rows':rows,'method':'Unadjusted completed close-to-close observation from prior-month last NSE session. Not entry/exit P&L; corporate actions/dividends/costs are not adjusted.'}


def with_previous_review(current,previous=None):
    """Actual price return since last sent review, not subtraction of MTD percentages."""
    prior={r['symbol']:r for r in (previous or {}).get('rows',[])}
    result={**current,'previous_review_date':(previous or {}).get('as_of'),'rows':[]}
    for row in current['rows']:
        before=prior.get(row['symbol'],{}).get('close')
        change=movement(before,row.get('close'),row['seasonal_side'])
        result['rows'].append({**row,'previous_review_close':before,'since_review_pct':change['return_pct']})
    return result


def review_counts(rows):
    result={'tracked':len(rows),'favorable':0,'against':0,'flat':0,'pending':0}
    for row in rows:
        key={'FAVORABLE':'favorable','UNFAVORABLE':'against','FLAT':'flat'}.get(row['outcome'],'pending')
        result[key]+=1
    result['evaluated']=result['tracked']-result['pending']
    return result


def render_tracking(payload):
    from app.services.seasonality_mint_media import BG,PANEL,LINE,TEAL,INK,UP,DOWN,n
    from app.services.sector_rotation_image import Page
    from app.services.planner_media import wrap
    from app.services.morning_brief_image import _font
    pages=[];rows=payload['rows'];chunks=[rows[i:i+8] for i in range(0,len(rows),8)]
    target=date.fromisoformat(payload['target'])
    for index,chunk in enumerate(chunks,1):
        p=Page(background=BG,panel=PANEL,line=LINE)
        p.text(48,36,'TradON | Monthly Seasonality Tracking',27,TEAL,True)
        p.text(48,91,f"{target:%B %Y} | "+('Month-end Review' if payload['final'] else 'Weekly Review'),42,INK,True)
        p.text(48,155,f"Completed {payload['as_of']} | Baseline close {payload['baseline_date']} | {index}/{len(chunks)}",23,INK)
        counts=review_counts(rows)
        for i,(key,label) in enumerate([('tracked','Tracked'),('favorable','Favourable'),('against','Against'),('flat','Flat'),('pending','Pending')]):
            x=48+i*284;p.box(x,204,268,76);p.text(x+14,215,label,20,TEAL,True);p.text(x+14,243,str(counts[key]),28,INK,True)
        groups=[]
        for side in ('BULLISH','BEARISH'):
            subset=[r for r in rows if r['seasonal_side']==side];c=review_counts(subset)
            groups.append(f"{side}: {c['favorable']}/{c['evaluated']} favourable, {c['against']} against, {c['pending']} pending")
        p.text(48,298,' | '.join(groups),20,INK)
        prior=payload.get('previous_review_date')
        p.text(48,330,'Since-review comparison: '+str(prior) if prior else 'First review: weekly change pending until a previous review exists.',20,TEAL)
        xs=[48,308,598,868,1128];widths=[260,290,270,260,324]
        for x,h in zip(xs,['Stock / seasonal side','Frozen expectation','Baseline / current','MTD / since review','Direction outcome']):p.text(x+8,367,h,19,TEAL,True)
        y=404
        for r in chunk:
            expectation=n(r.get('historical_consistency'),'%')+' / '+str(r.get('historical_years') or '?')+'Y'+'\nMedian '+n(r.get('historical_median'),'%',True)+'\nAverage '+n(r.get('historical_average'),'%',True)
            data=[r['symbol']+' / '+r['seasonal_side']+'\n'+r['selection']+'\nSelected '+str(r.get('selection_as_of') or payload['selection_as_of']),expectation,n(r['baseline_close'])+' -> '+n(r['close'])+'\nSeries '+r['series'],'MTD '+n(r['return_pct'],'%',True)+'\nReview '+n(r.get('since_review_pct'),'%',True),r['outcome']+'\nSide-adjusted '+n(r['direction_return_pct'],'%',True)]
            lines=[wrap(p.draw,v,_font(20,False),w-20) for v,w in zip(data,widths)];height=max(map(len,lines))*25+16
            assert y+height<1460,'Tracking image overflow'
            p.box(48,y,1404,height)
            for x,values in zip(xs,lines):
                for j,line in enumerate(values):p.text(x+8,y+8+j*25,line,20,DOWN if line.startswith(('UNFAVORABLE','-')) else UP if line.startswith('FAVORABLE') else INK)
            y+=height+6
        p.text(48,1490,'Bullish: price rise favorable. Bearish: price fall favorable. Frozen selection; no hindsight replacements.',20,INK)
        p.text(48,1526,'Raw close returns, not trading P&L. Corporate actions, dividends and costs are not adjusted.',20,INK)
        p.text(48,1562,f"Original selection data {payload['selection_as_of']} | Research review only.",20,INK)
        b=BytesIO();p.image.save(b,format='PNG',optimize=True);pages.append(b.getvalue())
    return tuple(pages)


def merge_month_plans(plans):
    """Union delivered monthly phases without replacing the first observed bias."""
    plans=sorted(plans,key=lambda p:(p.get('report_phase')=='start',p['as_of']))
    merged={**plans[0],'tracking_universe':[],'rows':[]}
    selected={};original={};phases=[]
    for plan in plans:
        phase=plan.get('report_phase','legacy');phases.append(phase)
        for row in plan['rows']:original.setdefault(row['symbol'],row)
        for chosen in plan.get('tracking_universe',[]):
            symbol=chosen['symbol']
            if symbol not in selected:selected[symbol]={**chosen,'selection_as_of':plan['as_of'],'selection_phases':[phase]}
            else:
                selected[symbol]['selection_phases'].append(phase)
                if selected[symbol]['seasonal_side']!=chosen['seasonal_side']:selected[symbol]['updated_seasonal_side']=chosen['seasonal_side']
    merged.update(tracking_universe=list(selected.values()),rows=list(original.values()),report_phase='+'.join(sorted(set(phases))),selection_window=[min(p['as_of'] for p in plans),max(p['as_of'] for p in plans)])
    return merged


def dispatch_tracking(db,token,policy,as_of):
    """Runs with existing completed-data daily job; only weekly/final sends."""
    from app.db.models.market_report import MarketReport
    from app.db.models.telegram import TelegramDelivery
    from app.services.telegram_alerts import _deliver_event
    from app.services.local_reports import ROOT
    reports=list(db.scalars(select(MarketReport).where(MarketReport.report_kind.in_(['SEASONALITY_MINT_V4','SEASONALITY_MINT_V4_EARLY','SEASONALITY_MINT_V4_START']),MarketReport.market_date<=as_of).order_by(MarketReport.market_date.desc()).limit(36)))
    delivered={};results=[]
    for stored in reports:
        report=stored.payload;month=report['target'][:7];phase=report.get('report_phase')
        prefix=f'seasonality-monthly-phase:{phase}:{month}:' if phase else f'seasonality-monthly-continuity:{month}:'
        recipients=set(db.scalars(select(TelegramDelivery.recipient_id).where(TelegramDelivery.event_key.startswith(prefix),TelegramDelivery.status=='SENT')))
        if recipients:
            group=delivered.setdefault(month,{'plans':[],'recipients':set()});group['plans'].append(report);group['recipients'].update(recipients)
    for month,group in delivered.items():
        report=merge_month_plans(group['plans']);recipients=group['recipients'];cohort=report['report_phase']
        try:data=snapshot(db,report,as_of)
        except ValueError as exc:
            results.append({'target':month,'status':'PENDING','reason':str(exc)});continue
        if data is None:continue
        if data['status']!='READY':results.append({'target':month,'status':'PENDING','reason':'Exact baseline or completed-session stock close missing.'});continue
        kind='SEASONALITY_TRACK_V2:'+month+':'+cohort
        previous=None
        candidates=list(db.scalars(select(MarketReport).where(MarketReport.report_kind.startswith('SEASONALITY_TRACK_V2:'+month+':'),MarketReport.market_date<date.fromisoformat(data['as_of'])).order_by(MarketReport.market_date.desc()).limit(40)))
        for candidate in candidates:
            value=candidate.payload
            if not value.get('weekly'):continue
            previous_key=value.get('review_event_key') or f"seasonality-tracking:{month}:week-{value['as_of']}"
            sent=db.scalar(select(TelegramDelivery.delivery_id).where(TelegramDelivery.event_key==previous_key,TelegramDelivery.status=='SENT').limit(1))
            if sent:previous=value;break
        data=with_previous_review(data,previous)
        review='final' if data['final'] else 'week-'+data['as_of']
        data['review_event_key']=f'seasonality-tracking:{month}:{review}:{cohort}'
        existing=db.scalar(select(MarketReport).where(MarketReport.report_kind==kind,MarketReport.market_date==date.fromisoformat(data['as_of'])))
        if existing:data=existing.payload
        else:
            db.execute(insert(MarketReport).values(report_id=str(uuid4()),report_kind=kind,market_date=date.fromisoformat(data['as_of']),status='COMPLETED',payload=data).on_conflict_do_nothing(constraint='uq_market_report_kind_date'));db.commit()
        if not (data['weekly'] or data['final']):continue
        review='final' if data['final'] else 'week-'+data['as_of'];key=data['review_event_key']
        directory=ROOT/'planners'/key.replace(':','-');directory.mkdir(parents=True,exist_ok=True)
        frozen=directory/'tracking.json'
        if frozen.exists():data=json.loads(frozen.read_text())
        else:frozen.write_text(json.dumps(data,indent=2))
        pages=render_tracking(data)
        for i,page in enumerate(pages,1):(directory/f'page-{i}.png').write_bytes(page)
        title=f"TradON | {date.fromisoformat(data['target']):%B %Y} Seasonality "+('Month-end Review' if data['final'] else 'Weekly Review')
        result=_deliver_event(db,token,policy,event_key=key,category='SEASONALITY_MONTHLY_PLAN',message=title+f"\nCompleted data {data['as_of']} | Baseline {data['baseline_date']}\nFrozen monthly shortlist (early watch + month-start additions, when delivered). Raw close movement, not entry/exit P&L.",recipient_ids=recipients,**({'photo':pages[0]} if len(pages)==1 else {'album':pages}))
        results.append({'target':month,'review':review,**result})
    return {'status':'READY','events':results}
