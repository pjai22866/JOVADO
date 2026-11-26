"""Two-page Parchment Sepia presentation; consumes validated hourly snapshots only."""
from datetime import datetime
from io import BytesIO
from PIL import Image, ImageDraw
from app.services.morning_brief_image import _font
from app.services.hourly_pulse_image import _num, _pct, _oi, _selected_oi_marks
from app.services.hourly_pulse_insights import bias, active_futures, chain_totals
from app.services.hourly_pulse import IST, MAJOR_INDICES, OPTION_INDICES, move

BG, PANEL, GREEN, RED, ACCENT, TEXT = '#F1E8D5','#FAF4E4','#4A7C3F','#A8442A','#8B5E34','#33291A'
MUTED, LINE, BLUE, AMBER = '#70634F','#D6C5A6','#376784','#96691C'
COLORS={'Long buildup':GREEN,'Short buildup':RED,'Short covering':BLUE,'Long unwinding':AMBER}
L,R,HALF=38,1462,698

def color(v):return GREEN if v is not None and v>0 else RED if v is not None and v<0 else MUTED

class Canvas:
    def __init__(self,number,title,boundary,start):
        self.image=Image.new('RGB',(1500,1620),BG);self.draw=ImageDraw.Draw(self.image)
        self.text(L,24,'TradON / HOURLY PULSE',24,ACCENT,True)
        self.text(R,24,f'{number} / 3',22,MUTED,True,'rt')
        self.text(L,66,title,38,TEXT,True)
        self.text(R,73,f'{boundary:%d %b %Y • %H:%M} IST',22,MUTED,anchor='rt')
        self.text(L,120,f'Completed hour {start:%H:%M}–{boundary:%H:%M} IST • Comparisons: latest hour / 10:15 / previous close',20,MUTED)
        self.draw.line((L,153,R,153),fill=LINE,width=2)
    def text(self,x,y,value,size=22,c=TEXT,b=False,anchor='lt',width=None):
        value=str(value);f=_font(size,b)
        if width:
            while size>17 and self.draw.textlength(value,font=f)>width:
                size-=1;f=_font(size,b)
            if self.draw.textlength(value,font=f)>width:
                while value and self.draw.textlength(value+'…',font=f)>width:value=value[:-1]
                value+='…'
        self.draw.text((x,y),value,font=f,fill=c,anchor=anchor)
    def box(self,x,y,w,h,title=None,c=TEXT):
        self.draw.rounded_rectangle((x,y,x+w,y+h),radius=14,fill=PANEL,outline=LINE)
        if title:self.text(x+18,y+14,title,23,c,True,width=w-36)
    def finish(self):
        self.draw.line((L,1550,R,1550),fill=LINE)
        self.text(L,1566,'Completed candles / dated snapshots • Missing inputs stay Pending • OI concentrations are watch levels, not guarantees.',19,MUTED,width=R-L)
        self.text(L,1593,'Research context • Relative sector values are percentage-point differences • L = lakh • Provider delays possible.',17,MUTED)
        out=BytesIO();self.image.save(out,format='PNG',optimize=True);return out.getvalue()

def breadth(item):
    item=item or {};v=item.get('latest') or {}
    return f"{v.get('up',0)} up / {v.get('down',0)} down / {v.get('flat',0)} flat • {item['matched']} covered" if item.get('matched') else 'Coverage pending'

def leader_trail(report):
    # New reports may carry a saved trail; never reconstruct past sector leaders from current ranks.
    trail=report.get('sector_leadership_history') or []
    return ' → '.join(f"{r['time']} {r['leader']}" for r in trail) if trail else 'Earlier sector-leader snapshots pending • Current leaders shown above'

def combined_movers(report,side):
    futures=report.get('futures',{});labels=report.get('futures_symbols',{});cash=report.get('cash_movers',{});out={}
    for scope in ('cash','futures'):
        for key in report.get('ranks',{}).get(f'{scope}_{side}',[]):
            row=futures.get(key,{})
            name=key if scope=='cash' else labels.get(key,row.get('name',key))
            item=out.setdefault(name,{'name':name,'scopes':[],'cash':None,'future':None})
            item['scopes'].append(scope.upper());item['cash' if scope=='cash' else 'future']=cash.get(key) if scope=='cash' else row.get('price_pct')
    rows=list(out.values())
    cash_rows=[r for r in rows if r['cash'] is not None];future_rows=[r for r in rows if r['future'] is not None]
    ordered=[]
    for group in zip(cash_rows+[None]*len(future_rows),future_rows+[None]*len(cash_rows)):
        for row in group:
            if row is not None and row not in ordered:ordered.append(row)
    return ordered

