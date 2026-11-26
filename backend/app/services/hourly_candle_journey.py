"""Completed 15m -> hourly -> developing daily evidence and chart presentation."""
from datetime import datetime,timedelta
from math import isfinite
from urllib.parse import quote
from app.services.hourly_pulse_compact import Canvas,L,PANEL,LINE,GREEN,RED,ACCENT,TEXT,MUTED,oi_read
from app.services.hourly_pulse import IST,OPTION_INDICES,_bar_for,_combine_bars,_safe_call,INTRADAY_CANDLE_URL,_parse_candles


def evidence(rows,windows,official_hours):
    quarters=[];hours=[]
    for stamp in windows:
        parts=[]
        for j in range(4):
            at=stamp+j*timedelta(minutes=15);bar=_bar_for(rows,at)
            quarters.append({'start':at.isoformat(),'bar':bar});parts.append(bar)
        combined=_combine_bars(parts);official=official_hours.get(stamp)
        matched=bool(combined and official and all(abs(combined[k]-official[k])<=.011 for k in ('open','high','low','close')))
        hours.append({'start':stamp.isoformat(),'bar':combined,'hour_match':matched,
                      'status':'MATCHED' if matched else 'DIFFERENT' if combined and official else 'PENDING'})
    daily=_combine_bars([r['bar'] for r in hours])
    return {'quarters':quarters,'hours':hours,'developing_day':daily,
            'status':'MATCHED' if hours and all(r['hour_match'] for r in hours) else 'PARTIAL_OR_UNVERIFIED'}


def fetch(client,key,windows,hours):
    url=INTRADAY_CANDLE_URL.format(instrument_key=quote(key,safe=''),unit='minutes',interval='15')
    rows=_safe_call(lambda:_parse_candles(client.get(url))) or []
    return evidence(rows,windows,hours)


def hour_story(row,previous=None):
    bar=row.get('bar')
    if not bar:return 'Candle pending'
    direction='Rose' if bar['close']>bar['open'] else 'Fell' if bar['close']<bar['open'] else 'Flat'
    if previous and previous.get('bar'):
        old=previous['bar']
        structure='higher high / higher low' if bar['high']>old['high'] and bar['low']>old['low'] else 'lower high / lower low' if bar['high']<old['high'] and bar['low']<old['low'] else 'mixed range'
        direction+='; '+structure
    else:direction+=' from hour open'
    if row.get('status')!='MATCHED':direction+=' • 1H check pending' if row.get('status')=='PENDING' else ' • differs from 1H feed'
    return direction


def chart_levels(chain):
    """Watch concentrations on the correct side of spot, plus validated max pain."""
    from app.services.hourly_pulse_insights import chain_totals
    metrics=chain_totals(chain)
    spot=(chain or {}).get('spot')
    if not metrics or not isinstance(spot,(int,float)) or not isfinite(spot):
        return {'S':None,'R':None,'MP':None}
    rows=[(float(k),v[0],v[1]) for k,v in chain['strikes'].items()]
    below=[r for r in rows if r[0]<spot and r[2]>0]
    above=[r for r in rows if r[0]>spot and r[1]>0]
    return {'S':max(below,key=lambda r:(r[2],r[0]))[0] if below else None,
            'R':max(above,key=lambda r:(r[1],-r[0]))[0] if above else None,
            'MP':metrics.get('max_pain')}


