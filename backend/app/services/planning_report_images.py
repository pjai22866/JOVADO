"""Approved Morning Brief canvas and colours, with planning/tracker previews."""
from io import BytesIO
from datetime import datetime
from PIL import Image,ImageDraw
from app.services.morning_brief_image import (BG,PANEL,LINE,TEXT,MUTED,TEAL,GREEN,RED,AMBER,WIDTH,HEIGHT,_font,render_morning_brief)
from app.services.market_data_freshness import INDIA_TIME


def short(name):return name.replace('Nifty ','').replace('Financial Services','Fin Services').replace('Consumer Durables','Consumer Durables')
def pp(v):return 'Pending' if v is None else f'{v:+.2f}'
def tone(v):return MUTED if v is None else GREEN if v>0 else RED if v<0 else MUTED


class Painter:
    def __init__(self,image=None):self.image=image or Image.new('RGB',(WIDTH,HEIGHT),BG);self.draw=ImageDraw.Draw(self.image)
    def text(self,x,y,value,size=20,color=TEXT,bold=False,width=None,right=False):
        value=str(value)
        while width and self.draw.textlength(value,font=_font(size,bold))>width and size>11:size-=1
        if width and self.draw.textlength(value,font=_font(size,bold))>width:
            while value and self.draw.textlength(value+'…',font=_font(size,bold))>width:value=value[:-1]
            value+='…'
        self.draw.text((x,y),value,font=_font(size,bold),fill=color,anchor='rt' if right else 'lt')
    def panel(self,x,y,w,h,title=None):
        self.draw.rounded_rectangle((x,y,x+w,y+h),radius=10,fill=PANEL,outline=LINE)
        if title:self.text(x+14,y+12,title,23,bold=True,width=w-28)
    def line(self,x,y,w):self.draw.line((x,y,x+w,y),fill=LINE,width=1)
    def header(self,title,now,as_of,page):
        self.text(30,24,'TradON',20,TEAL,True);self.text(30,56,title,42,bold=True,width=950)
        self.text(1470,28,f'{now:%d %b %Y · %H:%M} IST',20,MUTED,right=True)
        self.text(1470,62,f'Close {as_of} · {page}',17,MUTED,right=True);self.draw.line((30,110,1470,110),fill=TEAL,width=2)
    def footer(self,value):
        self.draw.rectangle((0,1575,WIDTH,HEIGHT),fill=BG)
        self.line(30,1574,1440);self.text(30,1588,value,14,MUTED,width=1440)
    def png(self):
        out=BytesIO();self.image.save(out,format='PNG',optimize=True);return out.getvalue()


STONE_MONO = {
    'background': '#ECECEA', 'panel': '#FAFAF8', 'positive': '#2E7D5B',
    'negative': '#B83A3A', 'accent': '#3D3D3D', 'text': '#222220',
}


class StonePainter(Painter):
    """Report-local palette; never mutates the approved Morning Brief colours."""
    def __init__(self):
        super().__init__(Image.new('RGB', (WIDTH, HEIGHT), STONE_MONO['background']))

    def text(self, x, y, value, size=20, color=TEXT, bold=False, width=None, right=False):
        mapped = {TEXT: STONE_MONO['text'], MUTED: STONE_MONO['accent'],
                  TEAL: STONE_MONO['accent'], GREEN: STONE_MONO['positive'],
                  RED: STONE_MONO['negative'], AMBER: STONE_MONO['accent']}
        super().text(x, y, value, size, mapped.get(color, color), bold, width, right)

    def panel(self, x, y, w, h, title=None):
        self.draw.rounded_rectangle((x, y, x+w, y+h), radius=10,
                                    fill=STONE_MONO['panel'], outline='#D2D2CD')
        if title: self.text(x+14, y+12, title, 23, bold=True, width=w-28)

    def line(self, x, y, w):
        self.draw.line((x, y, x+w, y), fill='#D2D2CD', width=1)

    def header(self, title, now, as_of, page):
        super().header(title, now, as_of, page)
        self.draw.line((30, 110, 1470, 110), fill=STONE_MONO['accent'], width=2)

    def footer(self, value):
        self.draw.rectangle((0, 1575, WIDTH, HEIGHT), fill=STONE_MONO['background'])
        self.line(30, 1574, 1440)
        self.text(30, 1588, value, 14, MUTED, width=1440)


def names(summary,key,limit=3):
    rows=summary.get(key,[])
    return ' · '.join(short(x) for x in rows[:limit]) or ('Pending coverage' if not summary.get('evaluated') else 'None in the evaluated set')


