"""One-page Nifty-only 5m -> 15m / developing 1H option-buying context."""
from datetime import datetime,timedelta
from io import BytesIO
from PIL import Image,ImageDraw
from app.services.hourly_pulse_compact import Canvas,BG,LINE,TEXT,MUTED,ACCENT,GREEN,RED,BLUE,AMBER,_num,_pct,_oi
from app.services.hourly_candle_journey import chart_levels
from app.services.hourly_pulse_image import _selected_oi_marks
from app.services.hourly_pulse import IST


def outlook(report):
    rows=report['candles']['fifteen'];last=rows[-1].get('bar') if rows else None
    if not last:return 'Latest 15m candle pending'
    direction='rose' if last['close']>last['open'] else 'fell' if last['close']<last['open'] else 'held flat'
    atm={r['side']:r for r in report.get('premiums',[]) if r.get('moneyness')=='ATM'}
    if not atm:return 'Nifty '+direction+' • Option snapshot pending'
    if not any(r.get('premium_pct') is not None for r in atm.values()):return 'Nifty '+direction+' • CE / PE comparison baseline starts here'
    return 'Nifty '+direction+' • ATM CE '+_pct(atm.get('call',{}).get('premium_pct'))+' / PE '+_pct(atm.get('put',{}).get('premium_pct'))+' vs prior snapshot'


def buyer_context(report):
    rows=report['candles']['fifteen'];bar=rows[-1].get('bar') if rows else None
    if not bar:return 'Price candle pending; do not infer a premium setup.'
    side='call' if bar['close']>bar['open'] else 'put' if bar['close']<bar['open'] else None
    row=next((r for r in report.get('premiums',[]) if r.get('moneyness')=='ATM' and r['side']==side),{})
    if not row:return 'No aligned ATM premium comparison yet; first capture establishes the baseline.'
    pct=row.get('premium_pct')
    if pct is None:return 'Same-contract 15m comparison pending; current premiums / Greeks remain visible.'
    leg='CE' if side=='call' else 'PE'
    return 'ATM '+leg+' '+_pct(pct)+(' follows the index move' if pct>0 else 'does not follow the index move')+' • IV change '+_num(row.get('iv_change'))+' points • Review price response at OI levels.'


