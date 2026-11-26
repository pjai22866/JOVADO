"""Capture boundary evidence and prepare hourly image data without sending alerts."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import logging
from math import sqrt
from statistics import mean
from urllib.parse import quote

import httpx
from sqlalchemy import text

from app.core.config import settings
from app.db.base import SessionLocal
from app.domains.market_data.equity_sessions import EquitySessionPolicy, IST
from app.domains.technical_screener.hourly import HOUR, hourly_duration, read_hourly_closes, read_hourly_ohlc
from app.domains.technical_screener.ohlc import reference_dates
from app.engines.data.upstox.candles import HISTORICAL_CANDLE_URL, INTRADAY_CANDLE_URL, NotConnectedError, _auth_headers, _parse_candles
from app.services.home_market_sources import _master, normalise_upstox
from app.services.market_data_freshness import latest_completed_market_date
from app.services.opening_pulse import SECTORS, _futures_snapshot, _option_snapshot, move, number, opening_bar
from app.services.telegram_alerts import _deliver_event, get_or_create_market_pulse_policy
from app.services.telegram_intraday_monitor import RELATIVE_THRESHOLD_PP, load_state, morning_plan, save_state

log = logging.getLogger(__name__)

OPENING = timedelta(minutes=15)
CAPTURE = timedelta(minutes=1)
REPORT_DELAY = timedelta(minutes=3)
REPORT_WINDOW = timedelta(minutes=12)
BASELINE_COUNT = 20
INDEX_FUTURES = {"NIFTY", "BANKNIFTY"}
OPTION_INDICES = ("Nifty 50", "Nifty Bank")
MAJOR_INDICES = ("Nifty 50", "Nifty Bank", "Nifty Midcap 100", "Nifty Smallcap 250")
UNIVERSES = ("Nifty 50", "Nifty 200", "Nifty 500", "F&O Stocks")
POSITION_LABELS = {
    (True, True): "Long buildup", (False, True): "Short buildup",
    (True, False): "Short covering", (False, False): "Long unwinding",
}


def state_key(boundary, kind):
    return f"hourly-pulse:{boundary:%Y-%m-%d}:{boundary:%H%M}:{kind}"


def due_stage(now):
    """Regular, full continuous cash-market hours only."""
    now = now.astimezone(IST)
    try:
        session = EquitySessionPolicy().resolve("", now.date())
    except ValueError:
        return None
    start = session.opens_at
    if hourly_duration(start) != HOUR or start.strftime("%H:%M") != "09:15":
        return None
    for boundary in (start, start + OPENING):
        if boundary <= now < boundary + CAPTURE:
            return "derivatives", start, boundary
    boundary = start + ((now - start) // HOUR) * HOUR
    if not start < boundary <= session.continuous_close:
        return None
    if boundary <= now < boundary + CAPTURE:
        return "derivatives", start, boundary
    if boundary + REPORT_DELAY <= now < boundary + REPORT_DELAY + REPORT_WINDOW:
        return "report", start, boundary
    return None


def _safe_call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


def _contracts(db, day, now):
    choices = {}
    for item in _master("NSE"):
        name = item.get("underlying_symbol")
        expiry_ms = number(item.get("expiry"))
        if (name in INDEX_FUTURES and item.get("segment") == "NSE_FO" and item.get("instrument_type") == "FUT"
            and expiry_ms and datetime.fromtimestamp(expiry_ms/1000,IST).date() >= now.astimezone(IST).date()
            and (name not in choices or expiry_ms < choices[name]["expiry"])):
            choices[name] = item
    from app.services.hourly_pulse_futures import current_contracts
    stocks = current_contracts(now)
    indices = {row["instrument_key"]: {"name": name, "expiry": datetime.fromtimestamp(
        row["expiry"]/1000, IST).date().isoformat()} for name, row in choices.items() if name in INDEX_FUTURES}
    return {**stocks, **indices}


def _gift_open(headers, boundary):
    key = "GLOBAL_INDEX|SGX NIFTY"
    response = httpx.get("https://api.upstox.com/v2/market-quote/quotes", headers=headers,
                         params={"instrument_key":key}, timeout=4)
    response.raise_for_status()
    raw = next(iter(response.json().get("data", {}).values()), {})
    observed = datetime.now(IST)
    if raw.get("instrument_token") != key or not boundary <= observed < boundary+CAPTURE:
        return None
    snapshot = normalise_upstox("GIFT NIFTY",key,raw,observed)
    if snapshot.get("price") and boundary-CAPTURE <= datetime.fromisoformat(snapshot["as_of"]) <= observed:
        return {field:snapshot[field] for field in ("price","change_pct","as_of")}
    return None


def capture_derivatives(db, opened, boundary, now, headers):
    previous_day, issue = latest_completed_market_date(opened)
    anchor = load_state(db, state_key(opened + OPENING, "derivatives"))
    opening = load_state(db, f"opening-pulse:{opened.date()}:end")
    options = anchor.get("options", {})
    if "Nifty 50" not in options and opening.get("options"):
        options = {**options, "Nifty 50": opening["options"]}
    contracts = _safe_call(_contracts, db, previous_day if not issue else None, now) or {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        gift_job = pool.submit(_safe_call, _gift_open, headers, boundary) if opened == boundary else None
        from app.services.hourly_pulse_futures import fetch_futures
        futures_job = pool.submit(_safe_call, fetch_futures, headers, contracts)
        chain_jobs = {name: pool.submit(_safe_call, _option_snapshot, headers, now,
                                      options.get(name, {}).get("expiry") if options.get(name, {}).get("expiry","")>=now.date().isoformat() else None, name=name)
                      for name in OPTION_INDICES}
        chains = {name: result for name, job in chain_jobs.items() if (result := job.result())}
        futures = futures_job.result() or {}
        gift = gift_job.result() if gift_job else None
    observed = datetime.now(IST)
    chains = {name: chain for name, chain in chains.items()
              if boundary <= datetime.fromisoformat(chain["observed_at"]) < boundary + CAPTURE}
    futures = {key: {**value, **contracts[key]} for key, value in futures.items()
               if boundary <= observed < boundary + CAPTURE
               and boundary-CAPTURE <= datetime.fromisoformat(value["stamp"]) <= observed}
    return {"boundary": boundary.isoformat(), "observed_at": observed.isoformat(), "options": chains,
            "futures": futures, "futures_expected": len(contracts), "gift_nifty_open":gift}


def option_change(old, now):
    if (not old or not now or not old["strikes"] or old["expiry"] != now["expiry"]
        or old["strikes"].keys() != now["strikes"].keys()):
        return None
    rows = [{"strike": float(key), "call": values[0]-old["strikes"][key][0],
             "put": values[1]-old["strikes"][key][1]} for key, values in now["strikes"].items()]
    fields = ("observed_at", "support_strike", "resistance_strike", "pcr")
    return {"expiry": now["expiry"], "matched_strikes": len(rows),
            "previous": {f: old[f] for f in fields}, "latest": {f: now[f] for f in fields},
            "strikes": sorted(rows, key=lambda row: row["strike"])}


def futures_changes(before, after):
    output = {}
    for key in sorted(before.keys() & after.keys()):
        a, b = before[key], after[key]
        if a["name"] != b["name"] or a["expiry"] != b["expiry"]:
            continue
        price, oi = move(b["price"], a["price"]), move(b["oi"], a["oi"])
        if price is None or oi is None:
            continue
        hour_volume = b.get("volume")-a.get("volume") if b.get("volume") is not None and a.get("volume") is not None and b["volume"]>=a["volume"] else None
        output[key] = {"price": b["price"], "current_oi":b["oi"], "hour_volume":hour_volume,
                       "current_volume":b.get("volume"), "name": b["name"], "expiry": b["expiry"], "instrument_key": key, "price_pct": price,
                       "oi_pct": oi, "position": POSITION_LABELS[(price > 0, oi > 0)] if price and oi else "Mixed"}
    return output


def rank_changes(previous, current, available):
    """A missing input cannot turn an old match into a confirmed dropped name."""
    old_rank = {name: i for i, name in enumerate(previous, 1)}
    new_rank = {name: i for i, name in enumerate(current, 1)}
    return {
        "new": [name for name in current if name not in old_rank and name in available[0]],
        "dropped": [name for name in previous if name not in new_rank and name in available[1]],
        "unverified": [name for name in previous if name not in available[1]] +
                      [name for name in current if name not in available[0]],
        "moved": {name: old_rank[name]-new_rank[name] for name in current
                  if name in old_rank and old_rank[name] != new_rank[name]},
    }


def _bar_for(rows, stamp):
    match = [row for row in rows if row["ts"] == stamp]
    return opening_bar(match[0]) if len(match) == 1 else None


def _provider_hours(client, key, windows):
    def read(interval):
        url = INTRADAY_CANDLE_URL.format(instrument_key=quote(key, safe=""), unit="minutes", interval=interval)
        return _safe_call(lambda: _parse_candles(client.get(url))) or []

    rows = read("60")
    bars = {stamp: _bar_for(rows, stamp) for stamp in windows}
    if not all(bars.values()):
        quarters = read("15")
        for stamp, bar in bars.items():
            if not bar:
                bars[stamp] = _combine_bars([_bar_for(quarters, stamp + i*OPENING) for i in range(4)])
    return bars


def _combine_bars(bars):
    if not bars or not all(bars):
        return None
    volumes = [bar["volume"] for bar in bars]
    return opening_bar({"open": bars[0]["open"], "close": bars[-1]["close"],
                        "high": max(bar["high"] for bar in bars), "low": min(bar["low"] for bar in bars),
                        "volume": sum(volumes) if all(v is not None for v in volumes) else None})


def _provider_hour(client, key, opened):
    return _provider_hours(client, key, (opened,))[opened]


def _index_evidence(db, opened, previous_day, headers, *, windows=()):
    names = [*MAJOR_INDICES, "Nifty 200", "Nifty 500", *(name for name, _ in SECTORS)]
    keys = dict(db.execute(text("""
        SELECT index_name, upstox_instrument_key FROM india.indices
        WHERE index_name=ANY(:names) AND upstox_instrument_key IS NOT NULL
    """), {"names": names}).all())
    keys["India VIX"] = "NSE_INDEX|India VIX"
    closes = dict(db.execute(text("""
        SELECT index_name,value FROM india.index_value_history
        WHERE date=:date AND source='NIFTY_INDICES_OFFICIAL' AND index_name=ANY(:names)
    """), {"date": previous_day, "names": list(keys)}).all())
    with httpx.Client(headers=headers, timeout=4) as client, ThreadPoolExecutor(max_workers=8) as pool:
        def read_index(pair):
            name, key = pair
            if windows and name in OPTION_INDICES:
                hours = _provider_hours(client, key, windows)
                bar = hours[opened]
                session = _combine_bars(list(hours.values()))
                from app.services.hourly_candle_journey import fetch
                journey = fetch(client,key,windows,hours)
            else:
                bar = _provider_hour(client, key, opened)
                session = None
            if not bar:
                return name, None
            previous_close = closes.get(name)
            result = {**bar, "session_pct": move(bar["close"], previous_close)}
            if windows and name in OPTION_INDICES:
                result["candle_journey"] = journey
            if session:
                result["session_bar"] = {**session, "previous_close": number(previous_close),
                                         "session_pct": result["session_pct"]}
            return name, result

        return {name: result for name, result in pool.map(read_index, keys.items()) if result}


def _volume_slots(opened, offset):
    try:
        days = reference_dates(opened.date(), 26)
    except ValueError:
        return []
    slots = []
    for day in days:
        try:
            session = EquitySessionPolicy().resolve("", day)
        except ValueError:
            continue
        slot = session.opens_at + offset
        if hourly_duration(session.opens_at) == HOUR and slot + HOUR <= session.continuous_close:
            slots.append(slot)
    return slots[-BASELINE_COUNT:] if len(slots) >= BASELINE_COUNT else []


def _volume_baseline(client, key, slots):
    """Match the same provider, instrument and complete 60-minute slot."""
    wanted = set(slots)
    seen = {}
    first, last = slots[0].date(), slots[-1].date()
    while first <= last:
        end = min(first+timedelta(days=27), last)
        url = HISTORICAL_CANDLE_URL.format(instrument_key=quote(key, safe=""), unit="minutes", interval=60,
                                           from_date=first, to_date=end)
        returned = _safe_call(lambda: _parse_candles(client.get(url))) or []
        for row in returned:
            if row["ts"] not in wanted:
                continue
            bar = opening_bar(row)
            if not bar or not bar["volume"] or row["ts"] in seen:
                return None
            seen[row["ts"]] = bar["volume"]
        first = end+timedelta(days=1)
    return mean(seen.values()) if len(seen) == len(wanted) else None


def _volume_evidence(db, opened, session_start, candidates, futures_keys, headers):
    slots = _volume_slots(opened, opened-session_start)
    if not (candidates or futures_keys) or not slots:
        return {}, {}
    keys = dict(db.execute(text("""
        SELECT symbol,upstox_instrument_key FROM india.nse_symbols
        WHERE symbol=ANY(:symbols) AND upstox_instrument_key IS NOT NULL
    """), {"symbols": list(candidates)}).all())
    with httpx.Client(headers=headers, timeout=4) as client, ThreadPoolExecutor(max_workers=6) as pool:
        def read(item):
            name, key = item
            # Volumes must use the 60m endpoint on both legs.
            url = INTRADAY_CANDLE_URL.format(instrument_key=quote(key, safe=""), unit="minutes", interval=60)
            bar = _bar_for(_safe_call(lambda: _parse_candles(client.get(url))) or [], opened)
            baseline = _volume_baseline(client,key,slots) if bar and bar["volume"] else None
            return name, {"ratio":bar["volume"]/baseline, "volume":bar["volume"],
                          "baseline":baseline,"sessions":len(slots)} if baseline else None
        rows = {name: value for name,value in pool.map(read, {**keys, **futures_keys}.items()) if value is not None}
    return ({name:value for name,value in rows.items() if name in keys},
            {name:value for name,value in rows.items() if name in futures_keys})


def _cash_scope(db, day):
    cash = set(db.execute(text("""
        SELECT p.symbol FROM india.prices p JOIN india.nse_symbols s USING(symbol)
        WHERE p.date=:day AND s.upstox_instrument_key LIKE 'NSE_EQ|%'
    """), {"day":day}).scalars())
    memberships = {name:set() for name in (*UNIVERSES, *(name for name, _ in SECTORS))}
    for name, symbol in db.execute(text("""
        SELECT index_name,symbol FROM india.index_constituents WHERE index_name=ANY(:names)
    """), {"names":list(memberships)}):
        memberships[name].add(symbol)
    return cash, memberships


def _moves_for(db, symbols, windows, deadline):
    full = read_hourly_ohlc(db, symbols, windows, deadline)
    closes = read_hourly_closes(db, symbols, windows, deadline)
    output = {slot:{} for slot in windows}
    for symbol in symbols:
        for slot in windows:
            bar = full.get(symbol, {}).get(slot)
            if bar:
                output[slot][symbol] = move(float(bar.close), float(bar.open))

    return output, full, closes


def _breadth(moves, members, prior):
    matched = members & moves.keys()
    if prior is not None:
        matched &= prior.keys()
    def count(values):
        up = sum(values[s] > 0 for s in matched)
        down = sum(values[s] < 0 for s in matched)
        return {"up":up, "down":down, "flat":len(matched)-up-down}
    return {"latest":count(moves), "previous":count(prior) if prior is not None else None,
            "matched":len(matched), "universe":len(members)}


def _rank(values, up, limit=5):
    return sorted((name for name, value in values.items() if value*up > 0),
                  key=lambda name:(-up*values[name], name))[:limit]


def _gap_evidence(nifty, start, end, headers):
    prior = nifty.get("previous")
    gap = nifty.get("gap")
    if not prior or not gap:
        return None
    url = INTRADAY_CANDLE_URL.format(instrument_key=quote("NSE_INDEX|Nifty 50", safe=""),
                                     unit="minutes", interval=1)
    with httpx.Client(headers=headers, timeout=4) as client:
        items = _safe_call(lambda: _parse_candles(client.get(url))) or []
    bars = {item["ts"]:bar for item in items
            if start <= item["ts"] < end and (bar := opening_bar(item))}
    expected = [start+timedelta(minutes=i) for i in range(int((end-start).total_seconds())//60)]
    complete = True
    for stamp in expected:
        bar = bars.get(stamp)
        if not bar:
            complete = False
        elif (gap > 0 and bar["low"] <= prior) or (gap < 0 and bar["high"] >= prior):
            return {"filled":True,"exact_first_minute":complete,
                    "filled_by":(stamp+timedelta(minutes=1)).isoformat()}
    return {"filled":False,"exact_first_minute":None,"filled_by":None} if complete else None


def _participation_evidence(boundary):
    from app.services.home_market_map import home_api, recent

    snapshot = home_api("live")
    now = datetime.now(IST)
    if (not snapshot.get("usable") or snapshot.get("session_date")!=boundary.date().isoformat()
            or not recent(snapshot.get("checked_at"),now,45)):
        return []
    interest = (snapshot.get("intelligence") or {}).get("interest",[])
    # A Home observation is separate from the completed-hour candle. Keep
    # its provider time and use it only near this hourly report boundary.
    rows = []
    for row in interest:
        observed = row.get("as_of")
        if not recent(observed,now) or abs((datetime.fromisoformat(observed)-boundary).total_seconds())>300:
            continue
        daily = row.get("daily") or {}
        rows.append({"symbol":row["symbol"],"as_of":observed,"relative_volume":row.get("relative_volume"),
                     "pressure":(row.get("pressure") or {}).get("state"),
                     "delivery":daily.get("delivery"),"obv":daily.get("obv"),"daily_as_of":daily.get("as_of")})
        if len(rows)==2:
            break
    return rows


def build_report(db, session_start, boundary, headers):
    slot = boundary-HOUR
    deadline = boundary+REPORT_DELAY
    previous_day, issue = latest_completed_market_date(session_start)
    _, memberships = _cash_scope(db, previous_day if not issue else None)
    cash = memberships["Nifty 500"]
    symbols = sorted(set.union(*(memberships[name] for name in UNIVERSES)))
    windows = [session_start + i*HOUR for i in range(int((boundary-session_start)//HOUR))]
    moves, full, closes = _moves_for(db, symbols, windows, deadline)
    index_bars = _index_evidence(db,slot,previous_day if not issue else None,headers,windows=windows)
    earlier = load_state(db,state_key(slot,"report")) if slot > session_start else {}
    earlier = earlier.get("report",earlier) or {}
    prior_options = load_state(db,state_key(slot,"derivatives"))
    prior_indices = earlier.get("index",{})
    current = load_state(db,state_key(boundary,"derivatives"))
    anchor_time = session_start+HOUR
    anchor = load_state(db,state_key(anchor_time,"report")) if slot > session_start else {}
    anchor = anchor.get("report",anchor) or {}
    anchor_indices = (anchor.get("index",{}) or (prior_indices if slot == anchor_time
                      else _index_evidence(db,session_start,previous_day,headers))) if slot > session_start else {}
    anchor_derivatives = load_state(db,state_key(anchor_time,"derivatives"))
    anchor_options = anchor_derivatives.get("options",{})
    opening_key = session_start+OPENING
    opening = load_state(db,state_key(opening_key,"derivatives"))
    existing_open = load_state(db,f"opening-pulse:{session_start.date()}:end")
    opening_options = {**({"Nifty 50":existing_open["options"]} if existing_open.get("options") else {}),
                       **opening.get("options",{})}
    latest_options = current.get("options",{})
    latest_futures = futures_changes(prior_options.get("futures",{}),current.get("futures",{}))
    anchor_futures = futures_changes(anchor_derivatives.get("futures",{}),current.get("futures",{})) if slot > session_start else {}
    previous_futures = earlier.get("futures",{})
    for key, item in latest_futures.items():
        item["previous_position"] = previous_futures.get(key,{}).get("position")
    labels = {name: bar["move"] for name,bar in index_bars.items() if name in dict(SECTORS)}
    cash_moves = {s:v for s,v in moves[slot].items() if s in cash}
    futures_moves = {key:item["price_pct"] for key,item in latest_futures.items()
                     if item["name"] not in INDEX_FUTURES}
    basis = {"cash":cash_moves,"sectors":labels,"futures":futures_moves}
    ranks = {f"{name}_{side}":_rank(values, sign) for name,values in basis.items()
             for side,sign in (("up",1),("down",-1))}
    changes = {}
    if earlier:
        for name, values in basis.items():
            coverage = set(earlier.get("rank_coverage", {}).get(name,[])),set(values)
            for side in ("up","down"):
                key = f"{name}_{side}"
                changes[key] = rank_changes(earlier["ranks"].get(key,[]),ranks[key],coverage)
    volume_names = set(ranks["cash_up"]+ranks["cash_down"])
    futures_keys = {key:key for key in ranks["futures_up"]+ranks["futures_down"]}
    cash_volume, futures_volume = _volume_evidence(db,slot,session_start,volume_names,futures_keys,headers)
    benchmark = index_bars.get("Nifty 50", {}).get("move")
    plan = morning_plan(db,session_start.date(),previous_day).get("labels",{})
    sectors = [
        {"name":name,"move":value,"relative_pp":value-benchmark if benchmark is not None else None,
         "previous_move":prior_indices.get(name,{}).get("move"),
         "since_anchor":move(index_bars[name]["close"],anchor_indices.get(name,{}).get("close")),
         "members_covered":len(memberships[name] & cash_moves.keys()),
         "morning_plan":plan.get(name),
         "against_morning_plan": (
             (plan[name] == "LEADING" and value-benchmark <= -RELATIVE_THRESHOLD_PP)
             or (plan[name] == "WEAK" and value-benchmark >= RELATIVE_THRESHOLD_PP)
         ) if name in plan and benchmark is not None else None,
         "leaders":[{"symbol":s,"move":cash_moves[s]} for s in _rank(
             {s:cash_moves[s] for s in memberships[name] & cash_moves.keys()},1,2)],
         "laggards":[{"symbol":s,"move":cash_moves[s]} for s in _rank(
             {s:cash_moves[s] for s in memberships[name] & cash_moves.keys()},-1,2)]}
        for name,value in sorted(labels.items(),key=lambda pair:(-pair[1],pair[0]))
    ]
    nifty200 = memberships["Nifty 200"]
    session_ranges, new_highs, new_lows, evaluated = {}, [], [], set()
    checked_extremes = set()
    ranked_cash = set(ranks["cash_up"] + ranks["cash_down"])
    for symbol in symbols:
        history = full.get(symbol,{})
        if not all(stamp in history for stamp in windows):
            continue
        if symbol in ranked_cash:
            checked_extremes.add(symbol)
        bars = [history[stamp] for stamp in windows]
        first, latest = bars[0],bars[-1]
        high, low = max(b.high for b in bars), min(b.low for b in bars)
        if first.open == high or first.open == low:
            session_ranges[symbol] = {"open_is_high":first.open==high,"open_is_low":first.open==low}
        if symbol in nifty200 and len(bars)>1:
            evaluated.add(symbol)
            if latest.high > max(b.high for b in bars[:-1]): new_highs.append(symbol)
            if latest.low < min(b.low for b in bars[:-1]): new_lows.append(symbol)
    hidden = []
    for sector in sectors:
        for stock in (sector["leaders"] if sector["move"]<0 else sector["laggards"] if sector["move"]>0 else []):
            hidden.append({**stock,"sector":sector["name"],"sector_move":sector["move"]})
    watch_sectors = {symbol: [dict(name=name,move=labels[name]) for name in labels if symbol in memberships[name]]
                     for symbol in ranked_cash}
    opening_report = load_state(db,f"opening-pulse:{session_start.date()}").get("data") or {}
    nifty_open = opening_report.get("bars",{}).get("Nifty 50") or {}
    vix = index_bars.get("India VIX",{}).get("close")
    prev_close = nifty_open.get("previous")
    anchor_breadth = None
    if slot > session_start:
        scope = memberships["Nifty 500"]
        returns = {}
        for name in scope:
            series = full.get(name,{})
            if slot in series and session_start in series:
                returns[name] = move(float(series[slot].close),float(series[session_start].close))
        anchor_breadth = _breadth(returns,scope,None)
    report = {
        "window_open":slot.isoformat(),"boundary":boundary.isoformat(),"data_cutoff":deadline.isoformat(),
        "first_hour":slot == session_start, "anchor_index":anchor_indices,"anchor_breadth_1015":anchor_breadth,
        "index":index_bars,"previous_index":prior_indices,"opening_range":opening_report.get("bars",{}),
        "sector_rotation":sectors,"hidden_strength_weakness":hidden,"watch_sectors":watch_sectors,
        "participation":_participation_evidence(boundary),
        "gift_nifty_open":load_state(db,state_key(session_start,"derivatives")).get("gift_nifty_open"),
        "opening_gap":_gap_evidence(nifty_open,session_start,boundary,headers),
        "estimated_vix_points":prev_close*(vix/100)/sqrt(252) if prev_close and vix else None,
        "breadth":{name:_breadth(moves[slot],memberships[name],moves.get(slot-HOUR))
                   for name in ("Nifty 50","Nifty 200","Nifty 500")},
        "coverage":{"cash_universe":len(cash),"cash_ohlc":len(cash_moves), "stock_close":sum(slot in rows for rows in closes.values()),
                    "futures_pairs":len(latest_futures),"futures_quotes":len(current.get("futures",{})),
                    "sector_indices":len(labels),"option_quotes":len(latest_options)},
        "rank_coverage":{name:sorted(values) for name,values in basis.items()},"ranks":ranks,"rank_changes":changes,
        "cash_movers":{s:cash_moves[s] for s in ranks["cash_up"]+ranks["cash_down"]},
        "futures":latest_futures,"futures_anchor":anchor_futures,"options_latest":latest_options,
        "futures_symbols":{**earlier.get("futures_symbols",{}),**{key:r["name"] for key,r in latest_futures.items()}},
        "option_anchor":{name:option_change(anchor_options.get(name),latest_options.get(name))
                         if slot > session_start else None for name in OPTION_INDICES},
        "option_baselines":{label:{name:{"expiry":snapshot["expiry"]} for name,snapshot in snapshots.items()}
                            for label,snapshots in (("previous",prior_options.get("options",{})),("anchor",anchor_options))},
        "option_hour":{name:option_change(prior_options.get("options",{}).get(name),latest_options.get(name)) for name in OPTION_INDICES},
        "option_opening":{name:option_change(opening_options.get(name),latest_options.get(name)) for name in OPTION_INDICES},
        "cash_relative_volume":cash_volume,"futures_relative_volume":futures_volume,
        "open_extremes":session_ranges,"open_extremes_checked":sorted(checked_extremes),
        "new_extremes":{"coverage":len(evaluated),"universe":len(nifty200),"highs":new_highs,"lows":new_lows},
    }
    from app.services.oi_watch_levels import comparison
    report["oi_level_shifts"]={name:comparison(prior_options.get("options",{}).get(name),latest_options.get(name)) for name in OPTION_INDICES}
    from app.services.hourly_pulse_evidence import enrich_hourly_report, previous_day_levels
    try:
        report["previous_day_levels"] = previous_day_levels(db,previous_day,headers)
    except Exception:
        log.warning("Prior-day index levels unavailable")
    try:
        enrich_hourly_report(db,report,session_start,boundary,full,memberships,current,prior_options)
    except Exception:
        log.exception("Additional Hourly Pulse evidence is unavailable; retained core report")
    return report


def deliver_report(db, token, boundary, report):
    policy = get_or_create_market_pulse_policy(db)
    if not policy.enabled or not token:
        return {"status":"DELIVERY_DISABLED"}
    key = state_key(boundary,"telegram")
    title = f"TradON · Hourly Pulse · {boundary:%d %b %Y · %H:%M} IST"
    images = ()
    if report:
        from app.services.hourly_pulse_image import render_hourly_pulse
        images = render_hourly_pulse(report, boundary)
        caption = f"{title}\nCompleted hour · {datetime.fromisoformat(report['window_open']):%H:%M}–{boundary:%H:%M} IST"
    else:
        caption = f"{title}\nHourly data incomplete. The completed Nifty candle could not be verified."
    return _deliver_event(db,token,policy,event_key=key,category="MARKET_HOURLY_PULSE",message=caption,
                          photo=images[0] if len(images)==1 else None,album=images if len(images)>1 else ())


def run(db, now, *, send=False, token=None):
    due = due_stage(now)
    if due is None:
        from app.domains.research_v2.nse_calendar import nse_capital_market_manifest

        try:
            nse_capital_market_manifest(now.astimezone(IST).year)
        except ValueError:
            return {"status": "CALENDAR_UNAVAILABLE", "reason": "Verified NSE session calendar is unavailable."}
        return {"status":"OUTSIDE_WINDOW"}
    stage, session_start, boundary = due
    key = state_key(boundary,stage)
    stored = load_state(db,key)
    if stored:
        result = {"status":"ALREADY_STORED","key":key}
        if send and stage == "report":
            result["delivery"] = deliver_report(db,token,boundary,stored.get("report") if "report" in stored else stored)
        return result
    try:
        headers = _auth_headers(db)
    except NotConnectedError:
        headers = None
    if stage == "derivatives":
        if not headers:
            return {"status":"UPSTOX_NOT_CONNECTED","key":key}
        payload = capture_derivatives(db,session_start,boundary,now,headers)
        if not (payload["options"] or payload["futures"]):
            return {"status":"DERIVATIVES_UNAVAILABLE","key":key}
        save_state(db,key,payload)
        return {"status":"STORED","key":key,"options":len(payload["options"]),"futures":len(payload["futures"])}
    report = build_report(db,session_start,boundary,headers) if headers else None
    ready = bool(report and report["index"].get("Nifty 50"))
    if not ready:
        if not send or now < boundary+REPORT_DELAY+REPORT_WINDOW-timedelta(minutes=1):
            return {"status":"NIFTY_HOUR_UNAVAILABLE","key":key}
        report = None
    save_state(db,key,report if ready else {"report":None})
    counts = report["coverage"] if ready else {}
    result = {"status":"STORED" if ready else "INCOMPLETE","key":key,**counts}
    if send:
        result["delivery"] = deliver_report(db,token,boundary,report)
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--send",action="store_true")
    args = parser.parse_args()
    token = settings.telegram_bot_token.get_secret_value() if args.send and settings.telegram_bot_token else None
    with SessionLocal() as db:
        print(json.dumps(run(db,datetime.now(IST),send=args.send,token=token)))
