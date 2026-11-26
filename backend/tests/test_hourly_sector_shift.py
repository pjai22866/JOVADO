from app.services.hourly_sector_shift import sector_shift

def snap(hour,**values):
    return {'boundary':f'2026-11-26T{hour:02}:15:00+05:30',
            'sector_rotation':[{'name':n,'move':v,'relative_pp':v} for n,v in values.items()]}

def test_classification_uses_relative_change_not_just_positive_return():
    result=sector_shift([snap(10,Metal=.1,IT=.4,Auto=-.5,Pharma=.2),snap(11,Metal=.3,IT=.1,Auto=-.2,Pharma=.2)])
    g=result['groups']
    assert g['gaining'][0]['name']=='Metal'
    assert g['fading'][0]['name']=='IT'
    assert g['recovering'][0]['name']=='Auto'
    assert g['holding'][0]['name']=='Pharma'
    assert g['gaining'][0]['outperformance_hours']==2

def test_missing_hour_does_not_imply_continuity_or_rank_change():
    result=sector_shift([snap(10,Metal=.1),snap(12,Metal=.3)])
    assert result['compared']==0 and result['groups']['pending'][0]['rank'] is None

def test_rank_only_uses_common_covered_sectors():
    result=sector_shift([snap(10,Metal=.1,IT=.3),snap(11,Metal=.2,IT=.1,New=.9)])
    assert result['compared']==2
    assert result['groups']['gaining'][0]['rank']==1
    assert result['groups']['pending'][0]['name']=='New'


def test_daily_streak_and_last_five_use_each_scheduled_close():
    from datetime import date,timedelta
    from app.services.hourly_sector_shift import daily_continuity
    dates=[date(2026,11,1)+timedelta(days=i) for i in range(7)]
    values={('Nifty 50',d):100.0 for d in dates}
    closes=[100,101,100,101,102,103,104]
    values.update({('Metal',d):v for d,v in zip(dates,closes)})
    result=daily_continuity(dates,values,'Metal')
    assert result['streak']==4 and result['direction']==1 and result['ahead_last5']==4
    values.pop(('Metal',dates[-2]))
    result=daily_continuity(dates,values,'Metal')
    assert result['streak'] is None and result['ahead_last5'] is None and result['covered_last5']==3


def test_negative_return_can_outperform_and_current_day_is_not_in_dates():
    from datetime import date
    from app.services.hourly_sector_shift import daily_continuity
    a,b=date(2026,11,23),date(2026,11,25)
    values={('Metal',a):100,('Metal',b):99,('Nifty 50',a):100,('Nifty 50',b):98}
    result=daily_continuity([a,b],values,'Metal')
    assert result['direction']==1 and result['streak']==1 and result['streak_lower_bound']
