"""Seasonality engine logic: 12-month avg/median/win-rate summary per
symbol. Postgres equivalent of the Streamlit project's
seasonality.py::get_stock_seasonality — raw yearly returns are stored in
india.monthly_returns (migrated from SQLite), this aggregates them at
request time exactly like the original did.
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date

import pandas as pd
from sqlalchemy import text

from app.db.base import engine
from app.engines.research.delivery_snapshot import build_delivery_snapshot


MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _evidence_tier(years: int) -> str:
    """Confidence label only; a newer listing is never silently excluded."""
    if years >= 10:
        return "ESTABLISHED"
    if years >= 6:
        return "USABLE"
    if years >= 3:
        return "EMERGING"
    return "INSUFFICIENT"


def _load_candidate_price_context(symbols: list[str]) -> dict[str, dict]:
    """Load the recent common price/delivery rows for a bounded result set.

    The workspace has already ranked and limited its seasonal candidates before
    this runs.  It therefore remains a single bulk query instead of a slow
    Stock Profile request per table row.
    """
    if not symbols:
        return {}
    fno_as_of = None
    fno_symbols: set[str] = set()
    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, date, open, high, low, close, volume, deliv_pct, deliv_qty, series, name, sector, industry
                FROM (
                    SELECT p.symbol, p.date, p.open, p.high, p.low, p.close, p.volume, p.deliv_pct, p.deliv_qty, p.series,
                           n.name, s.sector, s.industry,
                           ROW_NUMBER() OVER (PARTITION BY p.symbol ORDER BY p.date DESC) AS rank_desc
                    FROM india.prices p
                    LEFT JOIN india.nse_symbols n ON n.symbol = p.symbol
                    LEFT JOIN india.sectors s ON s.symbol = p.symbol
                    WHERE p.symbol = ANY(:symbols)
                ) recent
                WHERE rank_desc <= 40
                ORDER BY symbol, date
                """
            ),
            {"symbols": symbols},
        ).mappings().all()
        try:
            fno_as_of = con.execute(text("SELECT MAX(date) FROM india.fo_oi")).scalar()
            if fno_as_of is not None:
                fno_symbols = {
                    str(row["symbol"])
                    for row in con.execute(
                        text("SELECT DISTINCT symbol FROM india.fo_oi WHERE date = :as_of AND symbol = ANY(:symbols)"),
                        {"as_of": fno_as_of, "symbols": symbols},
                    ).mappings().all()
                }
        except Exception:
            # A seasonality response remains valid when the separate F&O
            # import is temporarily unavailable. Never guess classification.
            fno_as_of = None

    grouped: dict[str, list[dict]] = {}
    identity: dict[str, dict] = {}
    for row in rows:
        symbol = str(row["symbol"])
        grouped.setdefault(symbol, []).append(dict(row))
        identity[symbol] = {"name": row["name"], "sector": row["sector"], "industry": row["industry"]}

    result: dict[str, dict] = {}
    for symbol, values in grouped.items():
        frame = pd.DataFrame(values).rename(columns={"date": "DATE"})
        for column in ("open", "high", "low", "close", "volume", "deliv_pct"):
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        frame["DATE"] = pd.to_datetime(frame["DATE"], errors="coerce")
        frame = frame.dropna(subset=["DATE", "open", "high", "low", "close"]).sort_values("DATE").reset_index(drop=True)
        if frame.empty:
            continue
        latest = frame.iloc[-1]
        previous = frame.iloc[-2] if len(frame) > 1 else None
        change = None
        if previous is not None and float(previous["close"]):
            change = round((float(latest["close"]) / float(previous["close"]) - 1) * 100, 2)
        result[symbol] = {
            **identity.get(symbol, {}),
            "price": {
                "close": round(float(latest["close"]), 2),
                "change_pct": change,
                "data_as_of": pd.Timestamp(latest["DATE"]).date().isoformat(),
            },
            "delivery": build_delivery_snapshot(frame),
            "fno": {
                "status": "READY" if fno_as_of is not None else "UNAVAILABLE",
                "eligible": symbol in fno_symbols if fno_as_of is not None else None,
                "data_as_of": pd.Timestamp(fno_as_of).date().isoformat() if fno_as_of is not None else None,
            },
        }
    return result