def draw_candles(p,x,y,name,row,previous):
    p.box(x,y,HALF,190,name+' • session / latest hour')
    session=row.get('session_bar') or {};p.text(x+18,y+49,'Session O/H/L/C',18,MUTED)
    p.text(x+18,y+76,' / '.join(_num(session.get(k)) for k in ('open','high','low','close')),20,TEXT,width=HALF-36)
    p.text(x+18,y+109,'Hour O/H/L/C',18,MUTED)
    p.text(x+18,y+135,' / '.join(_num(row.get(k)) for k in ('open','high','low','close')),20,TEXT,width=HALF-36)
    p.text(x+18,y+166,'Prior H/L/C '+ ' / '.join(_num(previous.get(k)) for k in ('high','low','close')),18,MUTED,width=HALF-36)
    # Real candles use the same available OHLC; absent fields never generate synthetic shapes.
    for j,bar in enumerate((session,row)):
        vals=[bar.get(k) for k in ('open','high','low','close')]
        if all(isinstance(v,(int,float)) for v in vals):
            o,h,l,c=vals;scale=max(h-l,0.01);xx=x+HALF-62+j*25
            yy=lambda v:y+98-45*(v-l)/scale
            p.draw.line((xx,yy(h),xx,yy(l)),fill=color(c-o),width=2)
            p.draw.rectangle((xx-5,min(yy(o),yy(c)),xx+5,max(yy(o),yy(c))+1),fill=color(c-o))

