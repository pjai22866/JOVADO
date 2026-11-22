"""All Index engine logic: live index values (yfinance, TTL-cached) and
per-index constituent tables. Ported from tabs/all_index.py's
_ai_index_values() and _ai_stock_table()."""
from __future__ import annotations

import logging
import threading
import time
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.base import SessionLocal, engine
from app.db.models.symbol_heat import SymbolHeat
from app.domains.technical_screener.delivery import regular_delivery_dates, regular_delivery_metrics
from app.engines.data.upstox.candles import NotConnectedError
from app.engines.data.upstox.quotes import fetch_quotes
from app.engines.data.upstox.quotes import quote_timestamp
from app.services.market_data_freshness import latest_completed_market_date
from app.engines.indicators.obv import obv as _obv
from app.engines.indicators.rsi import rsi as _wilder_rsi
from app.engines.research.index_participation import get_index_participation_snapshot

logger = logging.getLogger(__name__)

_INDEX_VALUE_CACHE: dict = {"data": None, "time": None}
_INDEX_VALUE_TTL_SEC = 30  # Quote snapshots must not look live for fifteen minutes.
_INDEX_VALUE_LOCK = threading.Lock()
DeliveryObservation = namedtuple("DeliveryObservation", "volume deliv_pct deliv_qty series", defaults=[None, None])

_STOCK_TABLE_CACHE: dict[str, dict] = {}
_STOCK_TABLE_TTL_SEC = 300  # 5 min, matches the original's ttl

# The sector radar is a cached summary of the same constituent snapshots as
# the index drill-down. It deliberately avoids running five-timeframe trend
# analysis for every sector at page load; that heavier work starts only after
# the user opens one sector.
_SECTOR_ROTATION_CACHE: dict = {"data": None, "time": None}
_SECTOR_ROTATION_TTL_SEC = 300
_SECTOR_ROTATION_LOCK = threading.Lock()


def _slope(values: list[float]) -> float | None:
    """Linear-regression slope sign over an already-ordered (oldest ->
    newest) series. None if too short to mean anything. Shared by both
    obv_trend and the price leg of the divergence check below -- same
    regression math the old dashboard duplicated inline for each."""
    n = len(values)
    if n < 2:
        return None
    xm = (n - 1) / 2
    ym = sum(values) / n
    num = sum((i - xm) * (values[i] - ym) for i in range(n))
    den = sum((i - xm) ** 2 for i in range(n))
    return (num / den) if den else 0.0


def _get_all_indices_meta() -> list[dict]:
    with engine.connect() as con:
        rows = con.execute(
            text("SELECT index_name, category, ticker, upstox_instrument_key FROM india.indices ORDER BY index_name")
        ).mappings().all()
    return [dict(r) for r in rows]


def _cache_index_rows(index_name: str, rows: list[tuple], metadata: dict | None = None) -> None:
    """Keep fallback quotes separate: only official reports write daily closes."""
    if not rows:
        return
    with engine.begin() as con:
        import json
        d, v = rows[-1]
        con.execute(text('''INSERT INTO india.index_quote_latest(index_name,payload,fetched_at)
            VALUES (:name,CAST(:payload AS jsonb),CURRENT_TIMESTAMP)
            ON CONFLICT(index_name) DO UPDATE SET payload=EXCLUDED.payload,fetched_at=EXCLUDED.fetched_at'''),
            {"name": index_name, "payload": json.dumps({"as_of": str(d), "value": float(v), "source": "YAHOO_DELAYED", **(metadata or {})})})


def _last_cached_value(index_name: str, before=None):
    """Most recent (date, value) in india.index_value_history for this
    index -- optionally strictly before a given date (used to find a
    same-day-earlier comparison point) or otherwise the newest row at
    any age (used as the last-resort fallback)."""
    q = "SELECT date, value FROM india.index_value_history WHERE index_name=:n AND source='NIFTY_INDICES_OFFICIAL'"
    params: dict = {"n": index_name}
    if before is not None:
        q += " AND date < :before"
        params["before"] = before
    q += " ORDER BY date DESC LIMIT 1"
    with engine.connect() as con:
        row = con.execute(text(q), params).fetchone()
    return (row[0], row[1]) if row else None


