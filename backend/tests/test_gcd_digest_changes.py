from datetime import date
from app.services.gcd_digest_changes import compare_digest


def test_changes_compare_same_cycle_and_require_delivered_baseline():
    row = {"symbol":"TEST","cycle":{"cycle_id":"a","anchor_date":"2026-11-19","direction":"bullish"},
           "participation":{"obv":{"trend":"FALLING"}}}
    lists, baseline = compare_digest([row],[],None,date(2026,11,17))
    assert lists["quick"][0]["digest_comparison"]["label"]=="First baseline"
    assert lists["quick"][0]["starts_in_calendar_days"]==2
    lists,_=compare_digest([], [row],baseline,date(2026,11,18))
    assert lists["focus"][0]["digest_comparison"]["label"]=="Moved to Focus"
    changed = {**row,"participation":{"obv":{"trend":"RISING"}}}
    lists,_=compare_digest([changed],[],baseline,date(2026,11,18))
    assert lists["quick"][0]["digest_comparison"]["changed"]==["obv"]
    changed={**row,"cycle":{**row["cycle"],"anchor_date":"2026-12-19"}}
    lists,_=compare_digest([changed],[],baseline,date(2026,11,18))
    assert lists["quick"][0]["digest_comparison"]["label"]=="New"