def render_planning_morning(data,now):
    planning=data['_planning'];summary=planning['summary']
    p=Painter(Image.open(BytesIO(render_morning_brief(data,now))).convert('RGB'))
    # Replace only the explicitly superseded sector/stock RS area. All other cards stay.
    p.draw.rectangle((30,692,1470,1189),fill=BG)
    p.draw.rectangle((30,125,570,297),fill=BG);p.panel(30,125,540,172,'Morning planning · completed closes')
    p.text(44,162,'Leadership map',36,TEAL,True)
    for y,key,label in [(211,'consistent','Steady'),(238,'emerging','Emerging'),(265,'fading','Weakening')]:p.text(44,y,f'{label}: {names(summary,key,2)}',18,MUTED,width=512)
    p.draw.rectangle((30,50,950,103),fill=BG);p.text(30,54,'Morning market brief · Planning',40,bold=True,width=920)
    p.panel(30,692,714,496,'Indices · Outperformance vs Nifty (pp)')
    p.text(44,735,f"Through {planning['as_of']} close · 1D = yesterday vs prior close",14,MUTED)
    p.text(46,761,'Index',16,MUTED,True)
    ends=[340,433,526,619,712]
    for x,n in zip(ends,(1,5,10,15,20)):p.text(x,761,f'{n}D',16,MUTED,True,right=True)
    p.line(44,780,686)
    for i,row in enumerate(planning['indices']):
        y=790+i*20
        p.text(46,y,short(row['name']),16,bold=True,width=216)
        for x,n in zip(ends,(1,5,10,15,20)):
            value=row['windows'][str(n)];p.text(x,y,pp(value),16,tone(value),right=True)
    p.text(44,1172,'Each return window uses matching completed exchange sessions; Pending is not zero.',12,MUTED,width=686)
    p.panel(756,692,714,282,'How to read today’s planning')
    for y,key,label,color in [(738,'consistent','Consistent leaders',GREEN),(790,'emerging','New strength',TEAL),(842,'fading','Strength fading',AMBER),(894,'counter_move','Yesterday moved against the 5D view',RED)]:
        p.text(772,y,label,18,color,True);p.text(772,y+24,names(summary,key),20,width=680)
    p.text(772,950,f"Complete windows: {summary['evaluated']}/{len(planning['indices'])} · No forecast of today’s winner",14,MUTED,width=680)
    p.panel(756,986,714,98,f"Bulk & block deals · {data['as_of']:%d %b}")
    for i,row in enumerate(data['deals'][:2]):
        qty=f"{row['quantity']:,.0f} shares" if row.get('quantity') is not None else 'Quantity pending'
        p.text(770,1024+i*22,f"{row['side']} · {row['symbol']} · {qty}",19,width=686)
    if not data['deals']:p.text(770,1024,'No verified dated deal rows available.',18,AMBER)
    p.panel(756,1095,714,93,'F&O ban / MWPL · trade-date restriction')
    restriction=data['restrictions']
    if restriction.get('ban_available'):
        banned=[r['symbol'] for r in restriction['rows'] if r['ban_status']=='IN_BAN']
        near=[f"{r['symbol']} {r['utilization_pct']:.1f}%" for r in restriction['rows'] if r['watch']=='NEAR_ENTRY']
        p.text(770,1131,'In ban · '+(' · '.join(banned) or 'None'),19,RED,width=686)
        p.text(770,1156,'Near entry · '+(' · '.join(near) or ('None' if restriction['mwpl_available'] else 'MWPL pending')),17,AMBER,width=686)
    else:p.text(770,1134,'Trade-date restriction source pending.',18,AMBER)
    p.footer(('TradON' if data.get('_approved_planning') else 'DESIGN PREVIEW')+' · Completed-close planning · pp = return minus Nifty return · Research only · Global times IST · Silver USD/oz')
    return p.png()


def sector_value(row,n='5'):
    vals=[w[n] for w in row['sector_windows'].values() if w.get(n) is not None]
    if not vals:return 'Pending'
    return pp(vals[0]) if len(vals)==1 else f'{min(vals):+.2f}..{max(vals):+.2f} ({len(vals)})'


