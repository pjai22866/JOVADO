"""Local calendar-day checks for early and month-start seasonality reports."""
from datetime import datetime
import json
from app.core.config import settings
from app.db.base import SessionLocal
from app.services.market_data_freshness import INDIA_TIME,latest_completed_market_date
from app.services.telegram_alerts import dispatch_seasonality_monthly_plan


def run(now=None):
    now=now or datetime.now(INDIA_TIME)
    expected,issue=latest_completed_market_date(now)
    if issue or expected is None:return {'status':'DATA_PENDING','reason':issue or 'Completed session unknown.'}
    token=settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    with SessionLocal() as db:return dispatch_seasonality_monthly_plan(db,token,expected,now=now)

if __name__=='__main__':print(json.dumps(run(),default=str))
