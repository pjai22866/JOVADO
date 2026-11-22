"""Faithful three-page navy Closing preview over the saved dated evidence."""
import json, re, sys
from pathlib import Path
from datetime import date
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pypdf import PdfReader

R=json.loads(Path(sys.argv[1]).read_text())
S=R['home'];OUT=Path(sys.argv[2]);DAY=date.fromisoformat(R['session']);STAMP=f'{DAY.day} {DAY:%b %Y}'
W,H=595.92,841.92
BG='#0B1220';PANEL='#131E33';TEXT='#E6EDF8';MUTED='#A7B7D1';GREEN='#27D3A7';RED='#F2788C';BLUE='#4BC7F0';AMBER='#F0BE62';LINE='#293A58'
pdfmetrics.registerFont(TTFont('Arial','/System/Library/Fonts/Supplemental/Arial.ttf'))
pdfmetrics.registerFont(TTFont('ArialB','/System/Library/Fonts/Supplemental/Arial Bold.ttf'))
c=canvas.Canvas(str(OUT),pagesize=(W,H));c.setTitle('TradON Daily Closing Report - '+STAMP)
c.setAuthor('TradON');c.setSubject('Versioned automatic renderer; completed session and individually dated feeds')
records=[]
def txt(x,y,s,size=7.4,col=TEXT,bold=False,right=False,width=None):
    s=str(s);font='ArialB' if bold else 'Arial'
    if width:
        while pdfmetrics.stringWidth(s,font,size)>width and size>6.1:size-=.1
        assert pdfmetrics.stringWidth(s,font,size)<=width+.1,(s,width,size)
    assert y+size<813,(s,y)
    assert x-pdfmetrics.stringWidth(s,font,size)>=10 if right else x+pdfmetrics.stringWidth(s,font,size)<=W-10,(s,x)
    c.setFillColor(HexColor(col));c.setFont(font,size)
    if right:c.drawRightString(x,H-y-size*.82,s)
    else:c.drawString(x,H-y-size*.82,s)
    records.append((x,y,s))
def box(x,y,w,h):
    assert y+h<=801,(x,y,w,h)
    c.setFillColor(HexColor(PANEL));c.roundRect(x,H-y-h,w,h,5,fill=1,stroke=0)
def rule(x,y,w):
    c.setStrokeColor(HexColor(LINE));c.setLineWidth(.45);c.line(x,H-y,x+w,H-y)
def title(x,y,s,col=TEXT):txt(x,y,s,8.6,col,True,width=278)
def wrap(x,y,s,w,size=7.2,col=MUTED,leading=10):
    words=s.split();line='';count=0
    for word in words:
        candidate=(line+' '+word).strip()
        if line and pdfmetrics.stringWidth(candidate,'Arial',size)>w:
            txt(x,y+leading*count,line,size,col);count+=1;line=word
        else:line=candidate
    if line:txt(x,y+leading*count,line,size,col);count+=1
    return count*leading

def header(page,label):
    c.setFillColor(HexColor(BG));c.rect(0,0,W,H,fill=1,stroke=0)
    txt(15,13,'T R A D O N',7.5,GREEN,True)
    txt(15,25,'Daily closing report',18,TEXT,True)
    txt(W-15,20,f'{STAMP} · {DAY:%A} · Market close 15:30',8,TEXT,True,True)
    txt(W-15,34,f'Page {page} of 3 · {label}',7.7,MUTED,right=True)
    c.setStrokeColor(HexColor(BLUE));c.setLineWidth(.7);c.line(15,H-51,W-15,H-51)
    txt(15,804,f'{STAMP} completed session · Pending fields are not estimates.',6.2,AMBER)
    rule(15,818,W-30)
    # Footer is placed directly to keep the same baseline as the reference.
    c.setFont('Arial',6);c.setFillColor(HexColor(MUTED));c.drawString(15,11,'Research context only. Not a buy, sell or short call. F&O shows positioning, not direction.')
    c.drawRightString(W-15,11,'TradON')
