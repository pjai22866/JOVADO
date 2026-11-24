"""Lossless presentation of the existing frozen planner text; no research rules."""
from io import BytesIO
from pathlib import Path
import hashlib,json,re,unicodedata
from xml.sax.saxutils import escape
from PIL import ImageDraw
from app.services.morning_brief_image import BG,PANEL,LINE,TEXT,MUTED,TEAL,GREEN,RED,AMBER,WIDTH,HEIGHT,_font
from app.services.sector_rotation_image import Page

# Emoji status meaning is retained as text, avoiding unsupported-font squares.
SYMBOLS={'🟢':'[Green]','🔴':'[Red]','🟡':'[Amber]','⚪':'[Neutral]','✅':'[Pass]','⚠️':'[Review]','📈':'[Bullish]','📉':'[Bearish]','💧':'[Liquidity]','📌':'[Cluster]','📚':'[Reference]','🗓️':'','🗓':'','📅':'','₹':'Rs ','—':'Pending','→':' -> ','↳':'  '}

def clean(value):
    for old,new in SYMBOLS.items():value=value.replace(old,new)
    return ''.join(c for c in value if unicodedata.category(c) not in ('So','Cf') and c!='\ufe0f').strip()

def blocks(messages):
    """Each original paragraph retained in original order, including source dates."""
    return [clean(part) for message in messages for part in message.split('\n\n') if part.strip()]

def fingerprint(messages):return hashlib.sha256(json.dumps(messages,ensure_ascii=False).encode()).hexdigest()

def wrap(draw,value,font,width):
    lines=[]
    for raw in value.splitlines():
        line=''
        for word in raw.split():
            # Break a single very long identifier only for layout; never truncate it.
            if draw.textlength(word,font=font)>width:
                pieces=[];piece=''
                for char in word:
                    if piece and draw.textlength(piece+char,font=font)>width:pieces.append(piece);piece=''
                    piece+=char
                if piece:pieces.append(piece)
            else:pieces=[word]
            for piece in pieces:
                trial=(line+' '+piece).strip()
                if line and draw.textlength(trial,font=font)>width:lines.append(line);line=piece
                else:line=trial
        lines.append(line)
    return lines

def plan_images(messages,title,subtitle):
    """Compact two-column cards, repeated context, no ellipsis or omitted rows."""
    draw=ImageDraw.Draw(__import__('PIL.Image',fromlist=['Image']).new('RGB',(1,1)))
    font=_font(20,False);left=48;gap=20;width=(WIDTH-left*2-gap)//2
    available=HEIGHT-320-120;line_height=27;max_lines=(available-36)//line_height
    cards=[]
    for block in blocks(messages):
        lines=wrap(draw,block,font,width-32)
        for start in range(0,len(lines),max_lines):cards.append(lines[start:start+max_lines])
    layouts=[];current=[];ends=[270,270]
    for card in cards:
        h=32+line_height*len(card);column=0 if ends[0]<=ends[1] else 1
        if ends[column]+h>HEIGHT-115:
            layouts.append(current);current=[];ends=[270,270];column=0
        current.append((left+column*(width+gap),ends[column],h,card));ends[column]+=h+14
    if current:layouts.append(current)
    images=[]
    for index,layout in enumerate(layouts,1):
        p=Page();p.text(left,34,'TradON',27,TEAL,True);p.text(WIDTH-left,39,f'{index} / {len(layouts)}',23,MUTED,anchor='rt')
        p.text(left,85,title,46,TEXT,True);p.text(left,155,subtitle,23,MUTED)
        p.line(left,206,WIDTH-left);p.text(left,223,'Historical planning evidence | Confirm current structure, participation and liquidity.',20,AMBER)
        for x,y,h,lines in layout:
            p.box(x,y,width,h)
            for i,line in enumerate(lines):
                color=GREEN if '[Green]' in line or '[Pass]' in line else RED if '[Red]' in line else AMBER if any(tag in line for tag in ('[Amber]','[Review]','Pending','Unavailable')) else TEXT
                p.text(x+16,y+16+i*line_height,line,20,color)
        p.line(left,HEIGHT-88,WIDTH-left)
        p.text(left,HEIGHT-66,'Selected planning summary. All stocks and original fields are retained in the complete PDF.',19,MUTED)
        p.text(left,HEIGHT-36,'Research planning only. Historical win rates are not future probabilities or entry instructions.',18,MUTED)
        out=BytesIO();p.image.save(out,format='PNG',optimize=True);images.append(out.getvalue())
    return tuple(images)