def market_page(report,boundary,start):
    p=Canvas(1,'Market pulse & sector rotation',boundary,start);indices=report.get('index',{});b=report.get('bias') or bias(report)
    p.box(L,170,1424,123);p.text(56,185,'MARKET READ • '+b['label'],30,color(b.get('score')),True,width=770)
    p.text(56,235,' • '.join(b.get('reasons',[])) or 'Factor coverage pending',20,MUTED,width=770)
    for i,name in enumerate(OPTION_INDICES):
        x=860+i*300;r=indices.get(name,{})
        p.text(x,185,name,20,MUTED,True);p.text(x,214,_num(r.get('close')),30,TEXT,True)
        p.text(x,258,'Hour '+_pct(r.get('move'))+' • Day '+_pct(r.get('session_pct')),17,color(r.get('move')))
    p.box(L,307,HALF,133,'Breadth • Nifty 500');p.text(56,352,breadth(report.get('breadth',{}).get('Nifty 500')),20,GREEN,width=660)
    p.text(56,389,'Since open: '+breadth(report.get('breadth_day',{}).get('Nifty 500')),18,MUTED,width=660)
    p.text(56,416,'10:15 baseline starts with this report' if report.get('first_hour') else '10:15: '+breadth(report.get('anchor_breadth_1015')),17,MUTED,width=660)
    p.box(752,307,710,133,'Participation • latest hour');vol=report.get('volume_breadth') or {};total=vol.get('up',0)+vol.get('down',0)
    p.text(770,352,f"Up-volume {100*vol['up']/total:.1f}% / Down-volume {100*vol['down']/total:.1f}%" if total else 'Directional volume comparison pending',23,GREEN,width=674)
    vix=indices.get('India VIX',{});p.text(770,387,'VIX '+_num(vix.get('close'))+' • Hour '+_pct(vix.get('move')),20,TEXT)
    p.text(770,416,f"Volume coverage {vol.get('covered',0)} • Flat volume {_num(vol.get('flat'))} separately counted",17,MUTED,width=674)
    p.box(L,454,1424,80,'Major indices • price / hour / since 10:15')
    for i,name in enumerate(MAJOR_INDICES):
        x=56+i*355;r=indices.get(name,{})
        p.text(x,490,name+' '+_num(r.get('close')),20,TEXT,True,width=330)
        p.text(x,516,_pct(r.get('move'))+(' • baseline starts' if report.get('first_hour') else ' / '+_pct(move(r.get('close'),report.get('anchor_index',{}).get(name,{}).get('close')))),18,color(r.get('move')))
    from app.services.hourly_sector_shift import daily_label,shift_story
    shift=report.get('sector_shift') or {};groups=shift.get('groups') or {}
    for i,(key,title,col) in enumerate((('gaining','Gaining strength',GREEN),('holding','Holding strength',ACCENT),('fading','Losing strength',RED),('recovering','Recovering from weakness',BLUE))):
        x=L+i%2*714;y=546+i//2*187;rows=groups.get(key,[])
        p.box(x,y,HALF,175,title+' • '+str(len(rows)),col)
        if len(rows)>2:p.text(x+HALF-18,y+16,'Top 2 shown',15,MUTED,anchor='rt')
        for j,r in enumerate(rows[:2]):
            yy=y+44+j*62
            p.text(x+18,yy,r['name'].removeprefix('Nifty ')+' '+_pct(r.get('hour_pct')),23,col,True,width=420)
            p.text(x+HALF-18,yy,'Rank '+str(r.get('prior_rank'))+' → '+str(r.get('rank')),18,MUTED,anchor='rt')
            p.text(x+18,yy+27,str(r.get('outperformance_hours',0))+'h ahead • '+daily_label(report.get('sector_daily_continuity',{}).get(r['name'],{})),16,MUTED,width=660)
        if not rows:p.text(x+18,y+65,'Baseline pending' if not shift.get('compared') else 'No sectors in this group',20,MUTED)
    p.text(L,923,shift_story(shift,report.get('sector_daily_continuity',{})),18,ACCENT,width=1424)
    p.text(L,948,'Sector radar • index movement',25,TEXT,True);p.text(R,955,'Large: latest hour % • Day: vs prior close',18,MUTED,anchor='rt')
    sectors=report.get('sector_rotation') or []
    for i,r in enumerate(sectors[:17]):
        x=L+i%6*240;y=987+i//6*74;p.box(x,y,224,70)
        p.text(x+12,y+7,r['name'].removeprefix('Nifty '),18,TEXT,True,width=200)
        relative=r.get('relative_pp');p.text(x+12,y+29,_pct(r.get('move')),24,color(r.get('move')),True)
        day=indices.get(r['name'],{}).get('session_pct')
        p.text(x+212,y+34,'vs N '+(f'{relative:+.2f}' if relative is not None else 'Pending'),13,MUTED,anchor='rt')
        p.text(x+12,y+53,'Day '+_pct(day)+' • '+('10:15 start' if report.get('first_hour') else '10:15 '+_pct(r.get('since_anchor'))),13,MUTED)
    p.box(1238,1135,224,70,'Coverage');p.text(1256,1173,f'{len(sectors)} sectors',23,ACCENT,True)
    if not sectors:p.text(56,850,'Sector snapshot unavailable',24,MUTED)
    for i,(side,title) in enumerate((('up','Strength watch'),('down','Weakness watch'))):
        x=L+i*714;p.box(x,1217,HALF,145,title,GREEN if i==0 else RED);rows=combined_movers(report,side)
        for j,r in enumerate(rows[:4]):
            yy=1257+j*22;p.text(x+18,yy,r['name'],21,TEXT,True,width=175)
            p.text(x+210,yy,'+'.join(r['scopes']),15,ACCENT,width=210)
            p.text(x+HALF-18,yy,'C '+_pct(r['cash'])+' / F '+_pct(r['future']),17,GREEN if i==0 else RED,anchor='rt')
        if not rows:p.text(x+18,1265,'Hourly coverage pending / no verified matches',19,MUTED,width=660)
        p.text(x+18,1340,f'{len(rows)} names • Selected highlights; saved report retains full lists',16,MUTED,width=660)
    cov=report.get('coverage',{});changes=report.get('rank_changes',{})
    counts=[len(set(v for r in changes.values() for v in r.get(k,[]))) for k in ('new','dropped','moved')]
    p.text(L,1380,f'List changes: {counts[0]} new / {counts[1]} dropped / {counts[2]} rank moved' if changes else 'List comparison pending • First observation establishes the baseline',21,ACCENT)
    op=report.get('opening_range',{});gap=report.get('opening_gap');flow=report.get('previous_cash_flows')
    p.text(L,1415,'Opening range: '+' • '.join(n+' '+_num(op.get(n,{}).get('low'),0)+'–'+_num(op.get(n,{}).get('high'),0) for n in OPTION_INDICES),19,MUTED,width=1424)
    p.text(L,1445,'Gap '+('filled' if gap.get('filled') else 'unfilled') if gap else 'Gap status pending',19,MUTED)
    p.text(390,1445,'GIFT at open '+_num((report.get('gift_nifty_open') or {}).get('price')),19,MUTED)
    if flow:p.text(L,1475,f"Cash flows {flow['date']}: FII {flow['fii']:+,.0f} cr / DII {flow['dii']:+,.0f} cr • Not live flow",19,MUTED)
    ext=report.get('new_extremes',{});p.text(L,1507,f"Cash {cov.get('cash_ohlc',0)}/{cov.get('cash_universe',0)} • Futures pairs {cov.get('futures_pairs',0)} • Nifty 200 new highs/lows {len(ext.get('highs',[]))}/{len(ext.get('lows',[]))} • Extremes covered {ext.get('coverage',0)}",18,MUTED,width=1424)
    p.text(L,1531,'Leader trail: '+leader_trail(report)+' • Compared '+str(shift.get('compared',0))+' • Pending '+str(len(groups.get('pending',[])))+' • Unchanged '+str(len(groups.get('unchanged',[]))),15,MUTED,width=1424)
    return p.finish()

