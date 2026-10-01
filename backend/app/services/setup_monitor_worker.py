"""Refresh previously monitored symbols while the API is running."""
import logging
from threading import Event

from sqlalchemy import select, text

from app.db.base import SessionLocal
from app.db.models.setup_monitor import SetupMonitorState

logger = logging.getLogger(__name__)


def refresh_monitored_symbols(stop: Event) -> None:
    # Imports are delayed to avoid coupling API construction to worker startup.
    from app.api.research_v2_live import (
        SymbolResearchRequest, get_research_snapshot_service,
        get_supplemental_research_service, monitor_symbol_setup,
    )

    with SessionLocal() as lease:
        if not lease.scalar(text("SELECT pg_try_advisory_xact_lock(748392101)")):
            return
        symbols = lease.scalars(select(SetupMonitorState.symbol).order_by(SetupMonitorState.symbol)).all()
        for symbol in symbols:
            if stop.is_set():
                return
            try:
                with SessionLocal() as db:
                    monitor_symbol_setup(
                        SymbolResearchRequest(symbol=symbol, include_charts=False), db,
                        get_research_snapshot_service(db), get_supplemental_research_service(db),
                    )
            except Exception as exc:
                # Never log provider responses or tokens; last successful state remains intact.
                logger.warning("Setup monitoring failed for %s (%s)", symbol, type(exc).__name__)
            if stop.wait(1):
                return


def run_monitor(stop: Event) -> None:
    while not stop.wait(60):
        try:
            refresh_monitored_symbols(stop)
        except Exception as exc:
            logger.warning("Setup monitor cycle unavailable (%s)", type(exc).__name__)
