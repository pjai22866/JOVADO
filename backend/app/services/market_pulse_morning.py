"""Small launchd entry point for JOVADO's market-day morning Telegram plan."""
from __future__ import annotations

import json
from datetime import datetime

from app.core.config import settings
from app.db.base import SessionLocal
from app.services.telegram_alerts import dispatch_morning_market_pulse
from app.services.market_data_freshness import INDIA_TIME
from app.services.telegram_research_workflow import dispatch_weekend


def run() -> dict[str, object]:
    token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    with SessionLocal() as db:
        now = datetime.now(INDIA_TIME)
        return dispatch_weekend(db, token, now) if now.weekday() == 5 else dispatch_morning_market_pulse(db, token, now=now)


if __name__ == "__main__":
    print(json.dumps(run(), default=str))
