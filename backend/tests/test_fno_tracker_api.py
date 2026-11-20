from datetime import date
from fastapi import HTTPException
import pytest
from app.api.home import tracker_stock_options
from app.services import fno_tracker_workspace as service


def test_rejects_bad_symbol_and_date_before_query():
    for symbol,day in [('A;DROP','2026-11-19'),('PNB','bad-date')]:
        with pytest.raises(HTTPException) as caught:tracker_stock_options(symbol,day,None)
        assert caught.value.status_code==422


def test_rejects_future_and_universe_miss(monkeypatch):
    monkeypatch.setattr(service,'common_session',lambda db:(date(2026,11,19),None,None))
    with pytest.raises(HTTPException) as caught:tracker_stock_options('PNB','2026-11-20',None)
    assert caught.value.status_code==422
    monkeypatch.setattr(service,'stock_options',lambda *args:None)
    with pytest.raises(HTTPException) as caught:tracker_stock_options('UNKNOWN','2026-11-19',None)
    assert caught.value.status_code==404


def test_valid_stock_returns_exact_archive(monkeypatch):
    monkeypatch.setattr(service,'common_session',lambda db:(date(2026,11,19),None,None))
    monkeypatch.setattr(service,'stock_options',lambda db,symbol,day:{'symbol':symbol,'as_of':day,'rows':[]})
    result=tracker_stock_options('PNB','2026-11-19',None)
    assert result['as_of']==date(2026,11,19)
