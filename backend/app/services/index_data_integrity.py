"""Calendar and source boundaries for daily index closes and live quotes."""
from datetime import date, datetime, timezone

from sqlalchemy import text

from app.db.base import engine
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.services.market_data_freshness import latest_completed_market_date


def is_session(day: date) -> bool:
    try:
        return build_nse_capital_market_calendar(day.year).session_for(day) is not None
    except ValueError:
        # A provider-verified date from an older, unmodelled calendar is
        # retained rather than guessing away an official special session.
        return True


def valid_completed_date(day: date) -> bool:
    latest, _ = latest_completed_market_date()
    return bool(latest and day <= latest and is_session(day))


def quarantine_invalid_history() -> dict:
    """Move suspect records recoverably; never promote a carried-forward close."""
    cutoff, _ = latest_completed_market_date()
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        dates = connection.execute(text('SELECT DISTINCT date FROM india.index_value_history')).scalars().all()
        invalid = {day: 'Non-session calendar date' if not is_session(day) else 'Incomplete/future session' for day in dates if not is_session(day) or (cutoff and day > cutoff)}
        moved = 0
        for day, reason in invalid.items():
            result = connection.execute(text('''INSERT INTO india.index_history_quarantine(index_name,date,value,source,reason,quarantined_at)
                SELECT index_name,date,value,source,:reason,:now FROM india.index_value_history WHERE date=:day
                ON CONFLICT(index_name,date) DO NOTHING'''), {'reason': reason, 'now': now, 'day': day})
            moved += result.rowcount
            connection.execute(text('DELETE FROM india.index_value_history WHERE date=:day'), {'day': day})
        result = connection.execute(text('''INSERT INTO india.index_history_quarantine(index_name,date,value,source,reason,quarantined_at)
            SELECT index_name,date,value,source,'Legacy mixed-source record; official re-verification required',:now
            FROM india.index_value_history WHERE source<>'NIFTY_INDICES_OFFICIAL'
            ON CONFLICT(index_name,date) DO NOTHING'''), {'now': now})
        legacy_moved = result.rowcount
        connection.execute(text("DELETE FROM india.index_value_history WHERE source<>'NIFTY_INDICES_OFFICIAL'"))
    return {'status': 'READY', 'archived_rows': moved + legacy_moved, 'legacy_unverified_rows': legacy_moved, 'dates': {str(k): v for k,v in invalid.items()}}
