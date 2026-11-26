from datetime import datetime,timedelta
from io import BytesIO
from PIL import Image
from app.services.hourly_pulse import IST
from app.services.nifty_nr_patterns import narrow_tags,evaluate
from app.services.nifty_nr_alerts import due
from app.services.nifty_nr_image import render_pages

OPEN=datetime(2026,11,26,9,15,tzinfo=IST)
def slot(i,lo=100,hi=110,close=105):return {'start':(OPEN+timedelta(minutes=i*5)).isoformat(),'bar':{'open':105,'high':hi,'low':lo,'close':close,'volume':0}}

def test_strict_nr7_implies_nr5_and_ties_or_missing_never_match():
    bars=[{'high':100+r,'low':100} for r in (9,8,7,6,5,4,3)]
    assert narrow_tags(bars)==['NR5','NR7']
    assert narrow_tags(bars[:-1]+[{'high':104,'low':100}])==[]
    assert narrow_tags(bars[:-1]+[None])==[]
    decimals=[{'high':102,'low':100}]*4+[{'high':101.2,'low':100.1}]
    assert narrow_tags(decimals)==['NR5']
    assert narrow_tags([{'high':101.2,'low':100.1}]*5)==[]

def test_initialization_emits_latest_only_and_nr7_is_one_event():
    rows=[slot(i,100,100+r,101) for i,r in enumerate((9,8,7,6,5,4,3))]
    state,events=evaluate(rows,5)
    assert len(events)==1 and events[0]['tags']==['NR5','NR7']
    assert not evaluate(rows,5,state)[1]
    assert events[0]['closed_at']==(OPEN+timedelta(minutes=35)).isoformat()

def test_wick_does_not_break_but_close_breaks_and_returns_inside():
    setup={'at':OPEN.isoformat(),'tags':['NR5'],'high':110,'low':100}
    prior={'armed':setup,'broken':[],'cursor':OPEN.isoformat(),'gap':False}
    state,events=evaluate([slot(0,99,112,105)],5,prior)
    assert not events and state['armed']
    state,events=evaluate([slot(1,104,112,111)],5,state)
    assert len(events)==1 and events[0]['kind']=='RANGE_BROKEN' and events[0]['direction']=='UP'
    state,events=evaluate([slot(2,104,113,112)],5,state)
    assert not events
    state,events=evaluate([slot(3,102,110,108)],5,state)
    assert len(events)==1 and events[0]['kind']=='BACK_INSIDE'
    assert state['broken']==[]

def test_missing_bar_blocks_nr_and_marks_observation_gap():
    setup={'at':OPEN.isoformat(),'tags':['NR5'],'high':110,'low':100}
    prior={'armed':setup,'broken':[],'cursor':OPEN.isoformat(),'gap':False}
    rows=[{'start':OPEN.isoformat(),'bar':None},slot(1,105,113,112)]
    state,events=evaluate(rows,5,prior)
    assert events[0]['observation_gap'] and events[0]['kind']=='RANGE_BROKEN'

def test_session_gates_and_settle_window():
    assert due(OPEN+timedelta(minutes=5)) is None
    assert due(OPEN+timedelta(minutes=6))[1]==OPEN+timedelta(minutes=5)
    assert due(OPEN+timedelta(minutes=9)) is None
    assert due(datetime(2026,11,28,10,1,tzinfo=IST)) is None
    assert due(datetime(2026,11,24,10,1,tzinfo=IST)) is None
    assert due(datetime(2026,11,26,15,31,tzinfo=IST))
    assert due(datetime(2026,11,26,15,34,tzinfo=IST)) is None

def test_compact_cards_paginate_without_cutting_events():
    row={'kind':'SETUP','timeframe':5,'closed_at':(OPEN+timedelta(minutes=35)).isoformat(),'setup_at':OPEN.isoformat(),
         'tags':['NR5','NR7'],'high':110,'low':100,'range':10,'close':105,'direction':None}
    pages=render_pages([row]*9,row['closed_at'])
    assert len(pages)==2
    assert Image.open(BytesIO(pages[0])).size==(1500,1520)
    assert Image.open(BytesIO(pages[1])).size==(1500,460)