def _load_gcd_context(symbols: list[str]) -> dict[str, dict]:
    """Read the existing completed GCD Radar batch; never recompute on scan."""
    if not symbols:
        return {}
    try:
        with engine.connect() as con:
            as_of = con.execute(text("SELECT MAX(as_of_date) FROM india.gcd_cycle_radar_runs")).scalar()
            if as_of is None:
                return {}
            rows = con.execute(
                text(
                    """
                    SELECT symbol, payload
                    FROM india.gcd_cycle_radar_candidates
                    WHERE as_of_date = :as_of AND symbol = ANY(:symbols)
                    """
                ),
                {"as_of": as_of, "symbols": symbols},
            ).mappings().all()
    except Exception:
        return {}

    contexts: dict[str, dict] = {}
    for row in rows:
        payload = row["payload"] if isinstance(row["payload"], dict) else {}
        candidates = payload.get("candidates") if isinstance(payload.get("candidates"), list) else [payload]
        candidates = [candidate for candidate in candidates if isinstance(candidate, dict) and candidate.get("cycle")]
        if not candidates:
            continue
        candidates.sort(key=lambda candidate: (
            0 if candidate.get("cycle", {}).get("state") == "ACTIVE" else 1,
            int(candidate.get("cycle", {}).get("days_to_window", 9999)),
            -float(candidate.get("priority", 0)),
        ))
        candidate = candidates[0]
        cycle = candidate.get("cycle") or {}
        participation = candidate.get("participation") or {}
        contexts[str(row["symbol"])] = {
            "status": "READY",
            "data_as_of": as_of.isoformat(),
            "state": cycle.get("state"),
            "start_date": cycle.get("anchor_date"),
            "days_to_window": cycle.get("days_to_window"),
            "review_sessions": cycle.get("window_sessions"),
            "sample_years": cycle.get("sample_years"),
            "win_rate_pct": cycle.get("win_rate_pct"),
            "average_return_pct": cycle.get("average_return_pct"),
            "pre_cycle_delivery": participation.get("pre_cycle_delivery"),
            "daily_alignment": (candidate.get("technical") or {}).get("daily", {}).get("cycle_alignment"),
            "weekly_alignment": (candidate.get("technical") or {}).get("weekly", {}).get("cycle_alignment"),
        }
    return contexts


def _load_seasonal_window(symbols: list[str], month: int) -> dict[str, list[dict]]:
    """Return the selected month plus the next two months as evidence, not a forecast."""
    if not symbols:
        return {}
    months = [((month - 1 + offset) % 12) + 1 for offset in range(3)]
    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol, month, COUNT(ret_pct)::integer AS years,
                       ROUND(AVG(ret_pct), 2) AS avg_return,
                       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ret_pct)::numeric, 2) AS median_return,
                       ROUND(100.0 * AVG(CASE WHEN ret_pct > 0 THEN 1 ELSE 0 END), 1) AS win_rate
                FROM india.monthly_returns
                WHERE symbol = ANY(:symbols)
                  AND ret_pct IS NOT NULL
                  AND month = ANY(:months)
                  AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                GROUP BY symbol, month
                """
            ),
            {"symbols": symbols, "months": months},
        ).mappings().all()
    result: dict[str, list[dict]] = {symbol: [] for symbol in symbols}
    by_key = {(str(row["symbol"]), int(row["month"])): row for row in rows}
    for symbol in symbols:
        for item_month in months:
            row = by_key.get((symbol, item_month))
            result[symbol].append({
                "month": item_month,
                "month_name": MONTH_NAMES[item_month - 1],
                "years": int(row["years"]) if row else 0,
                "avg_return": float(row["avg_return"]) if row and row["avg_return"] is not None else None,
                "median_return": float(row["median_return"]) if row and row["median_return"] is not None else None,
                "win_rate": float(row["win_rate"]) if row and row["win_rate"] is not None else None,
            })
    return result


def get_master_history_through() -> date | None:
    """Return the final calendar day included in master seasonal history.

    All Seasonality surfaces use this value alongside the same completed-month
    predicate.  Keeping it here makes the cutoff visible and prevents a
    Profile card, the Seasonality workspace, and a research ribbon from
    silently describing different historical windows.
    """
    with engine.connect() as con:
        record = con.execute(
            text(
                """
                SELECT MAX(MAKE_DATE(year, month, 1)) AS latest_month
                FROM india.monthly_returns
                WHERE ret_pct IS NOT NULL AND (year, month) < (
                    EXTRACT(YEAR FROM CURRENT_DATE)::integer,
                    EXTRACT(MONTH FROM CURRENT_DATE)::integer
                )
                """
            )
        ).mappings().one()
    latest_month = record["latest_month"]
    if latest_month is None:
        return None
    return date(latest_month.year, latest_month.month, monthrange(latest_month.year, latest_month.month)[1])


def get_stock_seasonality(symbol: str) -> list[dict]:
    """All 12 months' avg/median return and win-rate for one symbol."""
    with engine.connect() as con:
        df = pd.read_sql(
            text(
                """
                SELECT year, month, ret_pct
                FROM india.monthly_returns
                WHERE symbol = :symbol
                  AND ret_pct IS NOT NULL
                  AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                """
            ),
            con, params={"symbol": symbol})
    if len(df) == 0:
        return []
    grouped = df.groupby("month", sort=True)
    summary = grouped.agg(
        avg_return=("ret_pct", "mean"),
        median_return=("ret_pct", "median"),
        win_rate=("ret_pct", lambda x: float((x > 0).sum()) / len(x) * 100),
        years=("ret_pct", "count"),
        worst_return=("ret_pct", "min"),
        best_return=("ret_pct", "max"),
    ).round(2).reset_index()

    # Recent history is deliberately measured from each stock's latest
    # completed observation.  This keeps a newer listing useful instead of
    # comparing it against a calendar range it could never have traded in.
    recent_3y: dict[int, float] = {}
    recent_5y: dict[int, float] = {}
    for month, values in grouped:
        latest_year = int(values["year"].max())
        recent_3y[int(month)] = float(values.loc[values["year"] >= latest_year - 2, "ret_pct"].mean())
        recent_5y[int(month)] = float(values.loc[values["year"] >= latest_year - 4, "ret_pct"].mean())
    summary["recent_3y"] = summary["month"].map(recent_3y).round(2)
    summary["recent_5y"] = summary["month"].map(recent_5y).round(2)
    summary["month_name"] = summary["month"].apply(lambda m: MONTH_NAMES[m - 1])
    return summary.to_dict("records")


