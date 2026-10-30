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
