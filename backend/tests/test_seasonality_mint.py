from datetime import date
from app.services.monthly_seasonality_plan import equity_gate,classify,highlights

ASOF=date(2026,11,23)
def fact(**kw):return {'as_of':str(ASOF),'close':100,'regime':'NORMAL','series':'EQ','average_turnover_cr':5,**kw}
def row(**kw):
 values={'symbol':'ABC','sector':'Test','years':5,'win_rate':80,'avg_return':6,'median_return':5,'best_return':20,'worst_return':-4,'daily':'BULLISH','weekly':'BULLISH','delivery_trend':'STABLE','obv':'RISING','fno_eligible':True,**kw}
 # Synthetic fixtures explicitly define zero flat observations unless overridden.
 positive=round(values['years']*values['win_rate']/100)
 values={'positive_years':positive,'negative_years':values['years']-positive,'flat_years':0,**values}
 return classify(values)

def test_confirmed_equity_and_dated_liquidity_are_required():
 assert equity_gate({'key':'NSE_EQ|INE000000001'},fact(),ASOF)=='ELIGIBLE'
 assert equity_gate({'key':'NSE_EQ|INF000000001'},fact(),ASOF)=='NON_EQUITY_ETF_FUND'
 assert equity_gate({},fact(),ASOF)=='INSTRUMENT_PENDING'
 assert equity_gate({'key':'NSE_EQ|INE000000001'},fact(series='BE',regime='T2T'),ASOF)=='T2T'
 assert equity_gate({'key':'NSE_EQ|INE000000001'},fact(average_turnover_cr=4.999),ASOF)=='BELOW_LIQUIDITY'
 assert equity_gate({'key':'NSE_EQ|INE000000001'},fact(average_turnover_cr=None),ASOF)=='LIQUIDITY_PENDING'
 assert equity_gate({'key':'NSE_EQ|INE000000001'},fact(as_of='2026-11-20'),ASOF)=='PRICE_PENDING_STALE'

def test_sample_size_and_confirmations_are_not_inferred():
 assert row()['category']=='PRIORITY'
 assert row(weekly='PENDING')['category']=='PREPARE'
 assert row(years=1,win_rate=100)['consistent'] is False
 assert row(years=1,win_rate=100)['limited_history'] is True
 assert row(median_return=-2)['seasonal_side']=='MIXED'

def test_typical_move_ranking_does_not_use_one_outlier_best_month():
 a=row(symbol='TYPICAL',median_return=7,best_return=15)
 b=row(symbol='OUTLIER',median_return=1,best_return=200)
 c=row(symbol='SMALL',years=1,win_rate=100,median_return=30,best_return=500)
 h=highlights([a,b,c])
 assert h['typical_move'][0]['symbol']=='TYPICAL'
 assert h['best_historical'][0]['symbol']=='OUTLIER'
 assert all(r['symbol']!='SMALL' for key in ('consistent','typical_move','best_historical') for r in h[key])

def test_liquidity_threshold_uses_unrounded_input_and_negative_season_checks():
 assert equity_gate({'key':'NSE_EQ|INE000000001'},fact(average_turnover_cr=4.999999),ASOF)=='BELOW_LIQUIDITY'
 bearish=row(win_rate=20,median_return=-2,avg_return=-1,daily='BEARISH',weekly='BEARISH',obv='FALLING')
 assert bearish['season_side']=='BEARISH'
 assert 'Review bearish chart' in bearish['next_check']

def test_mint_pdf_and_four_summary_images_retain_eligible_evidence():
 from app.services.seasonality_mint_media import render_pdf,render_images
 from io import BytesIO
 from pypdf import PdfReader
 from PIL import Image
 r=row();r.update(industry='Industry',price=123.45,turnover_cr=7.89,weekly_as_of='2026-11-23',delivery_5d=60,delivery_20d=50,quantity_ratio=1.5,volume_ratio=2.5,divergence='NONE',delivery_as_of='2026-11-23',fno_as_of='2026-11-23',gcd={'state':'UPCOMING','start_date':'2026-12-02','data_as_of':'2026-11-23'},gcd_overlap=True,continuity=[{'month':m,'years':5,'avg_return':6,'median_return':5,'win_rate':80} for m in (12,1,2)],three_month_positive=True)
 report={'target':'2026-12-01','as_of':'2026-11-23','history_through':'2026-10-31','counts':{'seasonal_universe':3,'eligible':1,'excluded':2,'excluded_by_reason':{'T2T':1,'NON_EQUITY_ETF_FUND':1},'categories':{'PRIORITY':1},'limited_history':0},'sectors':[{'sector':'Test','eligible':1,'positive':1,'negative':0,'flat':0,'consistent':1,'priority':1}],'rows':[r],'highlights':highlights([r])}
 text=' '.join(' '.join(p.extract_text().split()) for p in PdfReader(BytesIO(render_pdf(report))).pages)
 for value in ('ABC','Industry','123.45','7.89','80.00%','20.00%','-4.00%','60.00%','50.00%','1.50x','2.50x','UPCOMING','2026-12-02','2026-11-23','Next check','Three-month evidence','SECTOR BREADTH'):
  assert value in text,value
 pages=render_images(report)
 assert len(pages)==4 and all(Image.open(BytesIO(p)).size==(1500,1620) for p in pages)


