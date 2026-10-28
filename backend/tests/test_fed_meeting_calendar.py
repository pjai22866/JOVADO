from datetime import datetime,timezone
from app.services.home_official_news import parse_fed_meetings


def test_fed_date_ranges_include_ongoing_meeting_without_inventing_release_time():
    html='''<div class="panel"><div class="panel-heading">2026 FOMC Meetings</div>
    <div class="row fomc-meeting"><div class="fomc-meeting__month">October</div><div class="fomc-meeting__date">27-28</div></div>
    <div class="fomc-meeting--shaded"><div class="fomc-meeting__month">December</div><div class="fomc-meeting__date">8-9*</div></div></div>'''
    rows=parse_fed_meetings(html,datetime(2026,10,28,7,tzinfo=timezone.utc))
    assert len(rows)==1 and rows[0]['starts_at']=='2026-10-27' and rows[0]['ends_on']=='2026-10-28'
    assert rows[0]['time_precision']=='DATE_ONLY'
    assert rows[0]['forecast'] is None
    assert parse_fed_meetings(html,datetime(2026,10,29,7,tzinfo=timezone.utc))==[]


def test_cross_month_dates_and_invalid_rows_are_handled_explicitly():
    html='''<div class="panel"><div class="panel-heading">2026 FOMC Meetings</div>
    <div class="fomc-meeting"><div class="fomc-meeting__month">Oct/Nov</div><div class="fomc-meeting__date">31-1</div></div>
    <div class="fomc-meeting"><div class="fomc-meeting__month">Wrong</div><div class="fomc-meeting__date">31-1</div></div></div>'''
    rows=parse_fed_meetings(html,datetime(2026,10,28,7,tzinfo=timezone.utc))
    assert len(rows)==1 and rows[0]['ends_on']=='2026-11-01'
