"""Read the shared, date-bound constituent evidence for a market index.

The daily pipeline creates these snapshots once from canonical stock price,
delivery and seasonality records.  Research views only read that stored result
so Index, Stock Research and GCD never each derive a competing index summary.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import text

from app.db.base import engine


def _coverage(covered: int, total: int) -> dict:
    return {"covered": int(covered), "total": int(total)}


def _breadth(count: int, covered: int) -> dict:
    return {
        "count": int(count),
        "covered": int(covered),
        "pct": round((count / covered) * 100, 1) if covered else None,
    }


def _unavailable(index_name: str, reason: str) -> dict:
    return {
        "index_name": index_name,
        "status": "UNAVAILABLE",
        "data_as_of": None,
        "source_price_date": None,
        "constituent_count": 0,
        "coverage": {
            "price": _coverage(0, 0),
            "delivery": _coverage(0, 0),
            "obv": _coverage(0, 0),
            "volume": _coverage(0, 0),
            "seasonality": _coverage(0, 0),
        },
        "breadth": {
            "delivery_rising": _breadth(0, 0),
            "obv_rising": _breadth(0, 0),
            "volume_expansion": _breadth(0, 0),
            "seasonality_positive": _breadth(0, 0),
        },
        "reason": reason,
    }


def get_index_participation_snapshot(index_name: str, *, as_of: date | None = None) -> dict:
    """Return the latest stored snapshot at or before ``as_of``.

    An absent row remains explicitly unavailable.  This reader never falls
    back to an on-demand aggregation because a partial intraday calculation
    would make the three product surfaces disagree about coverage.
    """
    normalized_name = str(index_name or "").strip()
    if not normalized_name:
        return _unavailable("", "No index is mapped for this stock.")

    statement = """
        SELECT index_name, date, source_price_date, constituent_count,
               price_coverage_count, delivery_coverage_count,
               delivery_rising_count, obv_coverage_count, obv_rising_count,
               volume_coverage_count, volume_expansion_count,
               seasonality_coverage_count, seasonality_positive_count,
               status, reason
        FROM india.index_participation_snapshots
        WHERE index_name = :index_name
    """
    parameters: dict[str, object] = {"index_name": normalized_name}
    if as_of is not None:
        statement += " AND date <= :as_of"
        parameters["as_of"] = as_of
    statement += " ORDER BY date DESC LIMIT 1"

    try:
        with engine.connect() as connection:
            row = connection.execute(text(statement), parameters).mappings().first()
    except Exception:
        return _unavailable(
            normalized_name,
            "Index constituent evidence is temporarily unavailable while the shared snapshot store is being refreshed.",
        )

    if row is None:
        return _unavailable(
            normalized_name,
            "No completed index participation snapshot is stored yet. It will be created by the next verified daily refresh.",
        )

    total = int(row["constituent_count"] or 0)
    return {
        "index_name": str(row["index_name"]),
        "status": str(row["status"]),
        "data_as_of": row["date"].isoformat() if row["date"] else None,
        "source_price_date": row["source_price_date"].isoformat() if row["source_price_date"] else None,
        "constituent_count": total,
        "coverage": {
            "price": _coverage(row["price_coverage_count"], total),
            "delivery": _coverage(row["delivery_coverage_count"], total),
            "obv": _coverage(row["obv_coverage_count"], total),
            "volume": _coverage(row["volume_coverage_count"], total),
            "seasonality": _coverage(row["seasonality_coverage_count"], total),
        },
        "breadth": {
            "delivery_rising": _breadth(row["delivery_rising_count"], row["delivery_coverage_count"]),
            "obv_rising": _breadth(row["obv_rising_count"], row["obv_coverage_count"]),
            "volume_expansion": _breadth(row["volume_expansion_count"], row["volume_coverage_count"]),
            "seasonality_positive": _breadth(row["seasonality_positive_count"], row["seasonality_coverage_count"]),
        },
        "reason": row["reason"],
    }
