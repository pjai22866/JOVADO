"""Read-only operational evidence. Installing a schedule is not delivery proof."""
from datetime import datetime, timedelta
from pathlib import Path
import os
import plistlib
import subprocess

from sqlalchemy import text

from app.core.config import settings
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.services.market_data_freshness import INDIA_TIME

WORKFLOWS = (
    ('nifty-nr', 'Nifty NR5/NR7 range alerts', 'nifty-nr', 'MARKET_PULSE_DAILY', ('NIFTY_NR_ALERT',), '5m / 15m completed candles; setup, close outside range, return inside; changes only', 'GENERAL'),
    ('nifty-15m', 'Nifty 15m option pulse', 'nifty-quarter', 'MARKET_PULSE_DAILY', ('NIFTY_QUARTER_PULSE',), '15m futures/OI capture and image after ~2 minutes, 09:30–15:30 IST; completed-hour positioning shifts', 'GENERAL'),
    ('daily-closing', 'Daily Closing PDF', 'daily-closing', 'MARKET_PULSE_DAILY', ('DAILY_CLOSING_PDF',), 'Market days 20:45 IST; pending-data retries 20:55 / 21:10', 'GENERAL'),
    ('gcd-monthly', 'GCD Monthly Performance', 'gcd-monthly', 'LOCAL_REPORT', (), 'Month end 21:15 IST; downloadable report, no Telegram send', 'LOCAL_REPORT'),
    ('delivery', 'Delivery Rotation & Radar', 'delivery-radar', 'MARKET_PULSE_DAILY', ('DELIVERY_RADAR',), 'Market days 21:00 IST; pending-data retries 21:15 / 21:30 / 22:00', 'GENERAL'),
    ('morning', 'Morning Market Pulse', 'morning-market-pulse', 'MARKET_PULSE_DAILY', ('MARKET_PULSE_MAP','MARKET_PULSE_QUEUE','MARKET_PULSE_STALE_STATUS'), 'Market days 08:45 IST', 'GENERAL'),
    ('intraday', 'Live sector rotation', 'intraday-monitor', 'MARKET_PULSE_DAILY', ('INTRADAY_SECTOR_ROTATION',), 'Every 5 minutes in session; changes only', 'GENERAL'),
    ('weekend', 'Weekly GCD planner', 'morning-market-pulse', 'GCD_RESEARCH_AUTOMATION', ('GCD_WEEKEND_PLANNER',), 'Saturday 09:00 IST', 'GENERAL'),
    ('seasonality', 'Monthly Seasonality', 'seasonality-plan', 'SEASONALITY_RESEARCH_AUTOMATION', ('SEASONALITY_MONTHLY_PLAN',), '10 calendar days before month start + updated plan on the 1st; 21:20 / 21:45 IST', 'GENERAL'),
    ('gcd', 'GCD cycle alerts', 'market-refresh', 'GCD_RESEARCH_AUTOMATION', ('GCD_MONTHLY_PLAN','GCD_UPCOMING','GCD_FOCUS','GCD_ACTIVE_PRIORITY'), 'After verified daily refresh', 'GENERAL'),
    ('watchlist', 'Watchlist changes', 'market-refresh', 'MARKET_PULSE_DAILY', ('WATCHLIST_STRUCTURE_CHANGE',), 'After verified daily refresh; changes only', 'PERSONAL'),
    ('health', 'Data-health changes', 'intraday-monitor', 'MARKET_PULSE_DAILY', ('DATA_HEALTH_CHANGE',), '08:30–21:00 IST; persistent changes only', 'PERSONAL'),
    ('review', 'Daily follow-through & scanner digest', 'market-refresh', 'MARKET_PULSE_DAILY', ('DAILY_REVIEW',), 'After verified daily refresh; one dated digest', 'GENERAL'),
    ('setup', 'Saved watchlist setup transitions', 'intraday-monitor', 'MARKET_PULSE_DAILY', ('WATCHLIST_SETUP_CHANGE',), 'In session; 2 watched stocks per check, round-robin; changes only', 'PERSONAL'),
    ('filings', 'Official watchlist filings', 'market-refresh', 'MARKET_PULSE_DAILY', ('WATCHLIST_OFFICIAL_FILING',), 'After verified daily refresh; bounded personal watchlist checks', 'PERSONAL'),
    ('portfolio', 'Private weekly portfolio review', 'morning-market-pulse', 'MARKET_PULSE_DAILY', ('PRIVATE_PORTFOLIO_WEEKLY',), 'Saturday 09:00 IST; explicit unlocked-portfolio opt-in only', 'PERSONAL'),
)