def render(report):
    boundary=datetime.fromisoformat(report['boundary']).astimezone(IST);opened=datetime.fromisoformat(report['opened']).astimezone(IST)
    p=Canvas.__new__(Canvas);p.image=Image.new('RGB',(1500,1620),BG);p.draw=ImageDraw.Draw(p.image)
    p.text(38,22,'TradON / NIFTY 15m PULSE',26,ACCENT,True);p.text(1462,25,boundary.strftime('%d %b %Y • %H:%M IST'),22,MUTED,anchor='rt')
    p.text(38,66,'15m positioning • OI level shifts',41,TEXT,True)
    p.text(38,120,f'Completed interval {(boundary-timedelta(minutes=15)):%H:%M}–{boundary:%H:%M} • Nifty only • Developing 1H',21,MUTED)
    if report.get('chain_status','').startswith('PREVIEW_ONLY'):p.text(38,145,'PREVIEW • Options are a fresh retrieval, not a historical boundary snapshot; 15m deltas pending.',14,AMBER)
    p.draw.line((38,154,1462,154),fill=LINE)
    p.box(38,168,1424,94);p.text(56,180,'OI CONTINUITY • LAST COMPLETED HOUR → NOW',17,ACCENT,True)
    last=report['candles']['fifteen'][-1].get('bar') if report['candles']['fifteen'] else None
    p.text(1444,180,'15m close '+_num((last or {}).get('close')),18,MUTED,True,anchor='rt')
    p.text(56,210,((report.get('futures_transition') or {}).get('summary') or {}).get('text','Nifty futures positioning baseline building'),29,TEXT,True,width=1388)
    evidence=report['candles'];chain=report.get('chain') or {};pair=report.get('option_change');levels=chart_levels(chain)
    p.box(38,276,1424,412,'NIFTY • full session 5m → 15m / developing 1H')
    entries=evidence['five'];bars=[r['bar'] for r in entries if r.get('bar')]
    lo=min(r['low'] for r in bars) if bars else 0;hi=max(r['high'] for r in bars) if bars else 1;pad=max(.01,(hi-lo)*.16);lo-=pad;hi+=pad
    def plot(x,y,w,h,series,minutes,labels=True):
        if not series:return
        Y=lambda v:y+h-(v-lo)/(hi-lo)*h;step=w/len(series)
        for i,row in enumerate(series):
            xx=x+(i+.5)*step;r=row.get('bar')
            if i>=len(series)-(3 if minutes==5 else 1):p.draw.rectangle((x+i*step,y,x+(i+1)*step,y+h),fill='#E9DDC3')
            if not r:
                p.text(xx,y+h/2,'?',15,MUTED,anchor='mt');continue
            col=GREEN if r['close']>=r['open'] else RED;bw=min(24,step*.5)
            p.draw.line((xx,Y(r['high']),xx,Y(r['low'])),fill=col,width=2)
            p.draw.rectangle((xx-bw/2,min(Y(r['open']),Y(r['close'])),xx+bw/2,max(Y(r['open']),Y(r['close']))+1),fill=col)
            if labels and (len(series)<=15 or (i+1)%(3 if minutes==5 else 2)==0 or i==len(series)-1):
                end=datetime.fromisoformat(row['start'])+timedelta(minutes=minutes)
                p.text(xx,y+h+7,end.strftime('%H:%M'),12,MUTED,anchor='mt')
        for label,v in levels.items():
            if v is not None and lo<=v<=hi:
                at=Y(v);col=GREEN if label=='S' else RED if label=='R' else ACCENT
                for xx in range(int(x),int(x+w),16):p.draw.line((xx,at,min(xx+8,x+w),at),fill=col)
                p.text(x+w,at-17,label+' '+_num(v,0),14,col,True,anchor='rt')
    p.text(56,321,'5m • three candles make one 15m',18,ACCENT,True);plot(60,351,1140,80,entries,5)
    p.text(56,460,'15m • shared price range • latest interval shaded',18,ACCENT,True);plot(60,489,1140,60,evidence['fifteen'],15)
    from app.services.hourly_pulse import _combine_bars
    completed_hours=[]
    for i in range(0,len(evidence['fifteen'])-3,4):
        chunk=evidence['fifteen'][i:i+4]
        completed_hours.append({'start':chunk[0]['start'],'bar':_combine_bars([r['bar'] for r in chunk])})
    p.text(56,577,'1H • all completed hourly candles',16,ACCENT,True)
    if completed_hours:plot(60,601,1140,35,completed_hours,60)
    else:p.text(56,608,'First 1H still developing',17,MUTED)
    p.box(1220,321,222,315,'CLOSING 15m' if report.get('closing_stub') else '1H DEVELOPING' if not evidence['hour_complete'] else '1H COMPLETE')
    hour=evidence.get('hour');n=evidence.get('hour_slots',0)
    p.text(1235,364,f'{n} / 4 quarters',20,ACCENT,True)
    if hour:
        plot(1250,399,160,124,[{'bar':hour,'start':evidence['hour_start']}],60,False)
        p.text(1235,535,datetime.fromisoformat(evidence['hour_start']).strftime('%H:%M')+' start',16,MUTED)
        p.text(1235,561,'O '+_num(hour['open'],0)+' / C '+_num(hour['close'],0),16,MUTED)
        p.text(1235,589,'H '+_num(hour['high'],0)+' / L '+_num(hour['low'],0),16,MUTED)
    else:p.text(1235,416,'Pending candles',19,MUTED)
    prior=report.get('previous_levels') or {};op=evidence.get('opening_range') or {}
    p.text(56,666,'Prior H/L/C '+ '/'.join(_num(prior.get(k),0) for k in ('high','low','close'))+' • Date '+str(prior.get('date','Pending'))+' • Opening range '+_num(op.get('low'),0)+'–'+_num(op.get('high'),0),13,MUTED,width=1388)
    status=evidence['fifteen'][-1]['status'] if evidence['fifteen'] else 'PENDING'
    p.text(1444,671,'5m→15m '+status,12,MUTED,anchor='rt')
    p.box(38,702,1424,163,'OI MAP • snapshot concentrations, not guaranteed levels')
    for i,(lab,key,col) in enumerate((('Nearby support watch','S',GREEN),('Nearby resistance watch','R',RED),('Max Pain','MP',ACCENT))):
        x=56+i*380;p.text(x,746,lab,19,MUTED);p.text(x,773,_num(levels[key],0),29,col,True)
        spot=chain.get('spot')
        if levels[key] is not None and spot is not None:p.text(x+170,783,f'{levels[key]-spot:+,.0f} pts',17,MUTED)
    p.text(1190,746,'PCR',19,MUTED);p.text(1190,777,_num((pair or {}).get('previous',{}).get('pcr'),3)+' → '+_num(chain.get('pcr'),3),21,ACCENT,True)
    if pair:
        call=sum(r['call'] for r in pair['strikes']);put=sum(r['put'] for r in pair['strikes'])
        line='15m Call ΔOI '+_oi(call,True)+' / Put ΔOI '+_oi(put,True)+' • Max Put '+_num(pair['previous'].get('support_strike'),0)+' → '+_num(pair['latest'].get('support_strike'),0)+' • Max Call '+_num(pair['previous'].get('resistance_strike'),0)+' → '+_num(pair['latest'].get('resistance_strike'),0)
    else:line='Previous aligned option snapshot unavailable • 15m OI changes Pending'
    from app.services.oi_watch_levels import shift_line,activity_line
    shifts=report.get('oi_level_shifts') or {}
    p.text(56,815,shift_line(shifts) if shifts else line,17,MUTED,width=1388)
    if shifts:p.text(56,843,activity_line(shifts),15,ACCENT,width=1388)
    tracking=report.get('oi_followthrough') or {};frames=tracking.get('frames') or {}
    p.box(38,871,1424,223,'OI CHANGES • same expiry / identical strike coverage')
    for x,label in ((56,'Window'),(330,'Call ΔOI'),(610,'Put ΔOI'),(925,'PCR previous → now')):p.text(x,918,label,20,MUTED,True)
    for i,m in enumerate((15,60)):
        row=frames.get(str(m));yy=959+i*40
        p.text(56,yy,str(m)+' minutes'+(' rolling' if m==60 else ''),23,TEXT,True)
        p.text(330,yy,_oi(row['call_change'],True) if row else 'Pending',23,ACCENT)
        p.text(610,yy,_oi(row['put_change'],True) if row else 'Pending',23,ACCENT)
        p.text(925,yy,_num(row['previous'].get('pcr'),3)+' → '+_num(row['latest'].get('pcr'),3) if row else 'Baseline / alignment pending',21,MUTED)
    if shifts:
        p.text(56,1048,shift_line(shifts,major=True),19,MUTED,width=1388)
        p.text(56,1075,'Nearby = strongest OI within five nearest strikes on each side • Major = whole returned chain',16,MUTED,width=1388)
    p.box(38,1108,1424,192,'POSITIONING SHIFT • NIFTY FUTURES PRICE + OI',ACCENT)
    positions=report.get('futures_transition') or {};summary=positions.get('summary') or {}
    p.text(56,1153,summary.get('text','Futures snapshots pending; no option-OI proxy used'),25,TEXT,True,width=1388)
    base=positions.get('hour')
    if base:
        start=datetime.fromisoformat(positions['hour_start']).strftime('%H:%M');end=datetime.fromisoformat(positions['hour_end']).strftime('%H:%M')
        p.text(56,1196,f'Completed {start}–{end}: {base["position"]} • Futures Px {_pct(base["price_pct"])} / OI {_pct(base["oi_pct"])}',21,MUTED,width=1388)
    else:p.text(56,1196,'Completed-hour futures price/OI baseline missing or rolled contract',20,MUTED)
    displayed=positions.get('intervals',[])[-3:]
    if not displayed and positions.get('latest_interval'):
        displayed=[{'start':(boundary-timedelta(minutes=15)).isoformat(),'end':boundary.isoformat(),'state':positions['latest_interval']}]
    for i,item in enumerate(displayed):
        state=item.get('state');start=datetime.fromisoformat(item['start']).strftime('%H:%M');end=datetime.fromisoformat(item['end']).strftime('%H:%M')
        text=f'{start}–{end}: '+(state['position']+' • Px '+_pct(state['price_pct'])+' / OI '+_pct(state['oi_pct']) if state else 'Pending: no matched futures contract')
        p.text(56,1234+i*20,text,18,MUTED,width=1388)
    p.box(38,1314,1424,109,'STRIKE ACTIVITY • largest additions AND reductions')
    if pair:
        for i,leg in enumerate(('call','put')):
            marks=_selected_oi_marks(pair['strikes'],leg)
            text=leg.title()+': '+' / '.join(_num(r['strike'],0)+' '+_oi(r[leg],True) for r in marks if r)
            p.text(56+i*714,1362,text,22,TEXT,width=674)
    else:p.text(56,1362,'No matched previous expiry / strikes for a 15m comparison',22,MUTED)
    p.box(38,1437,1424,101,'READ THIS FIRST',ACCENT)
    bars=evidence.get('fifteen') or [];last=bars[-1].get('bar') if bars else None
    spot_text='Spot 15m '+('rose' if last['close']>last['open'] else 'fell' if last['close']<last['open'] else 'flat') if last else 'Spot candle pending'
    p.text(56,1477,spot_text+' • '+summary.get('text','Futures positioning pending'),21,TEXT,width=1388)
    stamp=chain.get('observed_at');clock=datetime.fromisoformat(stamp).astimezone(IST).strftime('%H:%M:%S IST') if stamp else 'Pending'
    p.text(56,1511,'Expiry '+str(chain.get('expiry','Pending'))+' • Options retrieved '+clock+' • Independent quote / OI tick freshness unavailable',17,MUTED,width=1388)
    p.draw.line((38,1552,1462,1552),fill=LINE)
    p.text(38,1568,'Research context • Positioning uses matched futures price + OI • Option OI concentrations are separate context',18,MUTED,width=1424)
    p.text(38,1594,'OI alone does not identify buying / writing • No automatic CE/PE instruction • Missing data stays Pending',16,MUTED)
    out=BytesIO();p.image.save(out,format='PNG',optimize=True);return out.getvalue()
