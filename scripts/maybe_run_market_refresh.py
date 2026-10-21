#!/usr/bin/env python3
"""Say whether JOVADO needs one safe after-market catch-up on app launch.

It performs no download and starts no scan itself. The launcher consumes its
small JSON decision and only starts the full worker when the latest completed
NSE session has no confirmed JOVADO refresh record. That covers a Mac being
off at the scheduled time without making every application launch expensive.
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg


INDIA_TIME = ZoneInfo("Asia/Kolkata")
# The cash market closes at 15:30, but the official end-of-day bhavcopy can
# arrive later.  Do not start a full catch-up at 16:00 and rescan yesterday's
# data when today's official file is predictably unavailable.  The scheduled
# worker owns the first safe attempt at 18:45.
AFTER_MARKET_TIME = (18, 45)
DATABASE_URL = os.environ.get(
    "JOVADO_DATABASE_URL", "postgresql://jovado:jovado_dev@127.0.0.1:5440/jovado"
)


def latest_completed_session(now: datetime) -> date:
    """Conservative weekday target; official calendar remains enforced in API."""
    target = now.date()
    if (now.hour, now.minute) < AFTER_MARKET_TIME:
        target -= timedelta(days=1)
    while target.weekday() >= 5:
        target -= timedelta(days=1)
    return target


def main() -> int:
    target = latest_completed_session(datetime.now(INDIA_TIME))
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=5) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT 1
                    FROM india.market_refresh_runs
                    WHERE pipeline_key = %s
                      AND market_date = %s
                      AND status = 'COMPLETED'
                    LIMIT 1
                    """,
                    ("daily_market_refresh", target),
                )
                already_confirmed = cursor.fetchone() is not None
    except Exception as exc:
        # An inconclusive check should never start a costly duplicate job.
        print(json.dumps({"run": False, "reason": f"Could not inspect refresh status: {exc}"}))
        return 0

    print(json.dumps({
        "run": not already_confirmed,
        "target_market_date": target.isoformat(),
        "reason": "No confirmed refresh exists for the latest completed session."
        if not already_confirmed
        else "The latest completed session is already refreshed.",
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