def _fetch_upstox_indices(indices: list[dict]) -> tuple[list[dict], set[str]]:
    """Primary data path (see get_live_index_values docstring): one
    batched live-quote call for every index with a mapped
    upstox_instrument_key (india.indices.upstox_instrument_key, see
    scripts/seed_upstox_index_keys.py -- 52/53 mapped). Returns
    (records, covered_index_names) so the caller knows exactly which
    indices still need the yfinance fallback -- not connected, no
    mapped key, or that specific instrument missing from the batch
    response all fall through the same way.

    Live quotes never write to the official completed-close history.
    Provider timestamps are retained; a missing timestamp is not live."""
    keyed = [idx for idx in indices if idx.get("upstox_instrument_key")]
    if not keyed:
        return [], set()

    db = SessionLocal()
    try:
        quotes = fetch_quotes(db, [idx["upstox_instrument_key"] for idx in keyed])
    except NotConnectedError:
        return [], set()
    except Exception:
        logger.exception("upstox batch quote fetch failed")
        return [], set()
    finally:
        db.close()

    today = datetime.now().date()
    records = []
    covered = set()
    for idx in keyed:
        q = quotes.get(idx["upstox_instrument_key"])
        if q is None:
            continue
        last_price, prev_close = q["last_price"], q["prev_close"]
        chg_pct = round((last_price - prev_close) / prev_close * 100, 2) if prev_close else None
        _cache_index_rows(idx["index_name"], [(today, last_price)], {"source": "UPSTOX", **q})
        records.append({
            "index_name": idx["index_name"], "category": idx["category"],
            "ticker": idx["ticker"], "ok": True, "value": round(last_price, 2),
            "chg_pct": chg_pct, "stale": not q.get("fresh", False),
            "as_of": q.get("quote_time") or today.isoformat(),
            "source": "UPSTOX", "quote_time": q.get("quote_time"),
            "fetched_at": q.get("fetched_at"),
        })
        covered.add(idx["index_name"])
    return records, covered


def _fetch_index_value(idx: dict) -> dict:
    """One index's live value/chg% via yfinance, with a last-known-value
    fallback backed by india.index_value_history when yfinance returns
    nothing at all. Retries once on a "thin" response (len(h) == 1)
    before accepting it -- under concurrent load Yahoo doesn't reject
    requests, it silently returns fewer bars than asked for (confirmed:
    8 concurrent requests to this process alone stays ~4/53 failing;
    two independent 8-way batches racing at once, e.g. TickerStrip +
    this page both cold-starting, pushed that to 42/53, almost all via
    this exact thin-response pattern, not HTTP errors).

    Separately -- and this is the common case, not the rare one --
    Yahoo often has a real data-completeness gap for the thinner-
    followed sector/thematic tickers even with no concurrency involved:
    confirmed directly that on a plain solo call, flagship tickers
    (^NSEI, ^NSEBANK, ^CNXIT) return a full 5-day window while tickers
    like ^CNXMETAL/^CNXFMCG return only today's single bar. A 1-row
    response still gets cached and, if an earlier date is already on
    file for this index, chg% is computed against OUR OWN history
    instead of requiring yfinance to hand back a pair in one call.

    A real 404/delisted ticker (0 rows, every attempt) falls back to
    the most recent cached value at any age, marked stale -- but only
    if one was ever successfully captured. Three tickers confirmed
    dead this session (Healthcare/Oil & Gas/Midsmallcap400 MQ100) have
    never returned data at all, so they stay ok:False; a cache can't
    produce a value that was never fetched even once."""
    import yfinance as yf
    rec = {"index_name": idx["index_name"], "category": idx["category"],
           "ticker": idx["ticker"], "ok": False, "value": None, "chg_pct": None,
           "stale": True, "as_of": None, "source": "YAHOO_DELAYED"}
    if not idx["ticker"]:
        return rec

    for attempt in range(2):
        try:
            h = yf.Ticker(idx["ticker"]).history(period="5d")["Close"].dropna()
        except Exception:
            if attempt == 0:
                time.sleep(1)
                continue
            h = None

        if h is not None and len(h) >= 2:
            _cache_index_rows(idx["index_name"], [(ts.date(), float(v)) for ts, v in h.items()])
            last, prev = float(h.iloc[-1]), float(h.iloc[-2])
            rec["ok"] = True
            rec["value"] = round(last, 2)
            rec["chg_pct"] = round((last - prev) / prev * 100, 2) if prev else None
            rec["as_of"] = h.index[-1].date().isoformat()
            return rec

        if h is not None and len(h) == 1:
            if attempt == 0:
                time.sleep(1)
                continue
            today_date = h.index[-1].date()
            today_value = float(h.iloc[-1])
            _cache_index_rows(idx["index_name"], [(today_date, today_value)])
            rec["ok"] = True
            rec["value"] = round(today_value, 2)
            rec["as_of"] = today_date.isoformat()
            prior = _last_cached_value(idx["index_name"], before=today_date)
            if prior is not None:
                _, prior_value = prior
                rec["chg_pct"] = round((today_value - prior_value) / prior_value * 100, 2) if prior_value else None
            return rec

        # 0 rows, or the exception branch was hit on both attempts --
        # genuinely nothing this call, no point retrying either case.
        break

    fallback = _last_cached_value(idx["index_name"])
    if fallback is not None:
        fb_date, fb_value = fallback
        rec["ok"] = True
        rec["value"] = round(fb_value, 2)
        rec["stale"] = True
        rec["as_of"] = fb_date.isoformat()
    return rec


