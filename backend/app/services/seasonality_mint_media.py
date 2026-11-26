"""Mint Fresh sector tables: complete PDF and clearly selected summary images."""
from io import BytesIO
from collections import Counter
from calendar import month_abbr
from datetime import date
from xml.sax.saxutils import escape
from app.services.sector_rotation_image import Page
from app.services.morning_brief_image import _font
BG,PANEL,UP,DOWN,TEAL,INK='#EAF6F1','#FBFFFD','#1F8A5F','#D1495B','#0F8B8D','#14312A'
LINE='#CFE5DA'

def n(v,unit='',signed=False):return ('Pending' if v is None else (f'{v:+.2f}' if signed else f'{v:.2f}')+unit)
def season(r):
 from app.services.monthly_seasonality_plan import seasonal_evidence
 e=seasonal_evidence(r)
 return f"{e['seasonal_side']} | {e['seasonal_strength']} | {r['years']}Y\nPositive {r.get('positive_years','Pending')} / Negative {r.get('negative_years','Pending')} / Flat {r.get('flat_years','Pending')}\nDirectional consistency {n(e['directional_consistency'],'%')}\nAvg {n(r['avg_return'],'%',True)} | Median {n(r['median_return'],'%',True)}\nBest {n(r['best_return'],'%',True)} | Worst {n(r['worst_return'],'%',True)}"

def fno(r):
 if r.get('fno_eligible') is None:
  reference='member' if r.get('fno_reference') is True else 'non-member' if r.get('fno_reference') is False else 'Pending'
  return 'Current Pending\nRef '+reference+' '+str(r.get('fno_as_of') or 'Pending')
 return ('Eligible' if r['fno_eligible'] else 'Not in dated file')+'\nData '+str(r.get('fno_as_of') or 'Pending')

def gcd(r):
 g=r.get('gcd') or {};return f"{g.get('state') or g.get('status') or 'Pending'} | {g.get('start_date') or 'Pending'}\nData {g.get('data_as_of') or 'Pending'} | Target overlap {'Yes' if r['gcd_overlap'] else 'Not confirmed'}"
def continuity(r):return '\n'.join(f"{month_abbr[x['month']]} {n(x['avg_return'],'%',True)} avg | {n(x['win_rate'],'%')} | {x['years']}Y" for x in r['continuity'])

