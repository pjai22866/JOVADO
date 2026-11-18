"""Private Stock Price Action Telegram reports using verified cash-market data."""
from collections import defaultdict
from datetime import timedelta
from math import isfinite
from statistics import mean
from types import SimpleNamespace

from sqlalchemy import text

from app.domains.technical_screener.hourly import read_complete_minute_bars
from app.domains.technical_screener.ohlc import reference_dates
from app.engines.data.upstox.quotes import quote_timestamp
from app.services.sector_rotation_price_action import fno_membership, price_action, stock_bars
from app.services.telegram_alerts import _deliver_event

BAR = timedelta(minutes=15)
DIGEST_INTERVAL = BAR * 3
SETTLE = timedelta(minutes=2)
DIGEST_DELAY_LIMIT = timedelta(minutes=13)
MIN_TURNOVER = 200_000_000
EVENT_DELAY = timedelta(minutes=45)
EVENT_CAP = 3
TITLE = "TradON · Stock Radar"


def due_digest(session, now):
    """Target closes 45m apart and let the five-minute worker settle the feed."""
    first = session.opens_at + BAR
    elapsed = now - SETTLE - first
    if elapsed < timedelta(0) or now >= session.closes_at:
        return None
    close = first + (elapsed // DIGEST_INTERVAL) * DIGEST_INTERVAL
    return close if now-close < DIGEST_DELAY_LIMIT else None


def _verified_prices(db, day):
    dates = reference_dates(day,21)
    prices = defaultdict(dict)
    query = text("""
        WITH liquid AS (
            SELECT symbol
            FROM india.prices
            WHERE date=ANY(:liquidity_dates) AND close>0 AND close<'Infinity'::numeric AND volume>0
            GROUP BY symbol
            HAVING count(*)=20 AND avg(close*volume)>=:minimum
        )
        SELECT p.symbol,p.date,p.high,p.low,p.close
        FROM india.prices p JOIN liquid USING(symbol)
        WHERE p.date=ANY(:dates) AND p.high>0 AND p.high<'Infinity'::numeric
          AND p.low>0 AND p.low<=p.high AND p.close BETWEEN p.low AND p.high
    """)
    for row in db.execute(query,{"liquidity_dates":dates[-20:],"dates":dates,"minimum":MIN_TURNOVER}).mappings():
        prices[row["symbol"]][row["date"]] = row
    return dates,prices


def _daily_context(db, day):
    dates,prices = _verified_prices(db,day)
    setup_days = dates[-2:]
    evidence = defaultdict(list)
    for row in db.execute(text("""
        SELECT symbol,as_of_date,'Inside Bar' AS label FROM india.inside_bar_alerts WHERE as_of_date=ANY(:days)
        UNION ALL
        SELECT symbol,as_of_date,'Daily VCP' FROM india.vcp_daily_alerts WHERE as_of_date=ANY(:days)
    """),{"days":setup_days}).mappings():
        evidence[(row["symbol"],row["as_of_date"])].append(row["label"])
    completed_flow = {r["symbol"]:r for r in db.execute(text("""
        SELECT symbol,obv_trend,deliv_state FROM india.scan_hub_symbol_context WHERE date=:date
    """),{"date":dates[-1]}).mappings()}
    universe = {}
    watch = {}
    for symbol,history in prices.items():
        window = [history.get(d) for d in dates[-20:]]
        if not all(window):
            continue
        flow = completed_flow.get(symbol,{})
        universe[symbol] = {"sma":float(mean(row["close"] for row in window)),
                            "obv":flow.get("obv_trend"),"delivery":flow.get("deliv_state")}
        for age,setup_day in enumerate(reversed(setup_days),1):
            stored = history.get(setup_day)
            previous = [history.get(d) for d in dates if d<setup_day][-6:]
            if not stored:
                continue
            tags = list(evidence[(symbol,setup_day)])
            high,low = stored["high"],stored["low"]
            if len(previous)==6 and all(previous) and all(high-low < row["high"]-row["low"] for row in previous):
                tags.insert(0,"NR7")
            if tags:
                watch[symbol] = {"tags":tags,"high":float(high),"low":float(low),"age":age,
                                 "date":setup_day.isoformat()}
                break
        if symbol not in watch and all(history.get(d) for d in dates):
            prior = [history[d] for d in dates[:-1]]
            high,low = max(row["high"] for row in prior),min(row["low"] for row in prior)
            close = history[dates[-1]]["close"]
            if low<=close<=high and min(high/close-1,1-low/close)<=.015:
                watch[symbol] = {"tags":["Near 20-session range"],"high":float(high),"low":float(low),
                                 "age":1,"date":dates[-1].isoformat()}
    return {"date":dates[-1].isoformat(),"universe":universe,"watch":watch}


def _fresh(row, now, through):
    stamp = quote_timestamp(row.get("as_of"))
    value = row.get("change_pct")
    return (stamp is not None and through <= stamp <= now+timedelta(seconds=5)
            and now-stamp <= timedelta(minutes=2) and isinstance(value,(int,float)) and isfinite(value)
            and isinstance(row.get("price"),(int,float)) and row["price"]>0)


def _evaluate(symbol, quote, bars, setup):
    opening = bars[0]
    previous = bars[-2] if len(bars)>1 else None
    latest = bars[-1]
    checks = price_action(bars,traded=True)
    result = {"symbol":symbol,"price":quote["price"],"change_pct":quote["change_pct"],
              "sector":quote.get("sector_index") or quote.get("sector"),"vs_sector":quote.get("vs_sector_pp"),
              "vs_nifty":quote.get("vs_nifty_pp"),"above_vwap":quote.get("above_vwap"),
              "rvol":quote.get("relative_volume"),"signal":checks["streak"],"status":None,"level":None,
              "priority":0,"event":None}
    if opening:
        result["from_open"] = 100*(quote["price"]/float(opening.open)-1)
    if not latest:
        return result
    body = float(100*(latest.close/latest.open-1))
    result["bar_move"] = body
    if setup and previous:
        for name,sign in (("high",1),("low",-1)):
            level = setup[name]
            if sign*(float(previous.close)-level)<=0<sign*(float(latest.close)-level):
                result.update(status="Watchlist Break" if sign>0 else "Watchlist Breakdown",
                              level=level,priority=4,event="watch:"+name,from_watch=True)
                return result
    opening_signal = checks.get("opening")
    if opening_signal and opening_signal != "—":
        result.update(status=opening_signal,level=checks.get("level"),priority=3)
    history = [float(100*(bar.high-bar.low)/bar.open) for bar in bars[:-1] if bar]
    usual = mean(history[-6:]) if len(history)>=3 else None
    relative = abs(body)/usual if usual else None
    if (abs(body)>=1 and (result["rvol"] or 0)>=1.5 and
        (relative is None or relative>=1.5)):
        result["event"] = "surge:up" if body>0 else "surge:down"
        result["priority"] = max(result["priority"],2)
        result["status"] = result["status"] or "15m Surge"
    elif not result["status"] and checks.get("vwap") not in (None,"—"):
        result.update(status=checks["vwap"],priority=2)
    elif not result["status"] and checks["streak"] in ("3 Green","3 Red"):
        result.update(status=checks["streak"],priority=1)
    if opening_signal and opening_signal.startswith("OR ") and (result["rvol"] or 0)>=1.5:
        result["event"] = "opening:"+opening_signal
    if len(bars)==1 and not result["status"] and (result["rvol"] or 0)>=1.5:
        result.update(status="Opening activity",priority=1)
    return result


def _ranked(rows):
    return sorted(rows,key=lambda r:(-r["priority"],-(r["rvol"] or 0),-abs(r.get("bar_move",0)),r["symbol"]))


def _report(db, snapshot, raw, context, session, through, now):
    universe = context["universe"]
    windows = [session.opens_at+i*BAR for i in range((through-session.opens_at)//BAR)]
    quotes = {row["symbol"]:row for row in raw if row["symbol"] in universe and _fresh(row,now,through)}
    if not windows or not quotes:
        return None
    histories = stock_bars(db, sorted(quotes), windows, now)
    incomplete = [symbol for symbol in quotes if len(histories[symbol]) < len(windows)]
    if incomplete:
        read_complete_minute_bars(db,incomplete,windows,now,histories,duration=BAR,
                                  allow_zero_volume=True,bulk=True)
    if not any(histories[symbol].get(windows[-1]) for symbol in quotes):
        return None
    rows = [_evaluate(symbol,row,[histories[symbol].get(t) for t in windows],context["watch"].get(symbol))
            for symbol,row in quotes.items()]
    technical = _ranked(rows)
    active = [r for r in technical if r["priority"]]
    gainers = sorted((r for r in rows if r["change_pct"]>0),key=lambda r:-r["change_pct"])
    losers = sorted((r for r in rows if r["change_pct"]<0),key=lambda r:r["change_pct"])
    watch = []
    for symbol, setup in context["watch"].items():
        quote = quotes.get(symbol)
        if not quote or quote["price"]>setup["high"] or quote["price"]<setup["low"]:
            continue
        distance = 100*min(setup["high"]/quote["price"]-1,1-setup["low"]/quote["price"])
        watch.append({"symbol":symbol,"distance":distance,**setup,**universe[symbol],
                      "above_sma":quote["price"]>universe[symbol]["sma"]})
    watch.sort(key=lambda row:(row["distance"],row["symbol"]))
    sectors = snapshot["rows"]
    return {"through":through.isoformat(),"checked":len(rows),"total":len(universe),
            "confirmed":sum(histories[symbol].get(windows[-1]) is not None for symbol in quotes),
            "up":len(gainers),"down":len(losers),"flat":len(rows)-len(gainers)-len(losers),
            "gainers":gainers[:5],"losers":losers[:5],"active":active[:6],"watch":watch[:5],
            "events":[r for r in active if r["event"]],
            "leaders":sorted((r for r in sectors if r["relative_pp"]>0),key=lambda r:-r["relative_pp"])[:3],
            "weak":sorted((r for r in sectors if r["relative_pp"]<0),key=lambda r:r["relative_pp"])[:3],
            "baseline":context["date"],"opening":len(windows)==1}


def _sent(result):
    return not result["failed"] and result["sent"]+result["skipped"]>0


def _fno_flags(state, report, day):
    visible = {r["symbol"] for name in ("gainers","losers","active","watch","events") for r in report[name]}
    known = state.setdefault("fno",{})
    missing = visible-known.keys()
    if missing:
        known.update(fno_membership(missing,day))
    return known


def run_stock_price_action(db, token, policy, snapshot, raw, session, now):
    from app.services.stock_price_action_image import render_stock_price_action
    from app.services.telegram_intraday_monitor import load_state, save_state

    if not policy.personal_enabled or not raw or not session.opens_at+BAR+SETTLE <= now < session.closes_at:
        return
    scope = f"stock-price-action:{session.trading_date}"
    state = load_state(db,scope)
    current = session.opens_at+((now-SETTLE-session.opens_at)//BAR)*BAR
    slot = due_digest(session,now)
    slot_key = slot.isoformat() if slot else None
    need_digest = slot_key is not None and state.get("sent_digest")!=slot_key
    need_events = state.get("checked_bar")!=current.isoformat()
    if not (need_digest or need_events):
        return
    if "daily" not in state:
        state["daily"] = _daily_context(db,session.trading_date)
        if not state["daily"]["universe"]:
            return
        save_state(db,scope,state)
    personal = SimpleNamespace(personal_enabled=policy.personal_enabled,group_enabled=False)
    if need_digest:
        report = _report(db,snapshot,raw,state["daily"],session,slot,now)
        if report:
            flags = _fno_flags(state,report,session.trading_date)
            report["previous"] = state.get("previous_digest")
            report["changes"] = [r for r in report["active"] if r["status"] != state.get("previous_status",{}).get(r["symbol"])]
            image = render_stock_price_action(report,flags)
            label = "Opening Focus" if report["opening"] else "45m Update"
            result = _deliver_event(db,token,personal,event_key=f"{scope}:digest:{slot_key}",
                category="STOCK_PRICE_ACTION",message=f"{TITLE}\n{label} · Candles through {slot:%H:%M} IST",photo=image)
            if _sent(result):
                state["sent_digest"] = slot_key
                state["previous_digest"] = slot_key
                state["previous_status"] = {r["symbol"]:r["status"] for r in report["active"]}
                save_state(db,scope,state)
    if not need_events or current==session.opens_at+BAR:
        return
    report = _report(db,snapshot,raw,state["daily"],session,current,now)
    if not report:
        return
    flags = _fno_flags(state,report,session.trading_date)
    last = state.setdefault("last_event",{})
    sent = 0
    failed = False
    for row in report["events"]:
        symbol = row["symbol"]
        previous = last.get(symbol,{})
        if previous.get("kind")==row["event"] and now.timestamp()-previous["at"]<EVENT_DELAY.total_seconds():
            continue
        if sent>=EVENT_CAP:
            break
        evidence = [f"15m {row['bar_move']:+.2f}%"]
        if row["level"] is not None:
            evidence.append(f"Level ₹{row['level']:,.2f}")
        if row["rvol"] is not None:
            evidence.append(f"RVOL {row['rvol']:.2f}×")
        if row.get("from_watch"):
            evidence.append("From 2-session watchlist")
        badge = " · F&O" if flags.get(symbol) else ""
        message = (f"{TITLE} Alert\n{symbol}{badge} · {row['status']}\n"
                   f"Closed candle {current:%H:%M} IST · "+" · ".join(evidence))
        outcome = _deliver_event(db,token,personal,event_key=f"{scope}:{current.isoformat()}:{symbol}:{row['event']}",
            category="STOCK_PRICE_ACTION_MOVE",message=message)
        if _sent(outcome):
            last[symbol] = {"at":now.timestamp(),"kind":row["event"]}
            sent+=1
        else:
            failed = True
    if not failed:
        state["checked_bar"] = current.isoformat()
    save_state(db,scope,state)