_HEAT_DOT_CAP = 30  # fixed dot count per tile regardless of index size --
# decided over true 1:1 (unworkable at tile scale: Nifty Total Market has
# 750 constituents) and over a size threshold that hides the strip
# entirely for large indices. Sampled proportionally, not truncated, so
# a big index's strip still reflects its overall green/amber/red mix.


def _get_breadth_and_heat() -> dict[str, dict]:
    """index_name -> {"advancing_pct", "heat_dots"} for every index,
    from india.symbol_heat (see run_symbol_heat_computation) joined
    against india.index_constituents membership. One bulk query, not
    per-index -- same pattern as get_index_constituents()'s sector_map.
    advancing_pct uses chg_pct's own sign (today's price move) -- a
    different signal from heat_dots' OBV/RSI color, not the same data
    read twice."""
    source_date, _ = latest_completed_market_date()
    with engine.connect() as con:
        rows = con.execute(text(
            "SELECT ic.index_name, sh.symbol, sh.chg_pct, sh.heat "
            "FROM india.index_constituents ic "
            "JOIN india.symbol_heat sh ON sh.symbol = ic.symbol WHERE sh.date=:source_date"
        ), {"source_date": source_date}).fetchall()

    by_index: dict[str, list] = {}
    for index_name, symbol, chg_pct, heat in rows:
        by_index.setdefault(index_name, []).append((symbol, chg_pct, heat))

    result: dict[str, dict] = {}
    for index_name, members in by_index.items():
        members.sort(key=lambda m: m[0])  # stable order before sampling
        n = len(members)
        advancing = sum(1 for _, chg_pct, _ in members if chg_pct is not None and chg_pct > 0)
        advancing_pct = round(advancing / n * 100, 1) if n else None

        if n <= _HEAT_DOT_CAP:
            sampled = members
        else:
            step = n / _HEAT_DOT_CAP
            sampled = [members[int(i * step)] for i in range(_HEAT_DOT_CAP)]

        result[index_name] = {
            "advancing_pct": advancing_pct,
            "advancing_count": advancing,
            "constituent_count": n,
            "heat_dots": [heat for _, _, heat in sampled],
        }
    return result


def get_live_index_values() -> list[dict]:
    """Index name -> timestamped quote/chg%, cached thirty seconds. Upstox is the
    primary source (one batched live-quote call, see
    _fetch_upstox_indices) when connected and an index has a mapped
    upstox_instrument_key -- covers 52/53 indices, including three
    that are permanently 404 on yfinance. Anything Upstox doesn't
    cover (not connected, no mapped key, or that instrument missing
    from the batch response) falls through unchanged to the existing
    per-index yfinance path below.

    Concurrent cache-cold callers (TickerStrip in the global header +
    this page's tile grid both fetch on mount) are coalesced onto one
    fetch via the lock + a re-check after acquiring it -- without
    this, two callers racing a cold cache each fire their own 8-way
    yfinance batch, doubling concurrent load to 16 and triggering the
    thin-response degradation described in _fetch_index_value below."""
    now = time.time()
    cached = _INDEX_VALUE_CACHE
    if cached["data"] is not None and (now - cached["time"]) < _INDEX_VALUE_TTL_SEC:
        return cached["data"]

    with _INDEX_VALUE_LOCK:
        now = time.time()
        cached = _INDEX_VALUE_CACHE
        if cached["data"] is not None and (now - cached["time"]) < _INDEX_VALUE_TTL_SEC:
            return cached["data"]

        indices = _get_all_indices_meta()

        upstox_results, covered = _fetch_upstox_indices(indices)
        remaining = [idx for idx in indices if idx["index_name"] not in covered]

        with ThreadPoolExecutor(max_workers=8) as ex:
            yfinance_results = list(ex.map(_fetch_index_value, remaining))

        breadth_and_heat = _get_breadth_and_heat()
        results = upstox_results + yfinance_results
        for rec in results:
            extra = breadth_and_heat.get(rec["index_name"])
            rec["advancing_pct"] = extra["advancing_pct"] if extra else None
            rec["advancing_count"] = extra["advancing_count"] if extra else None
            rec["constituent_count"] = extra["constituent_count"] if extra else None
            rec["heat_dots"] = extra["heat_dots"] if extra else None
            source_date, _ = latest_completed_market_date()
            rec["breadth_as_of"] = str(source_date) if extra else None
            rec["breadth_source"] = "COMPLETED_DAILY_STOCKS"

        _INDEX_VALUE_CACHE["data"] = results
        _INDEX_VALUE_CACHE["time"] = now
        return results


