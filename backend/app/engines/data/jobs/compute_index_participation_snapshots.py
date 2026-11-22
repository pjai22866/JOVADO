"""Build one coverage-aware constituent evidence snapshot per market index.

Raw delivery, OHLCV and month-return history remain in their existing master
tables.  This job writes only a daily *derived* index summary, so every
surface can compare an index with its constituents without reimplementing or
duplicating the stock calculations.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import logging

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import engine
from app.db.models.index_participation_snapshot import IndexParticipationSnapshot
from app.engines.research.delivery_snapshot import build_delivery_snapshot


logger = logging.getLogger(__name__)

HISTORY_SESSIONS = 60
VOLUME_EXPANSION_RATIO = 1.20


def _load_memberships() -> dict[str, list[str]]:
    """Return all real index constituent universes, excluding the synthetic F&O list."""
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT i.index_name, ic.symbol "
                "FROM india.indices AS i "
                "LEFT JOIN india.index_constituents AS ic ON ic.index_name = i.index_name "
                "WHERE COALESCE(i.category, '') <> 'F&O' "
                "ORDER BY i.index_name, ic.symbol"
            )
        ).fetchall()
    result: dict[str, list[str]] = defaultdict(list)
    for index_name, symbol in rows:
        result[str(index_name)]
        if symbol:
            result[str(index_name)].append(str(symbol))
    return dict(result)


def _load_histories(symbols: list[str], source_through: date) -> dict[str, pd.DataFrame]:
    if not symbols:
        return {}
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT symbol, date, open, high, low, close, volume, deliv_pct, deliv_qty, series
                FROM (
                    SELECT symbol, date, open, high, low, close, volume, deliv_pct, deliv_qty, series,
                           ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC) AS row_number
                    FROM india.prices
                    WHERE symbol = ANY(:symbols) AND date <= :source_through
                ) AS recent_rows
                WHERE row_number <= :sessions
                ORDER BY symbol, date
                """
            ),
            {"symbols": symbols, "sessions": HISTORY_SESSIONS, "source_through": source_through},
        ).mappings().all()
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[str(row["symbol"])].append(dict(row))
    return {
        symbol: pd.DataFrame(entries).rename(columns={"date": "DATE"})
        for symbol, entries in grouped.items()
    }


