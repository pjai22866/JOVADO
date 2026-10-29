"""Provider-adjusted daily closes, persisted with explicit acquisition metadata."""
from datetime import UTC, datetime
from math import isfinite
from zoneinfo import ZoneInfo


def capture_adjusted_prices(ticker, now=None):
    from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
    now=now or datetime.now(UTC)
    today=now.astimezone(ZoneInfo('Asia/Kolkata')).date()
    result={'status':'UNAVAILABLE','source':'Yahoo Finance','adjustment':'auto_adjust=True','retrieved_at':now.isoformat(),'prices':[],'reason':None}
    try:
        calendar=build_nse_capital_market_calendar(today.year)
        completed=[s.trading_date for s in calendar.sessions if s.closes_at<=now]
        if not completed:
            result['reason']='No completed session is verified for this calendar year.'
            return result
        cutoff=max(completed)
        frame=ticker.history(period='2y',auto_adjust=True,actions=True)
        observed={}
        if frame is not None and not frame.empty:
            for timestamp,row in frame.iterrows():
                value=float(row['Close'])
                if isfinite(value) and value>0 and timestamp.date()<=cutoff:
                    observed[timestamp.date().isoformat()]=value
        result['prices']=[{'date':d,'close':v} for d,v in sorted(observed.items())][-300:]
        result['status']='READY' if len(observed)>=253 and result['prices'][-1]['date']==cutoff.isoformat() else 'PARTIAL' if observed else 'UNAVAILABLE'
        result['expected_session']=cutoff.isoformat()
        result['reason']=None if result['status']=='READY' else 'At least 253 adjusted closes through the latest completed NSE session are required.'
    except Exception as exc:
        result['reason']=f'Adjusted price history unavailable ({type(exc).__name__}).'
    return result