def table(x,y,w,h,heads,rows,fractions,rowstep=14,footer=None):
    box(x,y,w,h);positions=[x+8+w*v for v in fractions]
    for xx,head in zip(positions,heads):txt(xx,y+10,head,6.7,MUTED,width=None)
    for i,row in enumerate(rows):
        yy=y+28+i*rowstep
        assert yy+9<y+h-(14 if footer else 1),(row,yy,y+h)
        rule(x+8,yy-4,w-16)
        for j,(xx,value) in enumerate(zip(positions,row)):
            ss=str(value);col=GREEN if ss.startswith('+') else RED if ss.startswith('-') else MUTED if ss=='Pending' else TEXT
            limit=(positions[j+1]-xx-4) if j<len(positions)-1 else (x+w-8-xx)
            txt(xx,yy,ss,7,col,j==0,width=limit)
    if footer:txt(x+8,y+h-11,footer,6.1,MUTED,width=w-16)
def percent(v):return f'{v:+.2f}%'
def pending_rows(n,columns):return [tuple('Pending' for _ in range(columns)) for _ in range(n)]

# PAGE 1 - identical section order and twin-column hierarchy.
header(1,'what happened today')
tiles=R['tiles']
for i,(label,value,note,col) in enumerate(tiles):
    x=15+i*95.3;box(x,59,89.4,59);txt(x+7,66,label,6.8,MUTED,width=76);txt(x+7,80,value,10.6,TEXT,True,width=76);txt(x+7,96,note,6.8,col,width=76)
box(15,125,566,40);c.setFillColor(HexColor(BLUE));c.roundRect(15,H-165,3,40,1,fill=1,stroke=0)
txt(26,133,R['day_read'],8.3,TEXT,True,width=544)
txt(26,149,R['breadth_note'],7.5,MUTED)
title(15,172,'Day candle');title(302,172,'Morning plan check')
box(15,187,279,129)
for i,(name,close,move) in enumerate(S['indices']):
    x=23+i*140
    txt(x,194,name,7.7,TEXT,True);txt(x+124,194,percent(move),7.7,GREEN if move>0 else RED,True,True)
    candle=R['candles'].get(name)
    if candle:
        low,high=candle['low'],candle['high'];scale=57/max(high-low,.01)
        yy=lambda value:H-277+(value-low)*scale
        color=GREEN if candle['close']>=candle['open'] else RED
        c.setStrokeColor(HexColor(color));c.line(x+15,yy(low),x+15,yy(high));c.setFillColor(HexColor(color))
        c.rect(x+6,min(yy(candle['open']),yy(candle['close'])),19,max(1,abs(yy(candle['open'])-yy(candle['close']))),fill=1,stroke=0)
    else:
        c.setStrokeColor(HexColor(LINE));c.setDash(2,2);c.rect(x+6,H-277,19,57,fill=0,stroke=1);c.setDash();txt(x+2,284,'Pending',6.2,AMBER)
    for j,(label,key) in enumerate((('Open','open'),('High','high'),('Low','low'),('Close','close'))):
        value=f"{candle[key]:,.2f}" if candle else f'{close:,.2f}' if key=='close' else 'Pending'
        yy_=216+j*16;txt(x+40,yy_,label,7,MUTED);txt(x+124,yy_,value,7.2,TEXT if value!='Pending' else AMBER,right=True)
    txt(x+2,304,f"Range: {candle['high']-candle['low']:.2f} pts" if candle else 'Range: Pending OHLC',6.4,MUTED)
box(302,187,279,129);txt(310,197,f'{STAMP} delivered morning plan: Pending verification',7,AMBER,width=261)
for xx,label in [(310,'Sector'),(362,'Planned'),(415,'20D vs Nifty'),(501,'Today vs Nifty')]:txt(xx,220,label,6.7,MUTED)
rule(310,233,263);txt(310,246,'Pending',7,AMBER)
wrap(310,284,'Checks whether the planned leading / weak sectors followed through versus Nifty today.',259,7,MUTED)

title(15,328,'Sector close · vs Nifty');title(302,328,'FII / DII and index futures')
# Include all 17 available sectors; no section or rows are removed.
sectors=[(n,percent(p),f'{v:+.2f}pp','Pending') for n,p,v in S['sectors']]
table(15,343,279,220,('Sector','Today','vs Nifty','Streak'),sectors,(0,.39,.59,.79),rowstep=10.4,footer=f"All {len(sectors)} dated sectors · streak history pending")
box(302,343,279,115)
flowrows=R['flows']
for i,(label,value,col) in enumerate(flowrows):txt(310,354+i*17,label,7.4,TEXT);txt(573,354+i*17,value,7.4,col,True,True)
txt(310,428,R['flow_note'],6.8,MUTED)
txt(310,443,R['five_dates'],6.8,MUTED)
box(302,467,279,67);txt(310,477,'Feed dates',7.5,TEXT,True)
wrap(310,492,R['feed_note'],261,7,MUTED)

