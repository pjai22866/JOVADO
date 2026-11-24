"""Cream Paper Saturday planner: compact tables over unchanged saved evidence."""
from collections import Counter
from datetime import datetime
from io import BytesIO
import re
from xml.sax.saxutils import escape
from app.services.planner_media import blocks

BG,PANEL,UP,DOWN,GOLD,INK='#F6F1E7','#FFFAF0','#2F7D4F','#C0392B','#B8860B','#2B2418'
CATEGORIES=('PRIORITY REVIEW','PREPARE & TRACK','HISTORICAL WATCH')

def parse_weekend(messages):
    category='Unclassified';rows=[];notes=[]
    for block in blocks(messages):
        block='\n'.join(line for line in block.splitlines() if not re.fullmatch(r'Part \d+/\d+',line.strip()))
        if not block:continue
        match=next((name for name in CATEGORIES if re.match(r'^\[[^]]+\] '+re.escape(name)+r' · \d+ cycles$',block)),None)
        if match:category=match;continue
        if not block.startswith('•'):
            if not block.startswith(('TradON • Weekend GCD','Part ')):notes.append(block)
            continue
        lines=block.splitlines();parts=[p.strip() for p in lines[0].removeprefix('•').strip().split(' · ')]
        row={'category':category,'raw':block,'symbol':parts[0],'detailed':len(lines)>=7,'lines':lines,'parts':parts}
        if row['detailed'] and len(lines)>=7:
            row.update(sector=parts[2] if len(parts)>2 else 'Unavailable',industry=' · '.join(parts[3:]) or 'Unavailable',price=parts[1] if len(parts)>1 else 'Unavailable')
            cycle=lines[1].split(' · ');row.update(direction=cycle[0],start=cycle[1] if len(cycle)>1 else None,window=cycle[2] if len(cycle)>2 else None)
        else:
            row['sector']=parts[1] if len(parts)>1 else 'Unavailable'
            cycle=parts[2] if len(parts)>2 else ''
            match=re.match(r'^(bullish|bearish) (\d{2}-\d{2}-\d{2})$',cycle,re.I)
            row.update(direction=match[1] if match else 'Pending',start=match[2] if match else None,window=None)
        if len(lines)>1 and not row['detailed']:notes.append('Additional source evidence: '+block)
        rows.append(row)
    return rows,notes

def summarize(rows,planning_day=None):
    count=Counter(r['category'] for r in rows);direction=Counter(str(r['direction']).lower() for r in rows)
    details=[r for r in rows if r['detailed']]
    aligned=sum(all(re.search(r'\b'+name+r' \[[^]]+\] ALIGNED\b',r['lines'][3]) for name in ('Daily','Weekly')) for r in details)
    missing=sum(any(s in r['raw'] for s in ('Unavailable','Pending','INSUFFICIENT')) for r in rows)
    if planning_day is not None:
        for r in rows:
            try:
                days=(datetime.strptime(r['start'],'%d-%m-%y').date()-planning_day).days
                r['window']='Next 7D' if 0<=days<7 else 'Following 7D' if 7<=days<14 else None
            except (ValueError,TypeError):r['window']=None
    return {'cycles':len(rows),'stocks':len({r['symbol'] for r in rows}),'categories':dict(count),'directions':dict(direction),'next7':sum(r['window']=='Next 7D' for r in rows),'following7':sum(r['window']=='Following 7D' for r in rows),'window_pending':sum(r['window'] is None for r in rows),'aligned_detailed':aligned,'detailed':len(details),'pending_evidence':missing}

