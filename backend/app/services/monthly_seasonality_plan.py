"""Dated liquid-equity monthly planner, separate from unfiltered website history."""
from collections import Counter
from datetime import date,datetime,time
from calendar import monthrange
import json,math
from sqlalchemy import text,select
from app.services.market_data_freshness import INDIA_TIME
VERSION='mint-fresh-liquid-equities-v4'
MIN_TURNOVER_CR=5

def finite(value):
    try:return float(value) if value is not None and math.isfinite(float(value)) else None
    except (ValueError,TypeError,OverflowError):return None

def equity_gate(identity,row,as_of):
    key=str((identity or {}).get('key') or '')
    if not key:return 'INSTRUMENT_PENDING'
    if not key.startswith('NSE_EQ|INE'):return 'NON_EQUITY_ETF_FUND'
    if str(row.get('as_of'))!=str(as_of) or finite(row.get('close')) is None or finite(row.get('close'))<=0:return 'PRICE_PENDING_STALE'
    if row.get('regime')=='T2T' or row.get('series') in {'BE','BZ','ST','SZ','RT','ID'}:return 'T2T'
    if row.get('series')!='EQ':return 'SERIES_PENDING_OTHER'
    turnover=finite(row.get('average_turnover_cr'))
    if turnover is None:return 'LIQUIDITY_PENDING'
    if turnover<MIN_TURNOVER_CR:return 'BELOW_LIQUIDITY'
    return 'ELIGIBLE'

def normalized_trend(value):
    value=str(value or '').upper()
    return {'UP':'BULLISH','DOWN':'BEARISH'}.get(value,value or 'PENDING')

def seasonal_evidence(row):
    """One direction definition using exact positive/negative/flat observations."""
    years=row.get('years') or 0
    counts=[row.get(k) for k in ('positive_years','negative_years','flat_years')]
    valid=years>0 and all(isinstance(c,int) and c>=0 for c in counts) and sum(counts)==years
    median=finite(row.get('median_return'));avg=finite(row.get('avg_return'))
    if not valid or median is None or avg is None:
        return {'seasonal_side':'PENDING','seasonal_strength':'DATA_PENDING','positive_frequency':None,'negative_frequency':None,'directional_consistency':None}
    up,down,flat=counts;positive=100*up/years;negative=100*down/years
    side='BULLISH' if positive>50 and median>0 and avg>0 else 'BEARISH' if negative>50 and median<0 and avg<0 else 'MIXED'
    strength='LIMITED_HISTORY' if years<5 else 'STRONG' if (side=='BULLISH' and positive>=70) or (side=='BEARISH' and negative>=70) else 'MILD' if side in ('BULLISH','BEARISH') else 'MIXED'
    return {'seasonal_side':side,'seasonal_strength':strength,'positive_frequency':positive,'negative_frequency':negative,'directional_consistency':positive if side=='BULLISH' else negative if side=='BEARISH' else None}


def classify(row):
    years=row.get('years') or 0;win=finite(row.get('win_rate'));median=finite(row.get('median_return'));avg=finite(row.get('avg_return'))
    evidence=seasonal_evidence(row)
    consistent=evidence['seasonal_side']=='BULLISH' and evidence['seasonal_strength']=='STRONG'
    core=consistent
    confirmed=row.get('daily')=='BULLISH' and row.get('weekly')=='BULLISH' and row.get('delivery_trend') in ('RISING','STABLE') and row.get('obv')=='RISING'
    row={**row,'consistent':consistent,'limited_history':years<5,'category':'PRIORITY' if core and confirmed else 'PREPARE' if core else 'WEAK_SEASON' if evidence['seasonal_side']=='BEARISH' else 'REFERENCE'}
    evidence=seasonal_evidence(row);side=evidence['seasonal_side'];row.update(evidence)
    row['season_side']=side;gaps=[]
    for frame in ('daily','weekly'):
        if side=='NEUTRAL' or row.get(frame)!=side:gaps.append(frame.title()+': '+str(row.get(frame,'Pending'))+'; seasonal side '+side)
    if row.get('delivery_trend') not in ('RISING','STABLE'):gaps.append('Participation: '+str(row.get('delivery_trend','Pending')))
    expected_obv='FALLING' if side=='BEARISH' else 'RISING'
    if row.get('obv')!=expected_obv:gaps.append('OBV '+str(row.get('obv','Pending'))+'; review '+expected_obv)
    row['next_check']='; '.join(gaps) or 'Review '+side.lower()+' chart, sector and risk; delivery is participation, not buyer identity'
    return row

