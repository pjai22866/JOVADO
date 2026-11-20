"""Explicit preview/send workflow. Scheduled morning delivery keys stay unchanged."""
from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime
from threading import Lock
from uuid import uuid4

from sqlalchemy import select
from app.services.market_data_freshness import INDIA_TIME

_PREVIEWS: dict[str, dict] = {}
_LOCK = Lock()
_BUILD_LOCK = Lock()
TTL_SECONDS = 900
MAX_PREVIEWS = 8


class BriefPreviewError(ValueError):
    pass


def create_preview(db, *, now=None):
    from app.services.telegram_alerts import market_source_freshness, latest_market_report, _is_nse_market_day
    from app.services.morning_brief_data import build_morning_brief
    from app.services.morning_brief_image import render_morning_brief
    now = (now or datetime.now(INDIA_TIME)).astimezone(INDIA_TIME)
    if not _is_nse_market_day(now.date()):
        raise BriefPreviewError('Morning Brief is available on NSE trading days.')
    if not _BUILD_LOCK.acquire(blocking=False):
        raise BriefPreviewError('A Morning Brief refresh is already running. Please wait.')
    try:
        freshness = market_source_freshness(now)
        if not freshness.get('fresh') or not freshness.get('latest_price_date'):
            raise BriefPreviewError('Completed NSE cash data is pending. Connect Upstox if needed, then retry after the cash feed is ready.')
        from datetime import date
        as_of = date.fromisoformat(str(freshness['latest_price_date']))
        report = latest_market_report('DAILY')
        if not report or report.get('status') not in ('COMPLETED', 'PARTIAL') or str(report.get('market_date')) != as_of.isoformat():
            raise BriefPreviewError('The sector report for the verified close is pending. Refresh again after it is ready.')
        from app.services.morning_brief_intraday_preview import prime_preview_feeds, project_preview_data
        data = build_morning_brief(db, as_of, now, report)
        data = project_preview_data(db, data, data.get("generated_at") or now)
        generated_at = data.get("generated_at") or now
        if generated_at.date() != now.date():
            raise BriefPreviewError("The date changed during refresh. Please refresh again.")
        if data.get("_planning"):
            from app.services.planning_report_images import render_planning_morning
            photo = render_planning_morning(data, generated_at)
        else:
            photo = render_morning_brief(data, generated_at)
        preview_id = uuid4().hex
        sources = [{k: row.get(k) for k in ('name', 'provider', 'status', 'as_of', 'reason')}
                   for row in data.get('quotes', {}).values()]
        public = {'preview_id': preview_id, 'generated_at': generated_at.isoformat(), 'cash_as_of': str(as_of),
                  'image_data_url': 'data:image/png;base64,' + base64.b64encode(photo).decode(),
                  'sources': sources, 'expires_in_seconds': TTL_SECONDS,
                  'view_mode': data.get('view_mode'),
                  'issues': [data[k] for k in ('view_reason','options_reason','fno_reason') if data.get(k)],
                  'design_preview': bool(data.get('preview_revision') and not data.get('_approved_planning'))}
        with _LOCK:
            for key in list(_PREVIEWS):
                if (now - _PREVIEWS[key]['created']).total_seconds() > TTL_SECONDS:
                    del _PREVIEWS[key]
            while len(_PREVIEWS) >= MAX_PREVIEWS:
                del _PREVIEWS[next(iter(_PREVIEWS))]
            _PREVIEWS[preview_id] = {'created': generated_at, 'as_of': as_of, 'photo': photo}
        return public
    finally:
        _BUILD_LOCK.release()


def send_preview(db, preview_id, token, *, now=None):
    from app.services.telegram_alerts import get_or_create_market_pulse_policy, _eligible_recipients, _deliver_event, market_source_freshness
    from app.db.models.telegram import TelegramDelivery
    now = (now or datetime.now(INDIA_TIME)).astimezone(INDIA_TIME)
    with _LOCK:
        item = deepcopy(_PREVIEWS.get(preview_id))
    if not item or not 0 <= (now-item['created']).total_seconds() <= TTL_SECONDS or item['created'].date() != now.date():
        raise BriefPreviewError('Preview expired or the server restarted. Refresh Morning Brief before sending.')
    freshness = market_source_freshness(now)
    if not freshness.get('fresh') or str(freshness.get('latest_price_date')) != str(item['as_of']):
        raise BriefPreviewError('The completed session changed or is no longer verified. Refresh the preview.')
    policy = get_or_create_market_pulse_policy(db)
    if not policy.enabled:
        raise BriefPreviewError('Market Pulse delivery is paused. Its saved policy has not been changed.')
    if not token:
        raise BriefPreviewError('Telegram bot is not connected.')
    recipients = _eligible_recipients(db, policy)
    if not recipients:
        raise BriefPreviewError('No enabled Market Pulse recipients.')
    key = f'market-pulse-morning-update:{now.date()}:{preview_id}'
    caption = (f'TradON · Updated Morning Brief · {now:%d-%m-%Y}\n'
               f'Generated {item["created"]:%H:%M} IST · NSE data {item["as_of"]:%d-%m-%Y} close\n'
               'Quote sources and observation times are labelled; delayed quotes are not live.')
    result = _deliver_event(db, token, policy, event_key=key, category='MARKET_PULSE_UPDATED_BRIEF', message=caption, photo=item['photo'])
    statuses = list(db.scalars(select(TelegramDelivery.status).where(
        TelegramDelivery.event_key == key,
        TelegramDelivery.recipient_id.in_([r.recipient_id for r in recipients]))))
    complete = len(statuses) == len(recipients) and all(s == 'SENT' for s in statuses)
    review = any(s in ('UNKNOWN', 'SENDING') for s in statuses)
    return {**result, 'status': 'DELIVERED' if complete else 'DELIVERY_REVIEW' if review else 'FAILED',
            'message': 'Updated Morning Brief delivered to all enabled Market Pulse recipients.' if complete
            else 'Delivery needs review. Do not create a new preview to retry an uncertain delivery.' if review
            else 'Delivery failed for at least one recipient. Retry this same preview to avoid duplicates.'}