def monthly_summary(messages):
    """Five labelled views; all unabridged cards remain in the companion PDF."""
    titles=['MOST PRIORITY','PREPARE & TRACK','BULLISH F&O','BEARISH F&O','REMAINING MATCHES','BULLISH F&O INDEX','BEARISH F&O INDEX','HIGH LIQUIDITY','MEDIUM LIQUIDITY','LOW / UNVERIFIED LIQUIDITY','3-MONTH CONTINUITY']
    groups={};headings={};current=None;target='Target month: see dated source'
    for block in blocks(messages):
        if block.startswith('Target:'):target=block
        # Match category headings, never the same words inside a stock's evidence.
        match=next((name for name in titles if re.match(r'^(?:\[[^]]+\] )?'+re.escape(name)+r' · \d+ stocks$',block)),None)
        if match:current=match;groups.setdefault(match,[]);headings[match]=block
        elif current and block.startswith('•'):groups[current].append(block)
    scope='SUMMARY ONLY | Selected cards keep source ordering. Every stock and every original field is in the complete companion PDF.'
    def cards(name,limit):
        chosen=groups.get(name,[])[:limit]
        return headings.get(name,name+' - Pending')+'\n\n'+('\n\n'.join(chosen) if chosen else 'No candidates in this saved category. No substitutes inferred.')
    overview=target+'\n\n'+'\n'.join(headings.get(name,name+' - Pending') for name in titles[:5])+'\n\n'+scope+'\n\nHow to use: start with priority/prepare, check Daily/Weekly and Delivery/OBV dates, then review the chart. Historical returns and cycle overlap are context, not an entry instruction.'
    focus=cards('MOST PRIORITY',3)+'\n\n'+cards('PREPARE & TRACK',4)+'\n\n'+scope
    fno=cards('BULLISH F&O',3)+'\n\n'+cards('BEARISH F&O',3)+'\n\nSeasonal sign classifies these F&O lists; it does not establish current futures positioning. '+scope
    liquid='LIQUIDITY REFERENCE\n'+ '\n'.join(headings.get(name,name+' - Pending') for name in titles[7:10])+'\n\n'+cards('PREPARE & TRACK',2)+'\n\nLiquidity is the existing planner tier. Full liquidity name lists and each source date are in the PDF. '+scope
    continuation=cards('3-MONTH CONTINUITY',12)+'\n\nFull continuity list and all remaining matches are retained in the PDF. '+scope
    return [overview,focus,fno,liquid,continuation]


