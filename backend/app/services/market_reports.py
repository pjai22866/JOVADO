"""Generate transparent sector-first daily and weekly market briefs.

This service intentionally produces a review report, not a composite score or
trade instruction. A user can see each time-window's result and open the
relevant sector to inspect the underlying stock evidence.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import SessionLocal
from app.db.models.market_report import MarketReport
from app.engines.research.sector_relative_strength import get_sector_relative_strength
from app.services.market_data_freshness import latest_completed_market_date

_INDIA_TIME = ZoneInfo("Asia/Kolkata")
_WINDOWS_BY_KIND = {
    "DAILY": (5, 10, 15, 20),
    "WEEKLY": (20, 60, 120),
}


def _json_value(value: object) -> dict:
    return json.loads(json.dumps(value, default=str))


def _ranking_for_window(days: int, market_date: date | None) -> dict:
    response = (get_sector_relative_strength(days) if market_date is not None
                else {"error": "Verified NSE close date is unavailable."})
    if "error" in response:
        return {
            "days": days,
            "available": False,
            "source": None,
            "leaders": [],
            "laggards": [],
            "unavailable_count": 0,
            "issue": str(response["error"]),
        }

    supplied_rows = response.get("sectors", [])
    rows = [row for row in supplied_rows
            if row.get("days") == days and row.get("as_of_date") == market_date.isoformat()]
    ranked = sorted(rows, key=lambda item: item["outperformance_pct"], reverse=True)
    leaders = [item for item in ranked if item["outperformance_pct"] > 0][:5]
    laggards = [item for item in reversed(ranked) if item["outperformance_pct"] < 0][:5]
    return {
        "days": days,
        "available": bool(rows),
        "source": response.get("source"),
        "leaders": leaders,
        "laggards": laggards,
        "unavailable_count": response.get("unavailable_count", 0) + len(supplied_rows) - len(rows),
        "issue": None if rows else "No confirmed sector history is available for this window.",
    }


def build_market_report(
    report_kind: str,
    *,
    generated_at: datetime | None = None,
    market_date: date | None = None,
) -> dict:
    normalized_kind = report_kind.upper()
    if normalized_kind not in _WINDOWS_BY_KIND:
        raise ValueError("report_kind must be DAILY or WEEKLY")
    now = generated_at or datetime.now(_INDIA_TIME)
    if market_date is None:
        completed_date, calendar_issue = latest_completed_market_date(now)
        market_date = None if calendar_issue else completed_date
    windows = [_ranking_for_window(days, market_date) for days in _WINDOWS_BY_KIND[normalized_kind]]
    available = [window for window in windows if window["available"]]
    complete = len(available) == len(windows) and all(not window["unavailable_count"] for window in windows)
    primary_days = 20 if normalized_kind == "DAILY" else 60
    primary = next((window for window in windows if window["days"] == primary_days), windows[0])
    return {
        "report_kind": normalized_kind,
        # A weekend/catch-up run can be generated after the market session it
        # describes. Keep the report tied to the confirmed source date rather
        # than silently labelling Friday's closes as Sunday's market data.
        "market_date": market_date.isoformat() if market_date is not None else None,
        "generated_at": now.isoformat(),
        "status": "COMPLETED" if complete else "PARTIAL" if available else "UNAVAILABLE",
        "basis": {
            "primary_window_days": primary["days"],
            "description": "Outperformance is the index return minus Nifty 50 return, using completed closes only.",
        },
        "primary_leaders": primary["leaders"],
        "primary_laggards": primary["laggards"],
        "windows": windows,
    }


def generate_market_report(
    report_kind: str,
    *,
    source_refresh_run_id: str | None = None,
    market_date: date | None = None,
) -> dict:
    report = build_market_report(report_kind, market_date=market_date)
    if report["market_date"] is None or report["status"] == "UNAVAILABLE":
        return report
    report_id = str(uuid4())
    generated_at = datetime.now(_INDIA_TIME)
    with SessionLocal() as db:
        stmt = pg_insert(MarketReport).values(
            report_id=report_id,
            report_kind=report["report_kind"],
            market_date=date.fromisoformat(report["market_date"]),
            status=report["status"],
            source_refresh_run_id=source_refresh_run_id,
            payload=_json_value(report),
            issue=None if report["status"] == "COMPLETED" else "Some sector windows are unavailable; no values were estimated.",
            generated_at=generated_at,
        )
        db.execute(
            stmt.on_conflict_do_update(
                constraint="uq_market_report_kind_date",
                set_={
                    "status": stmt.excluded.status,
                    "source_refresh_run_id": stmt.excluded.source_refresh_run_id,
                    "payload": stmt.excluded.payload,
                    "issue": stmt.excluded.issue,
                    "generated_at": stmt.excluded.generated_at,
                },
            )
        )
        db.commit()
    return report


def latest_market_report(report_kind: str) -> dict | None:
    normalized_kind = report_kind.upper()
    if normalized_kind not in _WINDOWS_BY_KIND:
        raise ValueError("report_kind must be DAILY or WEEKLY")
    with SessionLocal() as db:
        report = db.execute(
            select(MarketReport)
            .where(MarketReport.report_kind == normalized_kind)
            .order_by(MarketReport.market_date.desc(), MarketReport.generated_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if report is None:
            return None
        payload = dict(report.payload)
        payload.update(
            {
                "report_id": report.report_id,
                "status": report.status,
                "source_refresh_run_id": report.source_refresh_run_id,
                "issue": report.issue,
                "generated_at": report.generated_at.isoformat(),
            }
        )
        return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate a stored TradON market report")
    parser.add_argument("--kind", choices=("daily", "weekly"), required=True)
    arguments = parser.parse_args()
    print(generate_market_report(arguments.kind))
