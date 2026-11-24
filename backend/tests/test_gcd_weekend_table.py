from io import BytesIO
from datetime import date
from pypdf import PdfReader
from app.services.gcd_weekend_table import parse_weekend,summarize,render_weekend_table

SOURCE=['TradON • Weekend GCD · 21-11-26 to 04-12-26\nData as of: 20-11-26\n\n🟢 PRIORITY REVIEW · 1 cycles\n\n• TEST · ₹123.45 · Healthcare · Pharmaceuticals\nbullish · 23-11-26 · Next 7D\n6Y · 83.3% historical win · median 4.56% · avg 12.34%\nDaily 🟢 ALIGNED · Weekly 🟢 ALIGNED · Seasonality 🟡 PARTIAL · Delivery 🟢 RISING · OBV 🔴 FALLING\nDelivery as of 20-11-26 · 20D turnover ₹12,345,678\nValidation: VALIDATED · Worst adverse 9.87% · Risk VARIABLE\nNext check: Seasonality: PARTIAL, OBV: FALLING\n\n⚪ HISTORICAL WATCH · 1 cycles\n\n• TEST · Healthcare · bearish 02-12-26 · 66.7% win · 3Y · median 1.23% · /gcd TEST\nPart 1/1']

def test_parser_and_summary_keep_cycles_separate_from_unique_stocks():
 rows,notes=parse_weekend(SOURCE);s=summarize(rows,date(2026,11,21))
 assert len(rows)==2 and rows[0]['detailed'] and not rows[1]['detailed']
 assert s['cycles']==2 and s['stocks']==1
 assert s['directions']=={'bullish':1,'bearish':1}
 assert s['next7']==1 and s['following7']==1 and s['window_pending']==0
 assert s['aligned_detailed']==1 and s['detailed']==1

def test_pdf_retains_every_detail_and_repeats_table_headers():
 pdf,s=render_weekend_table(SOURCE,'Saturday GCD Planner','20 Nov 2026 completed evidence')
 text=' '.join(' '.join(p.extract_text().split()) for p in PdfReader(BytesIO(pdf)).pages)
 for value in ('TEST','Healthcare','Pharmaceuticals','123.45','23-11-26','Next 7D','6Y','83.3%','4.56%','12.34%','Daily ALIGNED','Weekly ALIGNED','Seasonality PARTIAL','Delivery RISING','OBV FALLING','20-11-26','12,345,678','VALIDATED','9.87%','VARIABLE','Next check: Seasonality: PARTIAL, OBV: FALLING','02-12-26','66.7%','3Y','1.23%','/gcd TEST'):
  assert value in text,value
 assert 'PLANNER SUMMARY' in text and 'Historical win' in text

def test_unfamiliar_evidence_is_retained_in_source_notes():
 source=['• OTHER · Sector · bullish 23-11-26\nNew field 9876\nPart 1/1']
 rows,notes=parse_weekend(source)
 assert rows[0]['symbol']=='OTHER' and any('New field 9876' in n for n in notes)
