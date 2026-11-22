"""Research Market Maps: confirmed-close market, F&O and delivery views.

The old Streamlit dashboard mixed three useful views under one Heatmap tab.
This service keeps the same visual use-cases, but makes the data provenance
explicit and keeps F&O positioning separate from price-performance tiles.
Every response is calculated from imported, completed NSE data only.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict
from datetime import datetime
from typing import Literal

from sqlalchemy import select, text

from app.db.base import engine
from app.db.models.prices import Price
from app.domains.technical_screener.delivery import regular_delivery_dates, regular_delivery_metrics, weighted_delivery_average

MapMode = Literal["market", "fno", "delivery"]

_CACHE: dict[tuple[str, int], tuple[float, dict]] = {}
_CACHE_TTL_SECONDS = 5 * 60
_LOCK = threading.Lock()
_FUTURES_INSTRUMENTS = ("FUTSTK", "STF", "FUTIDX", "IDF")
_VALID_WINDOWS = {5, 20, 60}


def _number(value: object) -> float | None:
    return round(float(value), 2) if value is not None else None


def _membership_rows(connection) -> dict[str, dict]:
    """Official membership tags only; never falls back to old Yahoo sectors."""
    rows = connection.execute(
        text(
            """
            SELECT ic.symbol, ic.index_name, i.category
            FROM india.index_constituents AS ic
            JOIN india.indices AS i ON i.index_name = ic.index_name
            ORDER BY ic.symbol, i.category, ic.index_name
            """
        )
    ).mappings().all()
    grouped: dict[str, dict] = defaultdict(lambda: {"memberships": [], "primary_group": "Other official indices"})
    for row in rows:
        symbol = str(row["symbol"])
        item = grouped[symbol]
        membership = {"index_name": str(row["index_name"]), "category": row["category"]}
        item["memberships"].append(membership)
        # A sector membership makes the tile wall easier to scan. The complete
        # official memberships stay in the payload, so a multi-index stock is
        # not silently reclassified or lost.
        if row["category"] == "Sector" and item["primary_group"] == "Other official indices":
            item["primary_group"] = str(row["index_name"]).replace("Nifty ", "")
    return dict(grouped)


def _availability(connection) -> list[dict]:
    """Small, real inventory shown in the UI instead of a vague 'fresh' flag."""
    rows = connection.execute(
        text(
            """
            SELECT 'prices' AS key, 'Price & delivery' AS label,
                   MAX(date)::text AS as_of, COUNT(*)::bigint AS rows,
                   COUNT(DISTINCT symbol)::bigint AS symbols
            FROM india.prices
            UNION ALL
            SELECT 'fo_oi', 'F&O open interest', MAX(date)::text, COUNT(*)::bigint,
                   COUNT(DISTINCT symbol)::bigint
            FROM india.fo_oi
            UNION ALL
            SELECT 'fo_candles', 'F&O candles', MAX(ts)::text, COUNT(*)::bigint,
                   COUNT(DISTINCT symbol)::bigint
            FROM india.fo_candles
            UNION ALL
            SELECT 'fii_dii', 'FII / DII flow', MAX(date)::text, COUNT(*)::bigint,
                   NULL::bigint
            FROM india.fii_dii
            """
        )
    ).mappings().all()
    order = {"prices": 0, "fo_oi": 1, "fo_candles": 2, "fii_dii": 3}
    result = [
        {
            "key": row["key"],
            "label": row["label"],
            "as_of": row["as_of"],
            "rows": int(row["rows"] or 0),
            "symbols": int(row["symbols"]) if row["symbols"] is not None else None,
            "available": row["as_of"] is not None,
        }
        for row in rows
    ]
    return sorted(result, key=lambda item: order[item["key"]])


def _price_rows(connection, days: int, memberships: dict[str, dict]) -> tuple[str | None, list[dict]]:
    """One latest and one completed-close lookback per official universe stock."""
    raw_rows = connection.execute(
        text(
            """
            WITH universe AS (
                SELECT DISTINCT symbol FROM india.index_constituents
            ), ranked AS (
                SELECT p.symbol, p.date, p.close, p.volume, p.deliv_pct, p.deliv_qty, p.series,
                       ROW_NUMBER() OVER (PARTITION BY p.symbol ORDER BY p.date DESC) AS rn
                FROM india.prices AS p
                JOIN universe AS u ON u.symbol = p.symbol
            ), current_rows AS (
                SELECT symbol, date, close, volume, deliv_pct, deliv_qty, series FROM ranked WHERE rn = 1
            ), prior_rows AS (
                SELECT symbol, close AS prior_close FROM ranked WHERE rn = :prior_rn
            ), delivery AS (
                SELECT
                    symbol,
                    AVG(close * volume) FILTER (WHERE rn BETWEEN 2 AND 21) AS average_turnover_20d,
                    COUNT(deliv_pct) FILTER (WHERE rn BETWEEN 1 AND 5) AS observations_5d,
                    COUNT(deliv_pct) FILTER (WHERE rn BETWEEN 1 AND 10) AS observations_10d,
                    COUNT(deliv_pct) FILTER (WHERE rn BETWEEN 2 AND 21) AS observations_20d
                FROM ranked
                WHERE rn <= 21
                GROUP BY symbol
            )
            SELECT c.symbol, c.date, c.close, c.volume, c.deliv_pct, c.deliv_qty, c.series,
                   p.prior_close,
                   d.average_turnover_20d,
                   d.observations_5d, d.observations_10d, d.observations_20d
            FROM current_rows AS c
            LEFT JOIN prior_rows AS p ON p.symbol = c.symbol
            LEFT JOIN delivery AS d ON d.symbol = c.symbol
            ORDER BY c.symbol
            """
        ),
        {"prior_rn": days + 1},
    ).mappings().all()

    dates_by_target = {row["date"]: regular_delivery_dates(row["date"]) for row in raw_rows}
    reference_dates = {day for dates in dates_by_target.values() for day in dates}
    history = defaultdict(dict)
    if reference_dates:
        query = select(Price.symbol, Price.date, Price.volume, Price.deliv_pct, Price.deliv_qty, Price.series).where(
            Price.symbol.in_(memberships), Price.date.in_(reference_dates),
        )
        for observation in connection.execute(query):
            history[observation.symbol][observation.date] = observation

    result: list[dict] = []
    latest: str | None = None
    for row in raw_rows:
        member = memberships.get(str(row["symbol"]))
        if member is None or row["close"] is None:
            continue
        close = float(row["close"])
        prior = float(row["prior_close"]) if row["prior_close"] is not None else None
        return_pct = round((close - prior) / prior * 100, 2) if prior else None
        delivery_pct = _number(row["deliv_pct"])
        observations = history.get(row["symbol"], {})
        prior_delivery = [observations.get(day) for day in dates_by_target[row["date"]]]
        metrics = regular_delivery_metrics(row, prior_delivery)
        inclusive_delivery = [*prior_delivery, row]
        delivery_average_5d = _number(weighted_delivery_average(inclusive_delivery, 5))
        delivery_average_10d = _number(weighted_delivery_average(inclusive_delivery, 10))
        delivery_average = _number(weighted_delivery_average(inclusive_delivery, 20))
        average_turnover = _number(row["average_turnover_20d"])
        delivery_consistency = "INSUFFICIENT_HISTORY"
        if int(row["observations_5d"] or 0) >= 4 and int(row["observations_10d"] or 0) >= 8 and int(row["observations_20d"] or 0) >= 16:
            if delivery_average_5d is not None and delivery_average_10d is not None and delivery_average is not None:
                # Delivery differs widely by stock. The direction of each stock's
                # own 5/10/20-session averages is more useful than one universal
                # percentage threshold, and remains an evidence flag, not a call.
                if delivery_average_5d > delivery_average_10d > delivery_average:
                    delivery_consistency = "RISING"
                elif delivery_average_5d < delivery_average_10d < delivery_average:
                    delivery_consistency = "FALLING"
                else:
                    delivery_consistency = "MIXED"
        if metrics["delivery_regime"] == "T2T":
            delivery_consistency = "NOT_APPLICABLE"
        elif not metrics["regime_comparable"]:
            delivery_consistency = "INSUFFICIENT_HISTORY"
        deliverable = _number(metrics["session_delivery_quantity"])
        latest = max(latest or "", str(row["date"]))
        result.append(
            {
                "symbol": str(row["symbol"]),
                "as_of": str(row["date"]),
                "close": round(close, 2),
                "return_pct": return_pct,
                "turnover": round(close * float(row["volume"] or 0), 2),
                "volume": int(row["volume"] or 0),
                "delivery_pct": delivery_pct,
                "delivery_volume": round(deliverable) if deliverable is not None else None,
                "delivery_value": round(close * deliverable, 2) if deliverable is not None else None,
                "delivery_average_5d": delivery_average_5d,
                "delivery_average_10d": delivery_average_10d,
                "delivery_average_20d": _number(metrics["weighted_delivery_20"]),
                "delivery_shock": _number(metrics["delivery_pct_ratio"]),
                "delivery_quantity_ratio": _number(metrics["regular_quantity_ratio"]),
                "delivery_consistency": delivery_consistency,
                "delivery_regime": metrics["delivery_regime"],
                "series": metrics["series"],
                "delivery_observation_days": int(row["observations_20d"] or 0),
                "volume_average_20d": _number(metrics["regular_average_volume"]),
                "volume_shock": _number(metrics["regular_volume_ratio"]),
                "turnover_average_20d": average_turnover,
                **member,
            }
        )
    return latest, result


def _positioning(price_change_pct: float | None, oi_change_pct: float | None) -> str:
    """Same material thresholds as the canonical F&O context: 0.25% / 2%."""
    if price_change_pct is None or oi_change_pct is None:
        return "UNAVAILABLE"
    if abs(price_change_pct) < 0.25 or abs(oi_change_pct) < 2:
        return "NO_MATERIAL_CHANGE"
    if price_change_pct > 0 and oi_change_pct > 0:
        return "LONG_BUILDUP"
    if price_change_pct < 0 and oi_change_pct > 0:
        return "SHORT_BUILDUP"
    if price_change_pct > 0 and oi_change_pct < 0:
        return "SHORT_COVERING"
    return "LONG_UNWINDING"


def _fno_rows(connection, memberships: dict[str, dict]) -> tuple[str | None, list[dict]]:
    raw_rows = connection.execute(
        text(
            """
            WITH latest AS (SELECT MAX(date) AS value FROM india.fo_oi),
            front_contract AS (
                SELECT DISTINCT ON (f.symbol)
                    f.symbol, f.date, f.expiry, f.oi, f.chg_oi, f.volume, f.close
                FROM india.fo_oi AS f
                JOIN latest ON f.date = latest.value
                WHERE f.instrument = ANY(:instruments) AND f.close IS NOT NULL
                ORDER BY f.symbol, f.expiry
            )
            SELECT f.symbol, f.date, f.expiry, f.oi, f.chg_oi, f.volume, f.close,
                   (
                       SELECT p.close
                       FROM india.fo_oi AS p
                       WHERE p.symbol = f.symbol
                         AND p.expiry = f.expiry
                         AND p.instrument = ANY(:instruments)
                         AND p.date < f.date
                         AND p.close IS NOT NULL
                       ORDER BY p.date DESC
                       LIMIT 1
                   ) AS prior_close
            FROM front_contract AS f
            ORDER BY f.symbol
            """
        ),
        {"instruments": list(_FUTURES_INSTRUMENTS)},
    ).mappings().all()
    latest: str | None = None
    result: list[dict] = []
    for row in raw_rows:
        member = memberships.get(str(row["symbol"]))
        if member is None:
            continue
        close = _number(row["close"])
        prior_close = _number(row["prior_close"])
        oi = int(row["oi"]) if row["oi"] is not None else None
        oi_change = int(row["chg_oi"]) if row["chg_oi"] is not None else None
        price_change_pct = round((close - prior_close) / prior_close * 100, 2) if close is not None and prior_close else None
        previous_oi = (oi - oi_change) if oi is not None and oi_change is not None else None
        oi_change_pct = round(oi_change / previous_oi * 100, 2) if oi_change is not None and previous_oi and previous_oi > 0 else None
        latest = max(latest or "", str(row["date"]))
        result.append(
            {
                "symbol": str(row["symbol"]),
                "as_of": str(row["date"]),
                "expiry": str(row["expiry"]),
                "close": close,
                "volume": int(row["volume"] or 0),
                "open_interest": oi,
                "open_interest_change": oi_change,
                "price_change_pct": price_change_pct,
                "open_interest_change_pct": oi_change_pct,
                "positioning": _positioning(price_change_pct, oi_change_pct),
                **member,
            }
        )
    return latest, result


def _summary(mode: MapMode, rows: list[dict]) -> dict:
    """Compact, transparent counts for the map header and no opaque score."""
    if mode == "delivery":
        shocks = [row["delivery_shock"] for row in rows if row.get("delivery_shock") is not None]
        return {
            "above_own_average": sum(value >= 1.2 for value in shocks),
            "below_own_average": sum(value <= 0.8 for value in shocks),
            "rising_consistency": sum(row.get("delivery_consistency") == "RISING" for row in rows),
            "with_history": sum(row.get("delivery_observation_days", 0) >= 16 for row in rows),
        }
    if mode == "fno":
        return {state.lower(): sum(row.get("positioning") == state for row in rows) for state in ("LONG_BUILDUP", "SHORT_BUILDUP", "SHORT_COVERING", "LONG_UNWINDING")}
    return {
        "up": sum((row.get("return_pct") or 0) > 0 for row in rows),
        "down": sum((row.get("return_pct") or 0) < 0 for row in rows),
    }


def get_market_map(mode: MapMode, days: int = 20) -> dict:
    if mode not in {"market", "fno", "delivery"}:
        return {"error": "Unknown market-map mode."}
    if days not in _VALID_WINDOWS:
        return {"error": "Choose a 5, 20 or 60 completed-session window."}

    key = (mode, days)
    now = time.time()
    cached = _CACHE.get(key)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]

    with _LOCK:
        cached = _CACHE.get(key)
        now = time.time()
        if cached and now - cached[0] < _CACHE_TTL_SECONDS:
            return cached[1]
        with engine.connect() as connection:
            memberships = _membership_rows(connection)
            availability = _availability(connection)
            if mode == "fno":
                as_of, rows = _fno_rows(connection, memberships)
                source = "Nearest-expiry NSE futures, completed EOD session; price + OI change classify positioning."
            else:
                as_of, price_rows = _price_rows(connection, days, memberships)
                rows = price_rows if mode == "market" else [row for row in price_rows if row["delivery_pct"] is not None]
                source = (
                    f"Completed NSE cash-market closes across the official loaded index universe; {days}-session return."
                    if mode == "market"
                    else "Completed NSE cash-market delivery percentage compared with each stock's previous 20 completed sessions."
                )
        payload = {
            "mode": mode,
            "days": days if mode != "fno" else None,
            "as_of": as_of or None,
            "source": source,
            "universe_count": len(memberships),
            "row_count": len(rows),
            "summary": _summary(mode, rows),
            "availability": availability,
            "rows": rows,
            "generated_at": datetime.now().astimezone().isoformat(),
        }
        _CACHE[key] = (now, payload)
        return payload