def option_summary(pair):
    if not pair:return 'Hourly comparison unavailable • check expiry / strike coverage'
    previous,latest=pair.get('previous',{}),pair.get('latest',{})
    parts=[]
    for field,label in (('support_strike','Put level'),('resistance_strike','Call level')):
        a,b=previous.get(field),latest.get(field)
        parts.append(label+(' higher' if b>a else ' lower' if b<a else ' unchanged') if a is not None and b is not None else label+' pending')
    return ' • '.join(parts)

def oi_read(chain,pair):
    """Presentation-only levels from validated chain; no writing/buying inference."""
    from math import isfinite
    if not chain_totals(chain) or not isinstance(chain.get('spot'),(int,float)) or not isfinite(chain['spot']):
        return ['OI analysis pending: verified chain / spot missing.',
                'Support / resistance cannot be assessed.', 'Focus: wait for aligned option data.']
    spot=chain['spot'];rows=[(float(k),v[0],v[1]) for k,v in chain['strikes'].items()]
    below=[r for r in rows if r[0]<spot and r[2]>0]
    above=[r for r in rows if r[0]>spot and r[1]>0]
    support=max(below,key=lambda r:(r[2],r[0]))[0] if below else None
    resistance=max(above,key=lambda r:(r[1],-r[0]))[0] if above else None
    levels='Support watch '+_num(support,0)+' / Resistance watch '+_num(resistance,0)+' (OI concentrations).'
    activity='Hourly strike activity not comparable.'
    if pair and pair.get('strikes'):
        # Greatest combined magnitude; describes additions/reductions, never assumes writers.
        r=max(pair['strikes'],key=lambda r:abs(r['call'])+abs(r['put']))
        activity=f"Activity {_num(r['strike'],0)}: Call {_oi(r['call'],True)} / Put {_oi(r['put'],True)}."
    focus=('Focus: '+_num(support,0)+' below / '+_num(resistance,0)+' above; confirm price response.')
    if support is not None and resistance is not None and (spot-support>spot*.02 or resistance-spot>spot*.02):
        focus='Focus: OI levels are distant; nearby support / resistance unclear.'
    if support is None or resistance is None:focus='Focus: '+('Below-spot support unclear. ' if support is None else '')+('Above-spot resistance unclear.' if resistance is None else '')
    return [levels,activity,focus]

