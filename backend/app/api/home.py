"""Home reads canonical data; opening a card does not place orders."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.base import get_db
from app.services.home_overview import read_overview, index_members
from app.services.home_market_sources import market_snapshot
from app.services.home_breadth import breadth_snapshot, live_index_members
from app.services.home_fno_live import fno_live_snapshot

router = APIRouter(prefix="/api/home", tags=["home"])

@router.get("/fno-restrictions")
def fno_restrictions():
    from app.services.fno_restrictions import restrictions_snapshot
    return restrictions_snapshot()

@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    return read_overview(db)

@router.get("/markets")
def markets():
    return market_snapshot()

@router.get("/breadth")
def breadth():
    return _browser_snapshot()

@router.get("/live")
def live():
    return _browser_snapshot()


def _browser_snapshot():
    # The lookup map duplicates every stock row and is only needed by local
    # F&O/member services. Browser and Telegram readers use the stocks array.
    return {k:v for k,v in breadth_snapshot().items() if k!='stock_map'}

@router.get("/fno-live")
def fno_live():
    return fno_live_snapshot()

@router.get("/index-members-live")
def current_members(index_name: str):
    if len(index_name)>120:
        raise HTTPException(status_code=422,detail="Index name too long")
    return live_index_members(index_name)

@router.get("/index-members")
def members(index_name: str):
    if len(index_name)>120:
        raise HTTPException(status_code=422,detail="Index name too long")
    return index_members(index_name)

@router.get("/options")
def options():
    from app.services.home_options import options_snapshot
    return options_snapshot()


@router.get('/fno-tracker')
def tracker_workspace(db: Session = Depends(get_db)):
    from app.services.fno_tracker_workspace import workspace
    return workspace(db)


@router.get('/fno-tracker/options')
def tracker_stock_options(symbol: str, session: str, db: Session = Depends(get_db)):
    from datetime import date
    import re
    from app.services.fno_tracker_workspace import stock_options, common_session
    if not re.fullmatch(r'[A-Z0-9&._-]{1,32}',symbol):
        raise HTTPException(422,'Invalid stock symbol')
    try: day=date.fromisoformat(session)
    except ValueError: raise HTTPException(422,'Invalid session date')
    latest,_,_=common_session(db)
    if latest is None or day>latest:raise HTTPException(422,'Completed session required')
    value=stock_options(db,symbol,day)
    if value is None:raise HTTPException(404,'No futures eligibility for this stock and session')
    return value