for x,label,color in [(15,'Focus list report · strength',GREEN),(302,'Focus list report · weakness',RED)]:
    title(x,575,label,color);box(x,590,279,83)
    txt(x+8,599,'10:15 cash movers',7,MUTED);txt(x+271,599,'Hit rate: Pending',7,AMBER,right=True)
    for xx,s in [(x+8,'Stock'),(x+103,'At pick'),(x+175,'At close'),(x+245,'Held?')]:txt(xx,615,s,6.8,MUTED)
    rule(x+8,628,263);txt(x+8,640,'Pending verified pick-to-close comparison',7,AMBER)
for x,label in [(15,'Focus list hit rate · last 5 sessions'),(302,'Morning sector calls · last 5 sessions')]:
    title(x,687,label);box(x,702,279,64);txt(x+10,715,'Five-session outcome history pending',7.5,AMBER)
    for i,day in enumerate(R['five_labels']):txt(x+9+i*55,745,day,6.7,MUTED)
txt(15,782,R['verification_note'],6.7,MUTED)
c.showPage()

# PAGE 2 - delivery, four F&O cards, paired tables, levels/events and watch cards.
header(2,'stocks and tomorrow')
title(15,59,'High delivery and volume stocks')
delivery=[(r['symbol'],'Cash',f"{r['pct']:.1f}%",f"{r['dq']:.1f}×",f"{r['vol']:.1f}×",percent(r['price']),'Accum. watch' if r['price']>0 else 'Distrib. watch' if r['price']<0 else 'Flat') for r in R['delivery']]
table(15,74,566,153,('Stock','Seg','Delivery','vs avg','Volume','Price','Signal'),delivery,(0,.22,.30,.43,.55,.67,.81),rowstep=15.4,footer='vs avg = delivery quantity / prior 20 sessions. Volume uses the same window; signals are descriptive.')
title(15,238,'F&O noticeable movement · closing OI')
for i,(name,desc,color) in enumerate([('Long buildup','price up, OI up',GREEN),('Short buildup','price down, OI up',RED),('Short covering','price up, OI down',BLUE),('Long unwinding','price down, OI down',AMBER)]):
    x=15+i*143.5;box(x,253,135.5,69);txt(x+7,260,name,7.6,color,True);txt(x+7,272,desc,6.2,MUTED)
    
    for j,row in enumerate(R['fno_groups'].get(name,[])[:2]):txt(x+7,287+j*12,row,6.1,TEXT,width=121)
    if not R['fno_groups'].get(name):txt(x+7,303,'No qualifying names' if R.get('fno_verified') else 'Pending',7,MUTED)

title(15,335,'Volume spike · vs average');title(302,335,'F&O ban and near ban')
volume=[(r['symbol'],'Cash',f"{r['vol']:.1f}×",percent(r['price'])) for r in R['volume']]
table(15,350,279,123,('Stock','Seg','Volume','Price'),volume,(0,.40,.57,.79),rowstep=14,footer='Cash EQ series · prior 20 archived sessions')
box(302,350,279,70)
for i,(a,b) in enumerate(R['ban']):txt(310,359+i*16,a,7,MUTED);txt(573,359+i*16,b,7,AMBER if i<2 else TEXT,right=True)
title(302,433,'Bulk deals and 52-week')
box(302,448,279,82)
for i,(a,b) in enumerate(R['bulk_extremes']):txt(310,458+i*16,a,7.2,MUTED);txt(573,458+i*16,b,7.2,AMBER,right=True)
box(15,482,279,48);wrap(23,491,'Delivery ratios use 20 prior sessions, excluding today. Price direction does not identify institutional buyers or sellers.',262,7,MUTED)

