"""Read the completed GCD Cycle Radar batch for the Scan screen."""
from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from app.db.base import engine
from app.db.models.gcd_cycle_radar import GcdCycleRadarCandidate, GcdCycleRadarRun
from app.services.market_data_freshness import market_source_freshness


_STAGE_ORDER = {"READY_FOR_REVIEW": 0, "WATCH_CLOSELY": 1, "CYCLE_ONLY": 2}
logger = logging.getLogger(__name__)


def _waiting(message: str, horizon_days: int) -> dict:
    return {
        "status": "WAITING_FOR_REFRESH",
        "message": message,
        "horizon_days": horizon_days,
        "candidates": [],
        "coverage": None,
    }


def _stale(
    message: str,
    horizon_days: int,
    *,
    data_as_of: str | None,
    freshness: dict,
    coverage: dict | None,
    candidates: list[dict],
) -> dict:
    """Present a prior verified batch for review, never as live confirmation.

    A user may reasonably want to inspect the last completed research queue
    before the current NSE session has finished publishing.  Keeping the rows
    available is useful; labelling the whole response ``STALE`` keeps callers
    from treating those rows as a new after-market confirmation.
    """
    return {
        "status": "STALE",
        "message": message,
        "data_as_of": data_as_of,
        "horizon_days": horizon_days,
        "candidates": candidates,
        "coverage": coverage,
        "freshness": freshness,
        "note": (
            "These are the last verified GCD Radar rows. Historical cycle evidence and "
            "current checks are as of the displayed batch date; review them only until "
            "the fresh after-market batch completes."
        ),
    }


def _present_candidates(
    rows: list,
    *,
    horizon_days: int,
    stage: str,
    cycle_month: int | None = None,
) -> list[dict]:
    """Flatten both current and legacy persisted Radar payload shapes."""
    def matches_requested_window(candidate: dict) -> bool:
        cycle = candidate.get("cycle", {})
        if cycle_month is not None:
            try:
                return int(str(cycle.get("calendar_anchor", "")).split("-", 1)[0]) == cycle_month
            except (TypeError, ValueError):
                return False
        return cycle.get("state") == "ACTIVE" or int(cycle.get("days_to_window", 9999)) <= horizon_days

    candidates = [
        candidate
        for row in rows
        for candidate in (
            row["payload"].get("candidates")
            if isinstance(row["payload"], dict) and "candidates" in row["payload"]
            else [dict(row["payload"])]
        )
        if matches_requested_window(candidate)
    ]
    if stage != "all":
        stage_value = {"ready": "READY_FOR_REVIEW", "watch": "WATCH_CLOSELY", "cycle": "CYCLE_ONLY"}.get(stage)
        candidates = [candidate for candidate in candidates if candidate.get("stage") == stage_value]
    candidates.sort(key=lambda item: (
        _STAGE_ORDER.get(str(item.get("stage")), 9),
        0 if item.get("cycle", {}).get("state") == "ACTIVE" else 1,
        int(item.get("cycle", {}).get("days_to_window", 9999)),
        -float(item.get("priority", 0)),
    ))
    return candidates


def _hydrate_identity(candidates: list[dict]) -> list[dict]:
    """Fill classification for older completed batches without duplicating data.

    Historical Radar rows created before industry was added only have a sector
    (or neither value).  The canonical ``india.sectors`` table is the one
    master source, so augmenting the read response keeps old batches useful
    immediately while the next after-market run writes its own snapshot.
    """
    symbols = sorted({str(candidate.get("symbol") or "") for candidate in candidates if candidate.get("symbol")})
    if not symbols:
        return candidates
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT symbol, sector, industry FROM india.sectors WHERE symbol = ANY(:symbols)"),
            {"symbols": symbols},
        ).mappings().all()
    identity = {
        str(row["symbol"]): {"sector": row["sector"], "industry": row["industry"]}
        for row in rows
    }
    return [
        {
            **candidate,
            "sector": candidate.get("sector") or identity.get(str(candidate.get("symbol")), {}).get("sector"),
            "industry": candidate.get("industry") or identity.get(str(candidate.get("symbol")), {}).get("industry"),
        }
        for candidate in candidates
    ]


def get_gcd_cycle_radar(
    *,
    horizon_days: int = 30,
    stage: str = "all",
    cycle_month: int | None = None,
) -> dict:
    """Return the latest completed radar batch without recomputing it in a request."""
    try:
        with engine.connect() as connection:
            # This uses a Core connection (not an ORM Session), so scalar()
            # would return only the first selected column -- as_of_date --
            # rather than a GcdCycleRadarRun object. Keep the complete row.
            run = connection.execute(
                select(GcdCycleRadarRun).order_by(GcdCycleRadarRun.as_of_date.desc()).limit(1)
            ).mappings().one_or_none()
            if run is None:
                return _waiting("Cycle Radar will appear after the next completed after-market refresh.", horizon_days)
            rows = connection.execute(
                select(GcdCycleRadarCandidate)
                .where(GcdCycleRadarCandidate.as_of_date == run["as_of_date"])
            ).mappings().all()
    except SQLAlchemyError:
        # A desktop launch can briefly precede migration application.  This is a
        # calm, actionable empty state rather than an opaque server error.
        return _waiting("Cycle Radar is preparing its local research table. It will be available after the next refresh.", horizon_days)

    source_freshness = market_source_freshness()
    coverage = {
        "universe_count": run["universe_count"],
        "analysed_count": run["analysed_count"],
        "candidate_count": run["candidate_count"],
        "ready_count": run["ready_count"],
        "watching_count": run["watching_count"],
        "cycle_only_count": run["cycle_only_count"],
        "insufficient_history_count": run["insufficient_history_count"],
        "stale_data_count": run["stale_data_count"],
        "no_window_count": run["no_window_count"],
        "processing_error_count": run["processing_error_count"],
        "issue": run["issue"],
        "completed_at": run["completed_at"].isoformat() if run["completed_at"] else None,
    }
    try:
        candidates = _present_candidates(
            rows,
            horizon_days=horizon_days,
            stage=stage,
            cycle_month=cycle_month,
        )
        candidates = _hydrate_identity(candidates)
        batch_is_current = (
            source_freshness["fresh"]
            and run["as_of_date"].isoformat() == source_freshness["latest_price_date"]
        )
        if not batch_is_current:
            reason = source_freshness.get("reason") or "The completed Cycle Radar batch is older than the latest local price data."
            return _stale(
                f"Showing the last verified GCD Radar batch while today’s fresh batch is pending. {reason}",
                horizon_days,
                data_as_of=run["as_of_date"].isoformat(),
                freshness=source_freshness,
                coverage=coverage,
                candidates=candidates,
            )
        return {
            "status": "READY",
            "data_as_of": run["as_of_date"].isoformat(),
            "horizon_days": horizon_days,
            "candidates": candidates,
            "coverage": coverage,
            "freshness": source_freshness,
            "note": "This is a historical research queue, not an automatic entry, exit or trade call.",
        }
    except Exception:
        logger.exception("GCD Cycle Radar: stored batch could not be presented")
        return _waiting("Cycle Radar data is being safely refreshed. Please try again after the current local refresh finishes.", horizon_days)