def test_image_leaders_keep_unaligned_high_win_and_high_median_stocks():
 from app.services.monthly_seasonality_plan import image_shortlists
 unaligned=row(symbol='WINNER',win_rate=100,median_return=4,daily='BEARISH',weekly='PENDING',obv='FALLING')
 mover=row(symbol='MOVER',win_rate=60,median_return=12,daily='PENDING',weekly='BEARISH')
 small=row(symbol='TINY',years=1,win_rate=100,median_return=100)
 g=image_shortlists([unaligned,mover,small])
 assert g['bullish']['rows'][0]['symbol']=='WINNER'
 assert {r['symbol'] for r in g['bullish']['rows']}=={'WINNER','MOVER'}
 assert len(g['bullish']['rows'])==2
 assert all(r['symbol']!='TINY' for group in g.values() for r in group['rows'])


def test_focus_requires_continuous_quantity_not_only_high_delivery_percentage():
 from app.services.monthly_seasonality_plan import focus_picks
 good=row(symbol='CONTINUOUS',delivery_continuity={'label':'SUSTAINED_IMPROVEMENT','checked_days':5,'above_baseline_days':4})
 spike=row(symbol='SPIKE',delivery_continuity={'label':'SINGLE_DAY_SPIKE','checked_days':5,'above_baseline_days':1})
 pending=row(symbol='MISSING',delivery_continuity={'label':'NEW_RECOVERY','checked_days':2,'above_baseline_days':2})
 extended={**good,'symbol':'EXTENDED','price_returns':{'5':20}}
 picks=focus_picks([spike,pending,extended,good])
 assert picks['evaluated']==4 and picks['qualified']==2
 assert picks['rows'][0]['symbol']=='CONTINUOUS'
 assert picks['rows'][1]['extended'] is True
 assert 'pullback' in picks['rows'][1]['focus_next']
 assert focus_picks([spike,pending])['rows']==[]


def test_seasonal_direction_and_alignment_never_imply_an_entry():
 from app.services.monthly_seasonality_plan import reading_state
 bullish=reading_state(row())
 assert bullish['seasonal_side']=='BULLISH' and bullish['current_alignment']=='ALIGNED'
 assert bullish['entry_trigger']=='WAITING' and bullish['entry_evaluation']=='NOT_EVALUATED'
 bear=reading_state(row(win_rate=20,median_return=-5,avg_return=-4,daily='BEARISH',weekly='BEARISH',obv='FALLING'))
 assert bear['seasonal_side']=='BEARISH' and bear['current_alignment']=='ALIGNED'
 assert bear['entry_trigger']=='WAITING'
 assert reading_state(row(weekly='BEARISH'))['current_alignment']=='CONFLICT'
 assert reading_state(row(weekly='PENDING'))['current_alignment']=='PENDING'
 assert reading_state(row(divergence='BEARISH'))['current_alignment']=='CONFLICT'
 assert reading_state(row(win_rate=50,median_return=0))['seasonal_side']=='MIXED'


def test_flat_years_are_not_bearish_years_and_direction_is_canonical():
 from app.services.monthly_seasonality_plan import seasonal_evidence,reading_state
 flat=row(years=10,positive_years=2,negative_years=2,flat_years=6,win_rate=20,median_return=-1,avg_return=-2)
 e=seasonal_evidence(flat)
 assert e['negative_frequency']==20 and e['seasonal_side']=='MIXED'
 bear=row(years=10,positive_years=1,negative_years=8,flat_years=1,win_rate=10,median_return=-4,avg_return=-3)
 assert bear['season_side']==reading_state(bear)['seasonal_side']=='BEARISH'
 assert bear['directional_consistency']==80 and bear['seasonal_strength']=='STRONG'
 assert row(years=1,win_rate=100)['seasonal_strength']=='LIMITED_HISTORY'
 assert row(positive_years=2,negative_years=2,flat_years=2)['seasonal_strength']=='DATA_PENDING'
 assert row(avg_return=-1)['seasonal_side']=='MIXED'


def test_bearish_non_fno_is_preserved_and_focus_supports_both_sides():
 from app.services.monthly_seasonality_plan import image_shortlists,focus_picks
 bear=row(symbol='BEAR',win_rate=20,median_return=-6,avg_return=-5,fno_eligible=False,daily='BEARISH',weekly='BEARISH',obv='FALLING',delivery_continuity={'label':'NEW_RECOVERY','checked_days':5,'above_baseline_days':4})
 assert image_shortlists([bear])['bearish']['rows'][0]['symbol']=='BEAR'
 assert focus_picks([bear])['rows'][0]['seasonal_side']=='BEARISH'


def test_forward_months_show_mixed_without_false_missing_data_label():
 from app.services.seasonality_mint_media import next_months
 r={'continuity':[{'month':12},{'month':1,'target_year':2027,'years':10,'positive_years':5,'negative_years':5,'flat_years':0,'avg_return':-1,'median_return':2},{'month':2,'target_year':2027,'years':10,'positive_years':2,'negative_years':8,'flat_years':0,'avg_return':-3,'median_return':-2}]}
 value=next_months(r)
 assert 'Jan 2027 MIXED' in value and 'Feb 2027 BEAR 80.00%' in value
 assert 'Pending' not in value


def test_delivery_outcome_keeps_quantity_distinct_from_rising_share():
 from app.services.seasonality_mint_media import delivery_outcome,trend_symbol
 fading=row(delivery_trend='RISING',delivery_continuity={'label':'FADING_STRENGTH'})
 assert 'weakening' in delivery_outcome(fading)
 spike=row(delivery_continuity={'label':'SINGLE_DAY_SPIKE'})
 assert 'One-day spike' in delivery_outcome(spike)
 assert trend_symbol('PENDING')[0]=='?'
 assert trend_symbol('STABLE')[0]=='→'
