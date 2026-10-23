"""Bridge existing shared membership and completed daily prices into Research v2."""
from decimal import Decimal
from sqlalchemy import text

from app.domains.research_v2.contracts import CandleState, DataStatus, MarketTimeframe
from app.domains.research_v2.market_regime import BreadthObservation, BreadthSeries
from app.services.market_data_freshness import INDIA_TIME


def sector_memberships(db, symbol: str) -> list[str]:
    # Keep the same primary rule as existing GCD and stock-profile readers.
    return list(db.execute(text('''SELECT ic.index_name FROM india.index_constituents ic
        JOIN india.indices i USING(index_name) WHERE ic.symbol=:symbol AND i.category='Sector'
        ORDER BY ic.index_name'''),{'symbol':symbol}).scalars())


def completed_market_breadth(db, snapshot):
    frame=next((f for f in snapshot.timeframes if f.timeframe==MarketTimeframe.DAILY),None)
    base=dict(universe_id='Nifty 50',retrieved_at=snapshot.as_of,
        quality_flags=('current_constituent_universe_not_historical_membership','completed_daily_only'))
    if not frame or not frame.confirmed_candles:
        return BreadthSeries(**base,status=DataStatus.UNAVAILABLE,reason='No confirmed market daily candle.')
    candle=frame.confirmed_candles[-1]
    day=candle.end_at.astimezone(INDIA_TIME).date()
    # Both endpoints are the same verified sessions for every member.
    previous=db.execute(text("SELECT MAX(date) FROM india.index_value_history WHERE index_name='Nifty 50' AND source='NIFTY_INDICES_OFFICIAL' AND date<:day"),{'day':day}).scalar()
    members=list(db.execute(text("SELECT symbol FROM india.index_constituents WHERE index_name='Nifty 50' ORDER BY symbol")).scalars())
    if not previous or len(members)!=50:
        return BreadthSeries(**base,status=DataStatus.UNAVAILABLE,reason='Nifty 50 membership or previous official session is incomplete.')
    rows=db.execute(text('''SELECT p.symbol,p.close,old.close AS previous_close FROM india.prices p
        JOIN india.prices old ON old.symbol=p.symbol AND old.date=:previous
        WHERE p.symbol=ANY(:members) AND p.date=:day AND p.close>0 AND old.close>0'''),
        {'members':members,'day':day,'previous':previous}).mappings().all()
    if len(rows)!=len(members):
        return BreadthSeries(**base,status=DataStatus.UNAVAILABLE,reason=f'Only {len(rows)}/50 members have matching completed session endpoints.')
    advances=sum(r['close']>r['previous_close'] for r in rows)
    declines=sum(r['close']<r['previous_close'] for r in rows)
    observation=BreadthObservation(timeframe=MarketTimeframe.DAILY,state=CandleState.CONFIRMED,
        end_at=candle.end_at,observed_at=snapshot.as_of,advances=advances,declines=declines,
        unchanged=50-advances-declines,universe_count=50,completion_ratio=Decimal('1'))
    return BreadthSeries(**base,status=DataStatus.READY,observations=(observation,))