def render_weekend_table(messages,title,subtitle):
    from reportlab.platypus import BaseDocTemplate,PageTemplate,Frame,NextPageTemplate,PageBreak,Paragraph,Spacer,LongTable,TableStyle,KeepTogether
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from pypdf import PdfReader
    for name,file in [('GcdTable','Arial.ttf'),('GcdTableBold','Arial Bold.ttf')]:
        if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,'/System/Library/Fonts/Supplemental/'+file))
    rows,notes=parse_weekend(messages)
    match=re.search(r'Weekend GCD · (\d{2}-\d{2}-\d{2}) to',messages[0] if messages else '')
    planning_day=datetime.strptime(match[1],'%d-%m-%y').date() if match else None
    summary=summarize(rows,planning_day)
    styles={key:ParagraphStyle(key,fontName='GcdTableBold' if key in ('head','title') else 'GcdTable',fontSize=size,leading=size+1.8,textColor=HexColor(GOLD if key in ('head','title') else INK),spaceAfter=3 if key=='title' else 0) for key,size in [('cell',7.5),('head',7.3),('title',11),('body',8.5)]}
    def cell(text,head=False):
        parts=[]
        for line in str(text).splitlines():
            tone=DOWN if any(w in line for w in ('CONFLICTING','FALLING','bearish')) else UP if any(w in line for w in ('ALIGNED','RISING','bullish')) else GOLD if any(w in line for w in ('MIXED','PARTIAL','Unavailable','Pending')) else INK
            parts.append(escape(line) if head else f'<font color="{tone}">{escape(line)}</font>')
        return Paragraph('<br/>'.join(parts),styles['head' if head else 'cell'])
    def table(heads,data,widths,pairs=False):
        t=LongTable([[cell(x,True) for x in heads],*[[cell(x) for x in row] for row in data]],colWidths=widths,repeatRows=1,hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),HexColor('#E7DDBF')),('BACKGROUND',(0,1),(-1,-1),HexColor(PANEL)),('LINEBELOW',(0,0),(-1,-1),.25,HexColor('#DDCFB3')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),1.2),('BOTTOMPADDING',(0,0),(-1,-1),1.2)]))
        if pairs:
            for index in range(2,len(data)+1,2):
                t.setStyle(TableStyle([('SPAN',(0,index),(-1,index)),('NOSPLIT',(0,index-1),(-1,index)),('BACKGROUND',(0,index),(-1,index),HexColor('#F1E8D6'))]))
        return t
    w,h=1190.55,841.89;margin=22;inner=w-2*margin;out=BytesIO()
    doc=BaseDocTemplate(out,pagesize=(w,h))
    story=[]
    story.append(Paragraph('PLANNER SUMMARY',styles['title']))
    story.append(table(['Cycles / stocks','Priority','Prepare','Historical','Bullish / Bearish'],[[f"{summary['cycles']} / {summary['stocks']}",summary['categories'].get(CATEGORIES[0],0),summary['categories'].get(CATEGORIES[1],0),summary['categories'].get(CATEGORIES[2],0),f"{summary['directions'].get('bullish',0)} / {summary['directions'].get('bearish',0)}"]],[inner*.22,inner*.16,inner*.16,inner*.20,inner*.26]))
    story.extend([Spacer(1,7),Paragraph(f"Start with {summary['categories'].get(CATEGORIES[0],0)} Priority Review cycles, then {summary['categories'].get(CATEGORIES[1],0)} Prepare & Track cycles. Historical Watch remains reference evidence. These are the existing planner groups, not new trade recommendations.",styles['body']),Spacer(1,5)])
    story.append(Paragraph(f"Daily and Weekly aligned: {summary['aligned_detailed']} of {summary['detailed']} detailed cards. Missing/insufficient evidence appears in {summary['pending_evidence']} cards; those are not failed signals. Starts in first 7 calendar days: {summary['next7']}; Following 7 calendar days: {summary['following7']}; window date pending/outside range: {summary['window_pending']}.",styles['body']))
    story.extend([Spacer(1,5),Paragraph('Reading guide: direction and start date identify the cycle. Historical years, win rate and return are sample evidence. Daily/Weekly, seasonality, delivery and OBV show confirmation. Read validation, adverse move, liquidity and next check before the live chart. All original fields remain in the tables; no combined success probability is calculated.',styles['body']),Spacer(1,10)])
    for category in (*CATEGORIES,'Unclassified'):
        selected=[r for r in rows if r['category']==category]
        if not selected:continue
        if category=='HISTORICAL WATCH':
            story.extend([NextPageTemplate('compact'),PageBreak()]);inner=(w-2*margin-16)/2
        story.append(Paragraph(f'{category} | {len(selected)} cycles',styles['title']))
        # Contiguous sector groups retain original stock ordering, rather than reranking evidence.
        groups=[]
        for r in selected:
            if not groups or groups[-1][0]!=r['sector']:groups.append((r['sector'],[]))
            groups[-1][1].append(r)
        for sector,members in groups:
            story.append(Paragraph(escape(sector)+f' | {len(members)} cycles',styles['title']))
            details=[r for r in members if r['detailed'] and len(r['lines'])>=7]
            if details:
                matrix=[]
                for r in details:
                    l=r['lines'];checks=[re.sub(r'\[[^]]+\] ','',x) for x in l[3].split(' · ')]
                    history=l[2].replace(' historical win',' win').replace(' · ','\n')
                    matrix.append([r['symbol']+'\n'+r['price']+'\n'+r['industry'],l[1].replace(' · ','\n'),history,'\n'.join(checks[:2]),checks[2] if len(checks)>2 else 'Seasonality Pending','\n'.join(checks[3:])+'\n'+l[4].split(' · ')[0],l[5].replace(' · ','\n'),l[4].split(' · ',1)[-1]])
                    matrix.append([r['symbol']+' | '+l[6]+(' | '+' | '.join(l[7:]) if l[7:] else ''),'','','','','','',''])
                story.append(table(['Stock / price / industry\n'+sector,'Side / start / window','History / returns','Daily / weekly','Seasonality','Delivery / OBV / date','Validation / adverse / risk','20D turnover'],matrix,[inner*f for f in (.20,.11,.13,.11,.09,.14,.13,.09)],pairs=True))
            compact=[r for r in members if r not in details]
            if compact:
                matrix=[]
                for r in compact:
                    p=r['parts'];matrix.append([r['symbol'],p[2] if len(p)>2 else r['raw'],p[3] if len(p)>3 else 'Pending',p[4] if len(p)>4 else 'Pending',p[5] if len(p)>5 else 'Pending',' · '.join(p[6:]) if len(p)>6 else 'Pending'])
                story.append(table(['Stock\n'+sector,'Side / start','Historical win','Years','Median return','Review command'],matrix,[inner*f for f in (.18,.22,.16,.08,.16,.20)]))
            story.append(Spacer(1,7))
    # Keep original sector-cluster and source metadata, compactly, without repeated message headers.
    unique=list(dict.fromkeys(notes))
    if unique:
        story.append(Paragraph('SOURCE CLUSTERS AND NOTES',styles['title']))
        story.append(table(['Original source note'],[[n] for n in unique],[inner]))
    def page(c,d):
        w,h=c._pagesize
        c.setFillColor(HexColor(BG));c.rect(0,0,w,h,fill=1,stroke=0);c.setFillColor(HexColor(GOLD));c.setFont('GcdTableBold',10);c.drawString(margin,h-24,'TradON')
        c.setFillColor(HexColor(INK));c.setFont('GcdTableBold',19);c.drawString(margin,h-47,title)
        c.setFont('GcdTable',8);c.drawString(margin,h-65,subtitle);c.setStrokeColor(HexColor('#DBCEB0'));c.line(margin,h-78,w-margin,h-78)
        c.setFont('GcdTable',6.8);c.drawString(margin,18,'Historical research only. Not an entry signal. Source dates and missing evidence remain explicit.');c.drawRightString(w-margin,18,str(d.page))
    templates=[]
    for name in ('detailed','compact'):
        pw,ph=1190.55,841.89
        count=2 if name=='compact' else 1;gap=16
        width=(pw-2*margin-gap*(count-1))/count
        frames=[Frame(margin+i*(width+gap),35,width,ph-128,id=name+str(i),leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0) for i in range(count)]
        templates.append(PageTemplate(id=name,frames=frames,onPage=page,pagesize=(pw,ph)))
    doc.addPageTemplates(templates);doc.build(story)
    data=out.getvalue();assert len(PdfReader(BytesIO(data)).pages)>0
    return data,summary
