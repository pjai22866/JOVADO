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
SCHEDULED_REFRESH_TIME = (18, 45)


def _scheduled_refresh_pending(now: datetime, expected_date: date) -> bool:
    """Whether today's completed candle is awaiting the normal EOD retry.

    NSE's final bhavcopy can arrive after the cash close.  Between the market
    close and JOVADO's scheduled retry, freshness must remain false, but the
    user should see an honest "waiting for the official file" explanation
    rather than an unexplained mismatch.
    """
    if expected_date != now.date() or (now.hour, now.minute) < AFTER_MARKET_REFRESH_TIME:
        return False
    try:
        return (
            build_nse_capital_market_calendar(now.year).session_for(now.date()) is not None
            and (now.hour, now.minute) < SCHEDULED_REFRESH_TIME
        )
    except ValueError:
        return now.weekday() < 5 and (now.hour, now.minute) < SCHEDULED_REFRESH_TIME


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
    local_now = now.astimezone(INDIA_TIME) if now else datetime.now(INDIA_TIME)
    expected_date, calendar_note = latest_completed_market_date(local_now)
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
    fresh = calendar_note is None and latest_price_date == expected_date
    refresh_pending = _scheduled_refresh_pending(local_now, expected_date)
    return {
        "expected_market_date": expected_date.isoformat(),
        "latest_price_date": latest_price_date.isoformat() if latest_price_date else None,
        "fresh": fresh,
        "scheduled_refresh_pending": refresh_pending,
        "reason": (
            calendar_note
            if calendar_note
            else None
            if fresh
            else "Today’s official NSE end-of-day file is still pending. TradON will retry automatically at 18:45 IST."
            if refresh_pending
            else "Latest local price date does not match the latest completed NSE session."
        ),
    }
