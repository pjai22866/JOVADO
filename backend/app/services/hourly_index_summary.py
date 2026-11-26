"""Short candle / matched-futures / options explanations; no trading thresholds."""
from app.services.hourly_pulse_compact import _num,_oi

def index_summary(report,name):
    index=report.get('index',{}).get(name,{})
    journey=index.get('candle_journey') or {};hours=journey.get('hours') or []
    from app.services.hourly_candle_journey import hour_story
    price=hour_story(hours[-1],hours[-2] if len(hours)>1 else None) if hours else 'Candle comparison pending'
    future_name='NIFTY' if name=='Nifty 50' else 'BANKNIFTY'
    f=next((r for r in report.get('futures',{}).values() if r.get('name')==future_name),{})
    position=(f.get('previous_position') or 'Prior pending')+' → '+f.get('position','Current pending')
    pair=report.get('option_hour',{}).get(name)
    if not pair:return [price+' • Futures '+position,'OI comparison pending: prior snapshot / expiry / strikes not aligned.','Outcome: candle view only; combined OI conclusion pending.']
    a,b=pair['previous'],pair['latest']
    levels='Put OI '+_num(a.get('support_strike'),0)+' → '+_num(b.get('support_strike'),0)+' / Call OI '+_num(a.get('resistance_strike'),0)+' → '+_num(b.get('resistance_strike'),0)
    spot=(report.get('options_latest',{}).get(name) or {}).get('spot')
    if spot is not None and b.get('support_strike') is not None and b['support_strike']>spot:
        levels+=' • Put concentration above spot, not support'
    call=sum(r['call'] for r in pair['strikes']);put=sum(r['put'] for r in pair['strikes'])
    oi='Call Δ '+_oi(call,True)+' / Put Δ '+_oi(put,True)+' • PCR '+_num(a.get('pcr'),3)+' → '+_num(b.get('pcr'),3)
    # Keep a cautious data description. OI growth does not identify writers or buyers.
    movement=index.get('move');outcome='Mixed / incomplete candle and futures evidence'
    if movement is not None and f.get('position'):
        outcome=('Spot rose; futures '+f['position'].lower()) if movement>0 else ('Spot fell; futures '+f['position'].lower()) if movement<0 else 'Spot flat; futures '+f['position'].lower()
    outcome+='; '+('Call OI rose' if call>0 else 'Call OI fell' if call<0 else 'Call OI flat')+', '+('Put OI rose' if put>0 else 'Put OI fell' if put<0 else 'Put OI flat')+'.'
    return [price+' • Futures '+position,levels,oi,'Outcome: '+outcome]
