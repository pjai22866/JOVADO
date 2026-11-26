"""Full-source alert images; frozen content, unchanged event keys and routing."""
from io import BytesIO
from app.services.sector_rotation_image import Page
from app.services.morning_brief_image import _font
from app.services.planner_media import wrap

PALETTES={
 'gcd':('#F6F1E7','#FFFAF0','#2F7D4F','#C0392B','#B8860B','#2B2418','#E2D8C5'),
 'stock':('#F8F3EA','#FFFDF7','#3B7D4A','#B8452F','#A67C2E','#2E2A20','#E5D9C4'),
}
SYMBOLS={'₹':'Rs ','🟢':'●','🔴':'●','🟡':'●','⚪':'○','✅':'✓','⚠️':'Review','↳':'↳'}


def display_text(value):
 for old,new in SYMBOLS.items():value=value.replace(old,new)
 return value


def alert_layout(message,theme):
 """Wrap every source line without ellipsis; split long blocks into full pages."""
 bg,panel,up,down,gold,ink,line=PALETTES[theme]
 p=Page(background=bg,panel=panel,line=line);body=24 if theme=='gcd' else 30;leading=body+9
 chunks=[];lines=[]
 for raw in message.splitlines():
  if not raw.strip():
   if lines:chunks.append(lines);lines=[]
   continue
  color=up if '🟢' in raw or '✅' in raw else down if '🔴' in raw else gold if '🟡' in raw or '⚠' in raw else ink
  for text in wrap(p.draw,display_text(raw),_font(body,False),1364):lines.append((text,color))
 if lines:chunks.append(lines)
 max_lines=(1460-280-36)//leading;pages=[];cards=[];y=280
 for chunk in chunks:
  for offset in range(0,len(chunk),max_lines):
   part=chunk[offset:offset+max_lines];height=len(part)*leading+36
   if y+height>1460:
    pages.append(cards);cards=[];y=280
   cards.append((y,height,part));y+=height+18
 if cards:pages.append(cards)
 return pages,body,leading


def stock_movement_page(message,title,subtitle):
    """Prominent symbol/status and original evidence cards, without invented metrics."""
    source=message.splitlines()
    if len(source)!=3:return None
    identity=source[1].split(' · ');facts=source[2].split(' · ')
    if not identity[0] or len(facts)>6:return None
    bg,panel,up,down,gold,ink,line=PALETTES['stock'];p=Page(background=bg,panel=panel,line=line)
    p.text(48,34,'TradON | Stock Radar',28,gold,True);p.text(48,91,'Movement Alert',54,ink,True)
    p.text(48,167,subtitle,24,ink);p.line(48,220,1452)
    p.box(48,265,1404,358);p.text(78,289,display_text(source[0]),25,gold,True)
    for j,value in enumerate(wrap(p.draw,identity[0],_font(80,True),1344)):p.text(78,349+j*88,value,80,ink,True)
    status=' · '.join(identity[1:]) or 'Observed movement'
    color=down if 'Breakdown' in status else up if 'Breakout' in status else gold
    for j,value in enumerate(wrap(p.draw,status,_font(42,True),1344)):p.text(78,491+j*50,value,42,color,True)
    for i,raw in enumerate(facts):
        x=48+(i%2)*714;y=650+(i//2)*254
        value=display_text(raw)
        label='Confirmed candle' if raw.startswith('Closed candle') else '15-minute price move' if raw.startswith('15m ') else 'Observed price level' if raw.startswith('Level ') else 'Relative volume' if raw.startswith('RVOL ') else 'Watch context'
        p.box(x,y,690,232);p.text(x+24,y+22,label,24,gold,True)
        values=wrap(p.draw,value,_font(34,False),642)
        if len(values)>3:return None
        for j,text in enumerate(values):p.text(x+24,y+84+j*43,text,34,down if raw.startswith('15m -') else up if raw.startswith('15m +') else ink)
    p.line(48,1500,1452)
    p.text(48,1528,'Observed completed-candle movement. Original alert evidence retained; timing and filters unchanged.',20,ink)
    p.text(48,1565,'Research watch only. Check the chart and risk; this is not an automatic trade instruction.',20,ink)
    output=BytesIO();p.image.save(output,format='PNG',optimize=True);return (output.getvalue(),)


def render_alert(message,title,subtitle,*,theme='gcd'):
 if theme=='stock':
  result=stock_movement_page(message,title,subtitle)
  if result is not None:return result
 bg,panel,up,down,gold,ink,line=PALETTES[theme]
 layouts,body,leading=alert_layout(message,theme);images=[]
 for index,layout in enumerate(layouts,1):
  p=Page(background=bg,panel=panel,line=line)
  p.text(48,34,'TradON',28,gold,True);p.text(1452,39,f'{index}/{len(layouts)}',22,ink,anchor='rt')
  p.text(48,90,title,48,ink,True);p.text(48,163,subtitle,24,ink);p.line(48,217,1452)
  p.text(48,236,'Confirmed research evidence · review the current chart · not an entry instruction',21,gold)
  for y,height,lines in layout:
   p.box(48,y,1404,height)
   for i,(text,color) in enumerate(lines):p.text(68,y+18+i*leading,text,body,color)
  p.line(48,1500,1452)
  p.text(48,1525,'Every original alert field is retained. No scanner thresholds or alert timing changed.',20,ink)
  p.text(48,1564,'Research watch only. Historical results and observed movement do not guarantee future returns.',19,ink)
  buffer=BytesIO();p.image.save(buffer,format='PNG',optimize=True);images.append(buffer.getvalue())
 return tuple(images)


def frozen_alert(db,key,message,title,subtitle,*,theme):
 from app.services.telegram_intraday_monitor import load_state,save_state
 scope='research-alert-image:'+key
 saved=load_state(db,scope)
 if not saved:
  saved={'message':message,'title':title,'subtitle':subtitle,'theme':theme}
  save_state(db,scope,saved)
 pages=render_alert(saved['message'],saved['title'],saved['subtitle'],theme=saved['theme'])
 if not pages or len(pages)>10:raise ValueError('Alert image requires review: invalid Telegram album page count')
 return saved,pages