def get_index_overview(index_name: str) -> dict | None:
    """One index's live value/chg% -- thin filter over the same cached
    get_live_index_values() the tile grid already uses (15-min TTL), not
    a second fetch path. Trend Analyzer's header (Part of the Index-scope
    build, 2026-08-22) is the caller. Returns the raw per-index record
    shape (value/chg_pct/category/...) rather than reshaping into Stock
    Profile overview's price.{close,prev_close,change_pct} nesting -- the
    two instrument types don't share the same available fields (no
    prev_close here), so the frontend adapts per market instead of this
    function faking a match."""
    for rec in get_live_index_values():
        if rec["index_name"] == index_name:
            return rec
    return None


def _percentage(part: int, whole: int) -> float | None:
    return round(part / whole * 100, 1) if whole else None


def _relative_move_label(relative_move_pct: float | None) -> str:
    if relative_move_pct is None:
        return "Relative move unavailable"
    if relative_move_pct >= 0.35:
        return "Leading Nifty today"
    if relative_move_pct <= -0.35:
        return "Lagging Nifty today"
    return "In line with Nifty today"


def aligned_live_quotes(sector: dict, benchmark: dict) -> bool:
    """Only compare provider-verified fresh quotes within one minute."""
    left = quote_timestamp(sector.get("quote_time"))
    right = quote_timestamp(benchmark.get("quote_time"))
    now = datetime.now(timezone.utc)
    return bool(
        sector.get("source") == benchmark.get("source") == "UPSTOX"
        and not sector.get("stale", True) and not benchmark.get("stale", True)
        and left and right and abs((left - right).total_seconds()) <= 60
        and -5 <= (now - left).total_seconds() <= 120
        and -5 <= (now - right).total_seconds() <= 120
    )


def _sector_rotation_labels(
    *,
    coverage_count: int,
    above_sma50_count: int,
    obv_rising_count: int,
    high_delivery_count: int,
    positive_count: int,
    relative_move_pct: float | None,
) -> tuple[str, str, str, str, str, str]:
    """Return evidence labels, never a hidden numeric ranking."""
    if coverage_count < 3:
        limited = "Wait for more constituent data before treating this sector as a rotation candidate."
        return "Data coverage limited", limited, "Data coverage limited", limited, "Under review", limited

    above_pct = above_sma50_count / coverage_count
    obv_pct = obv_rising_count / coverage_count
    positive_pct = positive_count / coverage_count
    delivery_pct = high_delivery_count / coverage_count

    if above_pct >= 0.60 and positive_pct >= 0.55:
        participation = "Broad strength"
        participation_detail = "Most available constituents are above their 50-day average and participating today."
    elif above_pct >= 0.45 or positive_pct >= 0.55:
        participation = "Improving breadth"
        participation_detail = "Participation is mixed, but enough constituents are improving to keep the sector on radar."
    elif above_pct <= 0.35 and positive_pct <= 0.40:
        participation = "Weak breadth"
        participation_detail = "Only a minority of available constituents are above their 50-day average or positive today."
    else:
        participation = "Mixed breadth"
        participation_detail = "Constituent participation is split; confirm the sector structure before acting."

    if obv_pct >= 0.55 and delivery_pct >= 0.15:
        flow = "Accumulation evidence"
        flow_detail = "A majority has rising OBV and some constituents show above-normal delivery participation."
    elif obv_pct <= 0.35:
        flow = "Distribution risk"
        flow_detail = "Rising-OBV participation is limited across the available constituents."
    else:
        flow = "Mixed flow"
        flow_detail = "OBV and delivery evidence is not aligned across enough constituents yet."

    if participation == "Broad strength" and flow == "Accumulation evidence" and (relative_move_pct or 0) >= 0:
        state = "Participation strengthening"
        state_detail = "Breadth, flow evidence and today’s relative move are aligned; inspect Monthly and Weekly zones next."
    elif flow == "Accumulation evidence" and participation != "Weak breadth":
        state = "Accumulation watch"
        state_detail = "Flow evidence is constructive, but price breadth still needs confirmation from the sector chart."
    elif participation == "Weak breadth" or flow == "Distribution risk":
        state = "Participation weakening"
        state_detail = "Breadth or flow is weak; use the drill-down to check whether a major support reaction is developing."
    else:
        state = "Under review"
        state_detail = "Evidence is mixed. The sector chart and its constituent groups decide the next review, not a single label."

    return participation, participation_detail, flow, flow_detail, state, state_detail


