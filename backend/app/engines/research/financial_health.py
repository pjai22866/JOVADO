"""Transparent financial research inputs. No peer, period or sector data is invented."""
from datetime import UTC, date, datetime
from math import isfinite, log, sqrt
from statistics import stdev

VERSION = 'jovado-financial-checklist-v1'
SOURCE_PLANS = [
    {'data':'Five-year annual and twenty-quarter statements', 'source':'Issuer annual reports and quarterly results; existing Yahoo captures for available periods', 'state':'PARTIAL', 'url':'https://www.sebi.gov.in/curation/corporate_filings.html'},
    {'data':'Comparable industry valuation medians', 'source':'Same-date, same-definition local peer snapshots; issuer reports for cross-check', 'state':'MISSING', 'url':None},
    {'data':'Bank/NBFC asset quality, NIM and capital adequacy', 'source':'Issuer investor presentations, annual reports and regulatory disclosures', 'state':'MISSING', 'url':None},
    {'data':'Auditor qualifications, pledged holdings, contingent liabilities', 'source':'Issuer annual-report notes and exchange filings', 'state':'MISSING', 'url':'https://www.sebi.gov.in/curation/corporate_filings.html'},
    {'data':'Corporate-action-verified momentum series', 'source':'Verified adjusted OHLC history plus official split/bonus records', 'state':'PARTIAL', 'url':'https://github.com/ranaroussi/yfinance'},
]


def numeric(v):
    try:
        n=float(v)
        return n if not isinstance(v,bool) and isfinite(n) else None
    except (ValueError,TypeError):return None


def _value(fin,section,label,period):
    st=(fin or {}).get('statements',{}).get(section,{})
    if period not in st.get('periods',[]):return None
    i=st['periods'].index(period)
    for row in st.get('rows',[]):
        if row['label']==label and i<len(row['values']):return numeric(row['values'][i])
    return None


def _period(fin,section):
    st=(fin or {}).get('statements',{}).get(section,{})
    # An occasional provider column only has share counts, not financial results.
    keys={'annual_income':('Total Revenue','Net Income'),'quarterly_income':('Total Revenue','Net Income')}.get(section,())
    return next((p for p in sorted(st.get('periods',[]),reverse=True) if not keys or any(_value(fin,section,k,p) is not None for k in keys)),None)


def _previous(fin,section,period,years=1):
    if not period:return None
    current=date.fromisoformat(period)
    candidates=[]
    for p in (fin or {}).get('statements',{}).get(section,{}).get('periods',[]):
        d=date.fromisoformat(p)
        if d.year==current.year-years and abs((d-date(d.year,current.month,min(current.day,28) if current.month==2 else current.day)).days)<=7:candidates.append(p)
    return min(candidates,key=lambda p:abs((current-date.fromisoformat(p)).days-years*365)) if candidates else None


def _ratio(a,b,multiplier=1):
    return a/b*multiplier if a is not None and b is not None and b>0 else None


def _growth(a,b,years=1):
    if a is None or b is None or b<=0:return None
    if years==1:return (a/b-1)*100
    return ((a/b)**(1/years)-1)*100 if a>=0 else None


def _scale(v,low,high):
    if v is None:return None
    return max(0,min(100,(v-low)/(high-low)*100))


