"""Butter Lemon daily delivery radar; all sustained candidates are paginated."""
from io import BytesIO
from PIL import Image, ImageDraw
from app.services.morning_brief_image import _font
from app.domains.delivery_settlement import T2T_SERIES
from app.services.delivery_rotation import sector_rotation

BG,PANEL,GREEN,RED,GOLD,TEXT='#FBF7DC','#FFFDF0','#4D8A2E','#C8442F','#B38A00','#332F10'
LINE='#D8D0A6'
WIDTH,HEIGHT=1500,1620


def radar_candidates(data):
    return sorted([r for r in data['rows'] if r['data_status']=='READY' and r.get('regime')=='NORMAL' and r.get('series') not in T2T_SERIES and r['continuity']['label']=='SUSTAINED_IMPROVEMENT'],key=lambda r:(r['review_category']!='BULLISH',r['sector'],r['symbol']))


def radar_changes(current, previous):
    if previous is None:return {'baseline':True,'new':[],'continuing':[],'removed':[]}
    before={r['symbol']:r for r in previous['stocks']};after={r['symbol']:r for r in current}
    return {'baseline':False,'new':sorted(after.keys()-before.keys()),'continuing':sorted(after.keys()&before.keys()),'removed':sorted(before.keys()-after.keys())}


def render_delivery_radar(data, previous=None, preview=False):
    candidates=radar_candidates(data);changes=radar_changes(candidates,previous)
    rotation=sector_rotation(data.get('sector_radar',[]),previous)
    rotation_map={s['sector']:s for s in rotation['sectors']}
    # Every candidate is retained; additional pages are never replaced by a top-N cap.
    chunks=[candidates[:13]]+[candidates[i:i+20] for i in range(13,len(candidates),20)]
    all_rows={r['symbol']:r for r in data['rows']}
    removed=[all_rows.get(s,{'symbol':s,'sector':'Outside current universe','review_category':'UNAVAILABLE'}) for s in changes['removed']]
    chunks += [removed[i:i+20] for i in range(0,len(removed),20)]
    pages=[]
    for pi,rows in enumerate(chunks):
        image=Image.new('RGB',(WIDTH,HEIGHT),BG);draw=ImageDraw.Draw(image)
        def text(x,y,value,size=23,bold=False,color=TEXT,width=None):
            value=str(value);font=_font(size,bold)
            if width:
                while size>15 and draw.textlength(value,font=font)>width:
                    size-=1;font=_font(size,bold)
            draw.text((x,y),value,font=font,fill=color)
        def wrap(x,y,value,width,size=20,color=TEXT):
            words=str(value).split();line='';lines=[];font=_font(size,False)
            for word in words:
                if line and draw.textlength(line+' '+word,font=font)>width:lines.append(line);line=word
                else:line=(line+' '+word).strip()
            if line:lines.append(line)
            for j,line in enumerate(lines):text(x,y+j*(size+3),line,size,color=color)
        def box(x,y,w,h):draw.rounded_rectangle((x,y,x+w,y+h),radius=12,fill=PANEL,outline=LINE,width=1)
        text(32,24,'TradON',24,True,GOLD);text(32,66,'Delivery Rotation & Radar',40,True)
        text(1000,32,f"NSE close · {data['as_of']}",23,True)
        text(1000,70,f'Page {pi+1} / {len(chunks)} · Butter Lemon',20)
        text(32,123,'DESIGN PREVIEW · Dated reference, not today\'s alert' if preview else 'Completed-session participation · next-session chart review',20,color=GOLD)
        draw.line((32,163,1468,163),fill=GOLD,width=2)
        if pi==0:
            labels=[('BULLISH','Bullish'),('BEARISH','Bearish'),('EARLY_WATCH','Early watch'),('MIXED','Mixed'),('PENDING','Pending'),('STALE','Stale'),('NOT_APPLICABLE','T2T / N.A.')]
            for i,(key,label) in enumerate(labels):
                x=32+i*207;box(x,185,194,92);text(x+12,197,label,19);text(x+12,230,data['counts'].get(key,0),30,True,RED if key=='BEARISH' else TEXT)
            box(32,295,1436,178);text(48,310,'Sector radar · sustained / evaluated',23,True)
            sectors=[s for s in data.get('sector_radar',[]) if s['sector'].lower() not in ('unknown','unclassified') and s['sustained']][:4]
            for i,s in enumerate(sectors):
                x=48+i*352;wrap(x,354,s['sector'],325,20);text(x,408,f"{s['sustained']} / {s['evaluated']} stocks",22,True,GREEN)
                rot=rotation_map[s['sector']];delta=rot['change_pp']
                text(x,442,f"{rot['rotation'].title()} {delta:+.1f}pp" if delta is not None else 'Previous-report baseline pending',16,color=GOLD)
            text(32,490,f"{len(candidates)} sustained candidates · all retained across {len(chunks)} pages",25,True)
            text(32,530,'Price + OBV confirmed candidates are shown first. Others remain review candidates.',20)
            if changes['baseline']:text(32,570,'First delivered report establishes the comparison baseline; no invented New labels.',19,color=GOLD)
            else:text(32,570,f"Since {previous['session']}: {len(changes['new'])} new · {len(changes['continuing'])} continuing · {len(changes['removed'])} left sustained list",20,color=GOLD)
            y=622
        else:
            text(32,192,'Left the sustained list · review current evidence' if rows and rows[0]['symbol'] in changes['removed'] else 'Sustained participation · continued',25,True)
            y=245
        box(32,y,1436,48)
        columns=[(48,'Stock'),(220,'Sector'),(430,'Delivery % · 5 / 10 / 15 / 20D'),(760,'Price 5D'),(875,'OBV'),(975,'Seasonality'),(1150,'Daily / weekly'),(1310,'Review / change')]
        for x,title in columns:text(x,y+13,title,18,True,width=315 if x==430 else 150 if x in (48,1310) else 185 if x==220 else 110 if x in (760,875) else 165)
        for i,r in enumerate(rows):
            yy=y+53+i*62
            draw.line((32,yy+58,1468,yy+58),fill=LINE,width=1)
            text(48,yy+8,r['symbol'],20,True,width=160);wrap(220,yy+4,r.get('sector','Unclassified'),195,17)
            vals=[(r.get('windows') or {}).get(str(n),{}).get('weighted_pct') for n in (5,10,15,20)]
            text(430,yy+8,' / '.join(f'{v:.1f}' if v is not None else '—' for v in vals),18,width=315)
            ret=(r.get('price_returns') or {}).get('5');text(760,yy+8,f'{ret:+.1f}%' if ret is not None else 'Pending',18,color=RED if ret is not None and ret<0 else GREEN)
            text(875,yy+8,(r.get('obv_trend') or 'Pending').title(),17,width=90)
            season=r.get('seasonality') or {}
            seasonal_label=('Positive' if season.get('average_return',0)>0 else 'Negative' if season.get('average_return',0)<0 else 'Neutral') if season.get('status')=='READY' and season.get('average_return') is not None else 'Pending'
            text(975,yy+4,seasonal_label,18,width=160)
            text(975,yy+29,f"{season.get('years',0)} years / month {season.get('month','—')}",15,width=160)
            text(1150,yy+4,'D '+str(r.get('daily_structure') or 'Pending').title(),16,width=145)
            text(1150,yy+29,'W '+str(r.get('weekly_trend') or 'Pending').title(),16,width=145)
            label=r.get('review_category','Pending').replace('_',' ').title();text(1310,yy+4,label,17,True,width=150)
            change='Left sustained' if r['symbol'] in changes['removed'] else 'Baseline' if changes['baseline'] else 'New' if r['symbol'] in changes['new'] else 'Continuing'
            text(1310,yy+30,change,16,color=GOLD,width=150)
        draw.line((32,1536,1468,1536),fill=LINE,width=1)
        text(32,1550,'Delivery quantity must build across four separate 5-session blocks; high delivery % alone is insufficient.',18)
        text(32,1580,'T2T excluded · Seasonality is historical context · D/W use dated confirmed/cached structure · Research radar, not an entry instruction',17)
        b=BytesIO();image.save(b,format='PNG',optimize=True);pages.append(b.getvalue())
    return tuple(pages),changes