def activity_page(report,boundary,start):
    p=Canvas(2,'Stock activity, F&O & options',boundary,start)
    active=report.get('active_futures') if 'active_futures' in report else active_futures(report)
    for i,(name,col) in enumerate(COLORS.items()):
        x=L+i%2*714;y=170+i//2*200;rows=sorted((r for r in active if r.get('position')==name),key=lambda r:-abs(r.get('oi_pct',0)))
        p.box(x,y,HALF,186,name,col);p.text(x+HALF-18,y+17,f'{len(rows)} stocks',20,MUTED,anchor='rt')
        for xx,label in ((18,'Stock'),(345,'Price Δ%'),(495,'OI Δ%'),(680,'Price')):p.text(x+xx,y+51,label,17,MUTED,anchor='lt' if xx==18 else 'rt')
        for j,r in enumerate(rows[:3]):
            yy=y+79+j*29;p.text(x+18,yy,r['name'],21,TEXT,True,width=205)
            for xx,v,c in ((345,_pct(r.get('price_pct')),color(r.get('price_pct'))),(495,_pct(r.get('oi_pct')),col),(680,_num(r.get('price')),TEXT)):p.text(x+xx,yy,v,21,c,anchor='rt')
        if not rows:p.text(x+18,y+88,'No verified qualifying matches / coverage pending',19,MUTED,width=660)
        p.text(x+18,y+165,'Existing activity filters • Same contract / expiry • Selected highlights',16,MUTED,width=660)
    p.box(L,570,HALF,124,'Hidden strength / weakness')
    hidden=report.get('hidden_strength_weakness') or []
    for j,r in enumerate(hidden[:2]):p.text(56,612+j*29,f"{r['symbol']} {_pct(r.get('move'))} • {r['sector']} {_pct(r.get('sector_move'))}",20,color(r.get('move')),width=660)
    if not hidden:p.text(56,615,'No verified sector divergence available',20,MUTED)
    p.box(752,570,710,124,'Unusual volume • same-time 20-session reference')
    volumes=[]
    for scope in ('cash','futures'):
        for key,r in report.get(scope+'_relative_volume',{}).items():
            if r.get('ratio') is not None:volumes.append((r['ratio'],scope,report.get('futures_symbols',{}).get(key,key)))
    for j,(ratio,scope,name) in enumerate(sorted(volumes,reverse=True)[:2]):p.text(770,612+j*29,f'{name} • {scope} volume {ratio:.2f}×',21,ACCENT,width=674)
    if not volumes:p.text(770,615,'Comparable volume baseline pending',20,MUTED)
    for i,name in enumerate(OPTION_INDICES):
        x=L+i*714;y=708;p.box(x,y,HALF,450,name+' • summary & watch levels',ACCENT)
        chain=report.get('options_latest',{}).get(name) or {};pair=report.get('option_hour',{}).get(name);metrics=(report.get('option_metrics') or {}).get(name) or chain_totals(chain) or {}
        summary=option_summary(pair)
        if chain.get('support_strike') is not None and chain.get('spot') is not None and chain['support_strike']>chain['spot']:
            summary='Max Put OI is above spot; not below-price support.'
        p.text(x+18,y+49,summary,20,TEXT,True,width=660)
        spot=chain.get('spot');put=chain.get('support_strike');call=chain.get('resistance_strike')
        for j,(label,value) in enumerate((('Max Put OI • watch level',put),('Spot',spot),('Max Call OI • watch level',call))):
            yy=y+83+j*32;p.text(x+18,yy,label,20,MUTED);p.text(x+HALF-18,yy,_num(value,0)+(f' ({value-spot:+,.0f} pts)' if j!=1 and value is not None and spot is not None else ''),23,TEXT,True,anchor='rt')
        old=(pair or {}).get('previous',{})
        p.text(x+18,y+184,'PCR '+(_num(old.get('pcr'),3)+' → ' if pair else '')+_num(chain.get('pcr'),3)+' • Max pain '+_num(metrics.get('max_pain'),0),19,ACCENT,width=660)
        totals=[]
        for leg in ('call','put'):totals.append(_oi(sum(r[leg] for r in pair['strikes']),True) if pair else 'Pending')
        p.text(x+18,y+214,'Hour Call / Put ΔOI '+ ' / '.join(totals),19,TEXT,width=660)
        p.text(x+18,y+245,'Supporting details',17,MUTED,True)
        future=next((r for r in report.get('futures_current',{}).values() if r.get('name')==('NIFTY' if i==0 else 'BANKNIFTY')), {})
        p.text(x+18,y+271,'Expiry '+str(chain.get('expiry','Pending'))+' • ATM '+_num(metrics.get('atm'),0)+' • '+str(len(chain.get('strikes') or {}))+' strikes',18,MUTED,width=660)
        p.text(x+18,y+298,'Futures '+_num(future.get('price'))+' • Total Call / Put OI '+_oi(metrics.get('call_oi'))+' / '+_oi(metrics.get('put_oi')),18,MUTED,width=660)
        estimate=report.get('estimated_vix_points') if i==0 else None
        p.text(x+18,y+325,'VIX range '+(f'±{estimate:,.0f} pts' if estimate else 'Pending')+' • Snapshot '+str(chain.get('observed_at','Pending'))[11:19],18,MUTED,width=660)
        from app.services.oi_watch_levels import shift_line,activity_line,compact_lines
        detail=oi_read(chain,pair)
        shifts=report.get('oi_level_shifts',{}).get(name)
        if shifts:detail=compact_lines(shifts)
        for j,line in enumerate(detail):
            p.text(x+18,y+346+j*22,line,17,ACCENT if j==2 else TEXT,width=660)
        p.text(x+18,y+432,'Matched hourly chain' if pair else 'Not comparable / prior chain pending',16,GREEN if pair else AMBER)
    p.box(L,1172,1424,140,'Strike activity • strongest addition AND reduction per leg')
    for i,name in enumerate(OPTION_INDICES):
        x=56+i*714;pair=report.get('option_hour',{}).get(name);p.text(x,1214,name,19,ACCENT,True)
        if not pair:p.text(x,1250,'Matched prior-hour strikes unavailable',20,MUTED);continue
        for j,leg in enumerate(('call','put')):
            marks=_selected_oi_marks(pair['strikes'],leg)
            chain=report.get('options_latest',{}).get(name) or {}
            spot=chain.get('spot');atm=(chain_totals(chain) or {}).get('atm')
            def label(r):
                strike=r['strike']
                tag='ATM' if strike==atm else ('ITM' if (strike<spot if leg=='call' else strike>spot) else 'OTM') if spot is not None else '?'
                return _num(strike,0)+' '+tag+' '+_oi(r[leg],True)
            text=' / '.join(label(r) for r in marks if r)
            p.text(x,1241+j*27,leg.title()+': '+text,20,TEXT,width=660)
    p.box(L,1326,1424,127,'The hourly story • what changed')
    b=report.get('bias') or bias(report)
    lines=['Market: '+b['label']+' • '+' / '.join(b.get('reasons',[])[:2])]
    sectors=sorted((r for r in report.get('sector_rotation',[]) if r.get('relative_pp') is not None),key=lambda r:-r['relative_pp'])
    if sectors:lines.append(sectors[0]['name']+' leads relative to Nifty; '+sectors[-1]['name']+' trails (latest hour).')
    if active:
        dominant=max(COLORS,key=lambda n:sum(r.get('position')==n for r in active));lines.append(f"{dominant}: {sum(r.get('position')==dominant for r in active)} of {len(active)} qualifying F&O stocks.")
    else:lines.append('F&O: no qualifying activity / matched coverage pending; this is not zero market activity.')
    for j,line in enumerate(lines[:3]):p.text(56,1368+j*25,line,21,TEXT,width=1388)
    for i,name in enumerate(('NIFTY','BANKNIFTY')):
        row=next((r for r in report.get('futures',{}).values() if r.get('name')==name),{})
        p.text(L,1471+i*28,name+' futures: '+_pct(row.get('price_pct'))+' price / '+_pct(row.get('oi_pct'))+' OI • '+row.get('position','Comparison pending'),19,MUTED,width=1424)
    return p.finish()

def render(report,boundary):
    start=datetime.fromisoformat(report['window_open']).astimezone(IST)
    from app.services.hourly_candle_journey import render as journey_page
    return (market_page(report,boundary,start),activity_page(report,boundary,start),journey_page(report,boundary))
