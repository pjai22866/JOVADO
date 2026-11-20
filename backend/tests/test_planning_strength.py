from app.services.planning_strength import change,window_row,summaries


def test_excess_returns_are_difference_in_percentage_points_not_ratio_rs():
    dates=list(range(22));stock={d:100 for d in dates};nifty={d:100 for d in dates}
    stock[21]=110;nifty[21]=105
    row=window_row('A',stock,nifty,dates)
    for n in (1,5,10,15,20):assert abs(row['windows'][str(n)]-5)<1e-10
    assert abs(row['returns']['5']-10)<1e-10


def test_missing_middle_session_is_pending_never_zero():
    dates=list(range(22));stock={d:100 for d in dates};nifty=stock.copy();del stock[18]
    row=window_row('A',stock,nifty,dates)
    assert row['windows']['1']==0
    assert row['windows']['5'] is None
    assert row['windows']['20'] is None
    assert row['needs_data'] is True


def test_summary_distinguishes_new_strength_fading_and_counter_move():
    def row(name,values):return {'name':name,'windows':dict(zip(('1','5','10','15','20'),values))}
    s=summaries([row('STEADY',[1,2,3,4,5]),row('NEW',[1,2,-1,-2,-3]),row('FADING',[-1,2,3,4,5]),row('UNKNOWN',[1,None,3,4,5])])
    assert s['consistent']==['STEADY','FADING']
    assert s['emerging']==['NEW']
    assert s['fading']==['FADING']
    assert s['counter_move']==['FADING']
    assert s['pending']==1