def scheduler_evidence(suffix: str) -> dict:
    label = f'com.jaimin.jovado.{suffix}'
    path = Path.home()/'Library/LaunchAgents'/f'{label}.plist'
    result = {'installed':path.is_file(), 'loaded':False, 'state':'UNVERIFIED', 'last_exit_code':None}
    if not result['installed']:
        return {**result, 'state':'NOT_INSTALLED'}
    try:
        with path.open('rb') as stream:
            plist = plistlib.load(stream)
        result['interval_seconds'] = plist.get('StartInterval')
        result['calendar'] = plist.get('StartCalendarInterval')
        check = subprocess.run(['launchctl','print',f'gui/{os.getuid()}/{label}'],capture_output=True,text=True,timeout=2)
        if check.returncode:
            return {**result,'state':'NOT_LOADED'}
        result.update(loaded=True, state='SCHEDULED')
        for line in check.stdout.splitlines():
            stripped=line.strip()
            if stripped.startswith('last exit code = '):
                value=stripped.split(' = ',1)[1]
                if value.lstrip('-').isdigit(): result['last_exit_code']=int(value)
            if stripped=='state = running': result['state']='RUNNING'
        if result['last_exit_code'] not in (None,0): result['state']='LAST_RUN_FAILED'
        legacy_lock=Path('/tmp')/f'jovado-{suffix}.lock'
        runner=plist.get('ProgramArguments', [''])[0]
        if legacy_lock.is_dir() and runner and 'mkdir "$lock_dir"' in Path(runner).read_text():
            result['state']='LEGACY_LOCK_REVIEW_REQUIRED'
        return result
    except (OSError,ValueError,subprocess.TimeoutExpired,plistlib.InvalidFileException):
        return result


def next_check(kind: str, now: datetime) -> str | None:
    """Next eligible check, never a promise that a qualifying alert will exist."""
    for offset in range(40):
        day=now.date()+timedelta(days=offset)
        if kind=='seasonality':
            from app.services.monthly_seasonality_plan import due_plans
            if due_plans(day):
                for h,m in ((21,20),(21,45)):
                    check=datetime.combine(day,datetime.min.time(),INDIA_TIME).replace(hour=h,minute=m)
                    if check>now:return check.isoformat()
            continue
        try:
            session=build_nse_capital_market_calendar(day.year).session_for(day)
        except ValueError:
            return None
        if kind=='gcd-monthly':
            from calendar import monthrange
            candidate=datetime.combine(day,datetime.min.time(),INDIA_TIME).replace(hour=21,minute=15) if day.day==monthrange(day.year,day.month)[1] or day.day<=3 else None
        elif kind=='daily-closing':
            candidate=next((datetime.combine(day,datetime.min.time(),INDIA_TIME).replace(hour=h,minute=m) for h,m in ((20,45),(20,55),(21,10)) if datetime.combine(day,datetime.min.time(),INDIA_TIME).replace(hour=h,minute=m)>now),None) if session else None
        elif kind=='weekend':
            candidate=datetime.combine(day,datetime.min.time(),INDIA_TIME).replace(hour=9) if day.weekday()==5 else None
        elif kind=='nifty-nr':
            candidate=None
            if session and session.opens_at.strftime('%H:%M')=='09:15':
                boundary=session.opens_at+timedelta(minutes=5)
                while boundary<=session.closes_at:
                    check=boundary+timedelta(minutes=1)
                    if check>now:
                        candidate=check;break
                    boundary+=timedelta(minutes=5)
        elif kind=='nifty-15m':
            candidate=None
            if session and session.opens_at.strftime('%H:%M')=='09:15':
                boundary=session.opens_at+timedelta(minutes=15)
                while boundary<=session.closes_at:
                    check=boundary+timedelta(minutes=2)
                    if check>now:
                        candidate=check;break
                    boundary+=timedelta(minutes=15)
        elif kind=='intraday':
            candidate=max(now+timedelta(minutes=5),session.opens_at+timedelta(minutes=15)) if session else None
            if candidate and candidate>=session.closes_at: candidate=None
        elif kind=='health':
            candidate=max(now+timedelta(minutes=5),datetime.combine(day,datetime.min.time(),INDIA_TIME).replace(hour=8,minute=30))
            if candidate.hour>=21: candidate=None
        elif kind=='delivery':
            candidate=next((datetime.combine(day,datetime.min.time(),INDIA_TIME).replace(hour=h,minute=m) for h,m in ((21,0),(21,15),(21,30),(22,0)) if datetime.combine(day,datetime.min.time(),INDIA_TIME).replace(hour=h,minute=m)>now),None) if session else None
        else:
            candidate=datetime.combine(day,datetime.min.time(),INDIA_TIME).replace(hour=8 if kind=='morning' else 18,minute=45) if session else None
        if candidate and candidate>now: return candidate.isoformat()
    return None


