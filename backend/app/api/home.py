"""Home reads canonical data; opening a card does not place orders."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.base import get_db
from app.services.home_overview import read_overview, index_members
from app.services.home_market_sources import market_snapshot

router = APIRouter(prefix="/api/home", tags=["home"])

@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    return read_overview(db)

@router.get("/markets")
def markets():
    return market_snapshot()

@router.get("/index-members")
def members(index_name: str):
    if len(index_name)>120:
        raise HTTPException(status_code=422,detail="Index name too long")
    return index_members(index_name)
