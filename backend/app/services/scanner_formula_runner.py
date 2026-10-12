"""Run the user-supplied scanner formulas against canonical JOVADO data.

The formula run is intentionally independent from imported Chartink snapshots:
it writes only ``user_formula`` source records. No Chartink membership is read,
changed or inferred here.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pandas as pd
from sqlalchemy import delete, func, select

from app.db.base import SessionLocal
from app.db.models.intraday_candle import IntradayCandle
from app.db.models.prices import Price
from app.engines.data.universe import get_etf_excluded_symbols
from app.db.models.scanner_workspace import ScannerMembership, ScannerRun
from app.domains.research_v2.external_scanners import evaluate_external_scanners
from app.domains.research_v2.scanner_catalog import CUSTOM_SCANNERS


def _frame(rows: list[object], time_key: str) -> pd.DataFrame:
    return pd.DataFrame([
        {"date": getattr(row, time_key), "open": float(row.open or 0), "high": float(row.high or 0), "low": float(row.low or 0), "close": float(row.close or 0), "volume": float(row.volume or 0)}
        for row in rows
    ])


def _resample_intraday(rows: list[IntradayCandle], frequency: str) -> pd.DataFrame | None:
    """Build completed 15m/5m candles from the immutable one-minute source."""
    if not rows:
        return None
    frame = _frame(rows, "ts")
    if frame.empty:
        return None
    frame["date"] = pd.to_datetime(frame["date"], utc=True, errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values("date").set_index("date")
    grouped = frame.resample(frequency).agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
    ).dropna(subset=["open", "high", "low", "close"])
    return grouped.reset_index()


def _daily_groups(db, *, earliest: date, target_date: date, excluded_symbols: set[str]):
    """Yield one complete daily frame source at a time.

    Long-history formulas must be accurate, but loading several years for the
    whole market into memory made an all-scanner run unnecessarily heavy.  A
    streaming, symbol-ordered query keeps memory bounded to one stock.
    """
    statement = (
        select(Price)
        .where(Price.date.between(earliest, target_date))
        .order_by(Price.symbol, Price.date)
        .execution_options(stream_results=True)
    )
    current_symbol: str | None = None
    current_rows: list[Price] = []
    for row in db.scalars(statement).yield_per(5_000):
        if row.symbol in excluded_symbols or any(value is None for value in (row.open, row.high, row.low, row.close)):
            continue
        if current_symbol is not None and row.symbol != current_symbol:
            if current_rows:
                yield current_symbol, current_rows
            current_rows = []
        current_symbol = row.symbol
        current_rows.append(row)
    if current_symbol is not None and current_rows:
        yield current_symbol, current_rows


def run_user_formula_scanners(
    as_of_date: date | None = None,
    *,
    scanner_ids: tuple[str, ...] | None = None,
) -> dict[str, object]:
    """Persist every formula-source result for the latest completed session.

    Missing provider-only inputs remain ``DATA_REQUIRED`` in run metadata. They
    are not converted to guesses or false matches. Re-running a formula on the
    same date refreshes only that formula's deterministic result record; raw
    imported scanner snapshots remain immutable and untouched.
    """
    with SessionLocal() as db:
        selected_scanners = CUSTOM_SCANNERS
        if scanner_ids is not None:
            wanted = set(scanner_ids)
            known = {item.scanner_id for item in CUSTOM_SCANNERS}
            unknown = wanted - known
            if unknown:
                raise ValueError(f"Unknown formula scanner id: {', '.join(sorted(unknown))}")
            selected_scanners = tuple(item for item in CUSTOM_SCANNERS if item.scanner_id in wanted)

        target_date = as_of_date or db.scalar(select(func.max(Price.date)))
        if target_date is None:
            return {"status": "NO_PRICE_DATA", "runs": []}

        excluded_symbols = get_etf_excluded_symbols()

        hourly_rows = db.scalars(
            select(IntradayCandle).where(
                IntradayCandle.timeframe == "60minute",
                IntradayCandle.ts >= datetime.combine(target_date - timedelta(days=45), datetime.min.time(), tzinfo=timezone.utc),
            ).order_by(IntradayCandle.symbol, IntradayCandle.ts)
        ).all()
        hourly_by_symbol: dict[str, list[IntradayCandle]] = defaultdict(list)
        for row in hourly_rows:
            if row.close is not None and row.high is not None and row.low is not None and row.open is not None:
                hourly_by_symbol[row.symbol].append(row)

        requires_minute_candles = any(
            "15m_candles" in item.requires
            or "5m_candles" in item.requires
            or "15m_session" in item.requires
            or "5m_session" in item.requires
            for item in selected_scanners
        )
        minute_by_symbol: dict[str, list[IntradayCandle]] = defaultdict(list)
        if requires_minute_candles:
            session_start = datetime.combine(target_date, datetime.min.time(), tzinfo=timezone.utc)
            session_end = session_start + timedelta(days=1)
            minute_rows = db.scalars(
                select(IntradayCandle).where(
                    IntradayCandle.timeframe == "1minute",
                    IntradayCandle.ts >= session_start,
                    IntradayCandle.ts < session_end,
                ).order_by(IntradayCandle.symbol, IntradayCandle.ts)
            ).all()
            for row in minute_rows:
                if row.close is not None and row.high is not None and row.low is not None and row.open is not None:
                    minute_by_symbol[row.symbol].append(row)

        results_by_scanner: dict[str, list[tuple[str, object]]] = defaultdict(list)
        status_counts: dict[str, Counter[str]] = defaultdict(Counter)
        evaluated_symbols: dict[str, int] = defaultdict(int)
        missing_requirements: dict[str, set[str]] = defaultdict(set)
        scanners_by_history: dict[int, tuple[object, ...]] = {}
        for item in selected_scanners:
            scanners_by_history[item.history_days] = (*scanners_by_history.get(item.history_days, ()), item)

        for history_days, scanners in scanners_by_history.items():
            earliest = target_date - timedelta(days=history_days)
            scanner_ids_for_history = tuple(item.scanner_id for item in scanners)
            for symbol, rows in _daily_groups(db, earliest=earliest, target_date=target_date, excluded_symbols=excluded_symbols):
                daily = _frame(rows, "date")
                hourly = _frame(hourly_by_symbol[symbol], "ts") if hourly_by_symbol.get(symbol) else None
                minute_15 = _resample_intraday(minute_by_symbol[symbol], "15min") if minute_by_symbol.get(symbol) else None
                minute_5 = _resample_intraday(minute_by_symbol[symbol], "5min") if minute_by_symbol.get(symbol) else None
                for result in evaluate_external_scanners(
                    daily,
                    hourly=hourly,
                    minute_15=minute_15,
                    minute_5=minute_5,
                    scanner_ids=scanner_ids_for_history,
                ):
                    evaluated_symbols[result.scanner_id] += 1
                    status_counts[result.scanner_id][result.status] += 1
                    if result.status == "DATA_REQUIRED":
                        required = result.evidence.get("required")
                        if isinstance(required, str):
                            missing_requirements[result.scanner_id].update(part.strip() for part in required.split(",") if part.strip())
                    if result.status == "MATCH":
                        results_by_scanner[result.scanner_id].append((symbol, result))

        summary_runs: list[dict[str, object]] = []
        for catalog_item in selected_scanners:
            existing = db.scalar(select(ScannerRun).where(
                ScannerRun.scanner_id == catalog_item.scanner_id,
                ScannerRun.as_of_date == target_date,
                ScannerRun.run_kind == "user_formula",
            ))
            if existing:
                db.execute(delete(ScannerMembership).where(ScannerMembership.run_id == existing.run_id))
                run = existing
            else:
                run = ScannerRun(run_id=str(uuid4()), scanner_id=catalog_item.scanner_id, as_of_date=target_date, run_kind="user_formula")
                db.add(run)
                # Memberships carry a database foreign key to this run.  Flush
                # the new parent before adding its result rows; commit alone
                # may otherwise insert the children first in one batch.
                db.flush()
            matches = results_by_scanner[catalog_item.scanner_id]
            counts = status_counts[catalog_item.scanner_id]
            decisive_count = counts["MATCH"] + counts["NO_MATCH"]
            coverage = "READY" if counts["DATA_REQUIRED"] == 0 else "PARTIAL" if decisive_count else "MISSING_SOURCE_DATA"
            run.status = "DATA_REQUIRED" if coverage == "MISSING_SOURCE_DATA" else "COMPLETE"
            run.source_count = len(matches)
            run.source_url = None
            run.metadata_json = {
                "integrity": "user_formula_evaluated_verbatim",
                "evaluated_symbols": evaluated_symbols[catalog_item.scanner_id],
                "result_counts": dict(counts),
                "coverage": coverage,
                "missing_requirements": sorted(missing_requirements[catalog_item.scanner_id]),
                "history_days_loaded": catalog_item.history_days,
                "duplicate_of": catalog_item.duplicate_of,
                "as_of": str(target_date),
            }
            run.imported_at = datetime.now(timezone.utc)
            for symbol, result in matches:
                db.add(ScannerMembership(
                    membership_id=str(uuid4()), run_id=run.run_id, scanner_id=catalog_item.scanner_id,
                    as_of_date=target_date, symbol=symbol, result_status=result.status,
                    evidence={"reason": result.reason, **result.evidence},
                ))
            summary_runs.append({"scanner_id": catalog_item.scanner_id, "matches": len(matches), "result_counts": dict(counts), "coverage": coverage})
        db.commit()
        return {"status": "COMPLETE", "as_of_date": str(target_date), "runs": summary_runs}
