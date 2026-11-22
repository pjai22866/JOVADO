"""Dated delivery continuity evidence; descriptive rules, not inferred ownership."""
from app.domains.delivery_settlement import delivery_regime
from app.domains.technical_screener.delivery import _deliverable_quantity, _volume, weighted_delivery_average, regular_delivery_dates


def summarize(rows, dates):
    quantities=[_deliverable_quantity(r)[0] for r in rows]
    valid=len(rows)==len(dates) and bool(rows) and all(r is not None and delivery_regime(r)=='NORMAL' and q is not None and _volume(r) is not None for r,q in zip(rows,quantities))
    return {'start':str(dates[0]) if dates else None,'end':str(dates[-1]) if dates else None,
            'sessions':len(dates),'available':sum(q is not None for q in quantities),
            'weighted_pct':float(weighted_delivery_average(rows,len(rows))) if valid else None,
            'average_quantity':float(sum(quantities)/len(rows)) if valid else None,
            'average_volume':float(sum(_volume(r) for r in rows)/len(rows)) if valid else None,
            'estimated_sessions':sum(q is not None and not _deliverable_quantity(r)[1] for r,q in zip(rows,quantities)),
            'status':'READY' if valid else 'PENDING'}


def continuity(history,target,price_dates):
    by_date={r.date:r for r in history}
    dates=[*regular_delivery_dates(target),target]
    windows={str(n):summarize([by_date.get(d) for d in dates[-n:]],dates[-n:]) for n in (5,10,15,20)}
    blocks=[summarize([by_date.get(d) for d in dates[-20:][i:i+5]],dates[-20:][i:i+5]) for i in (0,5,10,15)]
    above=0; checked=0; ratios=[]
    for i in range(len(dates)-5,len(dates)):
        scope=dates[i-20:i+1]
        summary=summarize([by_date.get(d) for d in scope],scope)
        if len(scope)==21 and summary['status']=='READY':
            q=_deliverable_quantity(by_date[dates[i]])[0]
            avg=sum(_deliverable_quantity(by_date[d])[0] for d in scope[:-1])/20
            if avg>0:
                checked+=1;above+=q>avg;ratios.append(float(q/avg))
    five=[_deliverable_quantity(by_date.get(d))[0] for d in dates[-5:]]
    largest=float(max(five)/sum(five)*100) if len(five)==5 and all(q is not None for q in five) and sum(five)>0 else None
    label='PENDING'; short='Pending'; long='Pending'
    if all(b['status']=='READY' for b in blocks):
        q=[b['average_quantity'] for b in blocks];p=[b['weighted_pct'] for b in blocks]
        short='IMPROVING' if q[-1]>q[-2] else 'WEAKENING' if q[-1]<q[-2] else 'STABLE'
        long='IMPROVING' if q[-1]>q[0] else 'WEAKENING' if q[-1]<q[0] else 'STABLE'
        if largest is not None and largest>=50 and q[-1]>q[-2]:label='SINGLE_DAY_SPIKE'
        elif q[0]<q[1]<q[2]<q[3] and p[-1]>=p[0]:label='SUSTAINED_IMPROVEMENT'
        elif short=='IMPROVING':label='NEW_RECOVERY'
        elif short=='WEAKENING' and long=='IMPROVING':label='FADING_STRENGTH'
        elif q[0]>q[1]>q[2]>q[3]:label='PERSISTENT_WEAKNESS'
        else:label='MIXED'
    returns={}
    for n in (1,5,10,15,20):
        ds=price_dates[-n-1:];rs=[by_date.get(d) for d in ds]
        returns[str(n)]=(float(rs[-1].close)/float(rs[0].close)-1)*100 if len(rs)==n+1 and all(r is not None and r.close is not None and r.close>0 for r in rs) else None
    prior_volume=summarize([by_date.get(d) for d in dates[-25:-5]],dates[-25:-5])
    volume_ratio=windows['5']['average_volume']/prior_volume['average_volume'] if prior_volume['average_volume'] and windows['5']['average_volume'] is not None else None
    chart=[]
    for i in range(max(0,len(dates)-5),len(dates)):
        row={'date':str(dates[i])}
        for n in (5,10,15,20):
            scope=dates[max(0,i-n+1):i+1]
            row[str(n)]=summarize([by_date.get(d) for d in scope],scope)['weighted_pct'] if len(scope)==n else None
        chart.append(row)
    return {'windows':windows,'blocks':blocks,'price_returns':returns,'delivery_chart':chart,
            'continuity':{'label':label,'short_trend':short,'long_trend':long,'above_baseline_days':int(above),'checked_days':checked,'required_days':5,'largest_day_share_pct':largest,
                          'recent_volume_ratio':volume_ratio,'note':'Descriptive continuity: four disjoint 5-session quantity blocks; weighted % confirms share. Spike means one day contributes at least 50% of latest 5D quantity. No buyer identity is inferred.'}}


def review_category(row):
    status=row['data_status']
    if status!='READY':return {'PENDING':'PENDING','STALE':'STALE','NOT_APPLICABLE':'NOT_APPLICABLE'}.get(status,'PENDING')
    c=row['continuity']
    if c['label']=='PENDING':return 'PENDING'
    bullish=(row.get('daily_structure')=='BULLISH' if 'daily_structure' in row else row.get('close') is not None and row.get('sma20') is not None and row.get('sma50') is not None and row['close']>row['sma20']>row['sma50']) and row.get('obv_trend')=='RISING' and row.get('divergence')!='BEARISH'
    bearish=(row.get('daily_structure')=='BEARISH' if 'daily_structure' in row else row.get('close') is not None and row.get('sma20') is not None and row.get('sma50') is not None and row['close']<row['sma20']<row['sma50']) and row.get('obv_trend')=='FALLING' and row.get('divergence')!='BULLISH'
    if c['label']=='SUSTAINED_IMPROVEMENT' and bullish:return 'BULLISH'
    if c['label']=='PERSISTENT_WEAKNESS' and bearish:return 'BEARISH'
    if c['label']=='NEW_RECOVERY' or row['category']=='EARLY_WATCH':return 'EARLY_WATCH'
    return 'MIXED'