title(15,543,'Tomorrow · levels');title(302,543,'Tomorrow · events')
box(15,558,279,99)
for i,label in enumerate(['Nifty resistance (max call OI)','Nifty max pain','Nifty support (max put OI)','Bank Nifty','PCR · VIX']):txt(23,567+i*16,label,7.2,MUTED);txt(286,567+i*16,R['levels'][i],7.2,TEXT,right=True)
box(302,558,279,99)
for i,label in enumerate([R['next_session'],'Expiry / exchange calendar','Results meetings','Ex-dates / other events']):
    txt(310,567+i*17,label,7.2,MUTED)
    if i:txt(573,567+i*17,'Pending',7,AMBER,right=True)
txt(310,638,'Dated exchange verification required.',6.5,MUTED)
for x,name,positive,color in [(15,'Tomorrow · strength watch',True,GREEN),(302,'Tomorrow · weakness watch',False,RED)]:
    title(x,670,name,color);box(x,685,279,108)
    selected=[r for r in R['delivery'] if (r['price']>0)==positive and r['price']!=0][:4]
    for i,r in enumerate(selected):
        yy=695+i*21
        txt(x+8,yy,f"{i+1}  {r['symbol']}",7.6,TEXT,True);txt(x+271,yy,percent(r['price']),7.6,color,True,True)
        txt(x+20,yy+11,f"Delivery {r['dq']:.1f}×   Vol {r['vol']:.1f}×",6.5,MUTED)
    txt(x+8,782,'Top 4 from delivery ranking; other checks Pending.',6.1,MUTED)
c.showPage()

# PAGE 3 - all deeper-signal sections retained in their reference positions.
header(3,'deeper signals')
title(15,59,'Closing strength · last 30 minutes')
box(15,74,566,41)
for i,label in enumerate(['Nifty last 30 min','Bank Nifty last 30 min']):txt(23,83+i*15,label,7.4,TEXT);txt(573,83+i*15,'Pending verified 15:00-15:30 bars',7.2,AMBER,right=True)
for x,label in [(15,'Strong closers'),(302,'Weak closers')]:
    title(x,128,label)
    table(x,143,279,49,('Stock','Last 30 min','Close in day range'),[('Pending','Pending','Pending')],(0,.33,.65))
title(15,205,'Delivery trend · 3 days rising')
trend=[(r['symbol'],f"{r['p2']:.1f}% → {r['p1']:.1f}% → {r['pct']:.1f}%",percent(r['price']),'Accum. watch' if r['price']>0 else 'Distrib. watch' if r['price']<0 else 'Flat') for r in R['trends']]
table(15,220,566,145,('Stock',R['trend_header'],'3-day price','Signal'),trend,(0,.23,.68,.83),rowstep=16.8,footer='Three regular-session rising readings; raw price change over the same three sessions.')
for x,title_,side in [(15,'Nifty call OI · resistance','CE'),(302,'Nifty put OI · support','PE')]:
    title(x,378,title_)
    # No previous-session or 15:15 readings masquerade as closing OI.
    table(x,393,279,100,('Strike','OI today','Change'),R['option_rows'][side] or [('Pending','Pending','Pending')],(0,.34,.67),rowstep=13,footer=R['option_note'])
    txt(x+8,456,'Expiry: '+R['option_expiry'],6.8,AMBER)

title(15,506,'Circuit hits');title(302,506,'Results today · market reaction')
box(15,521,279,88)
for i,label in enumerate(['Upper circuit','Lower circuit']):txt(23,532+i*18,label,7.3,MUTED);txt(286,532+i*18,'Pending',7.3,AMBER,right=True)
wrap(23,575,'Official NSE price-band confirmation required; a rounded price move is not proof of a circuit.',262,6.7,MUTED)
table(302,521,279,88,('Company','Profit YoY','Price','Volume'),[('Pending','Pending','Pending','Pending')],(0,.30,.58,.78),footer='Dated results and earnings reaction Pending.')
title(15,623,'Sector vs FII flow · estimate')
box(15,638,566,61);txt(23,650,'Sector-level FII flow pending verification',7.6,AMBER)
txt(23,678,'Market-wide NSE provisional cash flow is shown on page 1; no sector allocation is inferred.',7,MUTED)
box(15,713,566,69);txt(23,724,'Data dates & coverage',7.8,TEXT,True)
wrap(23,741,R['coverage_note'],550,7,MUTED,10)
c.save()
reader=PdfReader(str(OUT));assert len(reader.pages)==3
for page in reader.pages:
    text=page.extract_text();assert STAMP in text and 'TradON' in text
print(OUT)
