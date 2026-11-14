"""Shared NSE cash-stock universe for technical screens and their data jobs."""
import re

from sqlalchemy import select

from app.db.models.index_constituents import IndexConstituent, IndexMeta
from app.db.models.nse_symbols import NseSymbol

# NSE shares and ETFs can have the same series. The equity ISIN distinguishes them.
STOCK_SERIES = ("EQ", "BE", "BZ", "SM", "ST", "SZ")
RIGHTS_SUFFIX = re.compile(r"-RE[0-9]*$")


def stock_universe_rows(db, target_date, index_name=None, *, eq_only=False):
    stocks = select(NseSymbol.symbol, NseSymbol.upstox_instrument_key).where(
        NseSymbol.series.in_(("EQ",) if eq_only else STOCK_SERIES),
        NseSymbol.listed.is_(None) | (NseSymbol.listed <= target_date),
        NseSymbol.retired_on.is_(None) | (NseSymbol.retired_on > target_date),
        NseSymbol.upstox_instrument_key.startswith("NSE_EQ|INE", autoescape=True)
        | (NseSymbol.upstox_instrument_key.is_(None) & NseSymbol.listed.is_not(None)),
    )
    if index_name:
        if db.get(IndexMeta, index_name) is None:
            raise ValueError("Unknown index universe")
        members = select(IndexConstituent.symbol).where(IndexConstituent.index_name == index_name)
        if db.scalar(members.limit(1)) is None:
            raise ValueError("Constituents are unavailable for this index; choose another universe")
        stocks = stocks.where(NseSymbol.symbol.in_(members))
    return [
        (symbol, key) for symbol, key in db.execute(stocks.order_by(NseSymbol.symbol))
        if key is not None or not RIGHTS_SUFFIX.search(symbol)
    ]