def render_pdf(report):
 from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,LongTable,TableStyle,KeepTogether
 from reportlab.lib.styles import ParagraphStyle
 from reportlab.lib.colors import HexColor
 from reportlab.pdfbase import pdfmetrics
 from reportlab.pdfbase.ttfonts import TTFont
 for name,file in [('Mint','Arial.ttf'),('MintBold','Arial Bold.ttf')]:
  if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,'/System/Library/Fonts/Supplemental/'+file))
 styles={k:ParagraphStyle(k,fontName='MintBold' if k in ('head','title') else 'Mint',fontSize=size,leading=size+2,textColor=HexColor(TEAL if k in ('head','title') else INK),spaceAfter=5 if k=='title' else 0) for k,size in [('body',9),('cell',8),('head',8),('title',12)]}
 def cell(value,head=False):
  parts=[]
  for line in str(value).splitlines():
   tone=DOWN if any(word in line for word in ('BEARISH','FALLING','WEAK_SEASON')) or line.startswith('-') else UP if any(word in line for word in ('BULLISH','RISING','PRIORITY','CONSISTENT')) else INK
   parts.append(escape(line) if head else f'<font color="{tone}">{escape(line)}</font>')
  return Paragraph('<br/>'.join(parts),styles['head' if head else 'cell'])
 def table(heads,rows,widths,pairs=False):
  t=LongTable([[cell(h,True) for h in heads],*[[cell(v) for v in row] for row in rows]],colWidths=widths,repeatRows=1,hAlign='LEFT');t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),HexColor('#D4EDE3')),('BACKGROUND',(0,1),(-1,-1),HexColor(PANEL)),('LINEBELOW',(0,0),(-1,-1),.3,HexColor(LINE)),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),6),('RIGHTPADDING',(0,0),(-1,-1),6),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]));
  if pairs:
   for index in range(2,len(rows)+1,2):t.setStyle(TableStyle([('SPAN',(0,index),(-1,index)),('NOSPLIT',(0,index-1),(-1,index)),('BACKGROUND',(0,index),(-1,index),HexColor('#E0F1E9'))]))
  return t
 out=BytesIO();w,h=1190.55,841.89;inner=w-44
 doc=SimpleDocTemplate(out,pagesize=(w,h),leftMargin=22,rightMargin=22,topMargin=85,bottomMargin=35)
 counts=report['counts'];story=[Paragraph('MONTHLY PLANNING SUMMARY',styles['title'])]
 story.append(table(['Seasonal universe','Eligible liquid equities','Excluded / pending','Priority / Prepare','Limited history (<5Y)'],[[counts['seasonal_universe'],counts['eligible'],counts['excluded'],f"{counts['categories'].get('PRIORITY',0)} / {counts['categories'].get('PREPARE',0)}",counts['limited_history']]],[inner/5]*5))
 excluded=', '.join(f'{k}: {v}' for k,v in counts['excluded_by_reason'].items())
 for value in [f"Gate: prior-20-regular-session average turnover >= Rs 5 Cr/day; dated normal EQ settlement and confirmed equity ISIN. Exclusions: {excluded or 'None'}.",
  'Planning order: consistent seasonal evidence -> sector breadth -> current Daily/Weekly and participation -> live chart and risk. High win rate is a sample statistic, not a forecast. Best historical return is one past month, not expected upside or an intramonth high.',
  'Delivery 5D and 20D are shared volume-weighted inclusive windows; quantity and volume ratios use the shared prior-20-session baseline. Missing confirmation remains Pending, not a failed seasonal match. F&O lists describe the sign of historical seasonal returns, not live OI positioning.']:
  story.extend([Spacer(1,5),Paragraph(escape(value),styles['body'])])
 story.extend([Spacer(1,10),Paragraph('SECTOR BREADTH | eligible liquid-equity denominator',styles['title'])])
 story.append(table(['Sector','Eligible','Positive median','Negative median','Flat median','Consistent (5Y+)','Priority'],[[r[k] for k in ('sector','eligible','positive','negative','flat','consistent','priority')] for r in report['sectors']],[inner*f for f in (.28,.12,.12,.12,.12,.12,.12)]))
 for key,title in [('consistent','CONSISTENT SEASONAL PERFORMERS'),('typical_move','LARGER TYPICAL POSITIVE MOVES | ranked by median'),('weak_season','WEAK HISTORICAL SEASONS | ranked by negative median'),('best_historical','BEST SINGLE HISTORICAL MONTH | reference only')]:
  rows=report['highlights'][key]
  story.extend([Spacer(1,10),Paragraph(title+' | minimum five observations',styles['title'])])
  story.append(table(['Stock / sector','Years / positive frequency','Average / median','Best / worst','Current category'],[[r['symbol']+' / '+r['sector'],f"{r['years']}Y / {n(r['win_rate'],'%')}",n(r['avg_return'],'%',True)+' / '+n(r['median_return'],'%',True),n(r['best_return'],'%',True)+' / '+n(r['worst_return'],'%',True),r['category']] for r in rows] or [['No qualifying observations','Pending','Pending','Pending','Pending']],[inner*f for f in (.28,.15,.20,.20,.17)]))
 for sector in report['sectors']:
  rows=[r for r in report['rows'] if r['sector']==sector['sector']]
  story.extend([Spacer(1,12),Paragraph(escape(sector['sector'])+f" | {len(rows)} eligible stocks | {sector['consistent']} consistent | {sector['priority']} priority",styles['title'])])
  matrix=[]
  for r in rows:
   badges=[r['category'],r.get('season_side','Pending')+' season']+(['CONSISTENT'] if r['consistent'] else [])+(['LIMITED HISTORY'] if r['limited_history'] else [])
   matrix.append([r['symbol']+'\n'+r['industry']+'\nRs '+n(r['price'])+'\nAvg turnover Rs '+n(r['turnover_cr'])+' Cr',season(r),r['daily']+'\nWeekly '+r['weekly']+'\nWeekly data '+str(r.get('weekly_as_of') or 'Pending'),r['delivery_trend']+' / OBV '+r['obv']+'\n5D '+n(r['delivery_5d'],'%')+' / 20D '+n(r['delivery_20d'],'%')+'\n10D '+n(((r.get('delivery_windows') or {}).get('10') or {}).get('weighted_pct'),'%')+' / 15D '+n(((r.get('delivery_windows') or {}).get('15') or {}).get('weighted_pct'),'%')+'\nContinuity '+str((r.get('delivery_continuity') or {}).get('label') or 'Pending')+'\nPrice 5D '+n((r.get('price_returns') or {}).get('5'),'%',True)+'\nQuantity '+n(r['quantity_ratio'],'x')+' / Volume '+n(r['volume_ratio'],'x')+'\nDivergence '+r['divergence']+'\nData '+r['delivery_as_of'],fno(r)+'\nGCD '+gcd(r),continuity(r),'; '.join(badges)+'\nNext check: '+r['next_check']])
  story.append(table(['Stock / industry / liquidity\n'+sector['sector'],'Seasonality | direction / counts / returns','Daily / Weekly','Delivery / OBV / volume','F&O / GCD | dated references','Three-month evidence','Category / next check'],matrix,[inner*f for f in (.17,.17,.12,.17,.15,.12,.10)]))
 story.extend([Spacer(1,10),Paragraph('REFERENCE INDEXES | no stocks duplicated in the complete tables',styles['title'])])
 for key,label in [('bullish_fno','F&O with positive seasonal average'),('bearish_fno','F&O with negative seasonal average')]:
  names=', '.join(r['symbol'] for r in report['highlights'][key]) or 'No confirmed same-session members'
  story.append(Paragraph(escape(label+': '+names),styles['body']));story.append(Spacer(1,6))
 names=', '.join(r['symbol'] for r in report['rows'] if r['three_month_positive']) or 'None'
 story.append(Paragraph(escape('Positive average and median in all three months: '+names),styles['body']))
 def page(c,d):
  c.setFillColor(HexColor(BG));c.rect(0,0,w,h,fill=1,stroke=0);c.setFillColor(HexColor(TEAL));c.setFont('MintBold',10);c.drawString(22,h-22,'TradON')
  c.setFillColor(HexColor(INK));c.setFont('MintBold',20);c.drawString(22,h-46,'Monthly Seasonality Planner | '+report['target'][:7]);c.setFont('Mint',8);c.drawString(22,h-64,f"Data as of {report['as_of']} | Completed monthly history through {report['history_through']} | Mint Fresh")
  c.setFont('Mint',7);c.drawString(22,18,'Historical planning only. Not a trade instruction. All eligible stocks retained; ETF / fund, T2T and non-qualifying liquidity excluded.');c.drawRightString(w-22,18,str(d.page))
 doc.build(story,onFirstPage=page,onLaterPages=page);return out.getvalue()

