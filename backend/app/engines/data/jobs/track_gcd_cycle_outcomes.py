"""Persist factual follow-through for GCD windows already under review.

The Radar chooses historical calendar evidence.  This job does something
different: it records what subsequently happened in the actual, dated 15
trading-session window.  It reads the canonical ``india.prices`` master and
stores compact audit facts only, so it cannot create a second price dataset.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import SessionLocal
from app.db.models.gcd_cycle_outcome import GcdCycleOutcome
from app.db.models.gcd_cycle_radar import GcdCycleRadarCandidate
from app.db.models.prices import Price

TRACK_AHEAD_DAYS = 20


def _evidence(cycle: dict) -> dict:
    """Keep enough provenance to interpret an outcome without copying prices."""
    return {
        "sample_years": cycle.get("sample_years"),
        "win_rate_pct": cycle.get("win_rate_pct"),
        "median_return_pct": cycle.get("median_return_pct"),
        "validation": cycle.get("validation"),
        "risk_profile": cycle.get("risk_profile"),
    }


def _seed_tracking_rows(db, as_of: date) -> int:
    candidates = db.scalars(
        select(GcdCycleRadarCandidate).where(GcdCycleRadarCandidate.as_of_date == as_of)
    ).all()
    values: list[dict] = []
    for candidate in candidates:
        for payload in (candidate.payload or {}).get("candidates", []):
            cycle = payload.get("cycle") or {}
            try:
                anchor = date.fromisoformat(str(cycle["anchor_date"]))
                days_to_window = int(cycle.get("days_to_window") or 0)
                cycle_id = str(cycle["cycle_id"])
                direction = str(cycle["direction"])
                sessions = int(cycle.get("window_sessions") or 15)
            except (KeyError, TypeError, ValueError):
                continue
            if anchor < as_of - timedelta(days=3) or days_to_window > TRACK_AHEAD_DAYS:
                continue
            values.append({
                "symbol": candidate.symbol,
                "cycle_id": cycle_id,
                "window_year": anchor.year,
                "calendar_anchor": anchor,
                "direction": direction,
                "window_sessions": sessions,
                "status": "SCHEDULED" if anchor > as_of else "TRACKING",
                "source_as_of": as_of,
                "historical_evidence": _evidence(cycle),
            })
    if not values:
        return 0
    statement = pg_insert(GcdCycleOutcome).values(values)
    db.execute(
        statement.on_conflict_do_update(
            index_elements=["symbol", "cycle_id", "window_year"],
            set_={
                "source_as_of": statement.excluded.source_as_of,
                "historical_evidence": statement.excluded.historical_evidence,
                "updated_at": statement.excluded.updated_at,
            },
        )
    )
    return len(values)


def _follow_through(record: GcdCycleOutcome, rows: list[Price], as_of: date) -> None:
    """Set only factual status and outcome from the one canonical price series."""
    eligible = [row for row in rows if row.date >= record.calendar_anchor]
    if not eligible:
        record.status = "SCHEDULED"
        record.source_as_of = as_of
        return
    entry = eligible[0]
    if entry.date > record.calendar_anchor + timedelta(days=3):
        record.status = "INCOMPLETE"
        record.source_as_of = as_of
        return
    record.entry_date = entry.date
    record.entry_close = float(entry.close)
    if len(eligible) < record.window_sessions:
        record.status = "TRACKING"
        record.source_as_of = as_of
        return
    window = eligible[:record.window_sessions]
    exit_row = window[-1]
    entry_close = float(entry.close)
    exit_close = float(exit_row.close)
    raw_return = ((exit_close / entry_close) - 1) * 100 if entry_close else 0.0
    directed_return = raw_return if record.direction == "bullish" else -raw_return
    if record.direction == "bullish":
        maximum_adverse = ((min(float(row.low) for row in window) / entry_close) - 1) * 100 if entry_close else 0.0
        stressed = min(float(row.low) for row in window) < float(entry.low)
    else:
        maximum_adverse = ((entry_close / max(float(row.high) for row in window)) - 1) * 100 if entry_close else 0.0
        stressed = max(float(row.high) for row in window) > float(entry.high)
    record.exit_date = exit_row.date
    record.exit_close = exit_close
    record.raw_return_pct = round(raw_return, 2)
    record.directed_return_pct = round(directed_return, 2)
    record.maximum_adverse_pct = round(maximum_adverse, 2)
    record.outcome = "RECOVERED" if directed_return > 0 and stressed else "CLEAN" if directed_return > 0 else "FAILED"
    record.status = "COMPLETED"
    record.source_as_of = as_of


def run_gcd_cycle_outcome_tracking(*, as_of: date) -> dict:
    """Seed near-term windows and update their outcome after every fresh Radar."""
    with SessionLocal() as db:
        seeded = _seed_tracking_rows(db, as_of)
        records = db.scalars(
            select(GcdCycleOutcome).where(GcdCycleOutcome.status != "COMPLETED")
        ).all()
        completed = tracking = scheduled = incomplete = 0
        for record in records:
            prices = db.scalars(
                select(Price)
                .where(Price.symbol == record.symbol, Price.date >= record.calendar_anchor)
                .order_by(Price.date)
            ).all()
            _follow_through(record, prices, as_of)
            if record.status == "COMPLETED":
                completed += 1
            elif record.status == "TRACKING":
                tracking += 1
            elif record.status == "SCHEDULED":
                scheduled += 1
            else:
                incomplete += 1
        db.commit()
    return {
        "status": "READY",
        "as_of_date": as_of.isoformat(),
        "seeded": seeded,
        "completed": completed,
        "tracking": tracking,
        "scheduled": scheduled,
        "incomplete": incomplete,
        "note": "Tracked outcomes are factual 15-session results from the canonical daily price master; they do not change historical GCD scoring.",
    }
