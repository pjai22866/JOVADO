"""One plain-language health report over JOVADO's canonical market data.

This service reads the same PostgreSQL tables used by Research, Scanner, GCD
and Telegram. It never copies or recalculates prices, so the report is an
operational view of the master data rather than a second data source.
"""
from __future__ import annotations

import os
import hashlib
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.db.base import SessionLocal
from app.db.models.fo import FoCandle, FoOi
from app.db.models.gcd_cycle_radar import GcdCycleRadarRun
from app.db.models.index_value_history import IndexValueHistory
from app.db.models.index_data_audit import IndexDataRecoveryAudit
from app.db.models.market_refresh_run import MarketRefreshRun
from app.db.models.monthly_returns import MonthlyReturn
from app.db.models.nse_symbols import NseSymbol
from app.db.models.prices import Price
from app.services.market_data_freshness import market_source_freshness


DAILY_PIPELINE = "daily_market_refresh"
FNO_PIPELINE = "fno_candle_refresh"
MAX_RUN_HISTORY = 7


def _backup_root() -> Path:
    configured = os.getenv("JOVADO_BACKUP_DIR")
    return Path(configured).expanduser() if configured else Path.home() / "Library/Application Support/JOVADO/backups"


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _run_read(db, pipeline_key: str) -> MarketRefreshRun | None:
    return db.execute(
        select(MarketRefreshRun)
        .where(MarketRefreshRun.pipeline_key == pipeline_key)
        .order_by(MarketRefreshRun.started_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def _years_between(start: date | None, end: date | None) -> float | None:
    if start is None or end is None:
        return None
    return round(max(0, (end - start).days) / 365.25, 1)


def _history_band(start: date | None, end: date | None) -> str:
    years = _years_between(start, end)
    if years is None or years < 1:
        return "under_1y"
    if years < 3:
        return "1_to_3y"
    if years < 5:
        return "3_to_5y"
    if years < 7:
        return "5_to_7y"
    return "7y_plus"


def _coverage_label(start: date | None, end: date | None) -> str:
    years = _years_between(start, end)
    if start is None or end is None:
        return "No stored history"
    return f"{start.isoformat()} to {end.isoformat()} · {years:.1f} years"


def _date_alignment_status(reference: date | None, observed: date | None) -> tuple[str, str]:
    if reference is None or observed is None:
        return "REVIEW", "A matching completed-date check is not available yet."
    if reference == observed:
        return "PASS", "Matches the completed cash session."
    if observed < reference:
        return "REVIEW", f"Behind cash data by {(reference - observed).days} calendar day(s)."
    return "REVIEW", f"Ahead of the completed cash session by {(observed - reference).days} calendar day(s); not used as same-day confirmation."


def _verified_refresh(run, *, expected: str | None, fresh: bool) -> bool:
    return bool(fresh and expected and run and run.status == 'COMPLETED'
                and run.completed_at and run.market_date.isoformat() == expected)


def _fno_candles_ready(run, summary, latest_date, expected):
    return bool(run and expected and run.market_date.isoformat() == expected
                and run.status == 'COMPLETED' and latest_date and latest_date.isoformat() == expected
                and summary.get('expected_pairs', 0) > 0
                and summary.get('verified_pairs') == summary.get('expected_pairs'))


def _output_readiness(
    *,
    cash_ready: bool,
    delivery_coverage: float,
    seasonality_rows: int,
    gcd_run: GcdCycleRadarRun | None,
    latest_price_date: date | None,
    latest_index_date: date | None,
    fno_ready: bool,
) -> list[dict[str, str]]:
    """Describe the data gate for each user-facing output.

    The health screen must say *why* an output is available, instead of
    leaving users to infer it from a collection of source cards.  These are
    gates only: they never recalculate, copy, or promote any market data.
    """
    gcd_current = bool(gcd_run and gcd_run.as_of_date == latest_price_date and gcd_run.processing_error_count == 0)
    index_current = bool(cash_ready and latest_price_date and latest_index_date == latest_price_date)
    return [
        {
            "key": "scanner", "label": "Scanner workspace",
            "status": "PASS" if cash_ready else "REVIEW",
            "requires": "Completed cash OHLCV; each formula applies its own lookback.",
            "detail": "Ready from the canonical daily price master." if cash_ready else "Wait for the verified after-market cash refresh before using fresh scan results.",
        },
        {
            "key": "research", "label": "Stock Research & delivery",
            "status": "PASS" if cash_ready and delivery_coverage >= 80 else "REVIEW",
            "requires": "Completed cash OHLCV and delivery rows from the same session.",
            "detail": "Price, volume, delivery and OBV read the same dated master." if cash_ready and delivery_coverage >= 80 else "Delivery coverage or the after-market refresh still needs confirmation.",
        },
        {
            "key": "seasonality", "label": "Seasonality",
            "status": "PASS" if seasonality_rows else "REVIEW",
            "requires": "Completed monthly returns derived from daily cash history.",
            "detail": "The current partial month is intentionally not treated as completed historical evidence." if seasonality_rows else "The monthly history refresh has not produced a completed record yet.",
        },
        {
            "key": "gcd", "label": "GCD Radar & Telegram GCD",
            "status": "PASS" if gcd_current else "REVIEW",
            "requires": "Current completed GCD Radar plus sufficient daily OHLCV per stock.",
            "detail": "GCD reads daily candles only; monthly seasonality does not fill a missing daily-candle period." if gcd_current else "The GCD Radar batch must finish for the same cash session before cycle confirmation is shown.",
        },
        {
            "key": "index", "label": "Index comparisons",
            "status": "PASS" if index_current else "REVIEW",
            "requires": "Cash and official index close on the same completed session.",
            "detail": "Same-date comparison is confirmed." if index_current else "Index context remains visible, but it is not shown as a same-day confirmation until dates match.",
        },
        {
            "key": "fno", "label": "F&O context",
            "status": "PASS" if fno_ready else "REVIEW",
            "requires": "Current completed-session F&O underlying candles and futures/options OI reference.",
            "detail": "Stored F&O sources match the expected session; per-contract and chain coverage still apply. This is not live-feed verification." if fno_ready else "Candle or OI reference freshness needs review. This does not block unrelated cash-market outputs.",
        },
    ]


def _acquisition_plan(*, security_master_symbols: int, daily_start: date | None) -> list[dict[str, str]]:
    """State plainly whether Jaimin needs to obtain any extra data.

    This avoids an unsafe pattern where monthly data, or an unofficial
    download, is silently reused as daily price history.
    """
    return [
        {
            "key": "cash", "label": "Current cash, volume & delivery",
            "status": "AUTOMATIC", "scope": "Required now",
            "detail": "No manual download. The after-market pipeline imports and validates the official NSE daily bhavcopy, then archives the exact source file.",
        },
        {
            "key": "security_master", "label": "Security master & symbol changes",
            "status": "AUTOMATIC" if security_master_symbols else "REVIEW", "scope": "Required now",
            "detail": f"{security_master_symbols:,} listed-symbol records are available for universe checks. Refresh this official reference on the normal pipeline; do not duplicate it inside each feature.",
        },
        {
            "key": "index", "label": "Official index history & membership",
            "status": "AUTOMATIC", "scope": "Required for index comparison",
            "detail": "No manual download. The index refresh remains a separate official series so it can be date-checked against cash data.",
        },
        {
            "key": "fno", "label": "F&O candles and OI",
            "status": "AUTOMATIC", "scope": "Only for F&O outputs",
            "detail": "No general cash-data download is needed. Upstox/provider verification is required only for F&O-eligible symbols and timeframes.",
        },
        {
            "key": "gcd_backfill", "label": "Pre-2019 daily GCD history",
            "status": "OPTIONAL", "scope": "Recommended for deeper historical GCD evidence",
            "detail": f"Daily GCD history currently starts {daily_start.isoformat() if daily_start else 'when the first verified candle is imported'}. For a longer GCD study, add only a verified daily OHLCV archive; monthly seasonality rows must never be substituted for daily candles.",
        },
        {
            "key": "corporate_actions", "label": "Corporate-action event history",
            "status": "REVIEW", "scope": "Needed before adjustment-aware historical studies",
            "detail": "The current dividend/split panel is a research view. Before using corporate actions to adjust historical prices, import an official event history with a dated, auditable source; do not infer adjustments from price jumps.",
        },
    ]


def _archive_status(summary: dict[str, Any]) -> dict[str, Any]:
    archived = ((summary.get("nse_eod") or {}).get("raw_archive") or {}) if summary else {}
    path_text = archived.get("path")
    path = Path(path_text) if path_text else None
    verified, reason = False, archived.get('reason')
    if path and path.is_file():
        try:
            digest = hashlib.sha256()
            with path.open('rb') as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b''):
                    digest.update(chunk)
            verified = bool(archived.get('sha256') and digest.hexdigest() == archived['sha256']
                            and (archived.get('bytes') is None or path.stat().st_size == archived['bytes']))
            if not verified:
                reason = 'Saved source checksum/size does not match its recorded audit evidence.'
        except OSError:
            reason = 'Saved source file could not be verified.'
    elif path:
        reason = 'Recorded source file is missing.'
    return {
        "status": "READY" if verified else "UNAVAILABLE",
        "path": path_text,
        "sha256": archived.get("sha256"),
        "bytes": archived.get("bytes"),
        "reason": reason,
    }


def _backup_status() -> dict[str, Any]:
    root = _backup_root()
    try:
        backups = sorted(root.glob("jovado-*.dump"), key=lambda item: item.stat().st_mtime, reverse=True)
    except OSError as exc:
        return {"status": "UNAVAILABLE", "latest": None, "count": 0, "reason": f"{type(exc).__name__}: {exc}"}
    latest = backups[0] if backups else None
    restore_test = None
    try:
        with SessionLocal() as db:
            proof = db.get(IndexDataRecoveryAudit, 'database_restore_verification')
            if proof:
                restore_test = {**proof.payload, 'checked_at': proof.updated_at.isoformat()}
    except SQLAlchemyError:
        pass  # Missing proof is not a successful restore.
    return {
        "status": "READY" if latest else "PENDING",
        "latest": latest.name if latest else None,
        "latest_at": latest.stat().st_mtime if latest else None,
        "count": len(backups),
        "restore_test": restore_test,
        "last_known_good": (root / "last-known-good.dump").is_symlink(),
        "reason": None if latest else "No verified database backup exists yet.",
    }


def get_data_health() -> dict[str, Any]:
    """Return coverage, freshness and audit evidence without mutating data."""
    freshness = market_source_freshness()
    from app.services.fno_restrictions import restrictions_snapshot
    freshness['fno_restrictions'] = restrictions_snapshot(refresh=False)
    try:
        with SessionLocal() as db:
            latest_price_date = db.scalar(select(func.max(Price.date)))
            earliest_price_date = db.scalar(select(func.min(Price.date)))
            price_history_rows = int(db.scalar(select(func.count()).select_from(Price)) or 0)
            price_history_symbols = int(db.scalar(select(func.count(func.distinct(Price.symbol))).select_from(Price)) or 0)
            price_sessions = int(db.scalar(select(func.count(func.distinct(Price.date))).select_from(Price)) or 0)
            security_master_symbols = int(db.scalar(select(func.count()).select_from(NseSymbol)) or 0)
            security_master_fetched = db.scalar(select(func.max(NseSymbol.fetched)))
            price_rows = int(db.scalar(select(func.count()).select_from(Price).where(Price.date == latest_price_date)) or 0) if latest_price_date else 0
            delivery_rows = int(db.scalar(
                select(func.count()).select_from(Price).where(Price.date == latest_price_date, Price.deliv_pct.is_not(None))
            ) or 0) if latest_price_date else 0
            missing_delivery_rows = max(0, price_rows - delivery_rows)
            latest_month = db.execute(
                select(MonthlyReturn.year, MonthlyReturn.month)
                .order_by(MonthlyReturn.year.desc(), MonthlyReturn.month.desc())
                .limit(1)
            ).first()
            earliest_month = db.execute(
                select(MonthlyReturn.year, MonthlyReturn.month)
                .order_by(MonthlyReturn.year.asc(), MonthlyReturn.month.asc())
                .limit(1)
            ).first()
            seasonality_rows = int(db.scalar(select(func.count()).select_from(MonthlyReturn)) or 0)
            seasonality_symbols = int(db.scalar(select(func.count(func.distinct(MonthlyReturn.symbol))).select_from(MonthlyReturn)) or 0)
            latest_index_date = db.scalar(select(func.max(IndexValueHistory.date)))
            earliest_index_date = db.scalar(select(func.min(IndexValueHistory.date)))
            index_history_rows = int(db.scalar(select(func.count()).select_from(IndexValueHistory)) or 0)
            index_history_symbols = int(db.scalar(select(func.count(func.distinct(IndexValueHistory.index_name))).select_from(IndexValueHistory)) or 0)
            latest_fno_bar = db.scalar(select(func.max(FoCandle.ts)))
            earliest_fno_bar = db.scalar(select(func.min(FoCandle.ts)))
            fno_rows = int(db.scalar(select(func.count()).select_from(FoCandle)) or 0)
            fno_symbols = int(db.scalar(select(func.count(func.distinct(FoCandle.symbol))).select_from(FoCandle)) or 0)
            latest_oi_date = db.scalar(select(func.max(FoOi.date)))
            oi_symbols = int(db.scalar(select(func.count(func.distinct(FoOi.symbol))).where(
                FoOi.date == latest_oi_date, FoOi.instrument.in_(['STF', 'FUTSTK']))) or 0)
            daily_run = _run_read(db, DAILY_PIPELINE)
            completed_daily_run = db.execute(select(MarketRefreshRun).where(
                MarketRefreshRun.pipeline_key == DAILY_PIPELINE, MarketRefreshRun.status == 'COMPLETED',
                MarketRefreshRun.completed_at.is_not(None)).order_by(MarketRefreshRun.started_at.desc()).limit(1)).scalar_one_or_none()
            fno_run = _run_read(db, FNO_PIPELINE)
            gcd_run = db.execute(
                select(GcdCycleRadarRun).order_by(GcdCycleRadarRun.as_of_date.desc()).limit(1)
            ).scalar_one_or_none()
            current_symbols = select(Price.symbol).where(Price.date == latest_price_date).subquery() if latest_price_date else None
            seasonality_missing = int(db.scalar(
                select(func.count()).select_from(current_symbols.outerjoin(MonthlyReturn, MonthlyReturn.symbol == current_symbols.c.symbol))
                .where(MonthlyReturn.symbol.is_(None))
            ) or 0) if current_symbols is not None else 0
            # The current-universe join keeps this honest for IPOs and delisted
            # symbols: coverage describes stocks a user can actually open today.
            history_rows = db.execute(
                select(current_symbols.c.symbol, func.min(Price.date).label("first_date"))
                .join(Price, Price.symbol == current_symbols.c.symbol)
                .group_by(current_symbols.c.symbol)
            ).all() if latest_price_date else []
            daily_runs = db.execute(
                select(MarketRefreshRun)
                .where(MarketRefreshRun.pipeline_key == DAILY_PIPELINE)
                .order_by(MarketRefreshRun.started_at.desc())
                .limit(MAX_RUN_HISTORY)
            ).scalars().all()
            recovery_audits = db.execute(select(IndexDataRecoveryAudit).where(
                IndexDataRecoveryAudit.scope.in_(["current_index_gaps", "missing-seasonality-history", "monthly-gap-fill", "price-calendar-repair", "official-month-end-reconciliation"])
            )).scalars().all()
            recovery_details = {row.scope: {"updated_at": row.updated_at.isoformat(), **row.payload} for row in recovery_audits}
    except SQLAlchemyError as exc:
        return {
            "status": "UNAVAILABLE",
            "message": "TradON could not read the master database health.",
            "reason": f"{type(exc).__name__}: {exc}",
            "freshness": freshness,
            "components": [],
            "reconciliation": {"status": "UNAVAILABLE", "checks": []},
            "audit": {"raw_file": {"status": "UNAVAILABLE"}, "backup": _backup_status()},
            "history_coverage": [], "gaps": [], "alignment": [], "run_history": [], "gcd_history": None,
            "output_readiness": [], "acquisition_plan": [],
        }

    daily_summary = daily_run.summary if daily_run and isinstance(daily_run.summary, dict) else {}
    fno_summary = fno_run.summary if fno_run and isinstance(fno_run.summary, dict) else {}
    delivery_coverage = round((delivery_rows / price_rows) * 100, 1) if price_rows else 0.0
    expected = freshness.get("expected_market_date")
    latest = freshness.get("latest_price_date")
    source_ok = _verified_refresh(daily_run, expected=expected, fresh=bool(freshness.get('fresh')))
    in_progress = bool(daily_run and daily_run.status == 'RUNNING'
                       and daily_run.market_date.isoformat() == expected)
    cash_source = daily_summary.get("cash_data_source") or ('Source audit pending while after-market processing continues'
                  if in_progress else 'Source route not recorded for the latest refresh')
    latest_month_date = date(latest_month.year, latest_month.month, 1) if latest_month else None
    earliest_month_date = date(earliest_month.year, earliest_month.month, 1) if earliest_month else None
    latest_month_text = _iso(latest_month_date)
    earliest_month_text = _iso(earliest_month_date)
    fno_latest_date = latest_fno_bar.date() if latest_fno_bar else None
    fno_ready = _fno_candles_ready(fno_run, fno_summary, fno_latest_date, expected)
    oi_ready = bool(latest_oi_date and latest_oi_date.isoformat() == expected and oi_symbols >= 100)
    history_bands = {"under_1y": 0, "1_to_3y": 0, "3_to_5y": 0, "5_to_7y": 0, "7y_plus": 0}
    for _, first_date in history_rows:
        history_bands[_history_band(first_date, latest_price_date)] += 1
    index_alignment_status, index_alignment_detail = _date_alignment_status(latest_price_date, latest_index_date)
    fno_alignment_status, fno_alignment_detail = _date_alignment_status(latest_price_date, fno_latest_date)
    seasonality_alignment_status = "PASS" if latest_month and latest_price_date else "REVIEW"
    seasonality_alignment_detail = (
        "Monthly history is intentionally completed-month evidence; it is not a same-day price feed."
        if latest_month and latest_price_date else "No completed monthly seasonality record is available yet."
    )
    gcd_history = None
    if gcd_run:
        gcd_history = {
            "as_of": gcd_run.as_of_date.isoformat(),
            "universe_count": gcd_run.universe_count,
            "analysed_count": gcd_run.analysed_count,
            "candidate_count": gcd_run.candidate_count,
            "insufficient_history_count": gcd_run.insufficient_history_count,
            "stale_data_count": gcd_run.stale_data_count,
            "no_window_count": gcd_run.no_window_count,
            "processing_error_count": gcd_run.processing_error_count,
            "daily_history": _coverage_label(earliest_price_date, latest_price_date),
            "note": "GCD uses stored daily OHLCV candles, not monthly-only seasonality rows. Candidate count is a qualified cycle count, not the number of stocks with historical data.",
        }

    components = [
        {
            "key": "security_master",
            "label": "Security master",
            "status": "READY" if security_master_symbols else "UNAVAILABLE",
            "as_of": security_master_fetched.date().isoformat() if security_master_fetched else None,
            "detail": f"{security_master_symbols:,} listed symbols · official name, series and listing reference",
            "source": "Official NSE equity security list",
        },
        {
            "key": "cash_prices",
            "label": "Cash prices",
            "status": "READY" if source_ok else "PENDING" if in_progress else "STALE" if latest_price_date else "UNAVAILABLE",
            "as_of": _iso(latest_price_date),
            "detail": f"{price_rows:,} stocks · {cash_source}",
            "source": cash_source,
        },
        {
            "key": "delivery",
            "label": "Delivery",
            "status": "READY" if source_ok and delivery_coverage >= 80 else "PARTIAL" if delivery_rows else "UNAVAILABLE",
            "as_of": _iso(latest_price_date),
            "detail": f"{delivery_rows:,}/{price_rows:,} stocks · {delivery_coverage:.1f}% coverage",
            "source": "Verified NSE daily price master",
        },
        {
            "key": "seasonality",
            "label": "Seasonality history",
            "status": "READY" if latest_month else "UNAVAILABLE",
            "as_of": latest_month_text,
            "detail": f"{seasonality_rows:,} completed monthly observations",
            "source": "Derived only from TradON completed daily prices",
        },
        {
            "key": "indices",
            "label": "Index history",
            "status": "READY" if latest_index_date and latest_index_date.isoformat() == expected else "STALE" if latest_index_date else "UNAVAILABLE",
            "as_of": _iso(latest_index_date),
            "detail": "Official index closes and constituent comparisons",
            "source": "Official index history master",
        },
        {
            "key": "fno",
            "label": "F&O underlying candles",
            "status": "READY" if fno_ready else "PARTIAL" if latest_fno_bar else "UNAVAILABLE",
            "as_of": latest_fno_bar.isoformat() if latest_fno_bar else None,
            "detail": f"{fno_summary.get('verified_pairs', 0)}/{fno_summary.get('expected_pairs', 0)} verified symbol-timeframe pairs" if fno_run else "No F&O refresh record",
            "source": fno_summary.get("source") or "Upstox confirmed underlying candles",
        },
        {
            "key": "gcd",
            "label": "GCD historical Radar",
            "status": "READY" if gcd_run and gcd_run.as_of_date == latest_price_date and gcd_run.processing_error_count == 0 else "REVIEW" if gcd_run else "UNAVAILABLE",
            "as_of": gcd_run.as_of_date.isoformat() if gcd_run else None,
            "detail": f"{gcd_run.analysed_count:,}/{gcd_run.universe_count:,} current symbols analysed" if gcd_run else "Waiting for the first completed GCD Radar batch",
            "source": "Calculated only from the canonical stored daily price history",
        },
    ]
    components.insert(-1, {
        'key': 'fno_oi', 'label': 'Futures/options EOD OI reference',
        'status': 'READY' if oi_ready else 'STALE' if latest_oi_date else 'UNAVAILABLE',
        'as_of': _iso(latest_oi_date), 'detail': f'{oi_symbols:,} stock-futures symbols; per-contract baseline and option-chain completeness are checked separately.',
        'source': 'Shared NSE derivatives reference table',
    })
    history_coverage = [
        {
            "key": "daily_prices",
            "label": "Daily cash & delivery",
            "from": _iso(earliest_price_date), "to": _iso(latest_price_date),
            "years": _years_between(earliest_price_date, latest_price_date),
            "symbols": price_history_symbols, "rows": price_history_rows, "sessions": price_sessions,
            "detail": "Canonical NSE OHLCV and delivery history used by Scanner, Research, GCD and Telegram.",
        },
        {
            "key": "seasonality",
            "label": "Seasonality",
            "from": earliest_month_text, "to": latest_month_text,
            "years": round((latest_month.year + (latest_month.month - 1) / 12) - (earliest_month.year + (earliest_month.month - 1) / 12), 1) if latest_month and earliest_month else None,
            "symbols": seasonality_symbols, "rows": seasonality_rows, "sessions": None,
            "detail": "Completed monthly returns derived from the canonical daily price history.",
        },
        {
            "key": "indices",
            "label": "Index history",
            "from": _iso(earliest_index_date), "to": _iso(latest_index_date),
            "years": _years_between(earliest_index_date, latest_index_date),
            "symbols": index_history_symbols, "rows": index_history_rows, "sessions": None,
            "detail": "Official index close history and constituent comparison context.",
        },
        {
            "key": "fno",
            "label": "F&O underlying candles",
            "from": earliest_fno_bar.isoformat() if earliest_fno_bar else None, "to": latest_fno_bar.isoformat() if latest_fno_bar else None,
            "years": _years_between(earliest_fno_bar.date(), fno_latest_date) if earliest_fno_bar and fno_latest_date else None,
            "symbols": fno_symbols, "rows": fno_rows, "sessions": None,
            "detail": "Provider-confirmed intraday and daily candles for the F&O-eligible universe only.",
        },
    ]
    gaps = [
        {
            "key": "delivery", "label": "Current delivery coverage", "value": f"{delivery_rows:,}/{price_rows:,}",
            "status": "PASS" if missing_delivery_rows == 0 and price_rows else "REVIEW",
            "detail": "Every current cash symbol has delivery data." if missing_delivery_rows == 0 and price_rows else f"{missing_delivery_rows:,} current stock(s) do not have delivery data.",
        },
        {
            "key": "seasonality", "label": "Current stocks without seasonality", "value": f"{seasonality_missing:,}",
            "status": "PASS" if seasonality_missing == 0 else "REVIEW",
            "detail": "Every current stock has at least one completed month." if seasonality_missing == 0 else "New listings can be valid stocks before they have a completed seasonality month.",
        },
        {
            "key": "gcd", "label": "GCD historical coverage", "value": f"{gcd_run.analysed_count:,}/{gcd_run.universe_count:,}" if gcd_run else "—",
            "status": "PASS" if gcd_run and gcd_run.insufficient_history_count == 0 and gcd_run.stale_data_count == 0 and gcd_run.processing_error_count == 0 else "REVIEW",
            "detail": "Every eligible stock was analysed from its daily-candle history." if gcd_run and gcd_run.insufficient_history_count == 0 and gcd_run.stale_data_count == 0 and gcd_run.processing_error_count == 0 else "Short-history, stale or processing-exception stocks remain visible instead of being silently treated as no-cycle.",
        },
        {
            "key": "fno", "label": "F&O provider verification", "value": f"{fno_summary.get('verified_pairs', 0)}/{fno_summary.get('expected_pairs', 0)}",
            "status": "PASS" if fno_ready else "REVIEW",
            "detail": "F&O is intentionally limited to eligible symbols and never blocks cash-market outputs.",
        },
    ]
    alignment = [
        {"key": "cash_delivery", "label": "Cash and delivery", "reference": _iso(latest_price_date), "observed": _iso(latest_price_date), "status": "PASS" if latest_price_date and delivery_coverage >= 80 else "REVIEW", "detail": "Delivery rows are read from the same dated cash master."},
        {"key": "index", "label": "Cash and index history", "reference": _iso(latest_price_date), "observed": _iso(latest_index_date), "status": index_alignment_status, "detail": index_alignment_detail},
        {"key": "fno", "label": "Cash and F&O candles", "reference": _iso(latest_price_date), "observed": _iso(fno_latest_date), "status": fno_alignment_status, "detail": fno_alignment_detail},
        {"key": "seasonality", "label": "Cash and seasonality", "reference": _iso(latest_price_date), "observed": latest_month_text, "status": seasonality_alignment_status, "detail": seasonality_alignment_detail},
        {"key": "gcd", "label": "Cash and GCD Radar", "reference": _iso(latest_price_date), "observed": gcd_run.as_of_date.isoformat() if gcd_run else None, "status": "PASS" if gcd_run and gcd_run.as_of_date == latest_price_date else "REVIEW", "detail": "GCD confirmation is shown only when its completed Radar batch matches the current cash session."},
    ]
    output_readiness = _output_readiness(
        cash_ready=source_ok,
        delivery_coverage=delivery_coverage,
        seasonality_rows=seasonality_rows,
        gcd_run=gcd_run,
        latest_price_date=latest_price_date,
        latest_index_date=latest_index_date,
        fno_ready=fno_ready and oi_ready,
    )
    acquisition_plan = _acquisition_plan(
        security_master_symbols=security_master_symbols,
        daily_start=earliest_price_date,
    )
    run_history = [
        {
            "run_id": run.run_id,
            "market_date": run.market_date.isoformat(),
            "status": 'INTERRUPTED' if run.status == 'RUNNING' and any(
                other.status == 'COMPLETED' and other.started_at > run.started_at for other in daily_runs) else run.status,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "source": (run.summary or {}).get("cash_data_source") or "Historical refresh record",
            "message": run.error or ((run.summary or {}).get("nse_eod") or {}).get("reason"),
        }
        for run in daily_runs
    ]
    checks = [
        {"key": "fno_restrictions", "label": "Official F&O restrictions and MWPL", "status": "PASS" if freshness['fno_restrictions']['status'] == 'READY' else "REVIEW", "detail": f"Trade date {freshness['fno_restrictions'].get('effective_date') or '—'} · {freshness['fno_restrictions']['status']}"},
        {"key": "completed_session", "label": "Latest completed NSE session", "status": "PASS" if freshness.get("fresh") else "FAIL", "detail": f"Expected {expected or '—'} · local prices {latest or '—'}"},
        {"key": "daily_refresh", "label": "Verified after-market refresh", "status": "PASS" if source_ok else "REVIEW" if in_progress else "FAIL", "detail": "Current-session processing continues; the run is not yet confirmed complete." if in_progress else daily_run.status if daily_run else "No daily refresh record"},
        {"key": "delivery_coverage", "label": "Delivery coverage", "status": "PASS" if delivery_coverage >= 80 else "REVIEW", "detail": f"{delivery_coverage:.1f}% of current cash universe"},
        {"key": "source_route", "label": "Source route", "status": "PASS" if daily_summary.get("nse_eod", {}).get("status") == "COMPLETED" else "REVIEW", "detail": cash_source},
    ]
    reconciliation_status = "PASS" if all(check["status"] == "PASS" for check in checks) else "REVIEW"
    overall_ready = reconciliation_status == 'PASS' and all(row['status'] == 'READY' for row in components)
    return {
        "status": "READY" if overall_ready else "REVIEW",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "message": "Core source and component checks passed; per-symbol coverage limits still apply." if overall_ready else "After-market processing is still running. Imported dates and completed outputs are shown separately." if in_progress else "Some data needs review before treating every output as current.",
        "freshness": freshness,
        "last_refresh": {
            "market_date": daily_run.market_date.isoformat() if daily_run else None,
            "status": daily_run.status if daily_run else "UNAVAILABLE",
            "started_at": daily_run.started_at.isoformat() if daily_run else None,
            "completed_at": daily_run.completed_at.isoformat() if daily_run and daily_run.completed_at else None,
        },
        "last_completed_refresh": {
            'market_date': completed_daily_run.market_date.isoformat(),
            'completed_at': completed_daily_run.completed_at.isoformat(),
        } if completed_daily_run else None,
        "components": components,
        "reconciliation": {"status": reconciliation_status, "checks": checks},
        "audit": {"raw_file": {
            **_archive_status((completed_daily_run.summary or {}) if in_progress and completed_daily_run else daily_summary),
            'market_date': completed_daily_run.market_date.isoformat() if in_progress and completed_daily_run
                else daily_run.market_date.isoformat() if daily_run else None,
        }, "backup": _backup_status()},
        "history_coverage": history_coverage,
        "history_bands": history_bands,
        "gaps": gaps,
        "alignment": alignment,
        "run_history": run_history,
        "gcd_history": gcd_history,
        "output_readiness": output_readiness,
        "acquisition_plan": acquisition_plan,
        "data_recovery": recovery_details,
    }


def get_latest_cash_data(*, query: str = "", limit: int = 100) -> dict[str, Any]:
    """Browse the current canonical cash/delivery session without a CSV export.

    This makes the actual imported rows visible in Data Health while keeping
    the user on the same master table every research feature already uses.
    """
    needle = query.strip().upper()
    safe_limit = max(1, min(int(limit), 250))
    try:
        with SessionLocal() as db:
            latest_price_date = db.scalar(select(func.max(Price.date)))
            if latest_price_date is None:
                return {"available": False, "as_of": None, "total": 0, "rows": [], "message": "No daily cash data has been imported yet."}
            statement = select(Price).where(Price.date == latest_price_date)
            count_statement = select(func.count()).select_from(Price).where(Price.date == latest_price_date)
            if needle:
                statement = statement.where(Price.symbol.startswith(needle))
                count_statement = count_statement.where(Price.symbol.startswith(needle))
            rows = db.execute(statement.order_by(Price.symbol).limit(safe_limit)).scalars().all()
            total = int(db.scalar(count_statement) or 0)
    except SQLAlchemyError as exc:
        return {"available": False, "as_of": None, "total": 0, "rows": [], "message": f"Could not read current cash data: {type(exc).__name__}"}
    return {
        "available": True,
        "as_of": latest_price_date.isoformat(),
        "total": total,
        "rows": [
            {
                "symbol": row.symbol,
                "open": float(row.open) if row.open is not None else None,
                "high": float(row.high) if row.high is not None else None,
                "low": float(row.low) if row.low is not None else None,
                "close": float(row.close) if row.close is not None else None,
                "volume": row.volume,
                "delivery_pct": float(row.deliv_pct) if row.deliv_pct is not None else None,
            }
            for row in rows
        ],
        "message": f"Showing {len(rows):,} of {total:,} current-session stocks.",
    }
