"""Dated, read-only evidence joins for the F&O tracker preview."""
from collections import defaultdict
import pandas as pd
from sqlalchemy import text
from app.engines.research.delivery_snapshot import build_delivery_snapshot
from app.services.planning_strength import load_planning_strength
from app.services.fno_activity_tracker import load_activity


def combine(activity, planning):
    if str(activity.get('as_of')) != str(planning.get('as_of')):
        raise ValueError('Futures and cash planning dates must match')
    strengths = {r['name']: r for r in planning['stocks']}
    grouped = defaultdict(list)
    for row in activity['rows']:
        grouped[row['symbol']].append(row)
    result = []
    for symbol, contracts in sorted(grouped.items()):
        contracts.sort(key=lambda r: r['expiry'])
        # Explicit front contract, not the best-looking expiry.
        front = contracts[0]
        strength = strengths.get(symbol)
        result.append({'symbol': symbol, 'front': front, 'contracts': contracts,
                       'strength': strength, 'sector_memberships': list((strength or {}).get('sector_windows', {}))})
    return result


def load_context(db, as_of):
    activity = load_activity(db, as_of)
    planning = load_planning_strength(db, as_of)
    rows = combine(activity, planning)
    symbols = [r['symbol'] for r in rows]
    histories = defaultdict(list)
    for r in db.execute(text('SELECT symbol,date AS "DATE",open,high,low,close,volume,deliv_pct,deliv_qty,series FROM india.prices WHERE symbol=ANY(:symbols) AND date<=:day AND date>=:day-150 ORDER BY symbol,date'), {'symbols': symbols,'day': as_of}).mappings():
        histories[r['symbol']].append(dict(r))
    seasonal = {r['symbol']: dict(r) for r in db.execute(text('SELECT symbol,count(*) years,avg(ret_pct) mean_pct,percentile_cont(0.5) WITHIN GROUP (ORDER BY ret_pct) median_pct,100.0*count(*) FILTER (WHERE ret_pct>0)/count(*) win_pct,max(year) last_year FROM india.monthly_returns WHERE symbol=ANY(:symbols) AND month=:month AND year<:year AND ret_pct IS NOT NULL GROUP BY symbol'), {'symbols': symbols,'month':as_of.month,'year':as_of.year}).mappings()}
    gcd_day = db.execute(text('SELECT max(as_of_date) FROM india.gcd_cycle_radar_runs WHERE as_of_date<=:day'), {'day':as_of}).scalar()
    gcd = {}
    if gcd_day:
        gcd = {r['symbol']:r['payload'] for r in db.execute(text('SELECT symbol,payload FROM india.gcd_cycle_radar_candidates WHERE as_of_date=:day AND symbol=ANY(:symbols)'), {'day':gcd_day,'symbols':symbols}).mappings()}
    for row in rows:
        symbol=row['symbol']
        row['delivery']=build_delivery_snapshot(pd.DataFrame(histories[symbol]))
        row['seasonality']={'month':as_of.month,'computed_for':as_of, 'scope':'Completed same-calendar-month history; current month excluded', **seasonal.get(symbol,{'status':'PENDING'})}
        row['gcd']={'as_of':gcd_day,'payload':gcd.get(symbol), 'status':'AVAILABLE' if symbol in gcd else 'NO_STORED_CANDIDATE' if gcd_day else 'PENDING'}
    return {'as_of':as_of,'activity':activity,'planning':planning,'rows':rows,
            'scope':'Read-only research preview. No aggregate signal or automatic trade ranking.'}


def load_option_activity(db, symbol, as_of, limit=6):
    """EOD option activity per expiry. Daily change uses matched prior contract OI."""
    prior=db.execute(text("SELECT max(date) FROM india.fo_oi WHERE date<:day AND instrument IN ('STO','OPTSTK')"),{'day':as_of}).scalar()
    records=db.execute(text("SELECT a.expiry,a.strike,a.option_type,a.oi,a.volume,a.close,b.oi prior_oi FROM india.fo_oi a LEFT JOIN india.fo_oi b ON b.symbol=a.symbol AND b.expiry=a.expiry AND b.strike=a.strike AND b.option_type=a.option_type AND b.instrument=a.instrument AND b.date=:prior WHERE a.symbol=:symbol AND a.date=:day AND a.expiry>=:day AND a.instrument IN ('STO','OPTSTK') ORDER BY a.expiry,a.strike,a.option_type"),{'symbol':symbol,'day':as_of,'prior':prior}).mappings().all()
    output=[]
    for source in records:
        r=dict(source)
        if r['oi'] is None or r['oi']<0:
            continue
        r['oi_change']=r['oi']-r['prior_oi'] if r['prior_oi'] is not None and r['prior_oi']>=0 else None
        output.append(r)
    by_expiry=defaultdict(list)
    for r in output:by_expiry[r['expiry']].append(r)
    return {'symbol':symbol,'as_of':as_of,'prior_session':prior,'rows':output,
            'expiries':[{'expiry':expiry,'largest_existing':sorted(items,key=lambda r:(-r['oi'],r['strike'],r['option_type']))[:limit],
                         'largest_changes':sorted([r for r in items if r['oi_change'] is not None],key=lambda r:(-abs(r['oi_change']),r['strike'],r['option_type']))[:limit]} for expiry,items in sorted(by_expiry.items())],
            'scope':'EOD raw OI units within this stock/expiry only; no intraday claim, bid/ask or IV inferred.'}