def highlights(rows):
    sample=[r for r in rows if r['years']>=5]
    return {'consistent':sorted([r for r in sample if r['consistent']],key=lambda r:(-r['win_rate'],-r['median_return'],-r['years'],r['symbol']))[:5],
      'typical_move':sorted([r for r in sample if r['median_return'] is not None and r['median_return']>0],key=lambda r:(-r['median_return'],-r['win_rate'],r['symbol']))[:5],
      'weak_season':sorted([r for r in sample if r['median_return'] is not None and r['median_return']<0],key=lambda r:(r['median_return'],r['symbol']))[:5],
      'best_historical':sorted([r for r in sample if r['best_return'] is not None],key=lambda r:(-r['best_return'],r['symbol']))[:5],
      'bullish_fno':[r for r in rows if r.get('fno_eligible') is True and seasonal_evidence(r)['seasonal_side']=='BULLISH'],
      'bearish_fno':[r for r in rows if r.get('fno_eligible') is True and seasonal_evidence(r)['seasonal_side']=='BEARISH']}

def reading_state(row):
    """Monthly evidence is a bias, never an evaluated breakout/retest entry."""
    evidence=seasonal_evidence(row);side=evidence['seasonal_side']
    expected='RISING' if side=='BULLISH' else 'FALLING'
    frames=[normalized_trend(row.get(k)) for k in ('daily','weekly')]
    opposite='BEARISH' if side=='BULLISH' else 'BULLISH'
    if side not in ('BULLISH','BEARISH'):alignment='PENDING' if side=='PENDING' else 'NO CLEAR BIAS'
    elif opposite in frames or row.get('obv')==('FALLING' if expected=='RISING' else 'RISING') or row.get('divergence')==opposite:alignment='CONFLICT'
    elif any(x in ('PENDING','UNKNOWN') for x in frames) or row.get('obv') in (None,'PENDING','UNKNOWN') or row.get('delivery_trend') in (None,'PENDING','UNKNOWN'):alignment='PENDING'
    elif all(x==side for x in frames) and row.get('obv')==expected and row.get('delivery_trend') in ('RISING','STABLE'):alignment='ALIGNED'
    else:alignment='PARTIAL'
    return {**evidence,'current_alignment':alignment,'entry_trigger':'WAITING','entry_evaluation':'NOT_EVALUATED','entry_reason':'Completed-candle breakout/breakdown, retest and invalidation levels are not evaluated by the monthly planner.'}


