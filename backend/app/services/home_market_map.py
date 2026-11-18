"""Scheduled Telegram maps based on the same dated Home projections."""
import argparse
from datetime import datetime, time, timedelta
import json

import httpx
from sqlalchemy import text

from app.core.config import settings
from app.db.base import SessionLocal
from app.domains.fno_metrics import futures_changes, previous_exchange_session
from app.domains.market_data.equity_sessions import EquitySessionPolicy, IST
from app.engines.data.upstox.candles import NotConnectedError, _auth_headers
from app.engines.data.upstox.quotes import quote_timestamp
from app.services.home_closing import numeric
from app.services.hourly_pulse import INDEX_FUTURES, MAJOR_INDICES, _contracts, _futures_snapshot
from app.services.telegram_alerts import _deliver_event, get_or_create_market_pulse_policy
from app.services.telegram_intraday_monitor import load_state, save_state

LIVE_TIMES = (time(11,45), time(13,45))
CLOSING_TIME = time(15,40)


def due_slot(now):
    now = now.astimezone(IST)
    try:
        session = EquitySessionPolicy().resolve("",now.date())
    except ValueError:
        return None
    for slot in LIVE_TIMES:
        start = datetime.combine(now.date(),slot,IST)
        if session.opens_at <= start <= now < min(start+timedelta(minutes=3),session.continuous_close):
            return slot.strftime("%H%M")
    if (session.daily_final_at <= now
            and datetime.combine(now.date(),CLOSING_TIME,IST) <= now
            < datetime.combine(now.date(),time(21,31),IST)):
        return "close"
    return None


def home_api(resource):
    try:
        response = httpx.get(f"http://127.0.0.1:8021/api/home/{resource}",timeout=6)
        response.raise_for_status()
        value = response.json()
        return value if isinstance(value,dict) else {}
    except (httpx.HTTPError,ValueError):
        return {}


def recent(stamp, now, seconds=120):
    value = quote_timestamp(stamp)
    return bool(value and value.astimezone(IST).date()==now.astimezone(IST).date()
                and -5 <= (now-value).total_seconds() <= seconds)


def _index_reference(db, day, previous, live):
    """Only the same active index futures contract and expiry may be compared."""
    if not previous:
        return []
    if live:
        try:
            headers = _auth_headers(db)
            keys = {key:value for key,value in _contracts(db,previous,day).items() if value["name"] in INDEX_FUTURES}
            quotes = _futures_snapshot(headers,day,keys={key:value["name"] for key,value in keys.items()}) if keys else {}
        except (httpx.HTTPError,NotConnectedError,ValueError,KeyError,TypeError):
            return []
        latest = [{"symbol":keys[key]["name"],"expiry":keys[key]["expiry"],"close":row["price"],"oi":row["oi"]}
                  for key,row in quotes.items() if recent(row["stamp"],datetime.now(IST))]
    else:
        latest = db.execute(text("""
            SELECT DISTINCT ON (symbol) symbol, expiry, close, oi FROM india.fo_oi
            WHERE date=:day AND instrument IN ('IDF','FUTIDX') AND symbol IN ('NIFTY','BANKNIFTY') AND expiry>=:day
            ORDER BY symbol, expiry
        """),{"day":day.date()}).mappings().all()
    old = db.execute(text("""
        SELECT symbol, expiry, close, oi FROM india.fo_oi
        WHERE date=:day AND instrument IN ('IDF','FUTIDX') AND symbol IN ('NIFTY','BANKNIFTY')
    """),{"day":previous}).mappings().all()
    reference = {(r["symbol"],str(r["expiry"])):r for r in old}
    rows = []
    for r in latest:
        other = reference.get((r["symbol"],str(r["expiry"])))
        if other:
            values = futures_changes(r["close"],other["close"],r["oi"],other["oi"])
            if values["group"]!="UNAVAILABLE":
                rows.append({"symbol":r["symbol"],**values})
    return rows


