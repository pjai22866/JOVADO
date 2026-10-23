"""Small read-only projection of existing stores; no second research database."""
from datetime import datetime
from sqlalchemy import text
from app.services.market_data_freshness import INDIA_TIME, latest_completed_market_date


def daily_desk(db):
    now=datetime.now(INDIA_TIME)
    latest=db.execute(text('SELECT MAX(date) FROM india.prices')).scalar()
    expected,note=latest_completed_market_date(now)
    report=db.execute(text("SELECT market_date,payload,status FROM india.market_reports WHERE report_kind='DAILY' ORDER BY market_date DESC LIMIT 1")).mappings().first()
    gcd=db.execute(text('SELECT as_of_date,ready_count,watching_count,candidate_count,processing_error_count FROM india.gcd_cycle_radar_runs ORDER BY as_of_date DESC LIMIT 1')).mappings().first()
    watchlist=db.execute(text('''SELECT w.symbol,s.as_of_date,s.payload FROM india.manual_watchlist_items w
        LEFT JOIN india.telegram_watchlist_state s USING(symbol) ORDER BY w.symbol LIMIT 20''')).mappings().all()
    alerts=db.execute(text("SELECT category,status,delivered_at FROM india.telegram_deliveries ORDER BY attempted_at DESC NULLS LAST LIMIT 5")).mappings().all()
    return {'checked_at':now,'price_as_of':latest,'expected_session':expected,'fresh':latest==expected,'calendar_note':note,
        'market':dict(report) if report else None,'gcd':dict(gcd) if gcd else None,
        'watchlist':[dict(r) for r in watchlist],'recent_alerts':[dict(r) for r in alerts],
        'scope':'Completed data; this page does not imply live quotes, full watchlist coverage, or a trade instruction.'}