def get_sector_rotation_radar() -> dict:
    """Sector-first daily participation radar for the Indices page.

    Relative movement is explicitly a *today* comparison with Nifty 50.
    Monthly/Weekly technical context is loaded only when a sector is opened.
    """
    now = time.time()
    cached = _SECTOR_ROTATION_CACHE
    if cached["data"] is not None and (now - cached["time"]) < _SECTOR_ROTATION_TTL_SEC:
        return cached["data"]

    with _SECTOR_ROTATION_LOCK:
        now = time.time()
        cached = _SECTOR_ROTATION_CACHE
        if cached["data"] is not None and (now - cached["time"]) < _SECTOR_ROTATION_TTL_SEC:
            return cached["data"]

        live_by_name = {row["index_name"]: row for row in get_live_index_values()}
        benchmark = live_by_name.get("Nifty 50", {})
        benchmark_change = benchmark.get("chg_pct")
        source_date, _ = latest_completed_market_date()
        sector_meta = [row for row in _get_all_indices_meta() if row.get("category") == "Sector"]
        sector_names = [row["index_name"] for row in sector_meta]
        sector_symbols: dict[str, list[str]] = {name: [] for name in sector_names}
        with engine.connect() as con:
            membership_rows = con.execute(
                text("SELECT index_name, symbol FROM india.index_constituents WHERE index_name = ANY(:names)"),
                {"names": sector_names},
            ).fetchall()
            for index_name, symbol in membership_rows:
                sector_symbols[index_name].append(symbol)

            # One bulk pass over recent confirmed candles supplies every
            # radar-only input (50D SMA, OBV slope, delivery state and daily
            # change). The previous per-index table function is intentionally
            # not called here: doing that 17 times would repeat hundreds of
            # small SQL queries while the page is only trying to draw cards.
            all_symbols = sorted({symbol for symbols in sector_symbols.values() for symbol in symbols})
            raw_rows = con.execute(
                text("""
                    SELECT symbol, date, close, high, low, volume, deliv_pct, deliv_qty, series
                    FROM (
                        SELECT symbol, date, close, high, low, volume, deliv_pct, deliv_qty, series,
                               ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC) AS row_number
                        FROM india.prices
                        WHERE symbol = ANY(:symbols)
                    ) recent
                    WHERE row_number <= 60
                    ORDER BY symbol, date DESC
                """),
                {"symbols": all_symbols},
            ).fetchall() if all_symbols else []

        prices_by_symbol: dict[str, list[tuple]] = {}
        for symbol, date, close, high, low, volume, deliv_pct, deliv_qty, series in raw_rows:
            prices_by_symbol.setdefault(symbol, []).append((date, close, high, low, volume, deliv_pct, deliv_qty, series))
        snapshots_by_symbol = {
            symbol: snapshot
            for symbol, rows in prices_by_symbol.items()
            if rows and rows[0][0] == source_date and (snapshot := compute_symbol_snapshot(rows)) is not None
        }
        sectors: list[dict] = []

        for meta in sector_meta:
            index_name = meta["index_name"]
            symbols = sector_symbols[index_name]
            stocks = [{"symbol": symbol, **snapshot} for symbol in symbols if (snapshot := snapshots_by_symbol.get(symbol))]
            coverage = len(stocks)
            above_sma50 = sum(1 for stock in stocks if (stock.get("sma50_pct") or 0) >= 0)
            obv_rising = sum(1 for stock in stocks if stock.get("obv_trend") == "Rising")
            high_delivery = sum(1 for stock in stocks if stock.get("deliv_state") == "high")
            bullish_divergence = sum(1 for stock in stocks if stock.get("divergence") == "BULLISH")
            positive = sum(1 for stock in stocks if (stock.get("chg_pct") or 0) > 0)
            live = live_by_name.get(index_name, {})
            change_pct = live.get("chg_pct")
            relative_move = (
                round(float(change_pct) - float(benchmark_change), 2)
                if change_pct is not None and benchmark_change is not None and aligned_live_quotes(live, benchmark)
                else None
            )
            participation, participation_detail, flow, flow_detail, state, state_detail = _sector_rotation_labels(
                coverage_count=coverage,
                above_sma50_count=above_sma50,
                obv_rising_count=obv_rising,
                high_delivery_count=high_delivery,
                positive_count=positive,
                relative_move_pct=relative_move,
            )
            leaders = [
                {
                    "symbol": stock["symbol"],
                    "chg_pct": stock.get("chg_pct"),
                    "obv_trend": stock.get("obv_trend"),
                    "delivery_state": stock.get("deliv_state"),
                }
                for stock in sorted(stocks, key=lambda stock: stock.get("chg_pct") or -float("inf"), reverse=True)[:3]
            ]
            sectors.append({
                "index_name": index_name,
                "value": live.get("value"),
                "change_pct": change_pct,
                "relative_move_pct": relative_move,
                "relative_move_label": _relative_move_label(relative_move),
                "live_comparison_ready": aligned_live_quotes(live, benchmark),
                "quote_as_of": live.get("quote_time"),
                "participation_as_of": str(source_date),
                "participation_source": "COMPLETED_DAILY_STOCKS",
                "constituent_count": len(symbols),
                "coverage_count": coverage,
                "participation": {
                    "label": participation,
                    "detail": participation_detail,
                    "above_sma50_count": above_sma50,
                    "above_sma50_pct": _percentage(above_sma50, coverage),
                    "positive_count": positive,
                },
                "flow_evidence": {
                    "label": flow,
                    "detail": flow_detail,
                    "obv_rising_count": obv_rising,
                    "high_delivery_count": high_delivery,
                    "bullish_divergence_count": bullish_divergence,
                },
                "rotation_state": state,
                "rotation_detail": state_detail,
                "leaders": leaders,
            })

        sectors.sort(key=lambda row: (row["relative_move_pct"] is None, -(row["relative_move_pct"] or 0)))
        result = {
            "as_of": datetime.now().isoformat(),
            "benchmark": {"index_name": "Nifty 50", "change_pct": benchmark_change},
            "sectors": sectors,
        }
        _SECTOR_ROTATION_CACHE["data"] = result
        _SECTOR_ROTATION_CACHE["time"] = now
        return result