def get_monthly_seasonality_universe(month: int, *, min_years: int = 3) -> dict:
    """Return the complete stored monthly universe for Telegram planning.

    Unlike the interactive workspace this function does not apply a score,
    delivery, OBV, GCD, liquidity or F&O gate.  Those fields are attached as
    context only, so a monthly Telegram plan can show every eligible seasonal
    candidate before the reader decides what deserves closer review.
    """
    if month not in range(1, 13):
        raise ValueError("month must be between 1 and 12")
    min_years = max(1, min(int(min_years), 50))
    with engine.connect() as con:
        rows = con.execute(
            text(
                """
                SELECT symbol,
                       COUNT(ret_pct)::integer AS years,
                       ROUND(AVG(ret_pct), 2) AS avg_return,
                       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ret_pct)::numeric, 2) AS median_return,
                       ROUND(100.0 * AVG(CASE WHEN ret_pct > 0 THEN 1 ELSE 0 END), 1) AS win_rate,
                       ROUND(MIN(ret_pct), 2) AS worst_return,
                       ROUND(MAX(ret_pct), 2) AS best_return
                FROM india.monthly_returns
                WHERE month = :month
                  AND ret_pct IS NOT NULL
                  AND (year, month) < (
                    EXTRACT(YEAR FROM CURRENT_DATE)::integer,
                    EXTRACT(MONTH FROM CURRENT_DATE)::integer
                  )
                GROUP BY symbol
                HAVING COUNT(ret_pct) >= :min_years
                ORDER BY symbol
                """
            ),
            {"month": month, "min_years": min_years},
        ).mappings().all()

    candidates: list[dict] = []
    for record in rows:
        item = dict(record)
        item["symbol"] = str(item["symbol"])
        item["years"] = int(item["years"] or 0)
        for key in ("avg_return", "median_return", "win_rate", "worst_return", "best_return"):
            item[key] = float(item[key]) if item.get(key) is not None else None
        item["evidence_tier"] = _evidence_tier(item["years"])
        candidates.append(item)

    # Context batching avoids a slow query per stock while retaining the
    # complete candidate universe.  It is never used to remove a candidate.
    price_context: dict[str, dict] = {}
    gcd_context: dict[str, dict] = {}
    symbols = [item["symbol"] for item in candidates]
    for start in range(0, len(symbols), 350):
        chunk = symbols[start:start + 350]
        price_context.update(_load_candidate_price_context(chunk))
        gcd_context.update(_load_gcd_context(chunk))
    for item in candidates:
        context = price_context.get(item["symbol"], {})
        item["company_name"] = context.get("name")
        item["sector"] = context.get("sector")
        item["industry"] = context.get("industry")
        item["price"] = context.get("price")
        item["delivery"] = context.get("delivery")
        item["fno"] = context.get("fno", {"status": "UNAVAILABLE", "eligible": None, "data_as_of": None})
        item["gcd"] = gcd_context.get(item["symbol"], {"status": "NO_CYCLE", "data_as_of": None})
    history_through = get_master_history_through()
    return {
        "month": month,
        "month_name": MONTH_NAMES[month - 1],
        "min_years": min_years,
        "history_through": history_through.isoformat() if history_through else None,
        "matches": candidates,
    }


