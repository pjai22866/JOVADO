"""Preview-only session projection. Scheduled briefs retain their approved view."""
from copy import deepcopy
from datetime import datetime, time
from app.services.market_data_freshness import INDIA_TIME
from app.services.home_market_sources import number
from app.services.home_live_projection import aligned


def fresh(value, now, seconds=300):
    try:
        stamp=datetime.fromisoformat(value)
        return stamp.astimezone(INDIA_TIME).date()==now.astimezone(INDIA_TIME).date() and 0<=(now-stamp).total_seconds()<=seconds
    except (TypeError, ValueError):
        return False


def prime_preview_feeds(now):
    from app.services.home_breadth import session_state, breadth_snapshot
    if session_state(now)[1]:
        from app.services.home_options import options_snapshot
        from app.services.home_fno_live import fno_live_snapshot
        breadth_snapshot(); options_snapshot(); fno_live_snapshot()


def project_preview(base, live, options, fno, now, *, opened, completed=None):
    result=deepcopy(base)
    day=now.astimezone(INDIA_TIME).date().isoformat()
    result.update(preview_revision='intraday-v1',view_mode='INTRADAY' if opened else 'PREMARKET' if now.astimezone(INDIA_TIME).time()<time(9,15) else 'COMPLETED')
    result['completed_indices']=deepcopy(base['indices'])
    liquid=set(base.get('_liquid_symbols',[]))
    if opened:
        current=bool(live.get('usable') and live.get('session_date')==day and fresh(live.get('checked_at') or live.get('as_of'),now,75))
        indices={r['name']:r for r in live.get('indices',[]) if current and r.get('status')=='SNAPSHOT' and fresh(r.get('as_of'),now)}
        benchmark=indices.get('Nifty 50',{})
        stocks=[r for r in live.get('stocks',[]) if current and r['symbol'] in liquid and number(r.get('price')) is not None and r['price']>=20 and r.get('vs_nifty_pp') is not None and fresh(r.get('as_of'),now) and aligned(r,benchmark)]
        sectors=[{'name':r['index_name'],'change_pct':r['change_pct'],'rs_vs_nifty':r['relative_move_pct']} for r in live.get('sectors',{}).get('all',[]) if current and fresh(r.get('as_of'),now) and aligned(r,benchmark)]
        result['cash_breadth']={k:live.get(k) for k in ('advances','declines','unchanged','covered','universe')} if current else {}
        result['view_reason']=None if current else live.get('reason') or 'Waiting for fresh current-session quotes; prior closes are not used as live data.'
        result['mood']='Waiting for live data'
        result['guidance']=result['view_reason'] or 'Current-session snapshots; not synchronised exchange ticks.'
        if benchmark:
            change=benchmark.get('change_pct');a,d=result['cash_breadth'].get('advances'),result['cash_breadth'].get('declines')
            if a is not None and d is not None and a+d>0:
                result['mood']='Broad strength' if change>0 and a>d else 'Broad weakness' if change<0 and d>a else 'Mixed'
                result['guidance']=f'Nifty {change:+.2f}%; {a} advancing / {d} declining. Current quotes.'
            else:result['mood']='Index view only';result['guidance']='Current Nifty quote available; stock breadth pending.'
        valid_options=bool(options.get('usable') and options.get('session_date')==day and fresh(options.get('checked_at'),now,90))
        option_rows=[r for r in options.get('rows',[]) if valid_options and r.get('status')=='SNAPSHOT' and r.get('name')=='Nifty 50' and fresh(r.get('observed_at'),now,90)]
        result['options']={r['name']:r for r in option_rows}
        result['options_reason']=None if option_rows else options.get('reason') or 'Live Nifty option chain pending; refresh again after connection is ready.'
        result['options_label']=('OI '+datetime.fromisoformat(option_rows[0]['observed_at']).astimezone(INDIA_TIME).strftime('%H:%M')+' · exp '+option_rows[0]['expiry']) if option_rows else 'Live Nifty chain pending'
        valid_fno=bool(fno.get('usable') and fno.get('session_date')==day and fresh(fno.get('checked_at'),now,75))
        futures=[r for r in fno.get('rows',[]) if valid_fno and r.get('classification_verified') and fresh(r.get('quote_as_of') or r.get('as_of'),now) and number(r.get('oi_change_pct')) is not None and r.get('group') not in ('MIXED','UNAVAILABLE')]
        result['fno_reason']=None if futures else fno.get('reason') or ('No material verified positioning match.' if valid_fno else 'Current F&O quotes or same-contract reference pending.')
    else:
        indices=deepcopy(base['indices']);benchmark=indices.get('Nifty 50',{})
        b=benchmark.get('change_pct')
        sectors=[{'name':n,'change_pct':r['change_pct'],'rs_vs_nifty':round(r['change_pct']-b,3)} for n,r in indices.items() if r.get('category')=='Sector' and b is not None and r.get('change_pct') is not None]
        stocks=[{**r,'vs_nifty_pp':round(r['change_pct']-b,3),'relative_volume':None,'above_vwap':None,'sector_indices':[]} for r in (completed or {}).get('stocks',[]) if r['symbol'] in liquid and b is not None and r.get('change_pct') is not None and (r.get('price') or r.get('close') or 0)>=20]
        result.update(mood='Previous session',guidance=f'Completed close {base["as_of"]}; today’s intraday view starts after market opens.',view_reason=None)
        references=[r for r in base.get('_reference_options',[]) if r.get('name')=='Nifty 50' and r.get('available') and str(r.get('as_of'))<=str(base['as_of'])]
        result['options']={r['name']:r for r in references}
        result['options_label']='OI close · '+str(references[0]['as_of']) if references else 'Completed option chain pending'
        result['options_reason']=None if references else 'Dated NSE option archive pending; no live chain before the session.'
        futures=base.get('_reference_futures',base.get('futures',[]))
        result['fno_reason']=None if futures else 'Completed same-contract F&O archive pending.'
    futures=deepcopy(futures)
    for r in futures:
        try:r['rollover_window']=(datetime.fromisoformat(str(r['expiry'])).date()-now.astimezone(INDIA_TIME).date()).days<=7
        except (KeyError,ValueError):pass
    result.update(indices=indices,futures=futures)
    sectors.sort(key=lambda r:r['rs_vs_nifty'],reverse=True)
    result['strong_sectors']=[r for r in sectors if r['rs_vs_nifty']>0][:3]
    result['weak_sectors']=[r for r in reversed(sectors) if r['rs_vs_nifty']<0][:3]
    result['ahead']=sum(r['change_pct']>benchmark.get('change_pct',float('inf')) for r in indices.values() if r.get('change_pct') is not None) if benchmark else None
    result['behind']=sum(r['change_pct']<benchmark.get('change_pct',float('-inf')) for r in indices.values() if r.get('change_pct') is not None) if benchmark else None
    result['index_coverage']=max(0,len(indices)-bool(benchmark))
    result['stocks']=sorted([{**r,'rs_vs_nifty':r['vs_nifty_pp'],'sector_rs':r.get('sector_indices',[])} for r in stocks],key=lambda r:r['rs_vs_nifty'],reverse=True)
    delivery={r['symbol']:r['delivery_quantity_ratio'] for r in base.get('_delivery_rows',[]) if r.get('delivery_quantity_ratio') is not None}
    result['double']=sorted([{**r,'delivery_quantity_ratio':delivery[r['symbol']]} for r in futures if r.get('group') in ('LONG_BUILDUP','SHORT_BUILDUP') and delivery.get(r['symbol'],0)>=1.5],key=lambda r:-r['delivery_quantity_ratio'])[:3]
    return result


def project_preview_data(db,base,now):
    # Morning planning never turns into a live image just because Refresh is used after open.
    from app.services.home_overview import read_overview
    from app.services.planning_strength import load_planning_strength
    result=project_preview(base,{}, {}, {},now,opened=False,completed=read_overview(db).get('closing',{}))
    result.update(view_mode='PLANNING',preview_revision='planning-v2',_approved_planning=True,_planning=load_planning_strength(db,base['as_of']),generated_at=datetime.now(INDIA_TIME))
    return result