def build_financial_health(fin, facts=None, prices=None, sector=None, industry=None, today=None, adjusted=None):
    """Pure calculations using one statement partition; provider valuation stays separate."""
    today=today or date.today()
    facts=facts or {}
    sector=sector or facts.get('sector')
    industry=industry or facts.get('industry')
    classification=f'{sector or ""} {industry or ""}'.lower()
    bank='bank' in (industry or '').lower() or ('bank' in (sector or '').lower() and not industry)
    finance=any(word in classification for word in ('financial','bank','insurance','credit','capital market','asset management'))
    classified=bool(sector or industry)
    model='BANK' if bank else 'FINANCIAL_INSTITUTION' if finance else 'NON_FINANCIAL' if classified else 'UNCLASSIFIED'
    annual=_period(fin,'annual_income');prior=_previous(fin,'annual_income',annual);three=_previous(fin,'annual_income',annual,3)
    balance_prior=_previous(fin,'annual_balance',annual)
    quarter=_period(fin,'quarterly_income');quarter_prior=_previous(fin,'quarterly_income',quarter)
    annual_stale=not annual or (today-date.fromisoformat(annual)).days>550
    base_note='Provider consolidation basis is not supplied.' if fin and 'not supplied' in fin.get('basis','').lower() else 'Single reporting basis; no source partitions blended.'
    cards=[];flags=[]
    def cell(section,label,period=annual):return _value(fin,section,label,period)
    def metric(key,label,value,unit,formula,period=annual,reason=None,grade=None):
        return {'key':key,'label':label,'value':None if value is None else round(value,6),'unit':unit,'formula':formula,'period':period,'reason':reason if value is None else None,'grade':grade}
    def card(key,title,metrics,points,reason=None):
        ready=sum(m['value'] is not None for m in metrics)
        complete=ready==len(metrics) and all(p is not None for p in points)
        stale=annual_stale and key in {'quality','growth','safety'}
        score=round(sum(points)/len(points)) if complete and not reason and not stale else None
        cards.append({'key':key,'title':title,'score':score,'status':'PROVISIONAL' if score is not None else 'PARTIAL' if ready else 'UNAVAILABLE','available_inputs':ready,'total_inputs':len(metrics),'metrics':metrics,'reason':reason or ('Latest annual period is unavailable or older than 550 days.' if stale else None),'score_note':'TradON research heuristic; equal metric weights; not a success probability or credit rating.'})
    pat=cell('annual_income','Net Income');revenue=cell('annual_income','Total Revenue')
    equity=cell('annual_balance','Stockholders Equity');old_eq=cell('annual_balance','Stockholders Equity',balance_prior)
    assets=cell('annual_balance','Total Assets');old_assets=cell('annual_balance','Total Assets',balance_prior)
    liabilities=cell('annual_balance','Current Liabilities');old_liabilities=cell('annual_balance','Current Liabilities',balance_prior)
    avg_eq=(equity+old_eq)/2 if balance_prior and equity is not None and old_eq is not None and equity>0 and old_eq>0 else None
    avg_assets=(assets+old_assets)/2 if balance_prior and assets is not None and old_assets is not None and assets>0 and old_assets>0 else None
    capital=(assets-liabilities) if assets is not None and liabilities is not None else None
    old_capital=(old_assets-old_liabilities) if old_assets is not None and old_liabilities is not None else None
    avg_capital=(capital+old_capital)/2 if capital is not None and old_capital is not None and capital>0 and old_capital>0 else None
    roe=_ratio(pat,avg_eq,100);roa=_ratio(pat,avg_assets,100)
    roce=None if finance else _ratio(cell('annual_income','EBIT'),avg_capital,100)
    cash=None if finance else _ratio(cell('annual_cash','Operating Cash Flow'),pat)
    margin=None if finance else _ratio(cell('annual_income','Operating Income'),revenue,100)
    quality=[metric('roe','ROE · average parent equity',roe,'PERCENT','Parent PAT / average opening and closing parent equity × 100',reason='Matching annual PAT and two positive equity balances required.'),metric('roce','ROCE · average capital employed',roce,'PERCENT','Annual EBIT / average (assets − current liabilities) × 100',reason='Not used for financial institutions.' if finance else 'Matching EBIT and two positive capital-employed balances required.'),metric('cash_conversion','Operating cash / parent PAT',cash,'RATIO','Annual OCF / parent PAT; same reporting year',reason='Bank operating cash flow is not scored as industrial cash conversion.' if finance else 'Matching annual OCF and positive parent PAT required.'),metric('margin','Operating margin',margin,'PERCENT','Annual operating income / revenue × 100',reason='Bank NIM requires a separate bank model.' if finance else 'Matching positive revenue and operating income required.')]
    if finance:quality=[quality[0],metric('roa','ROA · average assets',roa,'PERCENT','Parent PAT / average opening and closing assets × 100',reason='Matching annual profit and assets required.'),metric('nim','Net interest margin',None,'PERCENT','Issuer-reported NIM; bank reporting basis',reason='Bank investor presentation / regulatory ratio not stored.'),metric('npa','Gross non-performing assets',None,'PERCENT','Issuer-reported GNPA / gross advances × 100',reason='Bank asset-quality disclosure not stored.')]
    if finance and not bank:
        quality=quality[:2]+[metric('sector_profitability','Sector profitability measure',None,'PERCENT','Requires a broker/insurer/NBFC-specific model',reason='This financial sector is not treated as a bank or industrial company.'),metric('sector_quality','Sector-specific risk measure',None,'PERCENT','Issuer financial-sector risk disclosure',reason='Sector-specific risk model is pending.')]
    card('quality','Quality',quality,[_scale(roe,0,20),_scale(roce,0,20),_scale(cash,0,1),_scale(margin,0,20)],'Bank-specific NIM and asset-quality inputs required.' if bank else 'Sector-specific financial-institution model required.' if finance else 'Company classification is unavailable.' if not classified else None)
    valuation=[]
    for key,label in [('trailing_pe','P/E · trailing'),('price_to_book','P/B'),('enterprise_to_ebitda','EV / EBITDA'),('price_to_sales','Price / sales')]:
        valuation.append(metric(key,label,numeric(facts.get(key)),'RATIO','Provider-reported multiple; peer interpretation requires same-definition industry median',period=facts.get('financial_period_end'),reason='Stored valuation snapshot is unavailable.'))
    card('valuation','Valuation',valuation,[None]*4,'Same-industry, same-date peer medians are required before a valuation score is assigned.')
    rev_yoy=_growth(revenue,cell('annual_income','Total Revenue',prior));pat_yoy=_growth(pat,cell('annual_income','Net Income',prior))
    rev_cagr=_growth(revenue,cell('annual_income','Total Revenue',three),3);pat_cagr=_growth(pat,cell('annual_income','Net Income',three),3)
    growth=[metric('revenue_yoy','Annual revenue growth',rev_yoy,'PERCENT','(Annual revenue / previous-year revenue − 1) × 100',reason='Exact year-ago positive base required.'),metric('profit_yoy','Annual parent-profit growth',pat_yoy,'PERCENT','(Annual parent PAT / previous-year parent PAT − 1) × 100',reason='Exact year-ago positive profit base required.'),metric('revenue_cagr','Revenue CAGR · 3 years',rev_cagr,'PERCENT','((Latest annual revenue / revenue three years earlier)^(1/3) − 1) × 100',reason='Matching year three years earlier with positive base required.'),metric('profit_cagr','Parent-profit CAGR · 3 years',pat_cagr,'PERCENT','((Latest annual parent PAT / PAT three years earlier)^(1/3) − 1) × 100',reason='Matching year three years earlier with positive base required.')]
    if finance:
        growth=[growth[1],metric('eps_yoy','Annual EPS growth',_growth(cell('annual_income','Diluted EPS'),cell('annual_income','Diluted EPS',prior)),'PERCENT','(Annual diluted EPS / previous-year diluted EPS − 1) × 100',reason='Comparable annual diluted EPS required; corporate-action comparability needs review.'),metric('nii_growth','Net interest income growth',None,'PERCENT','Issuer-reported NII YoY',reason='Comparable bank NII not stored.'),metric('loan_growth','Loan growth',None,'PERCENT','Issuer-reported advances YoY',reason='Comparable advances not stored.')]
    if finance and not bank:
        growth=growth[:2]+[metric('sector_growth','Sector operating growth',None,'PERCENT','Requires sector-appropriate operating measures',reason='Bank NII/loan growth is not substituted for a broker or insurer.'),metric('sector_balance_growth','Sector balance-sheet growth',None,'PERCENT','Requires sector-appropriate comparable disclosure',reason='Sector growth model is pending.')]
    card('growth','Growth',growth,[_scale(v,0,15) for v in [rev_yoy,pat_yoy,rev_cagr,pat_cagr]],'Bank growth model requires NII and advances.' if bank else 'Sector-specific financial growth inputs are required.' if finance else 'Company classification is unavailable.' if not classified else None)
    observations=[]
    for p in prices or []:
        close=numeric(p.get('close'))
        if close is not None and close>0 and str(p['date'])<=today.isoformat():observations.append({'date':str(p['date']),'close':close})
    observations.sort(key=lambda p:p['date'])
    closes=[p['close'] for p in observations];price_period=observations[-1]['date'] if observations else None
    last=closes[-1] if closes else None
    ma50=sum(closes[-50:])/50 if len(closes)>=50 else None
    ma200=sum(closes[-200:])/200 if len(closes)>=200 else None
    adjusted=adjusted or {}
    adjusted_observations={str(p['date']):numeric(p.get('close')) for p in adjusted.get('prices',[]) if str(p['date'])<=today.isoformat() and numeric(p.get('close')) is not None and numeric(p.get('close'))>0}
    adj=[v for _,v in sorted(adjusted_observations.items())]
    adj_date=max(adjusted_observations,default=None)
    trusted_adjustment=adjusted.get('adjustment')=='auto_adjust=True' and adjusted.get('status')=='READY' and adj_date==adjusted.get('expected_session')
    if trusted_adjustment and len(adj)>=253:
        volatility=stdev([log(adj[i]/adj[i-1]) for i in range(len(adj)-252,len(adj))])*sqrt(252)*100
        ret6=(adj[-1]/adj[-127]-1)*100;ret12=(adj[-1]/adj[-253]-1)*100
        sma50=sum(adj[-50:])/50;sma200=sum(adj[-200:])/200
        above=(adj[-1]/sma200-1)*100;alignment=(sma50/sma200-1)*100
        momentum=[metric('return6','Adjusted 6-month return',ret6,'PERCENT','(Latest adjusted close / close 126 sessions earlier − 1) × 100',adj_date),metric('return12','Adjusted 12-month return',ret12,'PERCENT','(Latest adjusted close / close 252 sessions earlier − 1) × 100',adj_date),metric('price_ma200','Adjusted price vs 200-session average',above,'PERCENT','(Adjusted close / adjusted SMA200 − 1) × 100',adj_date),metric('ma_alignment','Adjusted SMA50 vs SMA200',alignment,'PERCENT','(Adjusted SMA50 / adjusted SMA200 − 1) × 100',adj_date)]
        momentum_points=[_scale(_ratio(ret6,volatility),0,1),_scale(_ratio(ret12,volatility),0,1),100 if above>0 else 0,100 if alignment>0 else 0]
        card('momentum','Momentum',momentum,momentum_points,None if volatility>0 else 'Positive realised volatility is required for volatility-normalised momentum.')
        price_period=adj_date
    else:
        momentum=[metric('price_ma50','Price vs 50-session average',None if last is None or ma50 is None else (last/ma50-1)*100,'PERCENT','(Stored close / SMA50 − 1) × 100',price_period,'Fifty dated closes required.'),metric('price_ma200','Price vs 200-session average',None if last is None or ma200 is None else (last/ma200-1)*100,'PERCENT','(Stored close / SMA200 − 1) × 100',price_period,'Two hundred dated closes required.'),metric('ma_alignment','50-session vs 200-session average',None if ma50 is None or ma200 is None else (ma50/ma200-1)*100,'PERCENT','(SMA50 / SMA200 − 1) × 100',price_period,'Two hundred dated closes required.'),metric('adjusted_return','Adjusted 12-month return',None,'PERCENT','Corporate-action-verified adjusted closing series required',price_period,'Local bhavcopy series does not certify split/bonus adjustment.')]
        card('momentum','Momentum',momentum,[None]*4,'Stored-price context only; verified adjusted history is required for the final momentum score.')
    debt=cell('annual_balance','Total Debt');debt_eq=None if finance or debt is not None and debt<0 else _ratio(debt,equity)
    coverage=None if finance else _ratio(cell('annual_income','EBIT'),cell('annual_income','Interest Expense'))
    liquidity=None if finance else _ratio(cell('annual_balance','Current Assets'),liabilities)
    ocf=None if finance else cell('annual_cash','Operating Cash Flow')
    safety=[metric('debt_equity','Debt / parent equity',debt_eq,'RATIO','Annual total debt including source-defined lease obligations / closing parent equity',reason='Financial-institution leverage requires a separate model.' if finance else 'Same-year debt and positive equity required.'),metric('interest_cover','Interest coverage',coverage,'RATIO','Annual EBIT / positive interest expense',reason='Not an industrial coverage measure for banks.' if finance else 'Same-year EBIT and positive interest expense required.'),metric('current_ratio','Current ratio',liquidity,'RATIO','Same-year current assets / positive current liabilities',reason='Not scored for banks.' if finance else 'Matching current assets and liabilities required.'),metric('ocf','Annual operating cash flow',ocf,'CURRENCY','Issuer/provider-reported annual OCF',reason='Not scored as bank safety.' if finance else 'Matching annual OCF required.')]
    if finance:safety=[metric('capital','Capital adequacy · CRAR',None,'PERCENT','Issuer-reported regulatory capital / risk-weighted assets × 100',reason='Regulatory capital disclosure not stored.'),metric('cet1','CET1 ratio',None,'PERCENT','Issuer-reported CET1 / risk-weighted assets × 100',reason='CET1 disclosure not stored.'),metric('nnpa','Net NPA ratio',None,'PERCENT','Issuer-reported NNPA / net advances × 100',reason='Net asset-quality disclosure not stored.'),metric('provision','Provision coverage',None,'PERCENT','Issuer-reported provision coverage ratio',reason='Provision coverage disclosure not stored.')]
    if finance and not bank:
        safety=[metric('sector_safety','Sector-specific financial safety',None,'PERCENT','Requires the issuer sector risk and regulatory-capital model',reason='Bank CRAR/NPA thresholds are not applied to brokers or insurers.')]
    card('safety','Safety',safety,[_scale(debt_eq,2,.5),_scale(coverage,1,5),_scale(liquidity,.75,2),None if ocf is None else 100 if ocf>0 else 0],'Bank capital and asset-quality inputs are required.' if bank else 'Sector-specific capital, solvency and risk disclosures are required.' if finance else 'Company classification is unavailable.' if not classified else None)
    for value,positive,negative in [(rev_yoy,'Annual revenue increased','Annual revenue declined'),(pat_yoy,'Annual parent profit increased','Annual parent profit declined')]:
        if value is not None and value!=0:flags.append({'kind':'STRENGTH' if value>0 else 'RISK','title':positive if value>0 else negative,'detail':f'{value:+.2f}% YoY · FY ended {annual}','period':annual})
    if cash is not None:flags.append({'kind':'STRENGTH' if cash>=1 else 'REVIEW','title':'Operating cash supports profit' if cash>=1 else 'Cash conversion needs review','detail':f'OCF / parent PAT {cash:.2f}× · {annual}','period':annual})
    if pat is not None and pat<0:flags.append({'kind':'RISK','title':'Annual parent loss','detail':f'Parent PAT is negative · {annual}','period':annual})
    if equity is not None and equity<=0:flags.append({'kind':'RISK','title':'Non-positive parent equity','detail':f'Closing parent equity is zero or negative · {annual}','period':annual})
    if debt_eq is not None and debt_eq>2:flags.append({'kind':'RISK','title':'High balance-sheet leverage','detail':f'Debt / parent equity {debt_eq:.2f}×; source debt may include leases.','period':annual})
    if finance:flags.append({'kind':'REVIEW','title':'Financial-institution model','detail':'Bank/NBFC-specific asset-quality and capital inputs are required; generic industrial scores are withheld.','period':annual})
    raw_inputs={
        'roe':[('Parent PAT',pat,annual),('Opening parent equity',old_eq,balance_prior),('Closing parent equity',equity,annual)],
        'roa':[('Parent PAT',pat,annual),('Opening assets',old_assets,balance_prior),('Closing assets',assets,annual)],
        'roce':[('Annual EBIT',cell('annual_income','EBIT'),annual),('Opening assets',old_assets,balance_prior),('Opening current liabilities',old_liabilities,balance_prior),('Closing assets',assets,annual),('Closing current liabilities',liabilities,annual)],
        'cash_conversion':[('Annual OCF',cell('annual_cash','Operating Cash Flow'),annual),('Parent PAT',pat,annual)],
        'margin':[('Annual operating income',cell('annual_income','Operating Income'),annual),('Annual revenue',revenue,annual)],
        'revenue_yoy':[('Latest annual revenue',revenue,annual),('Previous annual revenue',cell('annual_income','Total Revenue',prior),prior)],
        'profit_yoy':[('Latest parent PAT',pat,annual),('Previous parent PAT',cell('annual_income','Net Income',prior),prior)],
        'revenue_cagr':[('Latest annual revenue',revenue,annual),('Revenue three years earlier',cell('annual_income','Total Revenue',three),three)],
        'profit_cagr':[('Latest parent PAT',pat,annual),('Parent PAT three years earlier',cell('annual_income','Net Income',three),three)],
        'debt_equity':[('Annual total debt',debt,annual),('Closing parent equity',equity,annual)],
        'interest_cover':[('Annual EBIT',cell('annual_income','EBIT'),annual),('Annual interest expense',cell('annual_income','Interest Expense'),annual)],
        'current_ratio':[('Current assets',cell('annual_balance','Current Assets'),annual),('Current liabilities',liabilities,annual)],
        'ocf':[('Reported annual OCF',ocf,annual)],
    }
    for c in cards:
        for m in c['metrics']:
            m['inputs']=[{'label':label,'value':value,'period':p,'unit':'CURRENCY'} for label,value,p in raw_inputs.get(m['key'],[])]
    if trusted_adjustment and len(adj)>=253:
        detail={
            'return6':[('Latest adjusted close',adj[-1],'QUOTE_INR'),('Close 126 sessions earlier',adj[-127],'QUOTE_INR'),('Annualised daily-log-return volatility',volatility,'PERCENT')],
            'return12':[('Latest adjusted close',adj[-1],'QUOTE_INR'),('Close 252 sessions earlier',adj[-253],'QUOTE_INR'),('Annualised daily-log-return volatility',volatility,'PERCENT')],
            'price_ma200':[('Latest adjusted close',adj[-1],'QUOTE_INR'),('Adjusted SMA200',sma200,'QUOTE_INR')],
            'ma_alignment':[('Adjusted SMA50',sma50,'QUOTE_INR'),('Adjusted SMA200',sma200,'QUOTE_INR')],
        }
        for m in next(c for c in cards if c['key']=='momentum')['metrics']:
            m['inputs']=[{'label':label,'value':value,'period':adj_date,'unit':unit} for label,value,unit in detail.get(m['key'],[])]
    qgrowth=_growth(cell('quarterly_income','Total Revenue',quarter),cell('quarterly_income','Total Revenue',quarter_prior))
    if quarter and (today-date.fromisoformat(quarter)).days>180:flags.append({'kind':'REVIEW','title':'Quarterly history needs refresh','detail':f'Latest supplied income quarter is {quarter}; annual and quarterly dates are separate.','period':quarter})
    summary=f'{sum(f["kind"]=="STRENGTH" for f in flags)} observed strengths · {sum(f["kind"]=="RISK" for f in flags)} observed risks. '
    summary+='Financial-institution inputs need completion.' if finance else 'Review growth, cash conversion and valuation together; missing inputs remain unscored.'
    return {'version':VERSION,'symbol':(fin or {}).get('symbol'),'source':(fin or {}).get('source'),'basis':(fin or {}).get('basis'),'currency':(fin or {}).get('currency'),'retrieved_at':(fin or {}).get('retrieved_at'),'annual_period':annual,'quarterly_period':quarter,'price_period':price_period,'valuation_retrieved_at':facts.get('retrieved_at'),'model':model,'sector':sector,'industry':industry,'as_of':today.isoformat(),'summary':summary,'cards':cards,'flags':flags,'source_note':base_note,'quarterly_revenue_yoy':qgrowth,'quarterly_growth_note':'Matching year-ago income quarter is missing.' if quarter and not quarter_prior else None,'data_plan':SOURCE_PLANS,'methodology':{'label':'TradON checklist v1 · provisional research scores','rules':['Quality: equal weights; ROE and ROCE scale 0–20%, cash conversion 0–1×, operating margin 0–20%.','Growth: equal weights; annual YoY revenue/profit and 3Y CAGRs scale 0–15%.','Safety: equal weights; D/E scales inversely from 2× to 0.5×, interest coverage 1–5×, current ratio 0.75–2×, positive annual OCF passes its check.','All required inputs must exist. Scores are withheld if the annual period is older than 550 days or the model is unsupported.','Momentum: equal weights; 6M and 12M returns divided by annualised daily-log-return volatility scale 0–1, plus adjusted price > SMA200 and SMA50 > SMA200. This is not a Nifty index replication.','Valuation scores wait for same-definition industry peer benchmarks. Momentum uses provider-adjusted closes; adjustments are not independently exchange-reconciled.','These are TradON heuristics, not StockeZee scores, a credit rating, a profit forecast or a trading instruction.']}}