def next_months(r):
 from app.services.monthly_seasonality_plan import seasonal_evidence
 lines=[]
 for x in r.get('continuity',[])[1:3]:
  e=seasonal_evidence(x);side={'BULLISH':'BULL','BEARISH':'BEAR'}.get(e['seasonal_side'],e['seasonal_side'])
  if e['seasonal_strength']=='LIMITED_HISTORY':side+='*'
  frequency=(' '+n(e['directional_consistency'],'%')) if e['directional_consistency'] is not None else ''
  year=(' '+str(x['target_year'])) if x.get('target_year') else ''
  lines.append(f"{month_abbr[x['month']]}{year} {side}{frequency} {x['years']}Y")
  lines.append('Med '+n(x.get('median_return'),'%',True)+' / Avg '+n(x.get('avg_return'),'%',True))
 return '\n'.join(lines) or 'Next two months Pending'


def trend_symbol(value):
 if value in ('BULLISH','RISING','IMPROVING'):return '↑',UP
 if value in ('BEARISH','FALLING','WEAKENING'):return '↓',DOWN
 if value in ('STABLE','FLAT','NEUTRAL'):return '→',TEAL
 if value in (None,'PENDING','UNKNOWN'):return '?',INK
 return '↔',INK


def delivery_outcome(row):
 """A concise reading of quantity continuity and price; never buyer identity."""
 from app.services.monthly_seasonality_plan import reading_state
 c=row.get('delivery_continuity') or {};label=c.get('label','PENDING')
 if label=='PENDING':return 'Delivery evidence pending'
 if label=='SINGLE_DAY_SPIKE':return 'One-day spike; continuity unconfirmed'
 if label in ('FADING_STRENGTH','PERSISTENT_WEAKNESS'):return 'Quantity participation weakening'
 state=reading_state(row)
 if label in ('SUSTAINED_IMPROVEMENT','NEW_RECOVERY'):
  if state['current_alignment']=='ALIGNED':return state['seasonal_side'].title()+' season + activity supported'
  if state['current_alignment']=='CONFLICT':return 'Activity present; technicals oppose season'
  return 'Activity recovering; confirmation incomplete'
 if state['current_alignment']=='CONFLICT':return 'Mixed activity; technicals oppose season'
 return 'Mixed quantity activity; inspect chart'


