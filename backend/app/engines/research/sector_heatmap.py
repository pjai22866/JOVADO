"""Sector Heatmap engine logic: sector performance summary + optional
Nifty-sector-index comparison. Ported from sectors.py::
compute_sector_performance / fetch_nifty_index_returns.

Adaptation: the original loaded the FULL `prices` table into pandas
(`SELECT * FROM prices ORDER BY symbol, DATE`) and did `.tail(days+1)`
per symbol group — fine against a local SQLite file, wasteful against
Postgres on every request (3.3M+ rows). Uses a window function to fetch
only the last `days+1` rows per symbol instead; same computation per
symbol, just fetched efficiently.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import text

from app.db.base import engine

NIFTY_SECTOR_INDICES = {
    "Technology": "^CNXIT",
    "Financial Services": "^CNXFIN",
    "Healthcare": "^CNXPHARMA",
    "Consumer Cyclical": "^CNXAUTO",
    "Consumer Defensive": "^CNXFMCG",
    "Energy": "^CNXENERGY",
    "Basic Materials": "^CNXMETAL",
    "Real Estate": "^CNXREALTY",
    "Utilities": "^CNXINFRA",
    "Industrials": "^CNXINFRA",
}


def _fetch_nifty_sector_returns(days: int) -> dict[str, float]:
    out = {}
    period = f"{max(days + 10, 30)}d"
    try:
        import yfinance as yf
    except ImportError:
        return out
    for sector, ticker in NIFTY_SECTOR_INDICES.items():
        try:
            h = yf.Ticker(ticker).history(period=period)
            if len(h) >= days:
                ret = (float(h["Close"].iloc[-1]) - float(h["Close"].iloc[-days - 1])) / float(h["Close"].iloc[-days - 1]) * 100
                out[sector] = round(ret, 2)
        except Exception:
            continue
    return out


def _confidence(n: int) -> str:
    if n >= 20:
        return "Strong"
    if n >= 10:
        return "Moderate"
    return "Weak"


def compute_sector_performance(days: int = 20, min_volume: int = 1_000_000,
                                min_stocks_per_sector: int = 5,
                                include_nifty_compare: bool = True) -> dict:
    with engine.connect() as con:
        sec_df = pd.read_sql(text("SELECT symbol, sector, industry FROM india.sectors"), con)
        if len(sec_df) == 0:
            return {"days": days, "min_volume": min_volume, "sectors": []}

        px = pd.read_sql(
            text("""
                SELECT symbol, date, close, volume FROM (
                    SELECT symbol, date, close, volume,
                           ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC) AS rn
                    FROM india.prices
                ) t
                WHERE rn <= :n
                ORDER BY symbol, date
            """),
            con, params={"n": days + 1})

    if len(px) == 0:
        return {"days": days, "min_volume": min_volume, "sectors": []}

    rows = []
    for sym, g in px.groupby("symbol"):
        g = g.sort_values("date")
        if len(g) < days:
            continue
        if float(g["volume"].astype(float).mean()) < min_volume:
            continue
        ret = (float(g["close"].iloc[-1]) - float(g["close"].iloc[0])) / float(g["close"].iloc[0]) * 100
        rows.append({"symbol": sym, "ret_pct": ret, "close": float(g["close"].iloc[-1])})

    perf = pd.DataFrame(rows)
    if len(perf) == 0:
        return {"days": days, "min_volume": min_volume, "sectors": []}

    merged = perf.merge(sec_df, on="symbol", how="inner")

    sec_summary = merged.groupby("sector").agg(
        avg_return=("ret_pct", "mean"),
        median_return=("ret_pct", "median"),
        stocks=("symbol", "count"),
        winners=("ret_pct", lambda x: int((x > 0).sum())),
        top_return=("ret_pct", "max"),
    ).round(2).reset_index()

    top_stock_map = (
        merged.sort_values("ret_pct", ascending=False)
        .groupby("sector").first()["symbol"]
    )
    sec_summary["top_stock"] = sec_summary["sector"].map(top_stock_map)
    sec_summary["win_rate_pct"] = (sec_summary["winners"] / sec_summary["stocks"] * 100).round(1)
    sec_summary = sec_summary[sec_summary["stocks"] >= min_stocks_per_sector].copy()
    sec_summary["confidence"] = sec_summary["stocks"].apply(_confidence)

    if include_nifty_compare:
        nifty_rets = _fetch_nifty_sector_returns(days)
        sec_summary["nifty_index_pct"] = sec_summary["sector"].map(nifty_rets)
        sec_summary["diff_vs_nifty"] = (sec_summary["avg_return"] - sec_summary["nifty_index_pct"]).round(2)
    else:
        sec_summary["nifty_index_pct"] = None
        sec_summary["diff_vs_nifty"] = None

    sec_summary = sec_summary.sort_values("avg_return", ascending=False)

    # NaN -> None: must happen on the Python records, not the DataFrame.
    # `.where(pd.notna(df), None)` looks right but doesn't work — pandas
    # silently coerces an assigned None back into NaN to preserve a
    # float64 column's dtype, so the DataFrame can never actually hold
    # None in a numeric column.
    records = sec_summary.to_dict("records")
    for r in records:
        for k, v in r.items():
            if isinstance(v, float) and v != v:  # NaN
                r[k] = None

    return {"days": days, "min_volume": min_volume, "sectors": records}
