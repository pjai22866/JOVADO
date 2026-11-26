"""Compact NR alert cards, batched across 5m and 15m without cutting events."""
from io import BytesIO
from datetime import datetime
from PIL import Image,ImageDraw
from app.services.hourly_pulse_compact import Canvas,BG,LINE,TEXT,MUTED,ACCENT,GREEN,RED,AMBER
from app.services.hourly_pulse import IST


def render_pages(events,boundary,*,preview=False):
    pages=[]
    for start in range(0,len(events),8):
        rows=events[start:start+8];height=max(460,150+len(rows)*160+90)
        p=Canvas.__new__(Canvas);p.image=Image.new('RGB',(1500,height),BG);p.draw=ImageDraw.Draw(p.image)
        p.text(38,22,'TradON / NIFTY RANGE RADAR',28,ACCENT,True)
        clock=datetime.fromisoformat(boundary).astimezone(IST)
        p.text(1462,28,clock.strftime('%d %b %Y • %H:%M IST'),23,MUTED,anchor='rt')
        p.text(38,74,'NR5 / NR7 • closed-candle alerts',37,TEXT,True)
        p.text(38,123,'ARCHIVED PREVIEW • NOT SENT TO TELEGRAM' if preview else 'Range = High − Low • Strict narrowest range • Same-session history • No automatic entry instruction',18,MUTED)
        for i,row in enumerate(rows):
            y=156+i*160
            kind=row['kind'];col=ACCENT if kind=='SETUP' else AMBER if kind=='BACK_INSIDE' else GREEN if row['direction']=='UP' else RED
            label='SETUP FORMED' if kind=='SETUP' else 'BACK INSIDE RANGE' if kind=='BACK_INSIDE' else 'CLOSE ABOVE RANGE' if row['direction']=='UP' else 'CLOSE BELOW RANGE'
            p.box(38,y,1424,148)
            tags='NR7 (+NR5)' if 'NR7' in row['tags'] else 'NR5'
            p.text(56,y+12,f'NIFTY • {row["timeframe"]}m • {tags}',25,TEXT,True)
            p.text(1444,y+15,label,23,col,True,anchor='rt')
            p.text(56,y+53,f'High {row["high"]:,.2f}   |   Low {row["low"]:,.2f}   |   Range {row["range"]:.2f} pts   |   Close {row["close"]:,.2f}',25,col,True)
            stamp=datetime.fromisoformat(row['setup_at']).astimezone(IST).strftime('%H:%M')
            p.text(56,y+92,'Setup ended '+stamp+' • Observed close '+datetime.fromisoformat(row['closed_at']).astimezone(IST).strftime('%H:%M')+(' • First observed after missing checks' if row.get('observation_gap') else ' • Confirmed candle close'),18,MUTED)
            context=row.get('context') or {'label':'Pending','text':'OI reference unavailable'}
            p.text(56,y+119,context['label']+': '+context['text'],18,MUTED,width=1388)
        p.draw.line((38,height-68,1462,height-68),fill=LINE)
        p.text(38,height-52,'Setup is neutral until range breaks • Back inside means the close returned into the original range',19,MUTED,width=1424)
        p.text(38,height-25,'OI context never suppresses the NR alert • Data missing = Pending • No replay of old setups at installation',16,MUTED,width=1424)
        out=BytesIO();p.image.save(out,format='PNG',optimize=True);pages.append(out.getvalue())
    return tuple(pages)