def build_map(db, now, slot):
    closing = slot=="close"
    today = now.astimezone(IST).date()
    day = today.isoformat()
    previous = previous_exchange_session(today)
    home = home_api("overview" if closing else "live")
    snapshot = home.get("closing",{}) if closing else home
    if str(snapshot.get("session_date"))!=day or not snapshot.get("usable"):
        return None
    if closing:
        if not snapshot.get("fresh") or str(snapshot.get("previous_session"))!=str(previous):
            return None
        eligible = lambda r: str(r.get("as_of"))==day
    else:
        if (snapshot.get("cache_status")!="READY" or not snapshot.get("is_market_open")
                or not recent(snapshot.get("checked_at"),now,45)):
            return None
        eligible = lambda r: recent(r.get("as_of"),now)
    indices = [{"name":r["name"],"change_pct":numeric(r.get("change_pct")),"category":r.get("category")}
               for r in snapshot.get("indices",[]) if eligible(r)
               and (not closing or str(r.get("previous_session"))==str(previous))
               and numeric(r.get("change_pct")) is not None]
    benchmark = next((r for r in indices if r["name"]=="Nifty 50"),None)
    stocks = [{"symbol":r["symbol"],"change_pct":numeric(r.get("change_pct"))}
              for r in snapshot.get("heatmap",[])[:36] if eligible(r) and numeric(r.get("change_pct")) is not None]
    if not benchmark or not stocks:
        return None
    if closing:
        raw = [r for r in home.get("fno",[]) if str(r.get("as_of"))==day]
    else:
        fo = home_api("fno-live")
        raw = fo.get("rows",[]) if (fo.get("usable") and fo.get("session_date")==day
                                     and recent(fo.get("checked_at"),now,60)) else []
        raw = [r for r in raw if recent(r.get("quote_as_of") or r.get("as_of"),now)]
    futures = [
        {"symbol":r["symbol"],"price_change_pct":numeric(r.get("price_change_pct")) if valid else None,
         "oi_change_pct":numeric(r.get("oi_change_pct")) if valid else None,
         "group":r["group"] if valid else "UNAVAILABLE"}
        for r in raw for valid in (bool(previous and str(r.get("previous_session"))==str(previous)
                                     and r.get("classification_verified",True) and r.get("group")!="UNAVAILABLE"),)
    ]
    return {
        "slot":slot,"session_date":day,"as_of":snapshot.get("as_of") or now.isoformat(),
        "observed_at":now.isoformat(),"previous_session":str(previous) if previous else None,
        "indices":indices,"stocks":stocks,"futures":futures,"index_futures":_index_reference(db,now,previous,not closing),
        "breadth":{key:snapshot.get(key) for key in ("advances","declines","covered","universe")},
    }


def compare_map(current, prior):
    if not prior or current["session_date"]!=prior.get("session_date"):
        return None
    before = {r["name"]:r["change_pct"] for r in prior["indices"]}
    after = {r["name"]:r["change_pct"] for r in current["indices"]}
    if "Nifty 50" not in before or "Nifty 50" not in after:
        return None
    common = before.keys() & after.keys()
    sector_names = {r["name"] for r in current["indices"] if r.get("category")=="Sector"}
    leader = max(common & sector_names,key=lambda name:after[name]-before[name],default=None)
    return {
        "prior_slot":prior["slot"],"nifty_pp":after["Nifty 50"]-before["Nifty 50"],
        "sector":leader,"sector_pp":after[leader]-before[leader] if leader else None,
    }


def run(db, now, *, send=False, token=None):
    slot = due_slot(now)
    if not slot:
        return {"status":"NOT_DUE"}
    day = now.astimezone(IST).date().isoformat()
    key = f"home-market-map:{day}:{slot}"
    policy = get_or_create_market_pulse_policy(db) if send else None
    if send and (not token or not policy.enabled):
        return {"status":"DISABLED","event":key}

    stored = load_state(db,key)
    if stored.get("delivered"):
        return {"status":"ALREADY_SENT","event":key}
    data = stored.get("data") or build_map(db,now,slot)
    if not data:
        return {"status":"WAITING_FOR_VERIFIED_SNAPSHOT","event":key}
    if "comparison" not in data:
        prior_slots = {"1145":(),"1345":("1145",),"close":("1345","1145")}[slot]
        prior = next((p["data"] for s in prior_slots if (p:=load_state(db,f"home-market-map:{day}:{s}")).get("delivered")),None)
        data["comparison"] = compare_map(data,prior)
    if not send:
        return {"status":"PREVIEW_READY","event":key,"data":data}

    from app.services.home_market_map_image import render_market_map

    save_state(db,key,{"data":data})
    photo = render_market_map(data)
    title = "Closing Market Map" if slot=="close" else "Home Market Map"
    delivery = _deliver_event(db,token,policy,event_key=key,category="HOME_MARKET_MAP",
                              message=f"TradON · {title} · {day}",photo=photo)
    if not delivery["failed"] and delivery["sent"]+delivery["skipped"]:
        save_state(db,key,{"data":data,"delivered":True})
    return {"status":"PROCESSED","event":key,"delivery":delivery}


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--send",action="store_true")
    args = parser.parse_args()
    token = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    with SessionLocal() as db:
        print(json.dumps(run(db,datetime.now(IST),send=args.send,token=token),default=str))
