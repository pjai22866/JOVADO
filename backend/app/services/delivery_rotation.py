"""Sector breadth changes against the previous delivered delivery report."""

def sector_rotation(sectors, previous=None):
    prior={r['sector']:r for r in (previous or {}).get('sectors',[])}
    result=[]
    for current in sectors:
        before=prior.get(current['sector'])
        current_pct=100*current['sustained']/current['evaluated'] if current['evaluated'] else None
        old_pct=100*before['sustained']/before['evaluated'] if before and before.get('evaluated') else None
        delta=current_pct-old_pct if current_pct is not None and old_pct is not None else None
        label='BASELINE_PENDING' if delta is None else 'BUILDING' if delta>0 else 'FADING' if delta<0 else 'UNCHANGED'
        result.append({**current,'breadth_pct':current_pct,'previous_sustained':before.get('sustained') if before else None,'previous_evaluated':before.get('evaluated') if before else None,'change_pp':delta,'rotation':label})
    return {'previous_session':(previous or {}).get('session') if prior else None,'sectors':result,'note':'Change in sustained/evaluated share, in percentage points, against the previous delivered report; coverage and eligible membership may change. Not intraday money flow.'}