def draw_panel(p,x,y,w,h,name,journey,chain,pair,report):
    from app.services.hourly_index_summary import index_summary
    summary=index_summary(report,name)
    outcome=next((r.removeprefix('Outcome: ') for r in summary if r.startswith('Outcome:')),'OI outcome pending')
    p.box(x,y,w,h)
    p.text(x+18,y+13,name,23,TEXT,True)
    p.text(x+220,y+16,outcome,19,ACCENT,True,width=w-240)
    levels=chart_levels(chain)
    quarters=journey.get('quarters') or [];hours=journey.get('hours') or []
    allbars=[r['bar'] for r in quarters if r.get('bar')]
    if not allbars:
        p.text(x+20,y+80,'15-minute candles unavailable • no synthetic candles drawn',24,MUTED,width=w-40)
        for j,line in enumerate(summary):p.text(x+20,y+140+j*33,line,20,TEXT,width=w-40)
        p.text(x+20,y+315,' • '.join(label+' '+(f'{value:,.0f}' if value is not None else 'Pending') for label,value in levels.items()),23,ACCENT,True,width=w-40)
        return
    # Same price range across all three timeframes; distant OI lines are explicitly off-chart.
    lo=min(b['low'] for b in allbars);hi=max(b['high'] for b in allbars);pad=max((hi-lo)*.18,.01);lo-=pad;hi+=pad
    def plot(xx,yy,ww,hh,entries,label_hour=False,labels=True):
        Y=lambda v:yy+hh-(v-lo)/(hi-lo)*hh
        if not entries:return
        step=ww/len(entries)
        if not label_hour and len(entries)>4:
            p.draw.rectangle((xx+(len(entries)-4)*step,yy,xx+ww,yy+hh),fill='#E9DDC3')
        for i,r in enumerate(entries):
            bx=xx+(i+.5)*step;bar=r.get('bar')
            if not bar:
                p.text(bx,yy+hh/2,'?',19,MUTED,anchor='mt');continue
            col=GREEN if bar['close']>=bar['open'] else RED;bw=min(30,step*.45)
            p.draw.line((bx,Y(bar['high']),bx,Y(bar['low'])),fill=col,width=2)
            p.draw.rectangle((bx-bw/2,min(Y(bar['open']),Y(bar['close'])),bx+bw/2,max(Y(bar['open']),Y(bar['close']))+1),fill=col)
            stamp=datetime.fromisoformat(r['start']);end=stamp+timedelta(hours=1) if label_hour else stamp+timedelta(minutes=15)
            if labels and (label_hour or len(entries)<=12 or (i+1)%4==0):p.text(bx,yy+hh+7,end.strftime('%H:%M'),14,MUTED,anchor='mt')
            if not label_hour and (i+1)%4==0 and i<len(entries)-1:p.draw.line((xx+(i+1)*step,yy,xx+(i+1)*step,yy+hh),fill=LINE)
        # All watch values remain visible even when outside the candle scale.
        grouped={}
        for label,value in levels.items():
            if value is not None:grouped.setdefault(value,[]).append(label)
        above=[];below=[];last_label=None
        for value,names in sorted(grouped.items()):
            col=GREEN if names==['S'] else RED if names==['R'] else ACCENT
            label='/'.join(names)+' '+f'{value:,.0f}'
            if value>hi:above.append(label);continue
            if value<lo:below.append(label);continue
            at=Y(value)
            for dx in range(int(xx),int(xx+ww),15):p.draw.line((dx,at,min(dx+8,xx+ww),at),fill=col)
            label_y=max(yy,min(yy+hh-15,at-18))
            if last_label is not None and abs(label_y-last_label)<17:label_y=max(yy,label_y-18)
            p.text(xx+ww,label_y,label,15,col,True,anchor='rt',width=ww)
            last_label=label_y
        if above:p.text(xx+ww,yy,' / '.join(above)+' ↑ off-chart',14,ACCENT,True,anchor='rt',width=ww)
        if below:p.text(xx+ww,yy+hh-16,' / '.join(below)+' ↓ off-chart',14,ACCENT,True,anchor='rt',width=ww)

    cw=w-238
    p.text(x+20,y+54,'15m • every completed candle since 09:15',20,ACCENT,True)
    plot(x+25,y+86,cw-35,150,quarters)
    p.text(x+20,y+277,'1H • four 15m candles combined • shared price range',19,ACCENT,True)
    plot(x+25,y+310,cw-35,85,hours,True)
    dx=x+w-214;p.box(dx,y+54,194,397,'DAY SO FAR')
    day=journey.get('developing_day')
    if day:
        plot(dx+25,y+100,144,220,[{'bar':day,'start':quarters[0]['start']}],True,False)
        p.text(dx+12,y+362,'Developing / not final',16,ACCENT,True)
        p.text(dx+12,y+392,'O '+f"{day['open']:,.0f}"+' / C '+f"{day['close']:,.0f}",15,MUTED)
        p.text(dx+12,y+420,'H '+f"{day['high']:,.0f}"+' / L '+f"{day['low']:,.0f}",15,MUTED)
    else:p.text(dx+15,y+150,'Daily view pending',18,MUTED)
    # C-style individual hourly summary, retained in layout A.
    p.text(x+20,y+430,'HOUR-BY-HOUR STORY',18,ACCENT,True)
    # One horizontal story row, including all six regular full hours.
    step=(w-40)/max(1,len(hours))
    for i,row in enumerate(hours):
        xx=x+20+i*step;yy=y+459
        at=datetime.fromisoformat(row['start']);bar=row.get('bar')
        p.text(xx,yy,at.strftime('%H:%M')+'–'+(at+timedelta(hours=1)).strftime('%H:%M'),16,ACCENT,True)
        if not bar:
            p.text(xx,yy+35,'Candle pending',17,MUTED,width=step-12)
            continue
        col=GREEN if bar['close']>=bar['open'] else RED
        # Miniature is the actual hourly OHLC, on the same session range as the charts.
        Y=lambda v:yy+78-(v-lo)/(hi-lo)*51
        bx=xx+13
        p.draw.line((bx,Y(bar['high']),bx,Y(bar['low'])),fill=col,width=2)
        p.draw.rectangle((bx-8,min(Y(bar['open']),Y(bar['close'])),bx+8,max(Y(bar['open']),Y(bar['close']))+1),fill=col)
        p.text(xx+34,yy+25,('Rise' if bar['close']>bar['open'] else 'Decline' if bar['close']<bar['open'] else 'Flat'),18,col,True)
        p.text(xx+34,yy+48,f"{bar['close']-bar['open']:+,.2f} pts",20,col,True)
        previous=hours[i-1].get('bar') if i else None
        structure=('Higher high + low' if bar['high']>previous['high'] and bar['low']>previous['low'] else 'Lower high + low' if bar['high']<previous['high'] and bar['low']<previous['low'] else 'Mixed range') if previous else 'First hour'
        p.text(xx+34,yy+74,structure if row.get('status')=='MATCHED' else '1H check '+row.get('status','pending'),14,MUTED,width=step-42)
    # Compact last-hour comparison sits alongside the candles instead of another long OI card.
    for j,line in enumerate(r for r in summary if not r.startswith('Outcome:')):
        p.text(x+20,y+558+j*22,line,18,TEXT,width=w-40)
    spot=chain.get('spot')
    level_text=[]
    for label,value in levels.items():
        distance=f' ({value-spot:+,.0f} pts)' if value is not None and isinstance(spot,(int,float)) else ''
        level_text.append({'S':'Support watch','R':'Resistance watch','MP':'Max Pain'}[label]+' '+(f'{value:,.0f}' if value is not None else 'Pending')+distance)
    p.text(x+20,y+624,' • '.join(level_text),18,ACCENT,True,width=w-40)
    p.text(x+20,y+h-22,'OI at '+(datetime.fromisoformat(chain['observed_at']).astimezone(IST).strftime('%H:%M:%S IST') if chain.get('observed_at') else 'Pending')+' • Current snapshot, not a historical OI path.',16,MUTED,width=w-40)



def render(report,boundary):
    start=datetime.fromisoformat(report['window_open']).astimezone(IST)
    p=Canvas(3,'Candle journey • 15m / 1H / developing Daily',boundary,start)
    for i,name in enumerate(OPTION_INDICES):
        draw_panel(p,L,175+i*680,1424,665,name,(report.get('index',{}).get(name) or {}).get('candle_journey') or {},
                   report.get('options_latest',{}).get(name) or {},report.get('option_hour',{}).get(name),report)
    return p.finish()
