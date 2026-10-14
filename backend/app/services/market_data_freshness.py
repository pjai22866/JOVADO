"""One conservative freshness contract for all after-market research.

Daily price rows, a completed GCD batch and NSE delivery data do not always
arrive at the exact same time.  This helper makes the difference visible and
prevents an older Radar batch being presented as today's confirmation.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.db.base import SessionLocal
from app.db.models.prices import Price
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar


INDIA_TIME = ZoneInfo("Asia/Kolkata")
AFTER_MARKET_REFRESH_TIME = (16, 0)


def latest_completed_market_date(now: datetime | None = None) -> tuple[date | None, str | None]:
    """Return the newest completed NSE session, never today's live candle."""
    now = now.astimezone(INDIA_TIME) if now else datetime.now(INDIA_TIME)
    candidate = now.date()
    if (now.hour, now.minute) < AFTER_MARKET_REFRESH_TIME:
        candidate -= timedelta(days=1)

    for _ in range(14):
        try:
            calendar = build_nse_capital_market_calendar(candidate.year)
            if calendar.session_for(candidate) is not None:
                return candidate, None
        except ValueError:
            # Preserve the existing cautious fallback when the official
            # calendar manifest has not reached a future year yet.
            if candidate.weekday() < 5:
                return candidate, "Verified NSE calendar unavailable; using weekday fallback."
        candidate -= timedelta(days=1)
    return None, "No completed NSE capital-market session could be resolved."


def market_source_freshness(now: datetime | None = None) -> dict:
    """Prove the local price store contains the latest completed candle."""
    expected_date, calendar_note = latest_completed_market_date(now)
    if expected_date is None:
        return {
            "expected_market_date": None,
            "latest_price_date": None,
            "fresh": False,
            "reason": calendar_note,
        }
    try:
        with SessionLocal() as db:
            latest_price_date = db.scalar(select(func.max(Price.date)))
    except SQLAlchemyError as exc:
        return {
            "expected_market_date": expected_date.isoformat(),
            "latest_price_date": None,
            "fresh": False,
            "reason": f"Could not verify the latest local price date: {exc}",
        }
    fresh = latest_price_date == expected_date
    return {
        "expected_market_date": expected_date.isoformat(),
        "latest_price_date": latest_price_date.isoformat() if latest_price_date else None,
        "fresh": fresh,
        "reason": (
            calendar_note
            if fresh and calendar_note
            else None
            if fresh
            else "Latest local price date does not match the latest completed NSE session."
        ),
    }
