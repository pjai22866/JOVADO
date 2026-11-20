"""Build a dated Morning Brief from the same evidence used on JOVADO."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from io import StringIO
from datetime import date, datetime, timezone

import httpx
from sqlalchemy import text

from app.domains.technical_screener.ohlc import reference_dates
from app.domains.technical_screener.relative_strength import screen_relative_strength
from app.domains.technical_screener.rsi import RSI_HISTORY_SESSIONS, evaluate_rsi
from app.domains.technical_screener.sma import evaluate_sma
from app.engines.data.upstox.auth import get_active_token
from app.engines.research.market_maps import get_market_map
from app.engines.research.nse_deals import get_official_nse_deals
from app.services.fno_restrictions import restrictions_snapshot
from app.services.home_market_sources import YAHOO_SPECS, _yahoo, normalise_upstox
from app.services.home_overview import read_overview
from app.services.market_data_freshness import INDIA_TIME
from app.services.telegram_alerts import _market_mood

INDEX_TILES = (
    ("Nifty Bank", "Bank Nifty"), ("Nifty Midcap 100", "Midcap 100"),
    ("Nifty Smallcap 100", "Smallcap 100"), ("Nifty IT", "Nifty IT"),
    ("Nifty Auto", "Nifty Auto"), ("Nifty Pharma", "Nifty Pharma"),
    ("Nifty FMCG", "Nifty FMCG"), ("Nifty Metal", "Nifty Metal"),
    ("Nifty Realty", "Nifty Realty"), ("Nifty PSU Bank", "PSU Bank"),
    ("Nifty Financial Services", "Fin Services"), ("Nifty Energy", "Nifty Energy"),
)
GLOBAL_KEYS = {
    "DOW JONES": "GLOBAL_INDEX|^DJI", "S&P": "GLOBAL_INDEX|^GSPC",
    "GIFT NIFTY": "GLOBAL_INDEX|SGX NIFTY",
}
CUE_NAMES = (
    ("DOW JONES", "Dow"), ("S&P", "S&P 500"), ("Nasdaq 100 futures", "Nasdaq futures"),
    ("Brent futures", "Brent"), ("USDINR", "USD/INR"),
    ("NIKKEI 225", "Nikkei"), ("HANG SENG", "Hang Seng"), ("Dollar Index", "Dollar Index"),
    ("Gold futures", "Gold"), ("Silver futures", "Silver futures"),
)


def _upstox_cues(bearer):
    from app.services.home_market_sources import _master

    try:
        keys = {r["name"]: r["instrument_key"] for r in _master("global")
                if r.get("segment") == "GLOBAL_INDEX"}
    except (ValueError, KeyError, httpx.HTTPError, OSError):
        keys = GLOBAL_KEYS
    selected = {name: keys[name] for name in ("GIFT NIFTY", "DOW JONES", "S&P", "NIKKEI 225", "HANG SENG")
                if name in keys}
    selected["India VIX"] = "NSE_INDEX|India VIX"

    def fetch(item):
        name, key = item
        try:
            response = httpx.get("https://api.upstox.com/v2/market-quote/quotes",
                                 headers={"Authorization": f"Bearer {bearer}"},
                                 params={"instrument_key": key}, timeout=8)
            response.raise_for_status()
            raw = next(iter(response.json().get("data", {}).values()), {})
            if raw.get("instrument_token") != key:
                return name, {}
            return name, normalise_upstox(name, key, raw, datetime.now(timezone.utc))
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            return name, {}

    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(fetch, selected.items()))


def select_brief_quote(primary, fallback, now):
    """Choose a whole validated quote; failed/older responses cannot erase it."""
    def stamp(row):
        from app.services.home_market_sources import number
        if not row or row.get('status') in ('STALE', 'UNAVAILABLE'):
            return None
        price=number(row.get('price'))
        if price is None or price <= 0 or number(row.get('change_pct')) is None:
            return None
        try:
            value=datetime.fromisoformat(row['as_of'])
            age=(now-value).total_seconds()
            return value if 0 <= age <= 4*86400 else None
        except (KeyError, TypeError, ValueError):
            return None
    first,second=stamp(primary),stamp(fallback)
    if first is not None and (second is None or first >= second):
        return primary
    if second is not None:
        return fallback
    return primary or fallback or {}


def _yahoo_brief_index(item):
    name,symbol,currency=item
    from app.services.home_market_sources import validate_yahoo, unavailable
    try:
        import yfinance as yf
        ticker=yf.Ticker(symbol)
        history=ticker.history(period='1mo',interval='1d',auto_adjust=False,timeout=10)
        return validate_yahoo(name,symbol,'Index points','INDEX',history,
                              ticker.history_metadata,datetime.now(timezone.utc),expected_currency=currency)
    except Exception as exc:
        return unavailable(name,f'Yahoo unavailable ({type(exc).__name__})',provider='YAHOO_FINANCE')


def brief_quotes(db):
    from app.services.home_market_sources import GLOBAL_HISTORY
    token = get_active_token(db)
    selected_names = {name for name, _ in CUE_NAMES}
    specs = [spec for spec in YAHOO_SPECS if spec[0] in selected_names]
    indices=[(name,*GLOBAL_HISTORY[name]) for name in selected_names if name in GLOBAL_HISTORY]
    indices.append(('India VIX','^INDIAVIX','INR'))
    with ThreadPoolExecutor(max_workers=7) as pool:
        upstox = pool.submit(_upstox_cues, token.access_token) if token else None
        values = {row['name']: row for row in pool.map(_yahoo, specs)}
        values.update({row['name']:row for row in pool.map(_yahoo_brief_index,indices)})
        primary=upstox.result() if upstox else {}
        now=datetime.now(timezone.utc)
        return {name:select_brief_quote(primary.get(name),values.get(name),now) or
                      {'name':name,'status':'UNAVAILABLE','price':None,'reason':'No verified matching quote available.'}
                for name in values.keys() | primary.keys() | selected_names | {'India VIX','GIFT NIFTY'}}


def _same_date(value, as_of):
    return str(value) == as_of.isoformat()


def _deal_date(value):
    for style in ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(value).strip().split(" ")[0], style).date()
        except ValueError:
            pass
    return None


def parse_52_week_report(content, effective_date, as_of, symbols):
    stream = StringIO(content.lstrip("\ufeff"), newline="")
    header = csv.reader(stream)
    next(header, None)
    effective = next(header, [])
    if len(effective) != 1 or _deal_date(effective[0].removeprefix("Effective for ")) != effective_date:
        raise ValueError("NSE 52-week report session did not match")
    rows = csv.DictReader(stream)
    required = {"SYMBOL", "52_Week_High_Date", "52_Week_Low_DT"}
    if not required.issubset(rows.fieldnames or ()):
        raise ValueError("NSE 52-week report columns are missing")
    seen, highs, lows = set(), set(), set()
    for row in rows:
        symbol = (row.get("SYMBOL") or "").strip()
        if symbol not in symbols:
            continue
        seen.add(symbol)
        if _deal_date(row.get("52_Week_High_Date")) == as_of:
            highs.add(symbol)
        if _deal_date(row.get("52_Week_Low_DT")) == as_of:
            lows.add(symbol)
    if not seen:
        raise ValueError("NSE 52-week report has no matching securities")
    return {"covered": len(seen), "highs": sorted(highs), "lows": sorted(lows)}


def _52_week_snapshot(effective_date, as_of, symbols):
    try:
        response = httpx.get(
            f"https://nsearchives.nseindia.com/content/CM_52_wk_High_low_{effective_date:%d%m%Y}.csv",
            headers={"User-Agent": "Mozilla/5.0"}, timeout=10,
        )
        response.raise_for_status()
        return parse_52_week_report(response.text, effective_date, as_of, symbols)
    except (httpx.HTTPError, ValueError, csv.Error):
        return None


def _index_means(db, as_of):
    try:
        dates = [*reference_dates(as_of, 49), as_of]
    except ValueError:
        return None, None, None
    indexed = dict(db.execute(text("""
        SELECT date,value FROM india.index_value_history
        WHERE index_name='Nifty 50' AND source='NIFTY_INDICES_OFFICIAL' AND date=ANY(:dates)
    """), {"dates": dates}).all())
    means = []
    for size in (20, 50):
        subset = [indexed.get(day) for day in dates[-size:]]
        means.append(sum(subset) / size if all(value is not None and value > 0 for value in subset) else None)
    base = indexed.get(dates[-21])
    close = indexed.get(as_of)
    return *means, (close / base - 1) * 100 if base and close else None


def _bullish_delivery_rows(db, delivery, as_of):
    candidates = {
        row["symbol"]: row for row in delivery
        if (row.get("delivery_quantity_ratio") or 0) >= 1.5
        and (row.get("volume_shock") or 0) >= 1.2
    }
    if not candidates:
        return [], 0
    try:
        days = [*reference_dates(as_of, RSI_HISTORY_SESSIONS - 1), as_of]
    except ValueError:
        return [], len(candidates)
    closes = defaultdict(dict)
    listing_dates = {}
    for symbol, day, close, listed in db.execute(text("""
        SELECT p.symbol, p.date, p.close, n.listed
        FROM india.prices p JOIN india.nse_symbols n ON n.symbol=p.symbol
        WHERE p.symbol=ANY(:symbols) AND p.date=ANY(:dates)
    """), {"symbols": list(candidates), "dates": days}):
        closes[symbol][day] = close
        listing_dates[symbol] = listed

    result = []
    unverified = 0
    for symbol, candidate in candidates.items():
        history = closes.get(symbol, {})
        window = [history.get(day) for day in days[-50:]]
        sma_status = [evaluate_sma(window, condition="above", period=period)["status"]
                      for period in (20, 50)]
        if "NO_MATCH" in sma_status:
            continue
        rsi = evaluate_rsi("rsi_above_60", days, history, listing_dates.get(symbol))["rsi"]
        if "DATA_REQUIRED" in sma_status or rsi is None:
            unverified += 1
        elif round(rsi, 12) >= 55:
            result.append({**candidate, "rsi": rsi})
    result.sort(key=lambda row: (-row["delivery_quantity_ratio"], row["symbol"]))
    return result[:4], unverified


def build_morning_brief(db, as_of, now, report):
    overview = read_overview(db)
    if not _same_date(overview.get("price_as_of"), as_of):
        raise ValueError("The completed TradON overview does not match the Brief session.")
    indices = {r["name"]: r for r in overview["indices"] if _same_date(r.get("as_of"), as_of)}
    nifty = indices.get("Nifty 50", {})
    baseline = (overview.get("breadth") or {}).get("previous_session")
    if baseline and nifty.get("previous_session") == baseline and nifty.get("change_pct") is not None:
        offsets = [row["change_pct"] - nifty["change_pct"] for name, row in indices.items()
                   if name != "Nifty 50" and row.get("previous_session") == baseline and row.get("change_pct") is not None]
    else:
        offsets = []
    sector_map = screen_relative_strength(db, now)
    usable_rs = _same_date(sector_map.get("as_of_date"), as_of)
    ranked = [r for r in sector_map["sectors"] if r["rs_vs_nifty"] is not None] if usable_rs else []
    strong = [r for r in ranked if r["rs_vs_nifty"] > 0][:3]
    weak = [r for r in reversed(ranked) if r["rs_vs_nifty"] < 0][:3]
    stocks = [r for r in sector_map["rows"] if r["rs_vs_nifty"] is not None] if usable_rs else []
    # Keep the Morning Pulse's established verdict from its completed sector report.
    mood, guidance = _market_mood([{"sector": r} for r in report.get("primary_leaders", [])],
                                  [{"sector": r} for r in report.get("primary_laggards", [])])
    index_means = _index_means(db, as_of)
    flow = next((r for r in overview["fii_dii"] if _same_date(r["date"], as_of)), {})
    options = {r["name"]: r for r in overview["closing_options"] if r["name"] == "Nifty 50" and _same_date(r.get("as_of"), as_of)}
    futures = [r for r in overview["fno"] if _same_date(r.get("as_of"), as_of)
               and r.get("oi_change_pct") is not None and not r.get("rollover_window")]
    delivery_map = get_market_map("delivery", 20)
    delivery = [r for r in delivery_map.get("rows", [])
                if _same_date(r.get("as_of"), as_of)
                and (r.get("turnover_average_20d") or 0) >= 10_000_000]
    obv = dict(db.execute(text("SELECT symbol,obv_trend FROM india.scan_hub_symbol_context WHERE date=:day"),
                          {"day": as_of}).all())
    high_delivery, delivery_unverified = _bullish_delivery_rows(db, delivery, as_of)
    delivery_by_symbol = {r["symbol"]: r for r in delivery}
    double = []
    for row in futures:
        quantity = delivery_by_symbol.get(row["symbol"], {}).get("delivery_quantity_ratio")
        if row["group"] in ("LONG_BUILDUP", "SHORT_BUILDUP") and quantity is not None and quantity >= 1.5:
            double.append({**row, "delivery_quantity_ratio": quantity})
    double.sort(key=lambda row: (-row["delivery_quantity_ratio"], row["symbol"]))

    with ThreadPoolExecutor(max_workers=2) as pool:
        year_range = pool.submit(_52_week_snapshot, now.date(), as_of, {row["symbol"] for row in sector_map["rows"]})
        deal_feed = get_official_nse_deals()
        range_52w = year_range.result()
    deals = [r for r in deal_feed["deals"] if _deal_date(r.get("trade_date")) == as_of]
    deals.sort(key=lambda r: -(r.get("quantity") or 0) * (r.get("price") or 0))
    restrictions = restrictions_snapshot(now, refresh=False)
    if not _same_date(restrictions.get("effective_date"), now.date()):
        restrictions = {}
    quotes = brief_quotes(db)
    generated_at = datetime.now(INDIA_TIME)
    return {
        "_liquid_symbols": [r["symbol"] for r in delivery],
        "_delivery_rows": delivery,
        "_reference_futures": [r for r in overview["fno"] if _same_date(r.get("as_of"), as_of)],
        "_reference_options": overview["closing_options"],
        "generated_at": generated_at,
        "report_date": now.date(), "as_of": as_of, "mood": mood.split(" ", 1)[-1], "guidance": guidance,
        "indices": indices, "flow": flow, "options": options, "index_means": index_means,
        "ahead": sum(value > 0 for value in offsets) if offsets else None,
        "behind": sum(value < 0 for value in offsets) if offsets else None,
        "index_coverage": len(offsets), "cash_breadth": overview["breadth"],
        "strong_sectors": strong, "weak_sectors": weak, "stocks": stocks,
        "futures": futures, "high_delivery": high_delivery, "double": double[:3], "obv": obv,
        "delivery_available": _same_date(delivery_map.get("as_of"), as_of) and bool(delivery_map.get("rows")),
        "delivery_unverified": delivery_unverified,
        "deals": deals[:3], "restrictions": restrictions, "range_52w": range_52w, "quotes": quotes,
    }
