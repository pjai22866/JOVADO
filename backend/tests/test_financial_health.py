from copy import deepcopy
from datetime import date
from app.engines.research.financial_health import build_financial_health


def st(periods,**rows):return {'periods':periods,'rows':[{'label':label.replace('_',' '),'values':values} for label,values in rows.items()]}


def sample():
    return {'symbol':'TEST','source':'Reviewed issuer','basis':'CONSOLIDATED','currency':'INR','statements':{
        'annual_income':st(['2026-03-31','2025-03-31','2023-03-31'],Total_Revenue=[200,180,100],Net_Income=[30,25,15],EBIT=[40,35,20],Operating_Income=[40,35,20],Interest_Expense=[5,4,3]),
        'annual_balance':st(['2026-03-31','2025-03-31'],Stockholders_Equity=[100,80],Total_Assets=[200,180],Current_Liabilities=[50,40],Current_Assets=[120,100],Total_Debt=[30,25]),
        'annual_cash':st(['2026-03-31'],Operating_Cash_Flow=[35]),
        'quarterly_income':st(['2026-09-30','2026-06-30','2025-06-30'],Total_Revenue=[60,50,40]),
    }}


def health(fin=None,**kwargs):return build_financial_health(fin or sample(),sector='Industrials',today=date(2026,10,29),**kwargs)
def card(result,key):return next(c for c in result['cards'] if c['key']==key)
def metric(result,key):return next(m for c in result['cards'] for m in c['metrics'] if m['key']==key)


def test_average_equity_and_capital_denominators_are_aligned_not_ttm_or_last_balance():
    result=health()
    assert abs(metric(result,'roe')['value']-33.333333)<1e-6
    assert abs(metric(result,'roce')['value']-27.586207)<1e-6
    assert result['quarterly_revenue_yoy'] is None
    assert 'missing' in result['quarterly_growth_note']
    assert card(result,'quality')['score']==100
    assert card(result,'valuation')['score'] is None
    assert card(result,'momentum')['score'] is None


def test_missing_or_zero_debt_does_not_mean_the_same_and_negative_equity_is_not_good():
    fin=sample();debt=next(r for r in fin['statements']['annual_balance']['rows'] if r['label']=='Total Debt')
    debt['values'][0]=None
    assert card(health(fin),'safety')['score'] is None
    debt['values'][0]=0
    assert metric(health(fin),'debt_equity')['value']==0
    equity=next(r for r in fin['statements']['annual_balance']['rows'] if r['label']=='Stockholders Equity');equity['values'][0]=-100
    result=health(fin)
    assert metric(result,'roe')['value'] is None
    assert card(result,'safety')['score'] is None
    assert any(f['kind']=='RISK' and 'equity' in f['title'] for f in result['flags'])


def test_bank_model_never_assigns_industrial_safety_or_cash_conversion_score():
    result=build_financial_health(sample(),sector='Financial Services',industry='Banks - Private',today=date(2026,10,29))
    assert result['model']=='BANK'
    assert card(result,'safety')['score'] is None
    assert card(result,'quality')['score'] is None
    assert card(result,'growth')['score'] is None
    assert all(m['value'] is None for m in card(result,'safety')['metrics'])


def test_no_renormalization_of_missing_inputs_and_stale_annual_score_is_withheld():
    fin=sample();fin['statements']['annual_income']['rows']=[r for r in fin['statements']['annual_income']['rows'] if r['label']!='EBIT']
    assert card(health(fin),'quality')['score'] is None
    stale=build_financial_health(sample(),sector='Industrials',today=date(2028,1,1))
    assert card(stale,'growth')['score'] is None
    assert 'older' in card(stale,'growth')['reason']


def test_negative_growth_base_and_missing_year_do_not_produce_fabricated_cagr():
    fin=sample();profit=next(r for r in fin['statements']['annual_income']['rows'] if r['label']=='Net Income');profit['values'][2]=-15
    assert metric(health(fin),'profit_cagr')['value'] is None
    fin['statements']['annual_income']['periods'][2]='2022-03-31'
    assert metric(health(fin),'revenue_cagr')['value'] is None


def test_broker_is_not_scored_using_bank_nim_and_npa():
    result=build_financial_health(sample(),sector='Financial Services',industry='Capital Markets',today=date(2026,10,29))
    assert result['model']=='FINANCIAL_INSTITUTION'
    assert card(result,'quality')['score'] is None
    assert 'nim' not in [m['key'] for m in card(result,'quality')['metrics']]
    assert 'nnpa' not in [m['key'] for m in card(result,'safety')['metrics']]


def test_adjusted_momentum_requires_explicit_adjustment_and_current_session():
    from datetime import timedelta
    rows=[{'date':(date(2026,1,1)+timedelta(days=i)).isoformat(),'close':100+i*.1+(i%3)*.3} for i in range(300)]
    adjusted={'status':'READY','adjustment':'auto_adjust=True','expected_session':rows[-1]['date'],'prices':rows}
    result=build_financial_health(sample(),sector='Industrials',today=date(2026,10,29),adjusted=adjusted)
    assert card(result,'momentum')['score'] is not None
    expected=(rows[-1]['close']/rows[-127]['close']-1)*100
    assert abs(metric(result,'return6')['value']-expected)<1e-6
    assert metric(result,'return6')['inputs'][0]['unit']=='QUOTE_INR'
    adjusted['adjustment']='unverified'
    assert card(build_financial_health(sample(),sector='Industrials',today=date(2026,10,29),adjusted=adjusted),'momentum')['score'] is None
    adjusted['adjustment']='auto_adjust=True';adjusted['expected_session']='2026-10-29'
    assert card(build_financial_health(sample(),sector='Industrials',today=date(2026,10,29),adjusted=adjusted),'momentum')['score'] is None


def test_future_prices_do_not_enter_momentum_or_price_context():
    result=build_financial_health(sample(),sector='Industrials',today=date(2026,10,29),prices=[{'date':'2026-10-28','close':100},{'date':'2027-01-01','close':999}])
    assert result['price_period']=='2026-10-28'


def test_roe_requires_prior_balance_not_prior_income_and_negative_debt_is_not_a_pass():
    fin=sample()
    fin['statements']['annual_income']['periods']=['2026-03-31']
    for row in fin['statements']['annual_income']['rows']:row['values']=row['values'][:1]
    assert abs(metric(health(fin),'roe')['value']-33.333333)<1e-6
    debt=next(r for r in fin['statements']['annual_balance']['rows'] if r['label']=='Total Debt');debt['values'][0]=-1
    assert metric(health(fin),'debt_equity')['value'] is None
    assert card(health(fin),'safety')['score'] is None