def get_seasonality_workspace(
    *,
    month: int,
    direction: str = "positive",
    min_years: int = 5,
    min_win_rate: float = 50.0,
    min_average_return: float = 0.0,
    limit: int = 100,
) -> dict:
    """Rank the full stored universe for one calendar month.

    This is the database-backed equivalent of the old Streamlit
    ``scan_seasonality`` view.  It deliberately reads only completed monthly
    observations from the JOVADO master table; it does not fetch a second,
    competing data source when the user opens the page.
    """
    if month not in range(1, 13):
        raise ValueError("month must be between 1 and 12")
    if direction not in {"positive", "negative"}:
        raise ValueError("direction must be positive or negative")

    min_years = max(1, min(int(min_years), 50))
    min_win_rate = max(0.0, min(float(min_win_rate), 100.0))
    min_average_return = max(0.0, min(float(min_average_return), 100.0))
    limit = max(1, min(int(limit), 250))

    with engine.connect() as con:
        coverage = con.execute(
            text(
                """
                SELECT COUNT(*) AS observations,
                       COUNT(DISTINCT symbol) AS symbols,
                       MIN(year) AS first_year,
                       MAX(year) AS last_year
                FROM india.monthly_returns
                WHERE ret_pct IS NOT NULL AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                """
            )
        ).mappings().one()
        rows = con.execute(
            text(
                """
                SELECT symbol,
                       COUNT(ret_pct)::integer AS years,
                       ROUND(AVG(ret_pct), 2) AS avg_return,
                       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ret_pct)::numeric, 2) AS median_return,
                       ROUND(100.0 * AVG(CASE WHEN ret_pct > 0 THEN 1 ELSE 0 END), 1) AS win_rate,
                       ROUND(MIN(ret_pct), 2) AS worst_return,
                       ROUND(MAX(ret_pct), 2) AS best_return,
                       ROUND(STDDEV_POP(ret_pct), 2) AS volatility
                FROM india.monthly_returns
                WHERE month = :month
                  AND ret_pct IS NOT NULL
                  AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)
                GROUP BY symbol
                HAVING COUNT(ret_pct) >= :min_years
                ORDER BY symbol
                """
            ),
            {"month": month, "min_years": min_years},
        ).mappings().all()

    candidates: list[dict] = []
    for record in rows:
        row = {key: (float(value) if key not in {"symbol", "years"} and value is not None else value) for key, value in dict(record).items()}
        row["years"] = int(row["years"])
        if direction == "positive":
            matches = row["avg_return"] >= min_average_return and row["win_rate"] >= min_win_rate
            sort_key = (-row["avg_return"], -row["win_rate"], -row["years"], str(row["symbol"]))
        else:
            # A weak seasonal month is useful as a caution list: a negative
            # average plus a low positive-frequency is required, not merely a
            # single poor historical return.
            matches = row["avg_return"] <= -min_average_return and row["win_rate"] <= (100.0 - min_win_rate)
            sort_key = (row["avg_return"], row["win_rate"], -row["years"], str(row["symbol"]))
        if matches:
            candidates.append((sort_key, row))

    candidates.sort(key=lambda item: item[0])
    history_through = get_master_history_through()
    selected = [row for _, row in candidates[:limit]]
    symbols = [str(row["symbol"]) for row in selected]
    price_context = _load_candidate_price_context(symbols)
    gcd_context = _load_gcd_context(symbols)
    seasonal_windows = _load_seasonal_window(symbols, month)
    for row in selected:
        symbol = str(row["symbol"])
        context = price_context.get(symbol, {})
        row["evidence_tier"] = _evidence_tier(int(row["years"]))
        row["company_name"] = context.get("name")
        row["sector"] = context.get("sector")
        row["industry"] = context.get("industry")
        row["price"] = context.get("price")
        row["delivery"] = context.get("delivery")
        row["fno"] = context.get("fno", {"status": "UNAVAILABLE", "eligible": None, "data_as_of": None})
        row["gcd"] = gcd_context.get(symbol, {"status": "NO_CYCLE", "data_as_of": None})
        row["seasonal_window"] = seasonal_windows.get(symbol, [])
    return {
        "month": month,
        "month_name": MONTH_NAMES[month - 1],
        "direction": direction,
        "filters": {
            "min_years": min_years,
            "min_win_rate": min_win_rate,
            "min_average_return": min_average_return,
        },
        "coverage": {
            "observations": int(coverage["observations"] or 0),
            "symbols": int(coverage["symbols"] or 0),
            "first_year": int(coverage["first_year"]) if coverage["first_year"] is not None else None,
            "last_year": int(coverage["last_year"]) if coverage["last_year"] is not None else None,
            "history_through": history_through.isoformat() if history_through else None,
        },
        "matches": selected,
        "match_count": len(candidates),
    }
