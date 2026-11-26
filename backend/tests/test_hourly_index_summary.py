from app.services.hourly_index_summary import index_summary


def test_missing_option_pair_never_invents_a_combined_oi_conclusion():
    rows=index_summary({'futures':{'a':{'name':'NIFTY','previous_position':'Long buildup','position':'Long unwinding'}}},'Nifty 50')
    assert 'Long buildup → Long unwinding' in rows[0]
    assert 'pending' in rows[-1]


def test_summary_keeps_levels_and_observed_oi_changes_separate_from_trade_inference():
    report={'index':{'Nifty 50':{'move':.2}},'option_hour':{'Nifty 50':{
        'previous':{'support_strike':100,'resistance_strike':110,'pcr':1.1},
        'latest':{'support_strike':100,'resistance_strike':110,'pcr':1.0},
        'strikes':[{'call':100,'put':-10}]}}}
    rows=index_summary(report,'Nifty 50')
    assert '100 → 100' in rows[1] and '1.100 → 1.000' in rows[2]
    assert 'Call OI rose, Put OI fell' in rows[-1]
    assert not any('writing' in r.lower() for r in rows)