def image_shortlists(rows, limit=8):
    """Four consistent leaders plus four nonduplicated typical-move leaders per side."""
    result={}
    for side,key in [('BULLISH','bullish'),('BEARISH','bearish')]:
        pool=[{**r,**seasonal_evidence(r)} for r in rows if r['years']>=5 and seasonal_evidence(r)['seasonal_side']==side]
        reliable=sorted([r for r in pool if r['seasonal_strength']=='STRONG'],key=lambda r:(-r['directional_consistency'],-r['years'],-abs(r['median_return']),r['symbol']))
        selected=[{**r,'selection_reason':'CONSISTENCY'} for r in reliable[:limit//2]]
        used={r['symbol'] for r in selected}
        movers=sorted(pool,key=lambda r:(-abs(r['median_return']),-r['directional_consistency'],-r['years'],r['symbol']))
        for r in movers:
            if r['symbol'] not in used and len(selected)<limit:
                selected.append({**r,'selection_reason':'TYPICAL MOVE'});used.add(r['symbol'])
        result[key]={'total':len(pool),'strong':len(reliable),'rows':selected}
    return result


def focus_picks(rows, limit=4):
    """Rank all reliable seasonal candidates; describe evidence, never infer ownership."""
    candidates=[]
    for r in rows:
        evidence=seasonal_evidence(r)
        if evidence['seasonal_strength']!='STRONG':continue
        side=evidence['seasonal_side'];expected_obv='RISING' if side=='BULLISH' else 'FALLING';opposite='BEARISH' if side=='BULLISH' else 'BULLISH'
        c=r.get('delivery_continuity') or {};label=c.get('label','PENDING')
        if label not in ('SUSTAINED_IMPROVEMENT','NEW_RECOVERY') or c.get('checked_days')!=5 or (c.get('above_baseline_days') or 0)<3:continue
        score=(4 if label=='SUSTAINED_IMPROVEMENT' else 2)+sum([r.get('daily')==side,r.get('weekly')==side,r.get('obv')==expected_obv,r.get('divergence') in ('NONE','NO_DIVERGENCE')])
        sign=1 if side=='BULLISH' else -1
        extended=sign*(finite(r.get('distance_sma20_pct')) or 0)>10 or sign*(finite((r.get('price_returns') or {}).get('5')) or 0)>15
        why=f"{label.replace('_',' ').title()}; quantity above baseline {c['above_baseline_days']}/5 days; {evidence['directional_consistency']:.1f}% {side.lower()} consistency; median {r['median_return']:+.1f}%"
        pending=[]
        if extended:pending.append('Extended: watch pullback / consolidation')
        for key in ('daily','weekly'):
            if r.get(key)!=side:pending.append(key.title()+' '+str(r.get(key) or 'Pending'))
        if r.get('obv')!=expected_obv:pending.append('OBV '+str(r.get('obv') or 'Pending'))
        if r.get('divergence')==opposite:pending.append(opposite.title()+' divergence')
        if not pending:pending=['Review chart breakout, sector and risk']
        candidates.append({**r,**evidence,'focus_reason':why,'focus_next':'; '.join(pending),'extended':extended,'focus_score':score})
    candidates.sort(key=lambda r:(r['extended'],-r['focus_score'],-r['directional_consistency'],-abs(r['median_return']),-r['years'],r['symbol']))
    selected=[];sectors=Counter()
    for r in candidates:
        if sectors[r['sector']]>=2:continue
        selected.append(r);sectors[r['sector']]+=1
        if len(selected)==limit:break
    return {'evaluated':len(rows),'qualified':len(candidates),'rows':selected,'rule':'5Y+, >=70% directional frequency, agreeing mean/median and bullish or bearish side, sustained improvement or new recovery, quantity above baseline >=3/5 fully checked days. Max two per sector. Extension flag: >10% above SMA20 or >15% five-session rise; descriptive thresholds, not entry signals.'}


def build_plan(db,target,as_of):
    from app.services.delivery_shortlist import get_delivery_shortlist
    from app.engines.research.delivery_snapshot import _trend
    from app.engines.research.seasonality import _load_gcd_context
    from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
    if not build_nse_capital_market_calendar(as_of.year).session_for(as_of):raise ValueError('Unverified completed NSE session')
    shortlist=get_delivery_shortlist(db,refresh=True,now=datetime.combine(as_of,time(21),INDIA_TIME))
    if shortlist.get('as_of')!=str(as_of) or shortlist.get('status')!='READY':raise ValueError('Same-session completed price and participation data pending')
    months=[(target.month-1+i)%12+1 for i in range(3)]
    history=[dict(r) for r in db.execute(text('''SELECT symbol,month,COUNT(ret_pct)::int years,
        COUNT(*) FILTER (WHERE ret_pct>0)::int positive_years,COUNT(*) FILTER (WHERE ret_pct<0)::int negative_years,COUNT(*) FILTER (WHERE ret_pct=0)::int flat_years,
        AVG(ret_pct) avg_return,PERCENTILE_CONT(0.5) WITHIN GROUP(ORDER BY ret_pct) median_return,
        100.0*AVG(CASE WHEN ret_pct>0 THEN 1 ELSE 0 END) win_rate,MIN(ret_pct) worst_return,MAX(ret_pct) best_return,
        MAX(make_date(year,month,1)) last_month
        FROM india.monthly_returns WHERE month=ANY(:months) AND ret_pct IS NOT NULL AND ret_pct::text NOT IN ('NaN','Infinity','-Infinity') AND (year,month)<(:year,:current_month)
        GROUP BY symbol,month'''),{'months':months,'year':as_of.year,'current_month':as_of.month}).mappings()]
    historical={(r['symbol'],r['month']):r for r in history};candidates={r['symbol']:r for r in history if r['month']==target.month}
    if not candidates:raise ValueError('Completed target-month seasonality history unavailable')
    identity={r['symbol']:dict(r) for r in db.execute(text('SELECT n.symbol,n.upstox_instrument_key key,s.industry FROM india.nse_symbols n LEFT JOIN india.sectors s USING(symbol)')).mappings()}
    facts={r['symbol']:dict(r) for r in shortlist['rows']};included=[];excluded=[]
    # Same prior regular-session turnover formula, retaining precision for the gate.
    from app.domains.technical_screener.delivery import regular_delivery_dates
    prior_dates=list(regular_delivery_dates(as_of)[-20:])
    precise={r['symbol']:float(r['turnover']) for r in db.execute(text('SELECT symbol,AVG(close*volume)/10000000 turnover FROM india.prices WHERE date=ANY(:days) AND close>0 AND volume>=0 GROUP BY symbol HAVING COUNT(*)=20'),{'days':prior_dates}).mappings()}
    for symbol,fact in facts.items():fact['average_turnover_cr']=precise.get(symbol)
    for symbol,season in sorted(candidates.items()):
        fact=facts.get(symbol,{})
        reason=equity_gate(identity.get(symbol),fact,as_of)
        if reason!='ELIGIBLE':excluded.append({'symbol':symbol,'reason':reason});continue
        row={k:finite(season[k]) for k in ('avg_return','median_return','win_rate','worst_return','best_return')}
        row.update(positive_years=season['positive_years'],negative_years=season['negative_years'],flat_years=season['flat_years'],symbol=symbol,years=season['years'],sector=fact.get('sector') or 'Unclassified',industry=(identity.get(symbol) or {}).get('industry') or 'Pending',price=fact.get('close'),price_as_of=str(as_of),turnover_cr=fact['average_turnover_cr'],daily=normalized_trend(fact.get('daily_structure')),weekly=normalized_trend(fact.get('weekly_trend')),weekly_as_of=fact.get('weekly_as_of'),obv=fact.get('obv_trend') or 'PENDING',divergence=fact.get('divergence') or 'PENDING',quantity_ratio=fact.get('quantity_ratio'),volume_ratio=fact.get('volume_ratio'),delivery_as_of=fact.get('as_of'))
        windows=fact.get('windows') or {};five=windows.get('5') or {};twenty=windows.get('20') or {};f=finite(five.get('weighted_pct'));t=finite(twenty.get('weighted_pct'))
        row.update(delivery_5d=f,delivery_20d=t,delivery_trend=_trend(f/t if f is not None and t is not None and t>0 else None,minimum_observations=20 if twenty.get('status')=='READY' else 0))
        row.update(delivery_windows={str(n):windows.get(str(n),{}) for n in (5,10,15,20)},delivery_continuity=fact.get('continuity') or {},price_returns=fact.get('price_returns') or {},sma20=fact.get('sma20'),sma50=fact.get('sma50'))
        row['distance_sma20_pct']=(row['price']/row['sma20']-1)*100 if row['price'] is not None and row['sma20'] and row['sma20']>0 else None
        row['continuity']=[{**{k:finite((historical.get((symbol,m)) or {}).get(k)) for k in ('avg_return','median_return','win_rate')},'month':m,'target_year':target.year+(target.month-1+months.index(m))//12,'years':(historical.get((symbol,m)) or {}).get('years',0),**{k:(historical.get((symbol,m)) or {}).get(k) for k in ('positive_years','negative_years','flat_years')}} for m in months]
        row['three_month_positive']=all(v['years']>0 and v['avg_return'] is not None and v['avg_return']>0 and v['median_return'] is not None and v['median_return']>0 for v in row['continuity'])
        included.append(row)
    fo_day=db.execute(text('SELECT MAX(date) FROM india.fo_oi WHERE date<=:day'),{'day':as_of}).scalar()
    fo=set(db.execute(text('SELECT DISTINCT symbol FROM india.fo_oi WHERE date=:day'),{'day':fo_day}).scalars()) if fo_day else set()
    gcd=_load_gcd_context([r['symbol'] for r in included]) if included else {}
    for r in included:
        r.update(fno_eligible=r['symbol'] in fo if fo_day==as_of else None,fno_reference=r['symbol'] in fo if fo_day else None,fno_as_of=str(fo_day) if fo_day else None)
        context=gcd.get(r['symbol'],{})
        if str(context.get('data_as_of') or '')>str(as_of):context={}
        from app.services.telegram_research_workflow import cycle_start
        reference=date.fromisoformat(context['data_as_of']) if context.get('data_as_of') else as_of
        resolved=cycle_start(context,reference) if context else None
        if resolved:context={**context,'calendar_anchor':context.get('start_date'),'start_date':str(resolved)}
        r['gcd']=context;r['gcd_overlap']=bool(context.get('start_date') and str(context['start_date'])[:7]==str(target)[:7])
    included=[{**classify(r),**reading_state(r)} for r in included]
    rank={'PRIORITY':0,'PREPARE':1,'WEAK_SEASON':2,'REFERENCE':3}
    included.sort(key=lambda r:(r['sector'],rank[r['category']],-(r.get('win_rate') or 0),-(r.get('median_return') or 0),r['symbol']))
    sectors=[]
    for sector in sorted({r['sector'] for r in included}):
        members=[r for r in included if r['sector']==sector]
        sectors.append({'sector':sector,'eligible':len(members),'positive':sum(r['median_return'] is not None and r['median_return']>0 for r in members),'negative':sum(r['median_return'] is not None and r['median_return']<0 for r in members),'flat':sum(r['median_return']==0 for r in members),'consistent':sum(r['consistent'] for r in members),'strong_bullish':sum(r['seasonal_side']=='BULLISH' and r['seasonal_strength']=='STRONG' for r in members),'strong_bearish':sum(r['seasonal_side']=='BEARISH' and r['seasonal_strength']=='STRONG' for r in members),'priority':sum(r['category']=='PRIORITY' for r in members)})
    latest=db.execute(text('SELECT MAX(make_date(year,month,1)) FROM india.monthly_returns WHERE ret_pct IS NOT NULL AND (year,month)<(:year,:month)'),{'year':as_of.year,'month':as_of.month}).scalar()
    result={'version':VERSION,'target':str(target),'as_of':str(as_of),'history_through':str(latest.replace(day=monthrange(latest.year,latest.month)[1])) if latest else None,'rules':{'minimum_average_turnover_cr':MIN_TURNOVER_CR,'turnover_window':'20 prior regular NSE sessions, excluding signal session','universe':'Confirmed NSE equity ISIN INE, dated EQ settlement only; funds/ETFs and T2T excluded. Unknown instrument classification remains excluded/pending.','consistency':'Strong: >=5 years, >=70% actual same-direction months, agreeing mean and median. Positive, negative and flat observations counted separately; technicals never change seasonal side.','return_scope':'Historical monthly close-to-close returns. Best is a single best historical month, not an intramonth high or expected return.'},'counts':{'seasonal_universe':len(candidates),'eligible':len(included),'excluded':len(excluded),'excluded_by_reason':dict(Counter(r['reason'] for r in excluded)),'categories':dict(Counter(r['category'] for r in included)),'limited_history':sum(r['limited_history'] for r in included)},'rows':included,'sectors':sectors,'excluded_audit':excluded,'highlights':highlights(included)}
    chosen={}
    for group in image_shortlists(included).values():
        for r in group['rows']:chosen[r['symbol']]={'symbol':r['symbol'],'seasonal_side':r['seasonal_side'],'selection':'SEASONAL_LEADER','historical_consistency':r['directional_consistency'],'historical_median':r['median_return'],'historical_average':r['avg_return'],'historical_years':r['years']}
    for r in focus_picks(included)['rows']:chosen[r['symbol']]={'symbol':r['symbol'],'seasonal_side':r['seasonal_side'],'selection':'FOCUS','historical_consistency':r['directional_consistency'],'historical_median':r['median_return'],'historical_average':r['avg_return'],'historical_years':r['years']}
    result['tracking_universe']=list(chosen.values())
    return result

def due_plans(run_day):
    """Calendar-day delivery windows, including weekends; each phase is deduped."""
    from datetime import timedelta
    first=run_day.replace(day=1)
    next_month=(first.replace(day=28)+timedelta(days=4)).replace(day=1)
    slots=[]
    if 1<=run_day.day<=7:slots.append({'target':first,'phase':'start','due':first})
    early=next_month-timedelta(days=10)
    if early<=run_day<next_month:slots.append({'target':next_month,'phase':'early','due':early})
    return slots


def stored_plan(db,target,as_of,phase="early"):
    from app.db.models.market_report import MarketReport
    from sqlalchemy.dialects.postgresql import insert
    from uuid import uuid4
    if phase not in ('early','start'):raise ValueError('Unknown monthly report phase')
    kind='SEASONALITY_MINT_V4_'+phase.upper()
    existing=db.scalar(select(MarketReport).where(MarketReport.report_kind==kind,MarketReport.market_date==target))
    if existing:return existing.payload
    payload=build_plan(db,target,as_of)
    payload['report_phase']=phase
    db.execute(insert(MarketReport).values(report_id=str(uuid4()),report_kind=kind,market_date=target,status='COMPLETED',payload=payload).on_conflict_do_nothing(constraint='uq_market_report_kind_date'));db.commit()
    return db.scalar(select(MarketReport).where(MarketReport.report_kind==kind,MarketReport.market_date==target)).payload