def draw_symbol(p,x,y,value):
 symbol,color=trend_symbol(value)
 p.draw.ellipse((x,y+9,x+9,y+18),fill=color);p.text(x+15,y,symbol,29,color,True)


def render_images(report):
 from app.services.planner_media import wrap
 def start(title,index):
  p=Page(background=BG,panel=PANEL,line=LINE);p.text(48,34,'TradON | Mint Fresh | '+('Early Watch' if report.get('report_phase')=='early' else 'Month-start Update' if report.get('report_phase')=='start' else 'Monthly Plan'),27,TEAL,True);p.text(1452,40,f'{index} / 4',22,INK,anchor='rt');p.text(48,86,title,43,INK,True)
  p.text(48,151,f"For {date.fromisoformat(report['target']):%B %Y} | Completed data {report['as_of']} | History through {report['history_through']}",22,INK);p.line(48,196,1452)
  return p
 def table(p,y,title,heads,rows,widths,body_size=20):
  p.text(48,y,title,25,TEAL,True);y+=42;xs=[48]
  for width in widths:xs.append(xs[-1]+width)
  p.box(48,y,1404,45)
  for x,h in zip(xs,heads):p.text(x+10,y+12,h,19,TEAL,True)
  y+=49
  for row in rows:
   leading=body_size+5
   lines=[wrap(p.draw,str(v),_font(body_size,False),width-20) for v,width in zip(row,widths)];height=max(len(v) for v in lines)*leading+14
   assert y+height<1490,'Summary table exceeds canvas; reduce explicitly selected preview rows'
   p.box(48,y,1404,height)
   for x,values in zip(xs,lines):
    for i,line in enumerate(values):p.text(x+10,y+8+i*leading,line,body_size,DOWN if line.startswith('-') else INK)
   y+=height+4
  return y+18
 def finish(p):
  p.line(48,1510,1452);p.text(48,1532,'Selected seasonal leaders; all eligible stocks and full evidence are retained in the local complete report.',20,INK);p.text(48,1571,'Historical returns are not a forecast. Best month is a past close-to-close return, not intramonth upside.',19,INK)
  b=BytesIO();p.image.save(b,format='PNG',optimize=True);return b.getvalue()

 from app.services.monthly_seasonality_plan import image_shortlists,focus_picks,reading_state,seasonal_evidence
 groups=image_shortlists(report['rows']);focus=focus_picks(report['rows'])
 images=[];c=report['counts'];p=start('Monthly seasonal direction & focus',1)
 totals=Counter(seasonal_evidence(r)['seasonal_strength'] for r in report['rows'])
 y=table(p,223,'Historical calendar-month evidence | current technicals do not change seasonal bias',['Liquid equities','Strong bullish','Strong bearish','Mild / Mixed / <5Y'],[[c['eligible'],groups['bullish']['strong'],groups['bearish']['strong'],f"{totals['MILD']} / {totals['MIXED']} / {totals['LIMITED_HISTORY']}"]],[351]*4)
 sectors=report['sectors'];sector_rows=[]
 for i in range(0,len(sectors),2):
  cells=[]
  for sector in sectors[i:i+2]:
   members=[r for r in report['rows'] if r['sector']==sector['sector']]
   bull=sum(seasonal_evidence(r)['seasonal_side']=='BULLISH' and seasonal_evidence(r)['seasonal_strength']=='STRONG' for r in members)
   bear=sum(seasonal_evidence(r)['seasonal_side']=='BEARISH' and seasonal_evidence(r)['seasonal_strength']=='STRONG' for r in members)
   cells.extend([sector['sector'],f"{bull} / {bear} / {sector['eligible']}"])
  sector_rows.append(cells+['',''] if len(cells)==2 else cells)
 y=table(p,y,'Sector map | strong bullish / strong bearish / eligible',['Sector','Bull / Bear / All','Sector','Bull / Bear / All'],sector_rows or [['Pending']*4],[450,252,450,252])
 y=table(p,y,f"Focus 3-4 | {focus['evaluated']} scanned, {focus['qualified']} qualify | max 2 per sector",['Stock / seasonal side','Why watch','Current technical status'],[[r['symbol']+' / '+r['seasonal_side'],r['focus_reason']+'\n'+' | '.join(next_months(r).splitlines()[::2]),reading_state(r)['current_alignment']+'\n'+r['focus_next']] for r in focus['rows']] or [['No qualifying focus','No forced picks','Wait for dated activity evidence']],[300,550,554])
 p.text(48,y,'Strong = >=5 years, >=70% same-direction months, agreeing median/average. Delivery is participation.',20,INK)
 images.append(finish(p))
 def fno_badge(r):return 'F&O' if r.get('fno_eligible') is True else 'F&O Pending' if r.get('fno_eligible') is None else 'Cash'
 def year_counts(r):return f"{r['years']}Y | +{r.get('positive_years','?')} / -{r.get('negative_years','?')} / ={r.get('flat_years','?')}"
 for index,key,title in [(2,'bullish','Bullish seasonal leaders'),(3,'bearish','Bearish seasonal leaders')]:
  p=start(title,index);g=groups[key]
  p.text(48,224,f"{len(g['rows'])} selected / {g['total']} directional stocks | {g['strong']} strong | no technical exclusion",24,TEAL,True)
  y=270
  for r in g['rows']:
   state=reading_state(r);e=seasonal_evidence(r);tone=UP if e['seasonal_side']=='BULLISH' else DOWN
   p.box(48,y,1404,128);p.draw.rounded_rectangle((48,y,55,y+128),radius=3,fill=tone)
   p.text(68,y+9,r['symbol'],23,INK,True)
   sector_lines=wrap(p.draw,r['sector'],_font(17,False),220)
   for j,v in enumerate(sector_lines):p.text(68,y+39+j*20,v,17,INK)
   p.text(68,y+79,e['seasonal_side']+' / '+state['current_alignment'],17,tone,True)
   p.text(68,y+104,fno_badge(r),16,INK)
   values=[r['seasonal_strength']+' '+n(r['directional_consistency'],'%')+' | '+str(r['years'])+'Y',f"+{r.get('positive_years','?')} / -{r.get('negative_years','?')} / ={r.get('flat_years','?')}",'Med '+n(r['median_return'],'%',True)+' / Avg '+n(r['avg_return'],'%',True),'Best '+n(r['best_return'],'%',True)+' / Worst '+n(r['worst_return'],'%',True),r.get('selection_reason','')]
   for j,v in enumerate(values):p.text(310,y+8+j*23,v,17,INK)
   for j,v in enumerate(next_months(r).splitlines()):p.text(694,y+10+j*25,v,18,INK)
   for xx,label,value in [(1095,'D',r['daily']),(1175,'W',r['weekly']),(1255,'OBV',r['obv']),(1350,'Delivery',r['delivery_trend'])]:
    p.text(xx,y+10,label,17,TEAL,True);draw_symbol(p,xx-8,y+36,value)
   outcome=wrap(p.draw,delivery_outcome(r),_font(17,False),352)
   for j,v in enumerate(outcome):p.text(1080,y+83+j*21,v,17,TEAL)
   y+=134
  p.text(48,1360,'↑ bullish/rising   ↓ bearish/falling   → stable/neutral   ↔ mixed   ? pending | D Daily · W Weekly',21,TEAL,True)
  p.text(48,1394,'Delivery arrow = weighted-share trend. Outcome checks quantity continuity separately; no entry signal.',20,INK)
  p.text(48,1426,'+ / - / = year counts. Next 2 months are historical patterns; * = <5 years. Best/worst retained as reference.',19,INK)
  latest_fo=max((r.get('fno_as_of') or '' for r in report['rows']),default='')
  if latest_fo<report['as_of']:p.text(48,1458,'F&O membership Pending: latest dated file '+(latest_fo or 'unavailable')+'. Cash equities remain included.',19,INK)
  images.append(finish(p))
 p=start('Delivery activity before the seasonal month',4)
 selected=list(focus['rows']);used={r['symbol'] for r in selected}
 # Fill the review table with leaders from both sides; no activity gate hides a seasonal leader.
 for i in range(8):
  for key in ('bullish','bearish'):
   group=groups[key]['rows']
   if i<len(group) and group[i]['symbol'] not in used and len(selected)<8:
    selected.append(group[i]);used.add(group[i]['symbol'])
 rows=[]
 for r in selected:
  e=seasonal_evidence(r);windows=r.get('delivery_windows') or {};ct=r.get('delivery_continuity') or {}
  delivery='5D '+n((windows.get('5') or {}).get('weighted_pct'),'%')+' | 10D '+n((windows.get('10') or {}).get('weighted_pct'),'%')+'\n15D '+n((windows.get('15') or {}).get('weighted_pct'),'%')+' | 20D '+n((windows.get('20') or {}).get('weighted_pct'),'%')
  checked=ct.get('checked_days');above=ct.get('above_baseline_days')
  activity=str(ct.get('label') or 'PENDING').replace('_',' ')+'\nQty above baseline '+(f"{above}/{checked} checked" if checked is not None else 'Pending')+'\nQty '+n(r['quantity_ratio'],'x')+' | Vol '+n(r['volume_ratio'],'x')+'\nLargest day '+n(ct.get('largest_day_share_pct'),'%')
  rows.append([r['symbol']+' / '+e['seasonal_side']+'\n'+r['sector'],delivery,activity,'Price 5D '+n((r.get('price_returns') or {}).get('5'),'%',True)+'\nOBV '+r['obv']+'\nDivergence '+r.get('divergence','PENDING')+'\n'+delivery_outcome(r)])
 y=table(p,223,'Focus stocks first, then bullish/bearish leaders | 8 selected | completed-session delivery',['Stock / seasonal side','Weighted delivery share','Quantity continuity / activity','Price / OBV'],rows or [['Pending']*4],[340,370,390,304],body_size=18)
 p.text(48,y,'Increasing delivery share alone is not accumulation. Read quantity, price and volume together.',20,INK)
 p.text(48,y+32,'Current chart direction may oppose the historical seasonal month. This is a planning shortlist, not an entry call.',20,INK)
 images.append(finish(p));return tuple(images)