def plan_pdf(messages,title,subtitle,*,cream=False):
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import BaseDocTemplate,PageTemplate,Frame,Paragraph,Spacer,KeepTogether
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.colors import HexColor
    for name,file in [('Planner','Arial.ttf'),('PlannerBold','Arial Bold.ttf')]:
        if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,'/System/Library/Fonts/Supplemental/'+file))
    bg,panel,ink,accent=('#F6F1E7','#FFFAF0','#2B2418','#B8860B') if cream else (BG,PANEL,TEXT,TEAL)
    out=BytesIO();w,h=595.28,841.89;margin=24;gap=12;column=(w-2*margin-gap)/2
    style=ParagraphStyle('planner',fontName='Planner',fontSize=7.8,leading=11,textColor=HexColor(ink),backColor=HexColor(panel),borderPadding=8,spaceAfter=10,splitLongWords=True)
    def page(c,doc):
        c.setFillColor(HexColor(bg));c.rect(0,0,w,h,fill=1,stroke=0)
        c.setFillColor(HexColor(accent));c.setFont('PlannerBold',10);c.drawString(margin,h-27,'TradON')
        c.setFillColor(HexColor(ink));c.setFont('PlannerBold',18);c.drawString(margin,h-51,title)
        c.setFont('Planner',8);c.drawString(margin,h-70,subtitle)
        c.setStrokeColor(HexColor(accent));c.line(margin,h-83,w-margin,h-83)
        c.setFont('Planner',6.5);c.drawString(margin,20,'Research planning only. Historical evidence is not an entry signal. All original fields retained.')
        c.drawRightString(w-margin,20,str(doc.page))
    frames=[Frame(margin+i*(column+gap),38,column,h-138,id=f'column{i}',leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0) for i in range(2)]
    doc=BaseDocTemplate(out,pagesize=(w,h));doc.addPageTemplates(PageTemplate(id='planner',frames=frames,onPage=page))
    story=[]
    for block in blocks(messages):
        text='<br/>'.join(escape(line) for line in block.splitlines())
        paragraph=Paragraph(text,style)
        # Keep ordinary stock cards together; allow unusually long reference lists to flow.
        _,height=paragraph.wrap(column,10000)
        story.append(KeepTogether([paragraph]) if height<h-160 else paragraph)
    doc.build(story);return out.getvalue()

def freeze_media(directory,messages,title,subtitle,*,images=False,cream=False,summary_images=False,monthly_report=None):
    """Freeze bytes before any send; retries cannot silently change content."""
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True);manifest=directory/'manifest.json';signature=fingerprint(messages if monthly_report is None else [*messages,json.dumps(monthly_report,sort_keys=True)])
    layout='seasonality-mint-option-c-v1' if monthly_report is not None else 'gcd-table-v1' if cream and title=='Saturday GCD Planner' else 'planner-v1'
    if manifest.exists():
        saved=json.loads(manifest.read_text())
        if saved.get('layout','planner-v1')!=layout or saved.get('fingerprint')!=signature or saved.get('summary_images',False)!=summary_images:raise ValueError('Planner already frozen with a different source; review before sending')
        for name,digest in saved['sha256'].items():
            if hashlib.sha256((directory/name).read_bytes()).hexdigest()!=digest:raise ValueError('Prepared planner media changed; review before sending')
        return saved
    if monthly_report is not None:
        from app.services.seasonality_mint_media import render_pdf
        pdf=render_pdf(monthly_report)
    elif cream and title=='Saturday GCD Planner':
        from app.services.gcd_weekend_table import render_weekend_table
        pdf,_=render_weekend_table(messages,title,subtitle)
    else:pdf=plan_pdf(messages,title,subtitle,cream=cream)
    (directory/'planner.pdf').write_bytes(pdf)
    names=[]
    if images:
        if monthly_report is not None:
            from app.services.seasonality_mint_media import render_images
            rendered=render_images(monthly_report)
        elif summary_images:
            rendered=tuple(page for section,summary in zip(('Monthly overview','Priority & preparation','Bullish / Bearish F&O','Liquidity reference','3-month continuity'),monthly_summary(messages)) for page in plan_images([summary],section,subtitle))
        else:rendered=plan_images(messages,title,subtitle)
        for i,data in enumerate(rendered,1):
            name=f'page-{i:03}.png';(directory/name).write_bytes(data);names.append(name)
    saved={'layout':layout,'fingerprint':signature,'summary_images':summary_images,'pdf':'planner.pdf','images':names,'source_parts':len(messages),'sha256':{name:hashlib.sha256((directory/name).read_bytes()).hexdigest() for name in ['planner.pdf',*names]}}
    if monthly_report is not None:(directory/'report.json').write_text(json.dumps(monthly_report,indent=2))
    (directory/'source.json').write_text(json.dumps(messages,ensure_ascii=False));temporary=manifest.with_suffix('.tmp');temporary.write_text(json.dumps(saved,indent=2));temporary.replace(manifest)
    return saved

