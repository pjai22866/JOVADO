"""Frozen, candle-scoped Stock Radar movement batches; no signal-rule changes."""
from datetime import datetime
from io import BytesIO
import json
import math
from PIL import ImageDraw
from sqlalchemy import text
from app.services.sector_rotation_image import Page
from app.services.stock_price_action_image import BG,PANEL,UP,DOWN,GOLD,TEXT,LINE
from app.services.morning_brief_image import _font
from app.services.planner_media import wrap
from app.services.market_data_freshness import INDIA_TIME

PAGE_SIZE=8
ALBUM_SIZE=10


def event_key(scope,candle,row):return f"{scope}:{candle}:{row['symbol']}:{row['event']}"


def select_movements(rows,last,now,delay_seconds,scope,candle,legacy=None):
    """Never take a top-N. Keep all distinct eligible events in source order."""
    selected=[];seen=set();blocked=[]
    for row in rows:
        identity=(row['symbol'],row['event'])
        if identity in seen:continue
        seen.add(identity);previous=last.get(row['symbol'],{})
        if previous.get('kind')==row['event'] and now-previous['at']<delay_seconds:continue
        statuses=(legacy or {}).get(event_key(scope,candle,row),set())
        if statuses & {'SENT','SENDING','UNKNOWN'}:
            blocked.append({'symbol':row['symbol'],'statuses':sorted(statuses)});continue
        selected.append(row)
    return selected,blocked


def cell_values(row,stamp):
    level='Not supplied' if row.get('level') is None else f"Rs {row['level']:,.2f}"
    rvol='Not supplied' if row.get('rvol') is None else f"{row['rvol']:.2f}x"
    return [row['symbol']+(' · F&O' if row.get('fno') else '')+'\n'+str(row.get('status') or 'Pending'),f"{row['bar_move']:+.2f}%",level,rvol,f"{stamp:%H:%M} IST"+('\nFrom 2-session watchlist' if row.get('from_watch') else '')]


def page_layout(batch):
    stamp=datetime.fromisoformat(batch['candle']).astimezone(INDIA_TIME)
    measure=ImageDraw.Draw(__import__('PIL.Image',fromlist=['Image']).new('RGB',(1,1)))
    widths=[420,180,240,180,384];pages=[];current=[];height=0
    for row in batch['rows']:
        cells=cell_values(row,stamp)
        lines=[wrap(measure,v,_font(23,False),w-24) for v,w in zip(cells,widths)]
        size=max(map(len,lines))*29+26
        if current and (len(current)>=PAGE_SIZE or height+size+10>1200):
            pages.append(current);current=[];height=0
        if size>1200:raise ValueError('Movement evidence exceeds one image row; review required')
        current.append((row,lines,size));height+=size+10
    if current:pages.append(current)
    return pages


def render_batch(batch):
    layouts=page_layout(batch);images=[]
    stamp=datetime.fromisoformat(batch['candle']).astimezone(INDIA_TIME)
    count=len(batch['rows']);xs=[48,468,648,888,1068]
    for index,layout in enumerate(layouts,1):
        height=max(500,280+sum(size+10 for _,_,size in layout)+116)
        p=Page(background=BG,panel=PANEL,line=LINE)
        p.image=p.image.crop((0,0,1500,height));p.draw=ImageDraw.Draw(p.image)
        p.text(48,30,'TradON | Stock Radar'+(' | Saved preview' if batch.get('preview_only') else ''),27,GOLD,True)
        p.text(1452,35,f'{index}/{len(layouts)}',22,TEXT,anchor='rt')
        p.text(48,80,'Movement Alert' if count==1 else f'Movement Batch · {count} stocks',44,TEXT,True)
        p.text(48,144,f"Closed 15-minute candle {stamp:%d %b %Y · %H:%M} IST | All eligible events retained",23,TEXT)
        p.line(48,189,1452)
        for x,label in zip(xs,['Stock / event','15m change','Observed level','RVOL','Candle / context']):p.text(x+10,217,label,21,GOLD,True)
        y=264
        for row,lines,size in layout:
            p.box(48,y,1404,size)
            tone=UP if row['bar_move']>0 else DOWN if row['bar_move']<0 else TEXT
            p.draw.rounded_rectangle((48,y,55,y+size),radius=3,fill=tone)
            for column,(x,values) in enumerate(zip(xs,lines)):
                for j,value in enumerate(values):p.text(x+12,y+12+j*29,value,23,tone if column==1 else TEXT,bold=column==0 and j==0)
            y+=size+10
        p.line(48,height-87,1452)
        p.text(48,height-67,'Observed movement, not an entry instruction. Regular 45-minute digest continues separately.',20,TEXT)
        p.text(48,height-35,'RVOL = relative volume. Missing optional fields stay Not supplied. No additional batching delay.',19,TEXT)
        buffer=BytesIO();p.image.save(buffer,format='PNG',optimize=True);images.append(buffer.getvalue())
    return tuple(images)


