"""Symbol search: prefix match against india.nse_symbols, powers the Stock
Profile page's live autocomplete. Same universe filter (series IN ('EQ',
'BE')) as the Streamlit project's ui_common.py::_get_all_nse_symbols()."""
from __future__ import annotations

from sqlalchemy import text

from app.db.base import engine


def search_symbols(prefix: str, limit: int = 15) -> list[dict]:
    prefix = prefix.strip().upper()
    if not prefix:
        return []
    with engine.connect() as con:
        rows = con.execute(
            text("SELECT symbol, name FROM india.nse_symbols "
                 "WHERE series IN ('EQ','BE') AND symbol LIKE :pattern "
                 "ORDER BY symbol LIMIT :limit"),
            {"pattern": f"{prefix}%", "limit": limit}).fetchall()
    return [{"symbol": r[0], "name": r[1]} for r in rows]


def search_indices(term: str, limit: int = 15) -> list[dict]:
    """Substring match, not prefix -- unlike stock tickers, index names
    are natural multi-word phrases ("Nifty Auto", "Nifty Bank") and
    someone typing "Auto" or "Bank" expects a hit, not just names
    starting with it. `symbol` here is the index_name itself -- every
    existing index route (quicklook-chart, constituents) already keys
    off that exact string, there's no separate ticker/display-name split
    the way stocks have. `name` carries the category (Broad/Sector/
    Thematic/Strategy/F&O) as the secondary label, same role
    india.nse_symbols' own `name` column plays for stocks."""
    term = term.strip()
    if not term:
        return []
    with engine.connect() as con:
        rows = con.execute(
            text("SELECT index_name, category FROM india.indices "
                 "WHERE index_name ILIKE :pattern "
                 "ORDER BY index_name LIMIT :limit"),
            {"pattern": f"%{term}%", "limit": limit}).fetchall()
    return [{"symbol": r[0], "name": r[1] or ""} for r in rows]