def _load_current_month_seasonality(symbols: list[str], source_through: date) -> dict[str, dict]:
    if not symbols:
        return {}
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT symbol, ret_pct
                FROM india.monthly_returns
                WHERE symbol = ANY(:symbols)
                  AND month = :month
                  AND ret_pct IS NOT NULL
                  AND (year, month) < (:year, :month)
                """
            ),
            {"symbols": symbols, "year": source_through.year, "month": source_through.month},
        ).fetchall()
    values: dict[str, list[float]] = defaultdict(list)
    for symbol, ret_pct in rows:
        values[str(symbol)].append(float(ret_pct))
    return {
        symbol: {
            "years": len(history),
            "average_return_pct": round(sum(history) / len(history), 2),
        }
        for symbol, history in values.items()
        if history
    }


def _symbol_context(history: pd.DataFrame, symbol: str) -> dict:
    """Keep one malformed stock record from stopping every index snapshot."""
    if history.empty:
        return {"has_price": False, "snapshot": None}
    try:
        return {"has_price": True, "snapshot": build_delivery_snapshot(history)}
    except Exception:
        logger.exception("index participation: canonical snapshot failed for %s", symbol)
        return {"has_price": True, "snapshot": None}


def summarize_index_participation(
    *,
    index_name: str,
    constituents: list[str],
    symbol_context: dict[str, dict],
    seasonality: dict[str, dict],
    source_through: date,
) -> dict:
    """Aggregate one index transparently from canonical per-stock snapshots."""
    total = len(constituents)
    if not total:
        return {
            "index_name": index_name, "date": source_through, "source_price_date": source_through,
            "constituent_count": 0, "price_coverage_count": 0, "delivery_coverage_count": 0,
            "delivery_rising_count": 0, "obv_coverage_count": 0, "obv_rising_count": 0,
            "volume_coverage_count": 0, "volume_expansion_count": 0,
            "seasonality_coverage_count": 0, "seasonality_positive_count": 0,
            "status": "UNAVAILABLE", "reason": "No locally stored constituents are available for this index.",
        }

    price_coverage = delivery_coverage = delivery_rising = 0
    obv_coverage = obv_rising = volume_coverage = volume_expansion = 0
    for symbol in constituents:
        context = symbol_context.get(symbol)
        if not context or not context.get("has_price"):
            continue
        if context.get('price_date') is not None and context['price_date'] != source_through.isoformat():
            continue
        price_coverage += 1
        snapshot = context.get("snapshot")
        if not snapshot:
            continue
        if snapshot.get("status") == "READY":
            delivery_coverage += 1
            if snapshot.get("baseline_trend") == "RISING":
                delivery_rising += 1
        obv = snapshot.get("obv") or {}
        if obv.get("status") == "READY":
            obv_coverage += 1
            if obv.get("trend") == "RISING":
                obv_rising += 1
        volume = snapshot.get("volume") or {}
        ratio = volume.get("vs_own_20d")
        if ratio is not None:
            volume_coverage += 1
            if float(ratio) >= VOLUME_EXPANSION_RATIO:
                volume_expansion += 1

    seasonal_symbols = [symbol for symbol in constituents if seasonality.get(symbol, {}).get("years", 0) > 0]
    seasonality_coverage = len(seasonal_symbols)
    seasonality_positive = sum(float(seasonality[symbol]["average_return_pct"]) > 0 for symbol in seasonal_symbols)
    gaps = []
    for label, covered in (
        ("price", price_coverage), ("delivery", delivery_coverage),
        ("OBV", obv_coverage), ("volume", volume_coverage), ("seasonality", seasonality_coverage),
    ):
        if covered < total:
            gaps.append(f"{label} coverage {covered}/{total}")
    return {
        "index_name": index_name, "date": source_through, "source_price_date": source_through,
        "constituent_count": total, "price_coverage_count": price_coverage,
        "delivery_coverage_count": delivery_coverage, "delivery_rising_count": delivery_rising,
        "obv_coverage_count": obv_coverage, "obv_rising_count": obv_rising,
        "volume_coverage_count": volume_coverage, "volume_expansion_count": volume_expansion,
        "seasonality_coverage_count": seasonality_coverage, "seasonality_positive_count": seasonality_positive,
        "status": "COMPLETE" if not gaps else "PARTIAL",
        "reason": None if not gaps else "; ".join(gaps) + ".",
    }


def run_index_participation_snapshot_computation(*, source_through: date) -> dict:
    """Compute and idempotently persist every real index's daily evidence row."""
    memberships = _load_memberships()
    symbols = sorted({symbol for constituents in memberships.values() for symbol in constituents})
    histories = _load_histories(symbols, source_through)
    seasonality = _load_current_month_seasonality(symbols, source_through)
    symbol_context = {
        symbol: {**_symbol_context(history, symbol), 'price_date': pd.Timestamp(history['DATE'].iloc[-1]).date().isoformat()}
        for symbol, history in histories.items()
    }
    rows = [
        summarize_index_participation(
            index_name=index_name,
            constituents=constituents,
            symbol_context=symbol_context,
            seasonality=seasonality,
            source_through=source_through,
        )
        for index_name, constituents in sorted(memberships.items())
    ]
    if rows:
        statement = pg_insert(IndexParticipationSnapshot).values(rows)
        statement = statement.on_conflict_do_update(
            index_elements=["index_name", "date"],
            set_={
                column: getattr(statement.excluded, column)
                for column in (
                    "source_price_date", "constituent_count", "price_coverage_count",
                    "delivery_coverage_count", "delivery_rising_count", "obv_coverage_count",
                    "obv_rising_count", "volume_coverage_count", "volume_expansion_count",
                    "seasonality_coverage_count", "seasonality_positive_count", "status", "reason",
                )
            },
        )
        with engine.begin() as connection:
            connection.execute(statement)
    return {
        "status": "READY",
        "source_through": source_through.isoformat(),
        "indices": len(rows),
        "complete": sum(row["status"] == "COMPLETE" for row in rows),
        "partial": sum(row["status"] == "PARTIAL" for row in rows),
        "unavailable": sum(row["status"] == "UNAVAILABLE" for row in rows),
        "distinct_symbols": len(symbols),
    }
