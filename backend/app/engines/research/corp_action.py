"""Corp Action sub-tab engine logic: Dividends/Splits (live yfinance,
TTL-cached — same profile as fundamentals.py: slow-changing, cheap
single-symbol call, no cross-symbol batch/historical need), Peers (pure
computation from already-migrated india.sectors + india.prices — NOT
india.bt_prices, confirmed stale as of investigation, last updated
~2026-06-04), and a merged Corporate Announcements + Industry News feed
sourced from NSE's public announcements API (official disclosures —
covers dividends/board-meetings/AGMs/M&A via NSE's own category
taxonomy, not a separate structured table) and Google News RSS
(company-scoped search, the media-coverage layer NSE's own filings never
include).

"Impact analysis" is observed price reaction before/after each item's
date via load_price_history() — never sentiment/keyword/LLM
classification, per the confirmed design. NSE and Google are never
semantically merged or deduplicated (genuinely different shapes:
structured filings vs. media headlines) — combined into one
chronologically-sorted, source-tagged feed with only mechanical dedup
(exact-duplicate links).
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import pandas as pd
import requests
import yfinance as yf
from sqlalchemy import bindparam, text

from app.db.base import engine
from app.engines.research.stock_profile import load_price_history

_CACHE: dict[str, dict] = {}
# 2h, longer than fundamentals.py's 30min — this is an EOD research tool,
# not live data, and Google News RSS's personal-use ToS makes conservative
# fetching the right default, not just an optimization.
_TTL_SECONDS = 7200

_BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}


def _cached(key: str, fetch_fn):
    cached = _CACHE.get(key)
    if cached and (datetime.now() - cached["time"]).total_seconds() < _TTL_SECONDS:
        return cached["data"]
    data = fetch_fn()
    _CACHE[key] = {"data": data, "time": datetime.now()}
    return data


# ---------------------------------------------------------------------------
# Dividends + Splits
# ---------------------------------------------------------------------------

def get_dividends_splits(symbol: str, lookback_years: int = 5) -> dict:
    def _fetch():
        result = {"dividends": [], "splits": []}
        try:
            tk = yf.Ticker(f"{symbol}.NS")
            actions = tk.actions
            if actions is None or len(actions) == 0:
                return result
            cutoff = pd.Timestamp.now(tz=actions.index.tz) - pd.DateOffset(years=lookback_years)
            actions = actions[actions.index >= cutoff]

            divs = actions[actions["Dividends"] > 0]
            result["dividends"] = sorted(
                (
                    {"date": idx.strftime("%Y-%m-%d"), "amount": round(float(v), 2)}
                    for idx, v in divs["Dividends"].items()
                ),
                key=lambda d: d["date"], reverse=True,
            )

            spl = actions[actions["Stock Splits"] != 0]
            result["splits"] = sorted(
                (
                    {"date": idx.strftime("%Y-%m-%d"), "ratio": float(v)}
                    for idx, v in spl["Stock Splits"].items()
                ),
                key=lambda d: d["date"], reverse=True,
            )
        except Exception:
            pass
        return result

    return _cached(f"divsplit:{symbol}", _fetch)


# ---------------------------------------------------------------------------
# Peers — pure computation, no external call.
# ---------------------------------------------------------------------------

_PERIODS = {"1W": 7, "1M": 30, "3M": 91, "6M": 182, "1Y": 365}


def _period_returns(symbol: str) -> dict:
    df = load_price_history(symbol)
    if len(df) < 5:
        return {}
    df = df.copy()
    df["DATE"] = pd.to_datetime(df["DATE"])
    last_price = float(df.iloc[-1]["close"])
    last_date = df.iloc[-1]["DATE"]

    out = {}
    for label, days in _PERIODS.items():
        target = last_date - pd.Timedelta(days=days)
        past = df[df["DATE"] <= target]
        if len(past) == 0:
            out[label] = None
            continue
        past_price = float(past.iloc[-1]["close"])
        out[label] = round((last_price - past_price) / past_price * 100, 2) if past_price else None

    ytd_start = pd.Timestamp(last_date.year, 1, 1)
    ytd_past = df[df["DATE"] >= ytd_start]
    out["YTD"] = (
        round((last_price - float(ytd_past.iloc[0]["close"])) / float(ytd_past.iloc[0]["close"]) * 100, 2)
        if len(ytd_past) > 0 and float(ytd_past.iloc[0]["close"]) else None
    )
    return out


def get_peers(symbol: str, top_n: int = 10) -> dict:
    with engine.connect() as con:
        own = con.execute(
            text("SELECT sector, industry FROM india.sectors WHERE symbol=:symbol"),
            {"symbol": symbol}).fetchone()

    if not own or not own.industry or own.industry == "Unknown":
        return {"sector": None, "industry": None, "peers": []}

    sector, industry = own.sector, own.industry

    with engine.connect() as con:
        peer_rows = con.execute(
            text("SELECT symbol FROM india.sectors WHERE industry=:industry AND symbol != :symbol"),
            {"industry": industry, "symbol": symbol}).fetchall()
    peer_symbols = [r.symbol for r in peer_rows]
    if not peer_symbols:
        return {"sector": sector, "industry": industry, "peers": []}

    with engine.connect() as con:
        latest_date = con.execute(text("SELECT MAX(date) FROM india.prices")).scalar()
        if latest_date is None:
            return {"sector": sector, "industry": industry, "peers": []}

        latest_stmt = text(
            "SELECT symbol, close FROM india.prices WHERE symbol IN :syms AND date=:latest_date"
        ).bindparams(bindparam("syms", expanding=True))
        latest_rows = con.execute(latest_stmt, {"syms": peer_symbols, "latest_date": latest_date}).fetchall()

        vol_stmt = text(
            "SELECT symbol, AVG(volume) AS avg_vol FROM ("
            "SELECT symbol, volume, ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC) AS rn "
            "FROM india.prices WHERE symbol IN :syms AND date <= :latest_date"
            ") ranked WHERE rn <= 20 GROUP BY symbol"
        ).bindparams(bindparam("syms", expanding=True))
        vol_rows = con.execute(vol_stmt, {"syms": peer_symbols, "latest_date": latest_date}).fetchall()

    vol_map = {r.symbol: float(r.avg_vol) for r in vol_rows if r.avg_vol is not None}
    ranked = sorted(latest_rows, key=lambda r: vol_map.get(r.symbol, 0), reverse=True)[:top_n]

    peers_out = []
    for r in ranked:
        returns = _period_returns(r.symbol)
        peers_out.append({
            "symbol": r.symbol,
            "close": float(r.close) if r.close is not None else None,
            "avg_volume_20d": int(vol_map.get(r.symbol, 0)),
            "return_1m": returns.get("1M"),
            "return_3m": returns.get("3M"),
            "return_1y": returns.get("1Y"),
        })

    return {"sector": sector, "industry": industry, "data_as_of": latest_date.isoformat(), "peers": peers_out}


# ---------------------------------------------------------------------------
# NSE Corporate Announcements — official disclosures. Same session-warmup
# pattern already proven in fo_data.py/fetch_data.py.
# ---------------------------------------------------------------------------

def _nse_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(_BROWSER_HEADERS)
    try:
        s.get("https://www.nseindia.com", timeout=15)
    except Exception:
        pass
    return s


def _fetch_nse_announcements(symbol: str, days_back: int) -> list[dict]:
    try:
        s = _nse_session()
        to_date = datetime.now()
        from_date = to_date - timedelta(days=days_back)
        url = (
            "https://www.nseindia.com/api/corporate-announcements"
            f"?index=equities&symbol={quote(symbol)}"
            f"&from_date={from_date.strftime('%d-%m-%Y')}"
            f"&to_date={to_date.strftime('%d-%m-%Y')}"
        )
        r = s.get(url, timeout=20)
        if r.status_code != 200:
            return []
        out = []
        for item in r.json():
            an_dt = item.get("an_dt")
            if not an_dt:
                continue
            try:
                dt = datetime.strptime(an_dt, "%d-%b-%Y %H:%M:%S")
            except ValueError:
                continue
            out.append({
                "source": "NSE",
                "date": dt.strftime("%Y-%m-%d"),
                "datetime": dt.isoformat(),
                "category": item.get("desc"),
                "summary": item.get("attchmntText") or item.get("desc") or "",
                "link": item.get("attchmntFile"),
            })
        return out
    except Exception:
        return []


def _cached_nse_announcements(symbol: str, days_back: int) -> list[dict]:
    return _cached(f"nse:{symbol}:{days_back}", lambda: _fetch_nse_announcements(symbol, days_back))


# ---------------------------------------------------------------------------
# Google News RSS — company-scoped search, the media-coverage layer NSE's
# own filings never include. Personal-use ToS confirmed acceptable.
# ---------------------------------------------------------------------------

def _company_name(symbol: str) -> str:
    """Full company name for the Google News query — the raw ticker is
    ambiguous for several NSE symbols (IOC collides with the Olympic
    Committee, ITC/SAIL/GAIL read as generic English words), so search by
    name, not symbol. Falls back to the symbol if unlisted/lookup fails."""
    def _fetch():
        try:
            with engine.connect() as con:
                row = con.execute(
                    text("SELECT name FROM india.nse_symbols WHERE symbol=:symbol"),
                    {"symbol": symbol}).fetchone()
            return row.name if row and row.name else symbol
        except Exception:
            return symbol

    return _cached(f"companyname:{symbol}", _fetch)


def _fetch_google_news(query: str, days_back: int, limit: int = 40) -> list[dict]:
    try:
        s = requests.Session()
        s.headers.update({"User-Agent": _BROWSER_HEADERS["User-Agent"]})
        url = (
            "https://news.google.com/rss/search"
            f"?q={quote(query)}+when:{days_back}d&hl=en-IN&gl=IN&ceid=IN:en"
        )
        r = s.get(url, timeout=15)
        if r.status_code != 200:
            return []
        root = ET.fromstring(r.content)
        out = []
        for item in root.findall(".//item")[:limit]:
            title = item.findtext("title") or ""
            link = item.findtext("link") or ""
            pub_date = item.findtext("pubDate") or ""
            source_el = item.find("source")
            source_name = source_el.text if source_el is not None else None
            try:
                dt = parsedate_to_datetime(pub_date)
            except (TypeError, ValueError):
                continue
            out.append({
                "source": "MEDIA",
                "date": dt.strftime("%Y-%m-%d"),
                "datetime": dt.isoformat(),
                "headline": title,
                "publisher": source_name,
                "link": link,
            })
        return out
    except Exception:
        return []


def _cached_google_news(query_symbol: str, days_back: int) -> list[dict]:
    company_name = _company_name(query_symbol)
    return _cached(f"googlenews:{query_symbol}:{days_back}", lambda: [
        item for item in _fetch_google_news(company_name, days_back)
        if headline_matches_company(item.get("headline", ""), company_name, query_symbol)
    ])


def headline_matches_company(headline: str, company_name: str, symbol: str) -> bool:
    """A search hit alone is not evidence that a headline concerns this company."""
    def tokens(text_value: str) -> list[str]:
        return re.findall(r"[a-z0-9]+", text_value.lower())
    headline_text = " " + " ".join(tokens(headline)) + " "
    core = [word for word in tokens(company_name) if word not in {"limited", "ltd", "the", "pvt", "private"}]
    if core == tokens(symbol) and len(symbol) < 4:
        return False
    if core and " " + " ".join(core) + " " in headline_text:
        return True
    # Short tickers such as ITC/IOC can be ambiguous in a news headline.
    return len(symbol) >= 4 and " " + symbol.lower() + " " in headline_text


# ---------------------------------------------------------------------------
# Price reaction ("impact analysis") — observed, not predicted.
# ---------------------------------------------------------------------------

def _price_reaction(df: pd.DataFrame, event_date: str) -> dict:
    if len(df) == 0:
        return {"before_close": None, "after_1d_pct": None, "after_5d_pct": None}

    d = df.copy()
    d["DATE"] = pd.to_datetime(d["DATE"])
    event_ts = pd.Timestamp(event_date)

    before = d[d["DATE"] <= event_ts]
    after = d[d["DATE"] > event_ts]
    if len(before) == 0:
        return {"before_close": None, "after_1d_pct": None, "after_5d_pct": None}

    before_close = float(before.iloc[-1]["close"])
    after_1d_pct = (
        round((float(after.iloc[0]["close"]) - before_close) / before_close * 100, 2)
        if len(after) >= 1 and before_close else None
    )
    after_5d_pct = (
        round((float(after.iloc[4]["close"]) - before_close) / before_close * 100, 2)
        if len(after) >= 5 and before_close else None
    )
    return {"before_close": round(before_close, 2), "after_1d_pct": after_1d_pct, "after_5d_pct": after_5d_pct}


def get_announcements_feed(symbol: str, days_back: int = 10) -> dict:
    nse_items = _cached_nse_announcements(symbol, days_back)
    google_items = _cached_google_news(symbol, days_back)

    seen_links: set[str] = set()
    merged = []
    for item in nse_items + google_items:
        link = item.get("link")
        if link and link in seen_links:
            continue
        if link:
            seen_links.add(link)
        merged.append(item)
    merged.sort(key=lambda x: x["datetime"], reverse=True)

    if not merged:
        return {"available": False, "items": []}

    # load_price_history() called once, reused for every item's before/
    # after lookup — not N+1 queries.
    df = load_price_history(symbol)
    enriched = [{**item, **_price_reaction(df, item["date"])} for item in merged]
    return {"available": True, "items": enriched}


def get_industry_news(symbol: str, days_back: int = 10, max_peers: int = 5) -> dict:
    peers_data = get_peers(symbol, top_n=max_peers)
    peer_symbols = [p["symbol"] for p in peers_data["peers"]]
    if not peer_symbols:
        return {"available": False, "industry": peers_data.get("industry"), "items": []}

    seen_links: set[str] = set()
    merged = []
    for peer_sym in peer_symbols:
        for item in _cached_google_news(peer_sym, days_back):
            link = item.get("link")
            if link and link in seen_links:
                continue
            if link:
                seen_links.add(link)
            merged.append({**item, "about_symbol": peer_sym})
    merged.sort(key=lambda x: x["datetime"], reverse=True)

    return {"available": len(merged) > 0, "industry": peers_data.get("industry"), "items": merged}
