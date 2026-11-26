from app.services.hourly_pulse_compact import combined_movers, option_summary, leader_trail


def test_options_summary_requires_validated_pair_and_does_not_claim_bullishness():
    assert 'unavailable' in option_summary(None)
    pair={'previous':{'support_strike':100,'resistance_strike':110},'latest':{'support_strike':105,'resistance_strike':108}}
    assert option_summary(pair)=='Put level higher • Call level lower'


def test_cash_and_futures_duplicate_retains_both_distinct_returns():
    report={'cash_movers':{'ABC':1,'OTHER':2},'futures':{'key':{'name':'ABC','price_pct':1.2}},
            'ranks':{'cash_up':['ABC','OTHER'],'futures_up':['key']}}
    rows=combined_movers(report,'up')
    assert len(rows)==2
    assert rows[0]['cash']==1 and rows[0]['future']==1.2
    assert rows[0]['scopes']==['CASH','FUTURES']


def test_missing_leader_history_is_not_reconstructed_from_current_winner():
    assert 'pending' in leader_trail({'sector_rotation':[{'name':'Nifty Bank','relative_pp':1}]})


def test_above_spot_max_put_is_not_called_support():
    from app.services.hourly_pulse_compact import oi_read
    chain={'spot':100,'expiry':'2026-12-01','strikes':{'90':[1,5],'110':[8,100]}}
    lines=oi_read(chain,None)
    assert '90' in lines[0] and '110' in lines[0]
    assert 'Support watch 90 / Resistance watch 110' in lines[0]
    no_support={**chain,'strikes':{'110':[8,100]}}
    assert 'support unclear' in oi_read(no_support,None)[2]