def get_financial_health(symbol, source_id=None):
    from sqlalchemy import text
    from zoneinfo import ZoneInfo
    from app.db.base import engine
    from app.engines.research.financial_history import load_history, load_preferred_history, load_selected_history, safe_symbol, list_history_sources
    from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
    symbol=safe_symbol(symbol)
    fin=load_selected_history(symbol,source_id) if source_id else load_preferred_history(symbol)
    if source_id and fin is None:raise LookupError('Saved financial source is unavailable for this stock.')
    now=datetime.now(UTC);today=now.astimezone(ZoneInfo('Asia/Kolkata')).date()
    try:
        calendar=build_nse_capital_market_calendar(today.year)
        completed=[s.trading_date for s in calendar.sessions if s.closes_at<=now]
        price_cutoff=max(completed) if completed else None
    except ValueError:
        price_cutoff=None
    with engine.connect() as conn:
        facts=conn.execute(text("SELECT payload->'company_facts' FROM india.financial_source_captures WHERE symbol=:s AND source='Yahoo Finance' AND payload->'company_facts' IS NOT NULL ORDER BY retrieved_at DESC LIMIT 1"),{'s':symbol}).scalar() or {}
        adjusted=conn.execute(text("SELECT payload->'momentum_history' FROM india.financial_source_captures WHERE symbol=:s AND source='Yahoo Finance' AND payload->'momentum_history' IS NOT NULL ORDER BY retrieved_at DESC LIMIT 1"),{'s':symbol}).scalar() or {}
        classification=conn.execute(text('SELECT sector,industry FROM india.sectors WHERE symbol=:s'),{'s':symbol}).mappings().first() or {}
        prices=[dict(r) for r in conn.execute(text('SELECT date,close FROM india.prices WHERE symbol=:s AND date<=:cutoff ORDER BY date DESC LIMIT 300'),{'s':symbol,'cutoff':price_cutoff}).mappings()] if price_cutoff else []
    data=build_financial_health(fin,facts,prices,classification.get('sector'),classification.get('industry'),today,adjusted=adjusted if adjusted.get('expected_session')==str(price_cutoff) else None)
    source_differences=[]
    selected_basis='UNDECLARED' if not fin or 'not supplied' in fin.get('basis','').lower() else fin.get('basis')
    for other in list_history_sources(symbol)[:8]:
        if not fin or other['id']==fin.get('source_id') or other['currency']!=fin.get('currency'):continue
        if selected_basis!='UNDECLARED' and other['basis']!='UNDECLARED' and selected_basis!=other['basis']:continue
        if other['source']=='Yahoo Finance' or fin.get('source')=='Yahoo Finance':
            reference=load_history(symbol,source=other['source'],basis=other['basis'],currency=other['currency'])
            for section,statement in fin.get('statements',{}).items():
                alternate=(reference or {}).get('statements',{}).get(section,{})
                for period in statement.get('periods',[]):
                    if period not in alternate.get('periods',[]):continue
                    for row in statement.get('rows',[]):
                        a=_value(fin,section,row['label'],period);b=_value(reference,section,row['label'],period)
                        if a is not None and b is not None and abs(a-b)>max(.000001,max(abs(a),abs(b))*1e-10):
                            source_differences.append({'section':section,'period':period,'metric':row['label'],'selected':a,'reference':b,'reference_source':other['source']})
    data['source_difference_count']=len(source_differences)
    data['source_differences']=source_differences[:50]
    if source_differences:
        data['flags'].append({'kind':'REVIEW','title':'Source figures need reconciliation','detail':f'{len(source_differences)} same-period observations differ across stored sources. Reporting scope or definitions may differ; neither source is overwritten. Use the source comparison below.','period':data['annual_period']})
    data['momentum_source']=adjusted.get('source')
    data['momentum_adjustment']=adjusted.get('adjustment')
    data['symbol']=symbol
    data['expected_price_session']=price_cutoff.isoformat() if price_cutoff else None
    data['price_stale']=price_cutoff is None or data['price_period']!=price_cutoff.isoformat()
    data['valuation_stale']=not facts.get('retrieved_at') or (now-datetime.fromisoformat(facts['retrieved_at'])).total_seconds()>7*86400
    from app.engines.research.financial_peer_service import comparison_for_history, attach_comparison
    comparison = comparison_for_history(fin,symbol=symbol,industry=data['industry'],model=data['model'],price_date=price_cutoff,today=today)
    return attach_comparison(data,comparison)