def compute_symbol_snapshot(price_rows: list) -> dict | None:
    """Per-symbol chg%/delivery/OBV/divergence/RSI/SMA50/52W snapshot,
    extracted out of get_index_constituents()'s per-symbol loop so the
    universe-wide symbol-heat batch (compute_symbol_heat.py) can reuse
    the exact same Wilder RSI / OBV logic instead of a second
    implementation -- same "don't build new indicators" spirit as
    everything else on this page. `price_rows` is the raw
    `SELECT date, close, high, low, volume, deliv_pct, deliv_qty, series FROM india.prices
    WHERE symbol=:s ORDER BY date DESC LIMIT 260` result for one symbol.
    None if there's not even 2 rows to compute a chg% from."""
    if len(price_rows) < 2:
        return None

    ltp = float(price_rows[0][1])
    prev = float(price_rows[1][1])
    chg_pct = round((ltp - prev) / prev * 100, 2) if prev else None
    today_deliv = float(price_rows[0][5]) if price_rows[0][5] is not None else None
    target = price_rows[0][0]
    prior_dates = regular_delivery_dates(target)
    by_date = {row[0]: DeliveryObservation(*row[4:8]) for row in price_rows}
    metrics = regular_delivery_metrics(
        DeliveryObservation(*price_rows[0][4:8]),
        (by_date.get(day) for day in prior_dates),
    )
    weighted_delivery = metrics["weighted_delivery_20"]

    recent21 = price_rows[:21]
    deliv_avg = float(weighted_delivery) if weighted_delivery is not None else None
    prior_slots = [by_date.get(day) for day in prior_dates[-20:]]
    deliv_vals = [float(row.deliv_pct) for row in prior_slots if row is not None and row.deliv_pct is not None]
    deliv_state = "-"
    if metrics["delivery_regime"] == "T2T":
        deliv_state = "t2t"
    elif not metrics["regime_comparable"]:
        deliv_state = "pending"
    elif today_deliv is not None and deliv_avg is not None and len(deliv_vals) == 20:
        weights = [float(row.volume) for row in prior_slots]
        std_d = (sum(weight*(value-deliv_avg)**2 for weight,value in zip(weights,deliv_vals))/sum(weights))**0.5
        deliv_state = "mid" if std_d <= 0 else "high" if today_deliv >= deliv_avg+std_d else "low" if today_deliv <= deliv_avg-std_d else "mid"

    # OBV trend over the recent-21-day window (oldest -> newest).
    # Canonical obv() seeds index 0 at 0 and the loop this replaced only
    # ever appended from i=1 onward (no day-0 entry) -- obv_full.iloc[1:]
    # reproduces that exact indexing, verified equivalent.
    seq = list(reversed(recent21))
    seq_df = pd.DataFrame({
        "close": [float(r[1]) for r in seq],
        "volume": [float(r[4] or 0) for r in seq],
    })
    obv_series = _obv(seq_df).iloc[1:].tolist()
    obv_slope = _slope(obv_series)
    obv_trend = "-"
    if obv_slope is not None:
        obv_trend = "Rising" if obv_slope > 0 else "Falling"

    # Divergence: whole-window price-slope vs OBV-slope disagreement --
    # ported from the old dashboard's _ai_stock_table() (price
    # flat/falling while OBV rises = hidden accumulation, and vice
    # versa). Deliberately NOT OBVDivergenceDetector (smart_engine/
    # analyzers.py) -- that's a pivot swing-high/low check needing >=35
    # bars; this only fetches 21, and it answers a different question
    # anyway. Output vocabulary normalized to match
    # StaircaseAlertRow.obv_divergence's NONE/BULLISH/BEARISH convention
    # even though the computation differs.
    price_slope = _slope([float(r[1]) for r in seq])
    divergence = "NONE"
    if price_slope is not None and obv_slope is not None:
        if price_slope <= 0 and obv_slope > 0:
            divergence = "BULLISH"
        elif price_slope > 0 and obv_slope < 0:
            divergence = "BEARISH"

    # RSI/SMA50/52W all use the full LIMIT-260 window (oldest -> newest),
    # unlike the OBV/divergence block above which stays on recent21 on
    # purpose (see comment there).
    full_seq = list(reversed(price_rows))
    close_series = pd.Series([float(r[1]) for r in full_seq])
    rsi_val = _wilder_rsi(close_series, 14).iloc[-1]
    rsi = round(float(rsi_val), 1) if pd.notna(rsi_val) else None

    sma_50 = None
    if len(close_series) >= 50:
        sma_val = close_series.rolling(50).mean().iloc[-1]
        if pd.notna(sma_val) and sma_val > 0:
            sma_50 = float(sma_val)
    sma50_pct = round((ltp - sma_50) / sma_50 * 100, 2) if sma_50 else None

    # KNOWN ISSUE (deferred, not urgent as of 2026-08-20): india.prices
    # isn't split-adjusted, so a stock that split within this ~260-day
    # window shows a raw pre-split high/low far outside where it
    # actually trades (confirmed on real data, e.g. KOTAKBANK). The
    # frontend's range-bar marker clamps to the track so it doesn't
    # visually overflow, but the printed low/high labels themselves are
    # still wrong for split-affected names. Fixing this properly needs
    # split-adjustment across india.prices generally, not a local patch
    # here -- out of scope until that's tackled.
    highs = [float(r[2]) for r in price_rows if r[2] is not None]
    lows = [float(r[3]) for r in price_rows if r[3] is not None]
    high_52w = max(highs) if highs else None
    low_52w = min(lows) if lows else None

    return {
        "ltp": ltp, "chg_pct": chg_pct,
        "rsi": rsi, "sma50_pct": sma50_pct,
        "high_52w": high_52w, "low_52w": low_52w,
        "deliv_pct": today_deliv,
        "deliv_avg_20d": round(float(weighted_delivery), 2) if weighted_delivery is not None else None,
        "deliv_state": deliv_state, "obv_trend": obv_trend, "divergence": divergence,
    }