def ledger_states(db,keys):
    if not keys:return {}
    rows=db.execute(text("SELECT event_key,status FROM india.telegram_deliveries WHERE event_key=ANY(:keys) AND status IN ('SENT','SENDING','UNKNOWN')"),{'keys':keys}).mappings()
    result={}
    for row in rows:result.setdefault(row['event_key'],set()).add(row['status'])
    return result


def freeze_batch(db,scope,candle,rows,flags,now):
    """First writer wins across workers; retries never recapture a different list."""
    from app.services.telegram_intraday_monitor import load_state
    frozen_scope=f'{scope}:movement-batch:{candle}'
    fields=('symbol','event','status','bar_move','level','rvol','from_watch')
    copied=[]
    for source in rows:
        row={**{k:source.get(k) for k in fields},'fno':bool(flags.get(source['symbol']))}
        if row['bar_move'] is None or not math.isfinite(float(row['bar_move'])):raise ValueError('Completed candle movement is not finite')
        row['bar_move']=float(row['bar_move'])
        for key in ('level','rvol'):
            value=row[key]
            row[key]=float(value) if value is not None and math.isfinite(float(value)) and (float(value)>0 if key=='level' else float(value)>=0) else None
        copied.append(row)
    payload={'version':1,'scope':scope,'candle':candle,'observed_at':now.timestamp(),'rows':copied}
    db.execute(text('INSERT INTO india.telegram_monitor_state(scope,payload,updated_at) VALUES(:scope,CAST(:payload AS jsonb),CURRENT_TIMESTAMP) ON CONFLICT(scope) DO NOTHING'),{'scope':frozen_scope,'payload':json.dumps(payload,allow_nan=False)})
    db.commit()
    return load_state(db,frozen_scope)


def deliver_pending_batch(db,token,policy,state,scope,now):
    from app.services.telegram_intraday_monitor import save_state
    from app.services.telegram_alerts import _deliver_event
    batch=state.get('pending_movement_batch')
    if not batch:return True
    pages=render_batch(batch);parts=[pages[i:i+ALBUM_SIZE] for i in range(0,len(pages),ALBUM_SIZE)]
    for index in range(batch.get('next_part',0),len(parts)):
        key=f"{scope}:movement-batch:{batch['candle']}:part:{index+1}"
        if ledger_states(db,[key]).get(key,set()) & {'SENDING','UNKNOWN'}:
            state['movement_batch_issue']='DELIVERY_REVIEW';save_state(db,scope,state);return False
        chunk=parts[index];stamp=datetime.fromisoformat(batch['candle']).astimezone(INDIA_TIME)
        names=', '.join(r['symbol'] for r in batch['rows'][:8])+(' · more in album' if len(batch['rows'])>8 else '')
        result=_deliver_event(db,token,policy,event_key=key,category='STOCK_PRICE_ACTION_MOVE',message=f"TradON · Stock Radar Movement {'Alert' if len(batch['rows'])==1 else 'Batch'}\n{names}\n{len(batch['rows'])} stocks · Closed candle {stamp:%d-%m-%Y %H:%M} IST\nAlbum {index+1}/{len(parts)} · Observed movement, not an entry instruction.",**({'photo':chunk[0]} if len(chunk)==1 else {'album':tuple(chunk)}))
        if result['failed'] or not (result['sent'] or result['skipped']):return False
        batch['next_part']=index+1;save_state(db,scope,state)
    for row in batch['rows']:state.setdefault('last_event',{})[row['symbol']]={'kind':row['event'],'at':now.timestamp()}
    state['checked_bar']=batch['candle'];state.pop('pending_movement_batch',None);state.pop('movement_batch_issue',None)
    save_state(db,scope,state);return True
