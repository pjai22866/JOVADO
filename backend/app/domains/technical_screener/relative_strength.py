"""Rank NSE stocks and sectors over one common completed daily window."""
from collections import defaultdict
from math import ceil

from sqlalchemy import func, select

from app.db.models.index_constituents import IndexConstituent, IndexMeta
from app.db.models.index_value_history import IndexValueHistory
from app.db.models.prices import Price
from app.domains.research_v2.relative_strength import relative_return_pct
from app.domains.technical_screener.ohlc import reference_dates
from app.domains.technical_screener.sma import valid_close
from app.domains.technical_screener.universe import stock_universe_rows
from app.services.market_data_freshness import latest_completed_market_date

RS_WINDOW = 20
LEADER_PCT = 10
BENCHMARK = "Nifty 50"
OFFICIAL_SOURCE = "NIFTY_INDICES_OFFICIAL"
RS_CARDS = [
    {"id": "stock_leaders", "title": "Stock Leaders", "group": "Relative Strength",
     "description": "Positive 20-session RS vs Nifty 50 in the top 10% of evaluated NSE stocks."},
    {"id": "sector_leaders", "title": "Sector Leaders", "group": "Relative Strength",
     "description": "Sector indices ranked by 20-session relative strength vs Nifty 50."},
]


def _endpoints(history, dates):
    closes = [valid_close(history.get(day)) for day in dates]
    if not closes or None in closes:
        return None
    return closes[0], closes[-1]


def _relative(stock, benchmark):
    if stock is None or benchmark is None:
        return None
    return relative_return_pct(stock[0] / benchmark[0], stock[1] / benchmark[1])


def rank_relative_strength(symbols, sectors, memberships, stock_closes, index_closes, dates, unavailable_reason=None):
    benchmark = _endpoints(index_closes.get(BENCHMARK, {}), dates)
    sector_closes = {name: _endpoints(index_closes.get(name, {}), dates) for name in sectors}
    # Compare equal exchange periods even when some instruments have short or gapped histories.
    index_reason = unavailable_reason or "The 21 official Nifty 50 closes are incomplete."
    sectors_ranked = []
    for name, closes in sector_closes.items():
        strength = _relative(closes, benchmark)
        reason = (index_reason if benchmark is None else "The 21 official sector closes are incomplete.")
        sectors_ranked.append({"name": name, "rs_vs_nifty": strength, "reason": reason if strength is None else None})
    sectors_ranked.sort(key=lambda row: (row["rs_vs_nifty"] is None, -(row["rs_vs_nifty"] or 0), row["name"]))

    evaluated, missing = [], []
    for symbol in symbols:
        closes = _endpoints(stock_closes.get(symbol, {}), dates)
        strength = _relative(closes, benchmark)
        row = {
            "symbol": symbol,
            "rs_vs_nifty": strength,
            "sector_rs": {name: _relative(closes, sector_closes[name]) for name in memberships.get(symbol, [])},
            "rank": None,
            "status": "DATA_REQUIRED",
            "reason": None,
        }
        if strength is None:
            row["reason"] = index_reason if benchmark is None else "The 21 NSE stock closes are incomplete."
            missing.append(row)
        else:
            evaluated.append(row)

    evaluated.sort(key=lambda row: (-row["rs_vs_nifty"], row["symbol"]))
    cutoff = ceil(len(evaluated) * LEADER_PCT / 100)
    for rank, row in enumerate(evaluated, 1):
        row["rank"] = rank
        row["status"] = "MATCH" if rank <= cutoff and row["rs_vs_nifty"] > 0 else "NO_MATCH"
    return evaluated + missing, sectors_ranked


def screen_relative_strength(db, as_of=None):
    expected, reason = latest_completed_market_date(as_of)
    if expected and not reason:
        try:
            dates = [*reference_dates(expected, RS_WINDOW), expected]
        except ValueError as exc:
            dates, reason = [], str(exc)
    else:
        dates = []

    symbols = [symbol for symbol, _ in stock_universe_rows(db, expected)] if expected else []
    sector_names = list(db.scalars(select(IndexMeta.index_name).where(IndexMeta.category == "Sector").order_by(IndexMeta.index_name)))
    memberships = defaultdict(list)
    for symbol, name in db.execute(
        select(IndexConstituent.symbol, IndexConstituent.index_name)
        .join(IndexMeta, IndexConstituent.index_name == IndexMeta.index_name)
        .where(IndexMeta.category == "Sector")
        .order_by(IndexConstituent.index_name)
    ):
        memberships[symbol].append(name)

    index_closes = defaultdict(dict)
    stock_closes = defaultdict(dict)
    if dates:
        for name, day, close in db.execute(select(
            IndexValueHistory.index_name, IndexValueHistory.date, IndexValueHistory.value,
        ).where(
            IndexValueHistory.index_name.in_([BENCHMARK, *sector_names]),
            IndexValueHistory.date.in_(dates), IndexValueHistory.source == OFFICIAL_SOURCE,
        )):
            index_closes[name][day] = close
        for symbol, day, close in db.execute(
            select(Price.symbol, Price.date, Price.close)
            .where(Price.date.in_(dates), Price.symbol.in_(symbols))
        ).yield_per(5000):
            stock_closes[symbol][day] = close

    rows, sectors = rank_relative_strength(symbols, sector_names, memberships, stock_closes, index_closes, dates, reason)
    latest_benchmark = db.scalar(select(func.max(IndexValueHistory.date)).where(
        IndexValueHistory.index_name == BENCHMARK, IndexValueHistory.source == OFFICIAL_SOURCE,
        IndexValueHistory.date <= expected,
    )) if expected else None
    latest_stock = db.scalar(select(func.max(Price.date)).where(Price.date <= expected)) if expected else None
    evaluated = sum(row["rank"] is not None for row in rows)
    evaluated_sectors = sum(row["rs_vs_nifty"] is not None for row in sectors)
    return {
        "expected_date": expected,
        "as_of_date": expected if evaluated or evaluated_sectors else None,
        "start_date": dates[0] if dates else None,
        "latest_benchmark_date": latest_benchmark,
        "latest_stock_date": latest_stock,
        "reason": reason,
        "coverage": {"total": len(rows), "evaluated": evaluated, "needs_data": len(rows) - evaluated,
                     "matches": sum(row["status"] == "MATCH" for row in rows),
                     "sectors_evaluated": evaluated_sectors},
        "sectors": sectors,
        "rows": rows,
    }