def render_fno_tracker(planning,live,futures,now,*,theme=None):
    if theme not in (None, "stone_mono"):
        raise ValueError("Unknown F&O report theme")
    painter = StonePainter if theme == "stone_mono" else Painter
    by_name={r['name']:r for r in planning['stocks']};focus=[by_name[s] for s in planning['focus']]
    outputs=[];s=planning['stock_summary'];asof=planning['as_of']
    p=painter();p.header('F&O Strength Tracker · Planning',now,asof,'1 / 2')
    cards=[('F&O universe',str(len(by_name)),f"Eligibility {planning['fno_universe_as_of']}"),('Complete 1D–20D',str(s['evaluated']),f"{s['pending']} need more data"),('Consistent leaders',str(len(s['consistent'])),'Positive 5D / 10D / 15D / 20D'),('Focus shown',str(len(focus)),'6 leading + 6 weak by 5D pp')]
    for i,(label,value,note) in enumerate(cards):
        x=30+i*363;p.panel(x,130,351,135,label);p.text(x+14,176,value,38,TEAL,True);p.text(x+14,227,note,15,MUTED,width=323)
    p.panel(30,283,1440,166,'Planning summary · completed sessions')
    for i,(label,key,color) in enumerate([('Steady','consistent',GREEN),('Emerging','emerging',TEAL),('Weakening','fading',AMBER)]):
        y=326+i*34;p.text(46,y,label,19,color,True);p.text(225,y,names(s,key,5),20,width=1220)
    p.text(30,472,'Focus matrix · Nifty excess returns in percentage points',25,bold=True)
    p.panel(30,510,1440,625)
    cols=[(46,'Stock / sector membership'),(460,'1D'),(600,'5D'),(740,'10D'),(880,'15D'),(1020,'20D'),(1160,'Sector 5D pp')]
    for x,label in cols:p.text(x,526,label,17,MUTED,True)
    p.line(44,552,1412)
    for i,row in enumerate(focus):
        y=565+i*44;p.text(46,y,row['name'],21,bold=True)
        memberships=' / '.join(short(x) for x in row['sector_windows']) or 'Sector membership pending'
        delta=row['rank_change'];p.text(46,y+24,memberships,13,MUTED,width=390)
        for x,n in zip([460,600,740,880,1020],(1,5,10,15,20)):
            v=row['windows'][str(n)];p.text(x,y,pp(v),20,tone(v))
        p.text(1160,y,sector_value(row),18,width=288)
        p.text(1160,y+24,'5D rank '+(f'{delta:+d}' if delta is not None else 'pending')+' vs prior close',12,MUTED,width=288)
        p.line(44,y+40,1412)
    p.text(46,1110,'Multiple sectors show the min..max range and count; every named comparison is retained in the accompanying data.',13,MUTED,width=1412)
    p.panel(30,1155,1440,153,'What needs confirmation after the open')
    for i,line in enumerate(['Daily strength is a watch list, not an entry signal. Check current price, relative strength, VWAP and participation.', 'Rank change compares completed closes in a common eligible universe; it is not a change since a Telegram message.', 'No previous delivered Tracker exists yet. New / dropped since last message will need an actual delivered baseline.']):p.text(46,1200+i*30,line,18,MUTED,width=1408)
    p.panel(30,1330,1440,213,'Coverage & method')
    for i,line in enumerate([planning['formula'],f"Stable-universe rank comparison: {planning['paired_rank_coverage']} stocks. F&O eligibility current: {planning['fno_eligibility_current']}.",'Full universe and every available window are retained in the evidence JSON; the image shows the labelled focus selection.','Next page adds current-session confirmation without changing this completed-close ranking.', 'Cash returns use unadjusted closes; corporate actions can affect rankings and require separate review.']):p.text(46,1375+i*34,line,17,MUTED,width=1408)
    p.footer('DESIGN PREVIEW · No Telegram schedule added · All windows are trading sessions · Research only')
    outputs.append(p.png())
    p=painter();p.header('F&O Strength Tracker · Intraday',now,asof,'2 / 2')
    from app.services.morning_brief_intraday_preview import fresh
    from app.services.home_live_projection import aligned
    valid=bool(live.get('usable') and live.get('session_date')==str(now.astimezone(INDIA_TIME).date()) and fresh(live.get('checked_at') or live.get('as_of'),now,75))
    benchmark=next((r for r in live.get('indices',[]) if r.get('name')=='Nifty 50' and fresh(r.get('as_of'),now)),{}) if valid else {}
    stocks={r['symbol']:r for r in live.get('stocks',[]) if valid and fresh(r.get('as_of'),now) and aligned(r,benchmark)}
    fv=bool(futures.get('usable') and futures.get('session_date')==str(now.astimezone(INDIA_TIME).date()) and fresh(futures.get('checked_at'),now,75))
    fo={r['symbol']:r for r in futures.get('rows',[]) if fv and r.get('classification_verified') and fresh(r.get('quote_as_of') or r.get('as_of'),now)}
    sector_quotes={r['name']:r for r in live.get('indices',[]) if valid and fresh(r.get('as_of'),now)}
    p.panel(30,130,1440,148,'Current confirmation · same completed-close focus')
    p.text(46,175,f"Nifty today {pp(benchmark.get('change_pct'))}% · Focus quotes {sum(r['name'] in stocks for r in focus)}/{len(focus)} · Futures classifications {len(fo)}",24,TEAL,True,width=1408)
    p.text(46,217,'Pending means the corresponding source/history is missing; it is not a flat price, zero volume or failed setup.',18,MUTED,width=1408)
    p.text(46,246,'Cash daily change vs prior close · OI uses the same futures contract and a dated prior-session reference.',17,MUTED,width=1408)
    p.panel(30,300,1440,693)
    heads=[(46,'Stock'),(260,'Today %'),(410,'vs Nifty pp'),(600,'vs sector pp'),(800,'VWAP'),(980,'RVOL'),(1140,'Futures price / OI')]
    for x,label in heads:p.text(x,318,label,17,MUTED,True)
    p.line(44,346,1412)
    for i,planning_row in enumerate(focus):
        symbol=planning_row['name'];r=stocks.get(symbol,{});f=fo.get(symbol,{});y=365+i*49
        p.text(46,y,symbol,21,bold=True,width=204)
        for x,key in [(260,'change_pct'),(410,'vs_nifty_pp')]:p.text(x,y,pp(r.get(key)),19,tone(r.get(key)))
        sector_values=[r['change_pct']-sector_quotes[name]['change_pct'] for name in planning_row['sector_windows'] if r and name in sector_quotes and aligned(r,sector_quotes[name])]
        sector_text=pp(sector_values[0]) if len(sector_values)==1 else f'{min(sector_values):+.2f}..{max(sector_values):+.2f} ({len(sector_values)})' if sector_values else 'Pending'
        p.text(600,y,sector_text,16 if len(sector_values)>1 else 19,tone(sector_values[0]) if len(sector_values)==1 else MUTED,width=185)
        vwap='Above' if r.get('above_vwap') is True else 'Below' if r.get('above_vwap') is False else 'Pending'
        p.text(800,y,vwap,19,GREEN if vwap=='Above' else RED if vwap=='Below' else MUTED)
        p.text(980,y,f"{r['relative_volume']:.2f}x" if r.get('relative_volume') is not None else 'Pending',19,MUTED)
        p.text(1140,y,(f.get('group') or 'Reference pending').replace('_',' '),14,MUTED,width=300)
        p.text(1140,y+16,f"P {pp(f.get('price_change_pct'))}% / OI {pp(f.get('oi_change_pct'))}%" if f else "Awaiting contract/reference",13,MUTED,width=300)
        expiry=str(f.get('expiry') or 'Pending')
        rollover=bool(f.get('expiry') and (datetime.fromisoformat(expiry).date()-now.astimezone(INDIA_TIME).date()).days<=7)
        p.text(1140,y+32,'Expiry '+expiry+(' · rollover' if rollover else ''),11,AMBER if rollover else MUTED,width=300)
        p.text(46,y+25,'Updated '+datetime.fromisoformat(r['as_of']).astimezone(INDIA_TIME).strftime('%H:%M:%S')+' IST' if r else 'Current quote pending',12,MUTED,width=200)
        p.line(44,y+43,1412)
    p.text(30,1015,'Intraday movers outside the planning focus · same F&O universe',24,bold=True)
    others=[r for symbol,r in stocks.items() if symbol in by_name and symbol not in planning['focus'] and r.get('vs_nifty_pp') is not None]
    others.sort(key=lambda r:r['vs_nifty_pp'],reverse=True)
    for x,label,items in [(30,'Strength today',others[:3]),(756,'Weakness today',list(reversed(others[-3:])) )]:
        p.panel(x,1055,714,220,label)
        for i,r in enumerate(items):
            y=1104+i*46;p.text(x+16,y,r['symbol'],23,bold=True);p.text(x+698,y,f"{r['change_pct']:+.2f}% · vs Nifty {r['vs_nifty_pp']:+.2f}pp",20,tone(r['vs_nifty_pp']),right=True,width=430)
        if not items:p.text(x+16,1110,'Current eligible quotes pending.',18,AMBER)
    p.panel(30,1300,1440,243,'Interpretation & limits')
    for i,line in enumerate(['Strong in planning + current outperformance + above VWAP is confirmation to review, not a trade instruction.', 'RVOL needs complete same-time historical minute sessions; daily volume averages are not substituted.', 'Futures expiry rollover can alter OI. Compare the named contract; do not read OI alone as fresh buying or selling.', 'First Tracker preview: no last-delivered-message changes are inferred. Existing hourly/Stock Radar timing can be reused after approval.']):p.text(46,1347+i*40,line,18,MUTED,width=1408)
    p.footer('DESIGN PREVIEW · REST/stream snapshots are not synchronised exchange ticks · No order or automatic trade call')
    outputs.append(p.png())
    return outputs
