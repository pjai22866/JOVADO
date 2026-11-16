"""Small launchd entry point for JOVADO's market-day morning Telegram plan."""
from __future__ import annotations

import json
from datetime import datetime

from app.core.config import settings
from app.db.base import SessionLocal
from app.services.telegram_alerts import dispatch_morning_market_pulse
from app.services.market_data_freshness import INDIA_TIME
from app.services.telegram_research_workflow import dispatch_weekend


def maybe_morning_catchup(db, now):
    """Bounded morning recovery, respecting per-recipient photo and legacy delivery."""
    local=now.astimezone(INDIA_TIME)
    if not (8*60+45<=local.hour*60+local.minute<10*60): return {'status':'OUTSIDE_RECOVERY_WINDOW'}
    from app.services.telegram_alerts import _is_nse_market_day, _eligible_recipients, get_or_create_market_pulse_policy
    if not _is_nse_market_day(local.date()): return {'status':'CLOSED'}
    from sqlalchemy import text
    from app.db.base import engine
    policy=get_or_create_market_pulse_policy(db)
    if not policy.enabled: return {'status':'DISABLED'}
    receivers=_eligible_recipients(db,policy)
    if not receivers: return {'status':'NO_RECIPIENTS'}
    prefix=f'market-pulse-morning:{local.date()}'
    delivered={(r[0],r[1]) for r in db.execute(text("SELECT recipient_id,event_key FROM india.telegram_deliveries WHERE event_key=ANY(:keys) AND status='SENT'"),{'keys':[prefix+':brief',prefix+':1',prefix+':2',prefix+':status']})}
    if all(
        any((r.recipient_id, prefix+suffix) in delivered for suffix in (':brief', ':status'))
        or all((r.recipient_id, prefix+f':{part}') in delivered for part in (1,2))
        for r in receivers
    ):
        return {'status':'ALREADY_DELIVERED'}
    with engine.connect() as lock:
        if not lock.execute(text('SELECT pg_try_advisory_lock(71840301)')).scalar(): return {'status':'ALREADY_RUNNING'}
        try: return run()
        finally: lock.execute(text('SELECT pg_advisory_unlock(71840301)'))


def run() -> dict[str, object]:
    token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    with SessionLocal() as db:
        now = datetime.now(INDIA_TIME)
        from app.services.telegram_intraday_monitor import save_state
        scope='worker:weekend' if now.weekday()==5 else 'worker:morning'
        try:
            result=dispatch_weekend(db, token, now) if now.weekday() == 5 else dispatch_morning_market_pulse(db, token, now=now)
            if now.weekday()==5:
                from app.services.market_data_freshness import market_source_freshness
                from app.services.telegram_portfolio_review import weekly_portfolio_reviews
                from datetime import date
                freshness=market_source_freshness(now)
                if freshness.get('fresh'):
                    result['portfolio_review']=weekly_portfolio_reviews(db,token,date.fromisoformat(freshness['latest_price_date']),now.date())
            save_state(db,scope,{'checked_at':now.isoformat(),'result':result})
            return result
        except Exception as exc:
            db.rollback()
            save_state(db,scope,{'checked_at':now.isoformat(),'result':{'status':'FAILED','reason':type(exc).__name__}})
            raise


if __name__ == "__main__":
    print(json.dumps(run(), default=str))
