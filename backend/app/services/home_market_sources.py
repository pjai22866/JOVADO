"""Shared, bounded Home feed cache. Provider time is never download time.

No orders, token writes, subscriptions, field-by-field provider mixing or
tick-history copies. Yahoo is explicitly delayed/unverified, never LIVE.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import json
import math
import xml.etree.ElementTree as ET
from threading import Lock, Thread
from time import monotonic

import httpx
from sqlalchemy import text
from zoneinfo import ZoneInfo

from app.db.base import SessionLocal
from app.engines.data.upstox.auth import get_active_token
from app.engines.data.upstox.quotes import quote_timestamp

UTC = timezone.utc
_guard = Lock()
_snapshot: dict | None = None
_updated = 0.0
_busy = False
_attempted = 0.0
_masters: dict[str, tuple[float, list[dict]]] = {}
_global_history: dict[str, tuple[float, dict]] = {}
# Exact cash-index identities only. GIFT and US30 have no verified matching
# Yahoo cash-index mapping here; never substitute a rolling futures chart.
GLOBAL_HISTORY = {
    'HANG SENG': ('^HSI','HKD'), 'DOW JONES': ('^DJI','USD'),
    'FTSE 100': ('^FTSE','GBP'), 'S&P': ('^GSPC','USD'),
    'DAX': ('^GDAXI','EUR'), 'CAC 40': ('^FCHI','EUR'),
    'NIKKEI 225': ('^N225','JPY'),
}

YAHOO_SPECS = (
    ("USDINR", "INR=X", "INR / USD", "CURRENCY"),
    ("WTI futures", "CL=F", "USD / barrel", "FUTURE"),
    ("Brent futures", "BZ=F", "USD / barrel", "FUTURE"),
    ("Gold futures", "GC=F", "USD / troy oz", "FUTURE"),
    ("Silver futures", "SI=F", "USD / troy oz", "FUTURE"),
    ("Copper futures", "HG=F", "USD / lb", "FUTURE"),
    ("Natural gas futures", "NG=F", "USD / MMBtu", "FUTURE"),
    ("Dollar Index", "DX-Y.NYB", "Index points", "INDEX"),
    ("US 10Y yield", "^TNX", "% yield", "INDEX"),
    ("S&P 500 futures", "ES=F", "Index points", "FUTURE"),
    ("Nasdaq 100 futures", "NQ=F", "Index points", "FUTURE"),
    ("Dow futures", "YM=F", "Index points", "FUTURE"),
    ("Russell 2000 futures", "RTY=F", "Index points", "FUTURE"),
)
VOLATILITY_SPECS = (("US VIX", "^VIX", "Volatility index", "INDEX"),)


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def unavailable(name, reason, **extra):
    return {"name": name, "status": "UNAVAILABLE", "price": None,
            "change_pct": None, "reason": reason, "series": [], **extra}


def _master(exchange: str) -> list[dict]:
    cached = _masters.get(exchange)
    if cached and monotonic() - cached[0] < 21600:
        return cached[1]
    response = httpx.get(
        f"https://assets.upstox.com/market-quote/instruments/exchange/{exchange}.json.gz",
        timeout=20)
    response.raise_for_status()
    records = json.loads(gzip.decompress(response.content))
    if not isinstance(records, list):
        raise ValueError("Invalid instrument master")
    _masters[exchange] = (monotonic(), records)
    return records


def validate_yahoo(name: str, symbol: str, unit: str, expected_type: str,
                   history, meta: dict, now: datetime, *, expected_currency=None) -> dict:
    """Same-provider integrity check, not independent price verification."""
    base = {"provider": "YAHOO_FINANCE", "symbol": symbol, "unit": unit,
            "instrument_type": expected_type, "independent_crosscheck": False,
            "comparison_basis": "previous daily close of same Yahoo series",
            "contract": "Provider-selected rolling futures series" if expected_type == "FUTURE" else None}
    if len(history) < 2:
        return unavailable(name, "At least two daily bars required", **base)
    expected_currency = expected_currency or ("INR" if symbol == "INR=X" else "USD")
    if meta.get("instrumentType") != expected_type or meta.get("currency") != expected_currency:
        return unavailable(name, "Instrument type/currency mismatch", **base)
    closes = [number(v) for v in history.Close]
    price = number(meta.get("regularMarketPrice"))
    previous = closes[-2]
    stamp = quote_timestamp(meta.get("regularMarketTime"))
    if price is None or price <= 0 or previous is None or previous <= 0 or stamp is None:
        return unavailable(name, "Price, timestamp or prior close missing", **base)
    if stamp > now or (now - stamp).total_seconds() > 4 * 86400:
        return unavailable(name, "Quote timestamp is future-dated or older than four days", **base)
    # Price/history can refer to different roll contracts or stale bars.
    # Suppress the quote rather than silently making those disagreeing fields
    # into a trustworthy-looking change percentage.
    last_bar = history.index[-1]
    same_day = last_bar.date() == stamp.astimezone(last_bar.tzinfo).date()
    last_close = closes[-1]
    if not same_day or not last_close or abs(price / last_close - 1) > .01:
        return unavailable(name, "Quote/history mismatch; withheld pending matching reference", **base)
    return {"name": name, **base, "status": "DELAYED_SNAPSHOT",
            "price": price, "change_pct": round((price / previous - 1) * 100, 3),
            "as_of": stamp.isoformat(), "fetched_at": now.isoformat(),
            "series": [v for v in closes[-20:] if v is not None],
            "reason": "Yahoo fallback: internal quote/history check only; latency and independent exchange verification not established"}


def _yahoo(spec):
    name, symbol, unit, expected_type = spec
    try:
        import yfinance as yf
        ticker = yf.Ticker(symbol)
        history = ticker.history(period="1mo", interval="1d", auto_adjust=False, timeout=12)
        return validate_yahoo(name, symbol, unit, expected_type, history,
                              ticker.history_metadata, datetime.now(UTC))
    except Exception as exc:
        return unavailable(name, f"Yahoo unavailable ({type(exc).__name__})",
                           provider="YAHOO_FINANCE", symbol=symbol, unit=unit)


def ecb_fx_reference(content, now):
    """Independent daily fixing comparison, NOT a real-time FX verification."""
    root = ET.fromstring(content)
    stamp = next((r.attrib['time'] for r in root.iter() if 'time' in r.attrib), None)
    rates = {r.attrib.get('currency'):number(r.attrib.get('rate')) for r in root.iter() if 'currency' in r.attrib}
    observed = datetime.strptime(stamp or '', '%Y-%m-%d').date()
    if observed > now.date() or (now.date()-observed).days > 4 or not rates.get('USD') or not rates.get('INR'):
        raise ValueError('ECB reference missing/stale/future-dated')
    return {'provider':'ECB_DAILY_REFERENCE','date':stamp,'usdinr':round(rates['INR']/rates['USD'],5),
            'url':'https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml',
            'scope':'EUR cross-rate-derived USDINR daily fixing; observation time differs from Yahoo quote'}


def normalise_upstox(name, key, raw, now, **extra):
    price, change = number(raw.get("last_price")), number(raw.get("net_change"))
    # last_trade_time remains authoritative for the age of the last trade.
    # Current timestamp alone can be a Saturday snapshot of Friday's trade.
    trade = quote_timestamp(raw.get("last_trade_time"))
    snapshot = quote_timestamp(raw.get("timestamp"))
    if price is None or price <= 0 or change is None or trade is None:
        return unavailable(name, "Quote lacks last-trade time/price/reference", provider="UPSTOX", **extra)
    previous = price - change
    if previous <= 0 or trade > now:
        return unavailable(name, "Invalid quote reference/time", provider="UPSTOX", **extra)
    age = (now - trade).total_seconds()
    return {"name": name, "symbol": key, "provider": "UPSTOX",
            "status": "SNAPSHOT" if age <= 300 else "LAST_SESSION" if age < 4*86400 else "STALE",
            "price": price, "change_pct": round(change / previous * 100, 3),
            "as_of": trade.isoformat(), "snapshot_at": snapshot.isoformat() if snapshot else None,
            "fetched_at": now.isoformat(), "oi": number(raw.get("oi")), "series": [],
            "day_high": number((raw.get('ohlc') or {}).get('high')),
            "day_low": number((raw.get('ohlc') or {}).get('low')),
            "reason": "Last trade, not guaranteed tick-by-tick real-time; session/latency must be considered", **extra}


def _cash_index_history(name):
    cached = _global_history.get(name)
    if cached and monotonic()-cached[0] < 21600:
        return cached[1]
    symbol,currency = GLOBAL_HISTORY[name]
    try:
        import yfinance as yf
        ticker = yf.Ticker(symbol)
        history = ticker.history(period='1mo',interval='1d',auto_adjust=False,timeout=10)
        row = validate_yahoo(name,symbol,'Index points','INDEX',history,ticker.history_metadata,
            datetime.now(UTC),expected_currency=currency)
    except Exception as exc:
        row = unavailable(name,f'History source unavailable ({type(exc).__name__})')
    # Failure backoff is shorter; do not hammer blocked/rate-limited providers.
    _global_history[name] = (monotonic() if row['price'] is not None else monotonic()-21000,row)
    return row


def attach_global_history(quotes):
    """Separate-source trend with explicit provenance and identity/date check."""
    wanted = [r['name'] for r in quotes if r['name'] in GLOBAL_HISTORY and r.get('price')]
    with ThreadPoolExecutor(max_workers=2) as pool:
        histories = dict(zip(wanted,pool.map(_cash_index_history,wanted)))
    for quote in quotes:
        history = histories.get(quote['name'])
        if not history or history.get('price') is None:
            quote['history_status'] = 'Quote available; matching daily history not supplied' if quote.get('price') else 'Quote unavailable'
            continue
        a,b = quote_timestamp(quote.get('as_of')),quote_timestamp(history.get('as_of'))
        if not a or not b or a.date()!=b.date() or abs(quote['price']/history['price']-1)>.01:
            quote['history_status'] = 'Separate-source history does not match quote date/value; chart withheld'
            continue
        quote.update(series=history['series'],history_provider='Yahoo Finance · matching cash index',
            history_as_of=history['as_of'],history_status='Same-index daily history; separate source, not Upstox intraday ticks')
    return quotes


def classify_futures_quote(symbol, contract, raw, baselines, now):
    """OI and prices stay in one named contract; choose a prior trade-session baseline."""
    from app.domains.research_v2.fno_context import _positioning, DEFAULT_FNO_CONTEXT_CONFIG
    quote = normalise_upstox(symbol, contract["instrument_key"], raw, now,
        contract=contract["trading_symbol"], instrument_type="STOCK_FUTURE", unit="INR")
    trade = quote_timestamp(raw.get("last_trade_time"))
    expiry = datetime.fromtimestamp(contract["expiry"]/1000, UTC).astimezone(ZoneInfo("Asia/Kolkata")).date()
    volume, average = number(raw.get('volume')), number(raw.get('average_price'))
    turnover = number(quote['price']*volume) if quote.get('price') and volume is not None and volume>0 else None
    quote.update(symbol=symbol, instrument_key=contract['instrument_key'], expiry=expiry.isoformat(), group="UNAVAILABLE",
                 price_change_pct=None, oi_change_pct=None, previous_session=None,
                 futures_volume=volume if volume is not None and volume>=0 else None,
                 average_price=average if average is not None and average>0 else None,
                 turnover_proxy_inr=round(turnover,2) if turnover is not None else None,
                 same_contract_baseline=False)
    if raw.get('instrument_token') and raw['instrument_token']!=contract['instrument_key']:
        quote.update(status='UNAVAILABLE',reason='Returned instrument identity does not match requested futures contract')
        return quote
    if trade is None or quote["status"] in ("UNAVAILABLE", "STALE"):
        return quote
    trade_day = trade.astimezone(ZoneInfo("Asia/Kolkata")).date()
    if expiry<trade_day:
        quote.update(status='UNAVAILABLE',reason='Futures contract expired before its observed trade date')
        return quote
    available = [r for r in baselines if r["symbol"] == symbol and r["expiry"] == expiry and r["date"] < trade_day]
    baseline = max(available, key=lambda r: r["date"], default=None)
    expected_previous = max((r["date"] for r in baselines if r["date"] < trade_day), default=None)
    oi = number(raw.get("oi"))
    if raw.get('_oi_as_of'):
        oi_stamp=quote_timestamp(raw['_oi_as_of'])
        if not oi_stamp or not 0<=(now-oi_stamp).total_seconds()<=120:
            quote['reason']='Current price available, but the retained OI snapshot is stale; no positioning classification'
            return quote
    if not baseline or baseline["date"] != expected_previous or number(baseline["close"]) is None or float(baseline["close"]) <= 0 or number(baseline["oi"]) is None or float(baseline["oi"]) <= 0 or oi is None or oi < 0:
        quote["reason"] = "Matching prior-session contract price/OI unavailable; no positioning classification"
        return quote
    # Do not bridge a missing prior session; ordinary weekend/holiday gaps are
    # acceptable, but a baseline older than four calendar days is not promoted.
    if (trade_day-baseline["date"]).days > 4:
        quote["reason"] = "Same-contract baseline is too old"
        return quote
    price_change = (quote["price"]/float(baseline["close"])-1)*100
    oi_change = (oi/float(baseline["oi"])-1)*100
    quote.update(group=_positioning(price_change,oi_change,DEFAULT_FNO_CONTEXT_CONFIG).value,
        price_change_pct=round(price_change,3),oi_change_pct=round(oi_change,3),
        previous_session=baseline["date"].isoformat(),as_of=trade_day.isoformat(),
        quote_as_of=trade.isoformat(),rollover_window=(expiry-trade_day).days<=7,
        same_contract_baseline=True,
        baseline_contract={'instrument_key':contract['instrument_key'],'expiry':expiry.isoformat(),
            'date':baseline['date'].isoformat(),'close':float(baseline['close']),'oi':float(baseline['oi'])},
        reason="Provider full-quote price/OI snapshot versus same-contract prior completed close/OI; not independently timestamped OI ticks")
    return quote


def _collect_stock_futures(headers, now):
    """One batch for the existing stored futures universe, not individual card calls."""
    with SessionLocal() as db:
        baselines = [dict(r) for r in db.execute(text("""SELECT symbol,expiry,date,close,oi
            FROM india.fo_oi WHERE instrument IN ('STF','FUTSTK') AND expiry>=:day
            AND date IN (SELECT DISTINCT date FROM india.fo_oi ORDER BY date DESC LIMIT 3)"""),
            {"day":now.astimezone(ZoneInfo('Asia/Kolkata')).date()}).mappings().all()]
    symbols = {r['symbol'] for r in baselines}
    contracts = {}
    for r in _master("NSE"):
        symbol = r.get('underlying_symbol')
        if symbol not in symbols or r.get('instrument_type') != 'FUT' or (number(r.get('expiry')) or 0) <= now.timestamp()*1000:
            continue
        if symbol not in contracts or r['expiry'] < contracts[symbol]['expiry']:
            contracts[symbol] = r
    if not contracts: return []
    from app.services.live_quote_bus import shared_quotes
    quotes=shared_quotes([r['instrument_key'] for r in contracts.values()],headers)
    if quotes is None:
        response = httpx.get("https://api.upstox.com/v2/market-quote/quotes",headers=headers,
            params={"instrument_key":','.join(r['instrument_key'] for r in contracts.values())},timeout=15)
        response.raise_for_status()
        quotes = {r.get('instrument_token'):r for r in response.json().get('data',{}).values()}
    return [classify_futures_quote(symbol,r,quotes.get(r['instrument_key'],{}),baselines,datetime.now(UTC)) for symbol,r in sorted(contracts.items())]


def _collect() -> dict:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        token = get_active_token(db)
        bearer = token.access_token if token else None
        india_keys = [dict(r) for r in db.execute(text(
            "SELECT index_name,upstox_instrument_key FROM india.indices WHERE upstox_instrument_key IS NOT NULL")).mappings().all()]
    if not any(r['upstox_instrument_key']=='NSE_INDEX|India VIX' for r in india_keys):
        india_keys.append({'index_name':'India VIX','upstox_instrument_key':'NSE_INDEX|India VIX'})
    global_rows, mcx_rows, india_rows, fno_rows, issues = [], [], [], [], []
    if bearer:
        headers = {"Authorization": f"Bearer {bearer}", "Accept": "application/json"}
        try:
            response = httpx.get("https://api.upstox.com/v2/market-quote/quotes", headers=headers,
                params={"instrument_key": ",".join(r["upstox_instrument_key"] for r in india_keys)}, timeout=12)
            response.raise_for_status()
            raw_by_key = {r.get("instrument_token"): r for r in response.json().get("data", {}).values()}
            india_rows = [normalise_upstox(r["index_name"],r["upstox_instrument_key"],
                raw_by_key.get(r["upstox_instrument_key"],{}),datetime.now(UTC),unit="Index points") for r in india_keys]
        except Exception as exc:
            issues.append(f"India quote snapshot unavailable ({type(exc).__name__}); official closes remain separate")
        try:
            fno_rows = _collect_stock_futures(headers,now)
        except Exception as exc:
            issues.append(f"Futures quote acquisition unavailable ({type(exc).__name__}); completed-session map stays available")
        try:
            # Keep each global key isolated: unsupported indicators return
            # 400 and otherwise invalidate a mixed request's good peers.
            for record in _master("global"):
                if record.get("segment") != "GLOBAL_INDEX":
                    continue  # Yahoo handles rejected USDINR/CLUSD/BZUSD keys.
                key, name = record["instrument_key"], record["name"]
                try:
                    response = httpx.get("https://api.upstox.com/v2/market-quote/quotes",
                        headers=headers, params={"instrument_key": key}, timeout=8)
                    response.raise_for_status()
                    raw = next(iter(response.json().get("data", {}).values()), {})
                    global_rows.append(normalise_upstox(name, key, raw, datetime.now(UTC),
                        unit="Index points", instrument_type="PROVIDER_GLOBAL_INDEX",
                        refresh_cadence=record.get("latency"), contract=None))
                except Exception as exc:
                    global_rows.append(unavailable(name, f"Upstox quote unavailable ({type(exc).__name__})"))
            records = _master("MCX")
            contracts = []
            for symbol, unit in (("GOLD", "INR / 10g"), ("SILVER", "INR / kg")):
                available = sorted((r for r in records if r.get("instrument_type") == "FUT"
                    and r.get("underlying_symbol") == symbol
                    and number(r.get("expiry")) is not None and r["expiry"] > now.timestamp()*1000),
                    key=lambda r: r["expiry"])
                if available:
                    contracts.append((available[0], unit))
                else:
                    mcx_rows.append(unavailable(f"MCX {symbol}", "No eligible contract in current master", unit=unit))
            if contracts:
                response = httpx.get("https://api.upstox.com/v2/market-quote/quotes", headers=headers,
                    params={"instrument_key": ",".join(r["instrument_key"] for r, _ in contracts)}, timeout=10)
                response.raise_for_status()
                raw_by_key = {r.get("instrument_token"): r for r in response.json().get("data", {}).values()}
                for record, unit in contracts:
                    mcx_rows.append(normalise_upstox("MCX " + record["underlying_symbol"], record["instrument_key"],
                        raw_by_key.get(record["instrument_key"], {}), datetime.now(UTC), unit=unit,
                        contract=record["trading_symbol"], instrument_type="EXCHANGE_FUTURE"))
        except Exception as exc:
            issues.append(f"Upstox master/acquisition issue ({type(exc).__name__})")
    else:
        issues.append("Upstox login required for global/MCX quotes")
        india_rows = [unavailable(r['index_name'],'Upstox login required',provider='UPSTOX',symbol=r['upstox_instrument_key']) for r in india_keys]
    # Expected instruments stay visible as missing, instead of disappearing
    # from Home when authentication or a master acquisition fails.
    if not india_rows:
        india_rows = [unavailable(r['index_name'],'India quote acquisition failed',provider='UPSTOX',symbol=r['upstox_instrument_key']) for r in india_keys]
    if not global_rows:
        global_rows = [unavailable(name,'Upstox global acquisition unavailable',provider='UPSTOX')
            for name in (*GLOBAL_HISTORY,'GIFT NIFTY','US Tech 100','US 30')]
    present_mcx = {r['name'] for r in mcx_rows}
    for name,unit in (('MCX GOLD','INR / 10g'),('MCX SILVER','INR / kg')):
        if name not in present_mcx:
            mcx_rows.append(unavailable(name,'Upstox MCX acquisition unavailable',unit=unit,provider='UPSTOX'))
    with ThreadPoolExecutor(max_workers=2) as pool:
        yahoo_rows = list(pool.map(_yahoo, YAHOO_SPECS + VOLATILITY_SPECS))
    attach_global_history(global_rows)
    try:
        response = httpx.get('https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml',timeout=10)
        response.raise_for_status()
        reference = ecb_fx_reference(response.content,datetime.now(UTC))
        fx = yahoo_rows[0]
        fx['reference_check'] = reference
        if fx['price'] is not None:
            difference = (fx['price']/reference['usdinr']-1)*100
            reference.update(difference_pct=round(difference,3),
                status='WITHIN_2PCT_DAILY_REFERENCE' if abs(difference)<=2 else 'REVIEW_REFERENCE_DIFFERENCE')
    except Exception as exc:
        yahoo_rows[0]['reference_check']={'status':'UNAVAILABLE','scope':f'Independent ECB daily reference unavailable ({type(exc).__name__})'}
    from app.services.home_official_news import collect_official_news
    news = collect_official_news()
    return {"checked_at": datetime.now(UTC).isoformat(), "global": global_rows,
            "india": india_rows,
            "fno": fno_rows,
            "commodities": mcx_rows + yahoo_rows[:9], "futures": yahoo_rows[9:len(YAHOO_SPECS)],
            "volatility": yahoo_rows[len(YAHOO_SPECS):], "issues": issues,
            "news": news,
            "scope": "Source-labelled snapshots. Yahoo is not an independently verified live exchange feed."}


def _refresh():
    global _snapshot, _updated, _busy
    try:
        value = _collect()
        with _guard:
            _snapshot, _updated = value, monotonic()
    except Exception:
        # Keep the last good snapshot, with its original times; never publish
        # token-bearing exception strings or replace old data with new dates.
        pass
    finally:
        with _guard:
            _busy = False


def market_snapshot() -> dict:
    global _busy, _attempted
    with _guard:
        if not _busy and monotonic() - _updated > 120 and monotonic() - _attempted > 120:
            _busy = True
            _attempted = monotonic()
            Thread(target=_refresh, daemon=True, name="home-market-sources").start()
        result = deepcopy(_snapshot) if _snapshot else {
            "global": [], "commodities": [], "futures": [], "issues": [], "checked_at": None}
        result["refreshing"] = _busy
        result["cache_status"] = "WARMING" if _snapshot is None else "STALE" if monotonic()-_updated > 600 else "READY"
        from app.services.home_feed_health import annotate_snapshot
        from app.services.home_fno_priority import enrich_fno_priorities
        result['fno'] = enrich_fno_priorities(result.get('fno',[]))
        return annotate_snapshot(result)
