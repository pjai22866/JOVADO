import pytest
from app.services.fno_tracker_context import combine


def test_date_mismatch_rejected():
    with pytest.raises(ValueError):combine({'as_of':'2026-11-19'}, {'as_of':'2026-11-18'})


def test_nearest_contract_not_best_performer_and_missing_sector_retained():
    a={'as_of':'2026-11-19','rows':[{'symbol':'X','expiry':'2026-12-01'}, {'symbol':'X','expiry':'2026-11-23'}]}
    p={'as_of':'2026-11-19','stocks':[]}
    row=combine(a,p)[0]
    assert row['front']['expiry']=='2026-11-23'
    assert len(row['contracts'])==2
    assert row['strength'] is None
    assert row['sector_memberships']==[]


def test_gcd_stored_label_cannot_make_past_date_upcoming():
    from app.services.fno_tracker_preview_image import current_cycles
    rows=[{'cycle':{'state':'UPCOMING','anchor_date':'2026-01-01'}},
          {'cycle':{'state':'UPCOMING','anchor_date':'2026-11-25'}},
          {'cycle':{'state':'ACTIVE','anchor_date':'2026-11-17'}}]
    assert current_cycles(rows,'2026-11-19')==[rows[1]]


def test_focus_checks_each_expiry_and_does_not_relabel_front():
    from app.services.fno_tracker_preview_image import focus_rows
    front={'expiry':'2026-11-23','windows':{'5':{'group':'SHORT_COVERING'}}}
    nxt={'expiry':'2026-12-29','windows':{'5':{'group':'LONG_BUILDUP','counts':{'LONG_BUILDUP':4}}}}
    rows=[{'symbol':'ABC','front':front,'contracts':[front,nxt],'strength':{'windows':{'5':2}}}]
    result=focus_rows(rows)
    assert result[0]['selected_contract'] is nxt
    assert result[0]['front'] is front