def deliver_planner(db,token,policy,*,messages,title,subtitle,key,category,legacy_prefix,images=False,cream=False,recipient_ids=None,monthly_report=None,send_pdf=True):
    """Preserve recipient routing; legacy uncertain or partial delivery requires review."""
    from sqlalchemy import select,or_
    from app.db.models.telegram import TelegramDelivery
    from app.services.telegram_alerts import _deliver_event,_eligible_recipients
    from app.services.local_reports import ROOT
    recipients=_eligible_recipients(db,policy)
    if recipient_ids is not None:recipients=[r for r in recipients if r.recipient_id in recipient_ids]
    allowed=set();legacy=0;review=0
    for recipient in recipients:
        uncertain=db.scalar(select(TelegramDelivery.delivery_id).where(TelegramDelivery.recipient_id==recipient.recipient_id,TelegramDelivery.event_key.startswith(key+':'),TelegramDelivery.status.in_(['SENDING','UNKNOWN'])).limit(1))
        if uncertain:review+=1;continue
        states=list(db.scalars(select(TelegramDelivery.status).where(TelegramDelivery.recipient_id==recipient.recipient_id,or_(*(TelegramDelivery.event_key.startswith(prefix) for prefix in (legacy_prefix if isinstance(legacy_prefix,tuple) else (legacy_prefix,)))))))
        if any(s in ('SENDING','UNKNOWN') for s in states) or (any(s=='SENT' for s in states) and sum(s=='SENT' for s in states)!=len(messages)):review+=1
        elif states and all(s=='SENT' for s in states):legacy+=1
        else:allowed.add(recipient.recipient_id)
    if not allowed:return {'status':'DELIVERY_REVIEW' if review else 'ALREADY_DELIVERED' if legacy else 'NO_RECIPIENTS','sent':0,'legacy_delivered':legacy,'review':review}
    directory=ROOT/'planners'/key.replace(':','-')
    media=freeze_media(directory,messages,title,subtitle,images=images,cream=cream,summary_images=images,monthly_report=monthly_report)
    outcomes=[]
    if images:
        for start in range(0,len(media['images']),10):
            names=media['images'][start:start+10];pages=tuple((directory/name).read_bytes() for name in names)
            result=_deliver_event(db,token,policy,event_key=f'{key}:images:{start//10+1}',category=category,message=f'TradON | {title}\n{subtitle}\nPages {start+1}-{start+len(pages)} of {len(media["images"])}. '+('Complete planner PDF follows.' if send_pdf else 'Seasonal shortlist; technical alignment is shown separately.'),recipient_ids=allowed,**({'photo':pages[0]} if len(pages)==1 else {'album':pages}))
            outcomes.append(result)
            if result['failed'] or not (result['sent'] or result['skipped']):return {'status':'RETRY','events':outcomes}
    if not send_pdf:
        return {'status':'DELIVERY_REVIEW' if review else 'READY','events':outcomes,'image_pages':len(media['images']),'source_parts':media['source_parts'],'legacy_delivered':legacy,'review':review}
    result=_deliver_event(db,token,policy,event_key=key+':pdf',category=category,message=f'TradON | {title}\n{subtitle}\nComplete planner: all eligible stock rows, evidence fields, sector groups and reference lists. Research planning only.',recipient_ids=allowed,document=(key.replace(':','-')+'.pdf',(directory/media['pdf']).read_bytes()))
    outcomes.append(result)
    return {'status':'DELIVERY_REVIEW' if review else 'RETRY' if result['failed'] else 'READY','events':outcomes,'image_pages':len(media['images']),'source_parts':media['source_parts'],'legacy_delivered':legacy,'review':review}
