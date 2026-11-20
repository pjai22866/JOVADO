"""Deliver a visually verified, dated Closing PDF through existing Telegram policy.

The Codex 20:45 automation prepares and visually checks the report before
calling this bridge. This module never generates a second report or starts a
scan. An approval binds the reviewed PDF bytes to the approved layout source.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from pypdf import PdfReader

from app.services.market_data_freshness import INDIA_TIME, latest_completed_market_date
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar

LAYOUT_ID = "tradon-closing-navy-3page-v1"
LAYOUT_REFERENCE = Path("/Users/jaimin/.codex/visualizations/2026/09/02/01a06088-1538-7c91-835c-8c377c2f6f99/output/pdf/JOVADO_Daily_Closing_16Nov2026_navy_compact.pdf")
REPORT_DIRECTORY = Path("/Users/jaimin/Documents/Codex/2026-09-02/jovado/outputs/daily-closing")
MAX_PDF_BYTES = 45_000_000


def validate_report(path: Path, session: date) -> bytes:
    path = path.resolve()
    if path.parent != REPORT_DIRECTORY.resolve() or path.suffix.lower() != ".pdf":
        raise ValueError("Closing PDF must be in the configured daily-closing directory")
    if not build_nse_capital_market_calendar(session.year).session_for(session):
        raise ValueError("The PDF date is not a verified NSE trading session")
    if path.stat().st_size > MAX_PDF_BYTES:
        raise ValueError("Closing PDF exceeds the upload size limit")
    data = path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF signature")
    reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted or len(reader.pages) != 3:
        raise ValueError("Closing report must have exactly three unencrypted pages")
    expected = f"{session.day} {session:%b %Y}"
    for page in reader.pages:
        text = " ".join((page.extract_text() or "").split())
        if expected not in text or "tradon" not in text.lower():
            raise ValueError("Every page must carry TradON and the report session date")
    return data


def approval_path(path: Path) -> Path:
    return path.with_suffix(".approved.json")


def approve_report(path: Path, session: date, now: datetime) -> dict:
    """Call only after rendering all pages and comparing the approved reference."""
    data = validate_report(path, session)
    record = {"layout_id": LAYOUT_ID, "session_date": session.isoformat(),
              "pdf_sha256": sha256(data).hexdigest(),
              "reference_sha256": sha256(LAYOUT_REFERENCE.read_bytes()).hexdigest(),
              "visually_verified": True, "verified_at": now.astimezone(INDIA_TIME).isoformat()}
    target = approval_path(path)
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, indent=2))
    temporary.replace(target)
    return record


def checked_document(path: Path, session: date) -> bytes:
    data = validate_report(path, session)
    record = json.loads(approval_path(path).read_text())
    expected = {"layout_id": LAYOUT_ID, "session_date": session.isoformat(),
                "pdf_sha256": sha256(data).hexdigest(),
                "reference_sha256": sha256(LAYOUT_REFERENCE.read_bytes()).hexdigest(),
                "visually_verified": True}
    if any(record.get(key) != value for key, value in expected.items()):
        raise ValueError("PDF or layout reference changed since the visual check")
    return data


def deliver_report(db, path: Path, session: date, now: datetime, *, token=None, send=False) -> dict:
    from app.services.telegram_alerts import _deliver_event, _eligible_recipients, get_or_create_market_pulse_policy

    expected, issue = latest_completed_market_date(now)
    if issue or session != expected:
        return {"status": "SESSION_MISMATCH", "report_session": str(session), "expected_session": str(expected)}
    data = checked_document(path, session)
    policy = get_or_create_market_pulse_policy(db)
    if not policy.enabled:
        return {"status": "POLICY_DISABLED"}
    recipients = _eligible_recipients(db, policy)
    if not recipients:
        return {"status": "NO_ENABLED_RECIPIENTS"}
    if not send:
        return {"status": "READY", "session": str(session), "pages": 3,
                "recipients": len(recipients), "format": "document", "sent": 0}
    if not token:
        return {"status": "TOKEN_NOT_CONFIGURED"}
    outcome = _deliver_event(
        db, token, policy, event_key=f"daily-closing-pdf:{session}", category="DAILY_CLOSING_PDF",
        message=f"TradON · Daily Closing Report\nCompleted NSE session: {session:%d-%m-%Y}\n3-page PDF · Dated feeds and Pending sections are labelled.\nResearch context only.",
        document=(path.name, data),
    )
    from app.db.models.telegram import TelegramDelivery
    from sqlalchemy import select
    statuses = list(db.scalars(select(TelegramDelivery.status).where(
        TelegramDelivery.event_key == f"daily-closing-pdf:{session}",
        TelegramDelivery.recipient_id.in_([r.recipient_id for r in recipients]),
    )))
    confirmed = len(statuses) == len(recipients) and all(value == "SENT" for value in statuses)
    return {"status": "DELIVERED" if confirmed else "DELIVERY_REVIEW", "session": str(session),
            "format": "document", **outcome}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", type=date.fromisoformat, required=True)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--approve-layout", action="store_true", help="Attest that all three rendered pages match the approved reference")
    parser.add_argument("--send", action="store_true")
    args = parser.parse_args()
    now = datetime.now(INDIA_TIME)
    if args.approve_layout:
        approve_report(args.pdf, args.session, now)
    from app.core.config import settings
    from app.db.base import SessionLocal
    token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    with SessionLocal() as db:
        result = deliver_report(db, args.pdf, args.session, now, token=token, send=args.send)
    print(json.dumps(result))
    if result["status"] not in ("READY", "DELIVERED"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