def _classify_heat(obv_trend: str, rsi: float | None) -> str:
    """Independent per-stock derived color (green/amber/red) for the
    tile grid's heat-dot strip -- not a cross-panel composite score
    (same category as the existing divergence badge / delivery-state
    dot), just two of a stock's own signals combined into one glance-
    able state. OBV Rising/Falling is +-1, RSI oversold(<30)/
    overbought(>70) is +-1; sum positive -> green, negative -> red,
    zero -> amber."""
    score = 0
    if obv_trend == "Rising":
        score += 1
    elif obv_trend == "Falling":
        score -= 1
    if rsi is not None:
        if rsi < 30:
            score += 1
        elif rsi > 70:
            score -= 1
    if score > 0:
        return "green"
    if score < 0:
        return "red"
    return "amber"


def run_symbol_heat_computation() -> dict:
    """Universe-wide batch: OBV+RSI-derived heat state for every symbol
    across all 53 indices' constituent lists -- 764 distinct symbols
    (checked directly), not the full ~3,349-symbol universe, since
    index membership overlaps heavily (Nifty 50/100/200/500 share most
    of theirs). Feeds india.symbol_heat, read by get_live_index_values()
    to build each tile's breadth bar + heat-dot strip. Reuses
    compute_symbol_snapshot() -- same Wilder RSI / OBV logic as the
    drill-down table, not a second implementation. Same skip-and-log
    resilience as run_pattern_alert_detection()/
    run_staircase_alert_detection() -- one symbol failing doesn't abort
    the batch."""
    with engine.connect() as con:
        symbols = [r[0] for r in con.execute(
            text("SELECT DISTINCT symbol FROM india.index_constituents")).fetchall()]

    ok, skipped, failed = 0, 0, 0
    t0 = time.time()

    for sym in symbols:
        try:
            with engine.connect() as con:
                price_rows = con.execute(
                    text("SELECT date, close, high, low, volume, deliv_pct, deliv_qty, series FROM india.prices "
                         "WHERE symbol=:s ORDER BY date DESC LIMIT 260"),
                    {"s": sym}).fetchall()
            snapshot = compute_symbol_snapshot(price_rows)
            if snapshot is None:
                skipped += 1
                continue

            heat = _classify_heat(snapshot["obv_trend"], snapshot["rsi"])
            stmt = pg_insert(SymbolHeat).values(
                symbol=sym, date=price_rows[0][0], chg_pct=snapshot["chg_pct"], heat=heat
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["symbol"],
                set_={"date": stmt.excluded.date, "chg_pct": stmt.excluded.chg_pct, "heat": stmt.excluded.heat},
            )
            with engine.begin() as con:
                con.execute(stmt)
            ok += 1
        except Exception:
            logger.exception("symbol heat computation failed for %s", sym)
            failed += 1

    elapsed = round(time.time() - t0, 1)
    summary = {"total": len(symbols), "ok": ok, "skipped": skipped, "failed": failed, "elapsed_sec": elapsed}
    logger.info("symbol heat computation complete: %s", summary)
    return summary