def control_center(db, now: datetime | None = None) -> dict:
    now=(now or datetime.now(INDIA_TIME)).astimezone(INDIA_TIME)
    policies={r['policy_key']:dict(r) for r in db.execute(text('SELECT * FROM india.telegram_alert_policies')).mappings()}
    deliveries=[dict(r) for r in db.execute(text('''SELECT d.category,d.status,d.event_key,d.attempted_at,d.delivered_at,
        d.provider_message_id,r.recipient_type FROM india.telegram_deliveries d
        JOIN india.telegram_recipients r USING(recipient_id)
        ORDER BY d.attempted_at DESC NULLS LAST LIMIT 300''')).mappings()]
    latest_by_category=[dict(r) for r in db.execute(text('''WITH ranked AS (
        SELECT d.category,d.status,d.event_key,d.attempted_at,d.delivered_at,d.provider_message_id,r.recipient_type,
        ROW_NUMBER() OVER(PARTITION BY d.category,r.recipient_type ORDER BY d.attempted_at DESC NULLS LAST) rank
        FROM india.telegram_deliveries d JOIN india.telegram_recipients r USING(recipient_id))
        SELECT * FROM ranked WHERE rank=1 ORDER BY attempted_at DESC NULLS LAST''')).mappings()]
    states={r['scope']:dict(r['payload']) for r in db.execute(text("SELECT scope,payload FROM india.telegram_monitor_state WHERE scope LIKE 'worker:%' OR scope=:live OR scope='watchlist-monitor'"),{'live':f'live:{now.date()}'}).mappings()}
    schedules={suffix:scheduler_evidence(suffix) for suffix in {w[2] for w in WORKFLOWS}}
    portfolio_opt_in=db.execute(text("SELECT COUNT(*) FROM india.telegram_monitor_state WHERE scope LIKE 'portfolio-share:%' AND payload->>'enabled'='true'")).scalar()
    workflows=[]
    for key,title,suffix,policy_key,categories,timing,route in WORKFLOWS:
        policy=policies.get(policy_key,{})
        events=[d for d in latest_by_category if d['category'] in categories]
        enabled=bool(policy.get('enabled'))
        if key=='gcd-monthly': enabled=True
        if key=='seasonality': enabled=enabled and bool(policy.get('monthly_plan_enabled'))
        if key=='portfolio': enabled=enabled and bool(portfolio_opt_in)
        destinations=[]
        if policy.get('personal_enabled'): destinations.append('PERSONAL')
        if route!='PERSONAL' and policy.get('group_enabled'): destinations.append('GROUP')
        if key=='portfolio' and not enabled: destinations=[]
        last=events[0] if events else None
        scheduler=dict(schedules[suffix])
        module='telegram_official_events.py' if key=='filings' else 'telegram_portfolio_review.py' if key=='portfolio' else 'telegram_daily_review.py'
        if key in ('review','setup','filings','portfolio') and not (Path.home()/'Library/Application Support/JOVADO/runtime/backend/app/services'/module).is_file():
            scheduler['state']='AWAITING_RUNTIME_RESTART'
        reason='Paused by policy.' if not enabled else 'No destination enabled.' if not destinations else (
            'Last attempt failed; inspect delivery history.' if last and last['status']=='FAILED' else
            'Delivery recorded; future checks remain conditional on data and qualifying changes.' if last else
            'No delivery proof yet. A loaded schedule alone does not prove a message was sent.')
        if key=='gcd-monthly': reason='Local downloadable report; no Telegram send. Incomplete recovery is labelled.'
        if key=='portfolio' and not portfolio_opt_in: reason='Unlock a portfolio and explicitly choose one personal receiver to enable weekly sharing.'
        worker=states.get('watchlist-monitor' if key=='setup' else 'worker:'+key)
        if worker and worker.get('checked_at'):
            observed=datetime.fromisoformat(worker['checked_at']).astimezone(INDIA_TIME)
            reason+=f" Last worker observation: {observed:%d-%m-%Y %H:%M} IST."
            if (worker.get('result') or {}).get('status'): reason+=' Result: '+str(worker['result']['status'])+'.'
        workflows.append(dict(key=key,title=title,enabled=enabled,destinations=destinations,timing=timing,
            scheduler=scheduler,next_eligible_check=next_check('intraday' if key=='setup' else 'weekend' if key=='portfolio' else key,now) if enabled else None,
            latest_delivery=last,reason=reason,worker=worker))
    return dict(checked_at=now.isoformat(),configured=bool(settings.telegram_bot_token),workflows=workflows,
        recent_deliveries=deliveries[:40],live_observation=states.get(f'live:{now.date()}',{}).get('last_check'),
        limitation='Mac must be awake, logged in, online, with database and provider login available. Next check is not a guaranteed send time.')
