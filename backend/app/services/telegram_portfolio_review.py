"""Private summaries require an unlocked-portfolio opt-in and exact recipient."""
from datetime import timedelta
from types import SimpleNamespace
from sqlalchemy import select, text

from app.db.models.telegram import TelegramRecipient
from app.services.telegram_intraday_monitor import load_state, save_state
from app.services.telegram_alerts import _deliver_event, get_or_create_market_pulse_policy


def portfolio_consent(db, portfolio_id, *, recipient_id=None, enabled=None):
    scope='portfolio-share:'+portfolio_id
    state=load_state(db,scope)
    if enabled is None: return {'enabled':bool(state.get('enabled')),'recipient_id':state.get('recipient_id')}
    if enabled:
        recipient=db.get(TelegramRecipient,recipient_id)
        if not recipient or not recipient.enabled or recipient.recipient_type!='PERSONAL':
            raise ValueError('Choose one enabled personal recipient, never a group.')
    state={'enabled':bool(enabled),'recipient_id':recipient_id if enabled else None}
    save_state(db,scope,state)
    return state


def weekly_portfolio_reviews(db, token, as_of, planning_day):
    from app.api.scan_workspace import _exit_payload
    from app.db.models.scanner_workspace import PositionRecord, PositionExit, Portfolio
    base=get_or_create_market_pulse_policy(db)
    if not token or not base.enabled: return {'status':'DISABLED'}
    policy=SimpleNamespace(personal_enabled=base.personal_enabled,group_enabled=False)
    consent_rows=db.execute(text("SELECT scope,payload FROM india.telegram_monitor_state WHERE scope LIKE 'portfolio-share:%'")).mappings().all()
    outcomes=[]
    for row in consent_rows:
        consent=row['payload']
        if not consent.get('enabled'): continue
        recipient=db.get(TelegramRecipient,consent.get('recipient_id'))
        if not recipient or not recipient.enabled or recipient.recipient_type!='PERSONAL': continue
        portfolio_id=row['scope'].split(':',1)[1]
        portfolio=db.get(Portfolio,portfolio_id)
        if not portfolio: continue
        positions=db.scalars(select(PositionRecord).where(PositionRecord.portfolio_id==portfolio_id)).all()
        positions_by_id={p.position_id:p for p in positions}
        start=as_of-timedelta(days=6)
        exits=db.scalars(select(PositionExit).where(PositionExit.position_id.in_(positions_by_id),PositionExit.exited_on>=start,PositionExit.exited_on<=as_of)).all() if positions else []
        realised=sum(float(_exit_payload(positions_by_id[e.position_id],e)['realised_pnl']) for e in exits)
        active=sum(p.status=='OPEN' and p.opened_on<=as_of for p in positions)
        message=f"🔒 JOVADO • PRIVATE PORTFOLIO REVIEW\n{portfolio.name}\nRecords through: {as_of:%d-%m-%Y}\nReview period: {start:%d-%m-%Y} to {as_of:%d-%m-%Y}\n\nOpen recorded positions: {active}\nRecorded exits in period: {len(exits)}\nNet realised P&L from recorded exits: ₹{realised:,.2f}\n\nBased only on your saved records, including their recorded charges. Not live broker P&L or a recommendation. Disable sharing from the unlocked portfolio at any time."
        outcomes.append(_deliver_event(db,token,policy,event_key=f'portfolio-weekly:{portfolio_id}:{planning_day}',category='PRIVATE_PORTFOLIO_WEEKLY',message=message,recipient_ids={recipient.recipient_id}))
    return {'status':'READY','events':outcomes}
