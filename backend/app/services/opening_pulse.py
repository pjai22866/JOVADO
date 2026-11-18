"""Once-per-session Telegram brief anchored to the first completed NSE candle."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from itertools import batched
import json
from math import isfinite
from statistics import mean
from time import monotonic, sleep
from urllib.parse import quote

import httpx
from sqlalchemy import text

from app.core.config import settings
from app.db.base import SessionLocal
from app.domains.technical_screener.ohlc import reference_dates
from app.engines.data.upstox.candles import HISTORICAL_CANDLE_URL, INTRADAY_CANDLE_URL, NotConnectedError, _auth_headers, _parse_candles
from app.engines.data.upstox.quotes import QUOTES_URL, quote_timestamp
from app.services.home_options import INDEX_KEYS, summarise_chain
from app.services.market_data_freshness import INDIA_TIME, latest_completed_market_date
from app.services.telegram_alerts import _deliver_event, _eligible_recipients, get_or_create_market_pulse_policy
from app.services.telegram_intraday_monitor import load_state, save_state, session_at

SECTORS = (
    ("Nifty Auto", "Auto"), ("Nifty Bank", "Bank"), ("Nifty Chemicals", "Chemicals"),
    ("Nifty Consumer Durables", "Consumer Durables"), ("Nifty Energy", "Energy"),
    ("Nifty FMCG", "FMCG"), ("Nifty Financial Services", "Financial Services"),
    ("Nifty Healthcare", "Healthcare"), ("Nifty IT", "IT"),
    ("Nifty Infrastructure", "Infrastructure"), ("Nifty Media", "Media"),
    ("Nifty Metal", "Metal"), ("Nifty Oil & Gas", "Oil & Gas"), ("Nifty Pharma", "Pharma"),
    ("Nifty Private Bank", "Private Bank"), ("Nifty PSU Bank", "PSU Bank"), ("Nifty Realty", "Realty"),
)
DURATION = timedelta(minutes=15)
BASELINES = 20
REST_STOCK_LIMIT = 120
UNIVERSES = ("Nifty 50", "Nifty 500", "F&O Stocks")
LOG_CATEGORY = "MARKET_OPENING_PULSE"


def number(value):
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return value if isfinite(value) else None


def move(close, base):
    return (close / base - 1) * 100 if close is not None and base and base > 0 else None


def opening_bar(row):
    vals = {name: number(row.get(name)) for name in ("open", "high", "low", "close", "volume")}
    o, h, l, c, v = vals.values()
    if None in (o, h, l, c) or not 0 < l <= min(o, c) <= max(o, c) <= h:
        return None
    return {**vals, "volume": v if v is not None and v >= 0 else None, "move": move(c, o)}


def _fetch_bar(client, name, key, opened):
    url = INTRADAY_CANDLE_URL.format(instrument_key=quote(key, safe=""), unit="minutes", interval="15")
    try:
        rows = _parse_candles(client.get(url))
    except (httpx.HTTPStatusError, httpx.RequestError, ValueError, KeyError, TypeError):
        return name, None
    matches = [row for row in rows if row["ts"] == opened]
    return name, opening_bar(matches[0]) if len(matches) == 1 else None


def _index_bars(db, opened, previous, headers):
    selected = dict(SECTORS)
    keys = dict(db.execute(text("""
        SELECT index_name, upstox_instrument_key FROM india.indices
        WHERE index_name = ANY(:names) AND upstox_instrument_key IS NOT NULL
    """), {"names": [*selected, "Nifty 50"]}).all())
    keys["India VIX"] = "NSE_INDEX|India VIX"
    with httpx.Client(headers=headers, timeout=5) as client, ThreadPoolExecutor(max_workers=8) as pool:
        bars = dict(pool.map(lambda pair: _fetch_bar(client, *pair, opened), keys.items()))
    prior = dict(db.execute(text("""
        SELECT index_name, value FROM india.index_value_history
        WHERE date=:previous AND source='NIFTY_INDICES_OFFICIAL' AND index_name=ANY(:names)
    """), {"previous": previous, "names": list(keys)}).all())
    for name, bar in bars.items():
        if bar:
            bar["gap"] = move(bar["open"], prior.get(name))
            bar["daily"] = move(bar["close"], prior.get(name))
            bar["previous"] = prior.get(name)
    return bars


def _stock_inputs(db, opened, previous, headers=None):
    memberships = {name: set() for name in UNIVERSES}
    for name, symbol in db.execute(text("""
        SELECT index_name, symbol FROM india.index_constituents WHERE index_name=ANY(:names)
    """), {"names": list(UNIVERSES)}):
        memberships[name].add(symbol)
    sector_by_symbol = {}
    for name, symbol in db.execute(text("""
        SELECT index_name, symbol FROM india.index_constituents
        WHERE index_name=ANY(:names) ORDER BY index_name
    """), {"names": [name for name, _ in SECTORS]}):
        sector_by_symbol.setdefault(symbol, []).append(name)
    symbols = sorted(set().union(*memberships.values()))
    prior = dict(db.execute(text("""
        SELECT symbol, close FROM india.prices WHERE date=:previous AND symbol=ANY(:symbols)
    """), {"previous": previous, "symbols": symbols}).all())
    # The provider's settled 15m bar takes priority over a complete 1m rollup.
    records = db.execute(text("""
        WITH raw AS (
            SELECT * FROM india.intraday_candles
            WHERE symbol=ANY(:symbols) AND ts>=:opened AND ts<:closed AND source='upstox_v3'
            AND low>0 AND high<'Infinity'::numeric AND open BETWEEN low AND high
            AND close BETWEEN low AND high AND volume>=0 AND volume<'Infinity'::numeric
        ), minutes AS (
            SELECT symbol, (array_agg(open ORDER BY ts))[1] AS open, max(high) AS high,
                   min(low) AS low, (array_agg(close ORDER BY ts DESC))[1] AS close, sum(volume) AS volume
            FROM raw WHERE timeframe='1minute' AND ts=date_trunc('minute',ts)
                AND fetched_at>=ts+interval '1 minute'
            GROUP BY symbol HAVING count(*)=15 AND max(volume)>0
        ), quarter AS (
            SELECT symbol, open, high, low, close, volume FROM raw
            WHERE timeframe='15minute' AND ts=:opened AND fetched_at>=:closed+interval '1 minute' AND volume>0
        )
        SELECT * FROM quarter UNION ALL SELECT * FROM minutes WHERE symbol NOT IN (SELECT symbol FROM quarter)
    """), {"opened": opened, "closed": opened + DURATION, "symbols": symbols}).mappings()
    bars = {}
    for row in records:
        if bar := opening_bar(row):
            bars[row["symbol"]] = bar
    if headers and len(bars) < len(symbols):
        missing = set(symbols) - bars.keys()
        keys = dict(db.execute(text("""
            SELECT symbol, upstox_instrument_key FROM india.nse_symbols
            WHERE symbol=ANY(:symbols) AND upstox_instrument_key IS NOT NULL
        """), {"symbols": list(missing)}).all())
        ordered = sorted(keys, key=lambda sym: (
            sym not in memberships["Nifty 50"], sym not in memberships["F&O Stocks"], sym))
        bars.update(_missing_stock_bars(headers, opened, [(sym, keys[sym]) for sym in ordered[:REST_STOCK_LIMIT]]))
    for symbol, bar in bars.items():
        bar["daily"] = move(bar["close"], number(prior.get(symbol)))
    return memberships, bars, sector_by_symbol


def _missing_stock_bars(headers, opened, keys):
    """Bound the extra calls and let the caller disclose the actual coverage."""
    result = {}
    deadline = monotonic() + 22
    with httpx.Client(headers=headers, timeout=2) as client, ThreadPoolExecutor(max_workers=8) as pool:
        for batch in batched(keys, 8):
            started = monotonic()
            if started >= deadline:
                break
            results = pool.map(lambda pair: _fetch_bar(client, *pair, opened), batch)
            result.update((name, bar) for name, bar in results if bar and bar["volume"])
            # Leave the majority of the shared API budget for the existing live collector.
            sleep(max(0, 1.0 - (monotonic() - started)))
    return result


def breadth(members, bars):
    counts = {"up": 0, "down": 0, "flat": 0, "total": len(members)}
    for symbol in members:
        change = bars.get(symbol, {}).get("daily")
        if change is not None:
            counts["up" if change > 1e-8 else "down" if change < -1e-8 else "flat"] += 1
    counts["covered"] = counts["up"] + counts["down"] + counts["flat"]
    return counts


def _provider_volume_baseline(client, key, starts):
    first, last = min(starts).date(), max(starts).date()
    observed = {}
    expected = set(starts)
    while first <= last:
        end = min(first + timedelta(days=27), last)
        url = HISTORICAL_CANDLE_URL.format(instrument_key=quote(key, safe=""), unit="minutes",
                                           interval="15", from_date=first, to_date=end)
        try:
            rows = _parse_candles(client.get(url))
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            return None
        for row in rows:
            if row["ts"] not in expected:
                continue
            bar = opening_bar(row)
            if not bar or not bar["volume"] or row["ts"] in observed:
                return None
            observed[row["ts"]] = bar["volume"]
        first = end + timedelta(days=1)
    return mean(observed.values()) if len(observed) == len(expected) else None


def _relative_volumes(db, opened, symbols, headers):
    if not symbols:
        return {}
    try:
        days = reference_dates(opened.date(), BASELINES)
    except ValueError:
        return {}
    # These ratios use the provider's 15-minute series at both ends of the
    # comparison. Minute-feed rollups can differ in volume from that series.
    sessions = [session_at(datetime.combine(day, opened.timetz())) for day in days]
    if any(session is None for session in sessions):
        return {}
    starts = [session.opens_at for session in sessions]
    pairs = db.execute(text("""
        SELECT symbol, upstox_instrument_key FROM india.nse_symbols
        WHERE symbol=ANY(:symbols) AND upstox_instrument_key IS NOT NULL
    """), {"symbols": list(symbols)}).all()

    with httpx.Client(headers=headers, timeout=4) as client, ThreadPoolExecutor(max_workers=6) as pool:
        def read(pair):
            symbol, key = pair
            _, current = _fetch_bar(client, symbol, key, opened)
            if not current or not current["volume"]:
                return symbol, None
            average = _provider_volume_baseline(client, key, starts)
            return symbol, current["volume"] / average if average else None

        return {symbol: ratio for symbol, ratio in pool.map(read, pairs) if ratio is not None}


def _movers(db, opened, memberships, stocks, sector_by_symbol, sectors, nifty, headers):
    rows = sorted(
        ({"symbol": symbol, **stocks[symbol]} for symbol in memberships["F&O Stocks"] if symbol in stocks),
        key=lambda row: (row["move"], row["symbol"]),
    )
    leaders = [r for r in reversed(rows) if r["move"] > 0][:5]
    laggards = [r for r in rows if r["move"] < 0][:5]
    ratios = _relative_volumes(db, opened, [r["symbol"] for r in leaders + laggards], headers)
    verified = {r["name"]: r["move"] for r in sectors}
    for row in leaders + laggards:
        row["relative_volume"] = ratios.get(row["symbol"])
    focus = []
    for row in leaders + laggards:
        if (row["relative_volume"] or 0) < 1.5 or abs(row["move"]) < 0.75:
            continue
        aligned = [name for name in sector_by_symbol.get(row["symbol"], [])
                   if (verified.get(name) or 0) * row["move"] > 0]
        against_market = nifty["move"] * row["move"] < 0 and abs(row["move"] - nifty["move"]) >= 1
        if aligned or against_market:
            focus.append({**row, "reason": aligned[0].removeprefix("Nifty ") if aligned else
                          "Relative strength" if row["move"] > 0 else "Relative weakness"})
    focus.sort(key=lambda r: (-abs(r["move"])*r["relative_volume"], r["symbol"]))
    covered = len(memberships["F&O Stocks"] & stocks.keys())
    return leaders, laggards, covered, focus[0] if focus else None


def _option_snapshot(headers, now, expiry=None, *, name="Nifty 50"):
    key = INDEX_KEYS[name]
    with httpx.Client(headers=headers, timeout=5) as client:
        if not expiry:
            response = client.get("https://api.upstox.com/v2/option/contract", params={"instrument_key": key})
            response.raise_for_status()
            dates = sorted({item["expiry"] for item in response.json()["data"] if item["expiry"] >= now.date().isoformat()})
            if not dates:
                return None
            expiry = dates[0]
        response = client.get("https://api.upstox.com/v2/option/chain", params={"instrument_key": key, "expiry_date": expiry})
        response.raise_for_status()
        stamp = datetime.now(INDIA_TIME)
        raw = response.json()["data"]
    data = summarise_chain(name, raw, expiry, stamp)
    return {k: data[k] for k in ("observed_at", "expiry", "spot", "pcr", "support_strike", "resistance_strike")} | {
        "strikes": {str(float(r["strike"])): [r["call"]["oi"], r["put"]["oi"]] for r in data["chain"]}
    }


def _futures_snapshot(headers, now, *, keys=None):
    if keys is None:
        from app.services.home_market_sources import _master
        contracts = {}
        for r in _master("NSE"):
            symbol = r.get("underlying_symbol")
            expiry = r.get("expiry") or 0
            if (r.get("segment") == "NSE_FO" and r.get("instrument_type") == "FUT"
                and symbol in ("NIFTY", "BANKNIFTY") and expiry > now.timestamp() * 1000
                and (symbol not in contracts or expiry < contracts[symbol]["expiry"])):
                contracts[symbol] = r
        keys = {r["instrument_key"]: name for name,r in contracts.items()}
    if not keys:
        return {}
    response = httpx.get(QUOTES_URL, headers=headers, params={"instrument_key": ",".join(keys)}, timeout=5)
    response.raise_for_status()
    result = {}
    for item in response.json()["data"].values():
        key = item.get("instrument_token")
        if key not in keys:
            continue
        stamp = quote_timestamp(item.get("last_trade_time") or item.get("timestamp"))
        price, oi = number(item.get("last_price")), number(item.get("oi"))
        if stamp and price and price > 0 and oi is not None and oi >= 0:
            result[key] = {"name":keys[key], "price":price, "oi":oi, "stamp":stamp.isoformat()}
    return result


def _capture(db, opened, now, edge):
    scope = f"opening-pulse:{opened.date()}:{edge}"
    if load_state(db, scope):
        return True
    try:
        headers = _auth_headers(db)
    except NotConnectedError:
        return
    start = load_state(db, f"opening-pulse:{opened.date()}:start") if edge == "end" else {}
    baseline = start.get("options") or {}
    keys = {k: v["name"] for k, v in start.get("futures", {}).items()} if edge == "end" else None
    with ThreadPoolExecutor(max_workers=2) as pool:
        option_job = pool.submit(_option_snapshot, headers, now, baseline.get("expiry"))
        futures_job = pool.submit(_futures_snapshot, headers, now, keys=keys)
        try:
            options = option_job.result()
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            options = None
        try:
            futures = futures_job.result()
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            futures = {}
    boundary = opened + (DURATION if edge == "end" else timedelta())
    if options and not boundary <= datetime.fromisoformat(options["observed_at"]) < boundary + timedelta(minutes=1):
        options = None
    futures = {k:v for k,v in futures.items() if boundary-timedelta(seconds=30) <=
               datetime.fromisoformat(v["stamp"]) < boundary+timedelta(minutes=1)}
    if options or futures:
        save_state(db, scope, {"options": options, "futures": futures})
    return bool(options or futures)


def _positioning(db, opened):
    start = load_state(db, f"opening-pulse:{opened.date()}:start")
    end = load_state(db, f"opening-pulse:{opened.date()}:end")
    a, b = start.get("options"), end.get("options")
    option = None
    if a and b and a["expiry"] == b["expiry"] and a["strikes"].keys() == b["strikes"].keys():
        strikes = sorted(b["strikes"], key=lambda k: (abs(float(k) - b["spot"]), float(k)))[:5]
        option = {"start": a, "end": b, "changes": [
            (float(k), b["strikes"][k][0] - a["strikes"][k][0], b["strikes"][k][1] - a["strikes"][k][1])
            for k in sorted(strikes, key=float)]}
    futures = []
    for key, current in end.get("futures", {}).items():
        prior = start.get("futures", {}).get(key)
        if prior and prior["oi"] > 0:
            price = move(current["price"], prior["price"])
            oi = move(current["oi"], prior["oi"])
            label = {
                (True, True): "Long buildup", (False, True): "Short buildup",
                (True, False): "Short covering", (False, False): "Long unwinding",
            }[(price > 0, oi > 0)] if price and oi else "Mixed"
            futures.append({"name": current["name"], "price": price, "oi": oi, "label": label})
    return option, futures


def build_opening_pulse(db, opened):
    headers = _auth_headers(db)
    previous, calendar_issue = latest_completed_market_date(opened)
    if calendar_issue:
        previous = None
    bars = _index_bars(db, opened, previous, headers)
    if not (nifty := bars.get("Nifty 50")):
        return None
    sectors = [{"name": name, "label": label, "move": bars[name]["move"]}
               for name, label in SECTORS if bars.get(name)]
    memberships, stocks, sector_by_symbol = _stock_inputs(db, opened, previous, headers)
    leaders, laggards, covered, focus = _movers(db, opened, memberships, stocks, sector_by_symbol, sectors, nifty, headers)
    option, futures = _positioning(db, opened)
    nifty_members = sorted(
        ({"symbol": sym, "daily": stocks[sym]["daily"]} for sym in memberships["Nifty 50"]
         if sym in stocks and stocks[sym]["daily"] is not None),
        key=lambda row: (row["daily"], row["symbol"]),
    )
    return {"opened": opened, "closed": opened+DURATION, "bars": bars, "sectors": sectors,
            "sector_total": len(SECTORS), "nifty500": breadth(memberships["Nifty 500"], stocks),
            "nifty50": breadth(memberships["Nifty 50"], stocks), "options": option, "futures": futures,
            "leaders": leaders, "laggards": laggards, "fno_covered": covered,
            "fno_total": len(memberships["F&O Stocks"]), "focus": focus,
            "nifty_members_up": [r for r in reversed(nifty_members) if r["daily"] > 0][:2],
            "nifty_members_down": [r for r in nifty_members if r["daily"] < 0][:2]}


def dispatch(db, token, now):
    now = now.astimezone(INDIA_TIME)
    session = session_at(now)
    if not session:
        return {"status": "CLOSED"}
    opened = session.opens_at
    closed = opened + DURATION
    if not opened <= now <= closed + timedelta(minutes=4):
        return {"status": "OUTSIDE_WINDOW"}
    policy = get_or_create_market_pulse_policy(db)
    recipients = _eligible_recipients(db, policy) if policy.enabled and token else []
    if not recipients:
        return {"status": "NO_ENABLED_RECIPIENTS"}
    if opened <= now < opened+timedelta(minutes=1):
        return {"status": "OPENING_OBSERVATION" if _capture(db, opened, now, "start") else "OPENING_OBSERVATION_UNAVAILABLE"}
    if closed <= now < closed+timedelta(minutes=1):
        return {"status": "CLOSING_OBSERVATION" if _capture(db, opened, now, "end") else "CLOSING_OBSERVATION_UNAVAILABLE"}
    if now < closed+timedelta(minutes=1):
        return {"status": "WAITING_FOR_CLOSE"}

    key = f"opening-pulse:{opened.date()}"
    sent = set(db.execute(text("""
        SELECT recipient_id FROM india.telegram_deliveries WHERE event_key=:key AND status='SENT'
    """), {"key": key}).scalars())
    pending = {r.recipient_id for r in recipients} - sent
    if not pending:
        return {"status": "ALREADY_DELIVERED"}
    saved = load_state(db, key)
    if not saved:
        try:
            data = build_opening_pulse(db, opened)
        except NotConnectedError:
            data = None
        if now < closed+timedelta(minutes=3):
            if not data:
                return {"status": "WAITING_FOR_VERIFIED_CANDLE"}
            if not data["bars"].get("Nifty Bank") or len(data["sectors"]) < 14:
                return {"status": "WAITING_FOR_MAJOR_SECTOR_CANDLES"}
        saved = {"data": data}
        save_state(db, key, saved)
    photo = None
    if data := saved["data"]:
        from app.services.opening_pulse_image import render_opening_pulse
        photo = render_opening_pulse({**data, "opened": opened, "closed": closed})
        message = (f"TradON · Opening Pulse · {opened:%d %b %Y}\n"
                   f"First 15 minutes · {opened:%H:%M}–{closed:%H:%M} IST")
    else:
        message = (f"TradON · Opening Pulse · {opened:%d %b %Y}\n"
                   f"Opening data incomplete · {opened:%H:%M}–{closed:%H:%M} IST\n"
                   "The completed Nifty opening candle could not be verified.")
    result = _deliver_event(db, token, policy, event_key=key, category=LOG_CATEGORY,
                            message=message, recipient_ids=pending, photo=photo)
    return {"status": "PHOTO" if photo else "INCOMPLETE_NOTICE", **result}


if __name__ == "__main__":
    token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    with SessionLocal() as db:
        print(json.dumps(dispatch(db, token, datetime.now(INDIA_TIME))))