def get_index_constituents(index_name: str) -> dict:
    """Per-stock table: LTP, chg%, delivery + state, OBV trend,
    seasonality. Mirrors tabs/all_index.py::_ai_stock_table. Cached 5 min
    per index."""
    now = time.time()
    cached = _STOCK_TABLE_CACHE.get(index_name)
    if cached and (now - cached["time"]) < _STOCK_TABLE_TTL_SEC:
        return cached["data"]

    with engine.connect() as con:
        meta = con.execute(
            text("SELECT category, ticker FROM india.indices WHERE index_name=:n"),
            {"n": index_name}).mappings().first()
        if meta is None:
            return {"error": f"Unknown index: {index_name}"}

        symbols = [r[0] for r in con.execute(
            text("SELECT symbol FROM india.index_constituents WHERE index_name=:n ORDER BY symbol"),
            {"n": index_name}).fetchall()]

        # Bulk load, not per-symbol -- same pattern sector_heatmap.py already
        # uses for this table. "Unknown" is a real existing value in the
        # data (~24% of symbols aren't covered), not a new case to invent.
        sector_map = {
            r[0]: (r[1], r[2]) for r in con.execute(
                text("SELECT symbol, sector, industry FROM india.sectors")).fetchall()
        }

        cur_month = datetime.now().month
        rows = []
        for sym in symbols:
            # LIMIT 260: enough for 52-week high/low (needs >=252 trading
            # days) and a converged Wilder RSI -- see compute_symbol_snapshot's
            # own docstring for why 260 rather than unbounded history.
            price_rows = con.execute(
                text("SELECT date, close, high, low, volume, deliv_pct, deliv_qty, series FROM india.prices "
                     "WHERE symbol=:s ORDER BY date DESC LIMIT 260"),
                {"s": sym}).fetchall()
            snapshot = compute_symbol_snapshot(price_rows)
            if snapshot is None:
                continue

            sector, industry = sector_map.get(sym, (None, None))

            sea_rows = con.execute(
                text("SELECT ret_pct FROM india.monthly_returns WHERE symbol=:s AND month=:m "
                     "AND (year, month) < (EXTRACT(YEAR FROM CURRENT_DATE)::integer, EXTRACT(MONTH FROM CURRENT_DATE)::integer)"),
                {"s": sym, "m": cur_month}).fetchall()
            sea_vals = [float(r[0]) for r in sea_rows if r[0] is not None]
            seas_ret = round(sum(sea_vals) / len(sea_vals), 2) if sea_vals else None
            seas_win = round(sum(1 for v in sea_vals if v > 0) / len(sea_vals) * 100, 1) if sea_vals else None

            rows.append({
                "symbol": sym, "sector": sector, "industry": industry,
                "seasonality_return": seas_ret, "seasonality_win_rate": seas_win,
                "seasonality_years": len(sea_vals),
                **snapshot,
            })

    rows.sort(key=lambda r: (r["chg_pct"] is None, -(r["chg_pct"] or 0)))
    result = {
        "index_name": index_name,
        "category": meta["category"],
        "ticker": meta["ticker"],
        "constituent_count": len(symbols),
        "stocks": rows,
        # The daily pipeline creates this once from canonical stock data.
        # Read it here rather than deriving another index summary in the UI.
        "participation": get_index_participation_snapshot(index_name),
    }

    _STOCK_TABLE_CACHE[index_name] = {"data": result, "time": now}
    return result
