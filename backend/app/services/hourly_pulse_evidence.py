"""Timed additional evidence for the four-page Hourly Pulse."""
from datetime import datetime, timedelta
import logging
from urllib.parse import quote

import httpx
from sqlalchemy import text

from app.engines.data.upstox.candles import HISTORICAL_CANDLE_URL, _parse_candles
from app.services.hourly_pulse_insights import active_futures, alerts, bias, chain_totals, timeline_row

log=logging.getLogger(__name__)


def _day_participation(full, members, windows):
    counted={"up":0,"down":0,"flat":0}
    volume={"up":0.0,"down":0.0,"flat":0.0,"covered":0,"scope":"Latest hour"}
    for symbol in members:
        bars=full.get(symbol,{})
        if all(stamp in bars for stamp in windows):
            first,last=bars[windows[0]],bars[windows[-1]]
            key="up" if last.close>first.open else "down" if last.close<first.open else "flat"
            counted[key]+=1
        if windows[-1] in bars:
            latest=bars[windows[-1]]
            if latest.volume is not None and latest.volume>=0:
                key="up" if latest.close>latest.open else "down" if latest.close<latest.open else "flat"
                volume[key]+=float(latest.volume)
                volume["covered"]+=1
    return {"latest":counted,"previous":None,"matched":sum(counted.values()),
            "universe":len(members),"scope":"Since 09:15"},volume


def previous_day_levels(db, day, headers):
    from app.services.hourly_pulse import OPTION_INDICES, _safe_call, opening_bar
    keys=dict(db.execute(text("""SELECT index_name,upstox_instrument_key FROM india.indices
        WHERE index_name=ANY(:names) AND upstox_instrument_key IS NOT NULL"""),{"names":list(OPTION_INDICES)}).all())
    result={}
    if not day or not headers:
        return result
    with httpx.Client(headers=headers,timeout=4) as client:
        for name,key in keys.items():
            url=HISTORICAL_CANDLE_URL.format(instrument_key=quote(key,safe=""),unit="days",interval=1,
                                             from_date=day,to_date=day)
            values=_safe_call(lambda:_parse_candles(client.get(url))) or []
            exact=[row for row in values if row["ts"].date()==day]
            if len(exact)==1 and (bar:=opening_bar(exact[0])):
                result[name]={**bar,"date":day.isoformat()}
    return result


def enrich_hourly_report(db, report, session_start, boundary, full, memberships, current, previous):
    from app.services.hourly_pulse import HOUR, OPTION_INDICES, option_change, state_key
    from app.services.telegram_intraday_monitor import load_state

    windows=[session_start+i*HOUR for i in range((boundary-session_start)//HOUR)]
    report["breadth_day"]={}
    for name in ("Nifty 50","Nifty 200","Nifty 500"):
        breadth,volume=_day_participation(full,memberships[name],windows)
        report["breadth_day"][name]=breadth
        if name=="Nifty 500":
            report["volume_breadth"]=volume
    # Compare identical keys/expiry and reject missing, changed or rolled contracts.
    day_open=load_state(db,state_key(session_start,"derivatives"))
    report["option_day"]={name:option_change(day_open.get("options",{}).get(name),
                            current.get("options",{}).get(name)) for name in OPTION_INDICES}
    report["option_metrics"]={name:chain_totals(report.get("options_latest",{}).get(name)) for name in OPTION_INDICES}
    report["futures_current"]=current.get("futures",{})
    report["futures_previous"]=previous.get("futures",{})
    baseline=day_open
    baseline_label="09:15"
    if not day_open.get("futures"):
        baseline=load_state(db,state_key(session_start+HOUR,"derivatives"))
        baseline_label="10:15"
    for key,row in report.get("futures",{}).items():
        opening=baseline.get("futures",{}).get(key)
        latest=current.get("futures",{}).get(key)
        if opening and latest and opening["name"]==latest["name"] and opening["expiry"]==latest["expiry"] and opening["oi"]>0:
            row["since_open_oi_pct"]=100*(latest["oi"]/opening["oi"]-1)
            row["oi_baseline_time"]=baseline_label
    report["active_futures"]=active_futures(report)
    timeline=[]
    leadership=[]
    sector_snapshots=[]
    def remember_leader(snapshot):
        sectors=[r for r in snapshot.get("sector_rotation",[]) if r.get("relative_pp") is not None]
        if sectors:
            leader=max(sectors,key=lambda r:r["relative_pp"])
            leadership.append({"time":datetime.fromisoformat(snapshot["boundary"]).strftime("%H:%M"),
                               "leader":leader["name"].removeprefix("Nifty ")})
    point=session_start+HOUR
    while point<boundary:
        stored=load_state(db,state_key(point,"report"))
        earlier=stored.get("report",stored) or {}
        if earlier.get("boundary")==point.isoformat():
            timeline.append(timeline_row(earlier))
            remember_leader(earlier)
            sector_snapshots.append(earlier)
        else:
            timeline.append({"boundary":point.isoformat(),"breadth_scope":"Since 09:15"})
        point+=HOUR
    timeline.append(timeline_row(report))
    remember_leader(report)
    sector_snapshots.append(report)
    from app.services.hourly_sector_shift import sector_shift
    report["sector_shift"]=sector_shift(sector_snapshots)
    from app.services.hourly_sector_shift import read_daily_continuity
    try:
        with db.begin_nested():
            report["sector_daily_continuity"]=read_daily_continuity(db,session_start.date(),[r["name"] for r in report.get("sector_rotation",[])])
    except Exception:
        report["sector_daily_continuity"]={}
        log.warning("Official sector daily continuity unavailable; retained hourly evidence")
    report["sector_leadership_history"]=leadership
    report["day_timeline"]=timeline
    report["alerts"]=alerts(report)
    report["bias"]=bias(report)

    from app.services.market_data_freshness import latest_completed_market_date
    expected,_=latest_completed_market_date(session_start)
    # All cash flow references retain their explicit completed-session date.
    try:
        with db.begin_nested():
            row=db.execute(text("SELECT date,fii_net,dii_net FROM india.fii_dii WHERE date=:day"),
                           {"day":expected}).mappings().first()
            if row:
                report["previous_cash_flows"]={"date":str(row["date"]),"fii":float(row["fii_net"]),"dii":float(row["dii_net"])}
    except Exception:
        log.warning("Hourly prior-session FII/DII reference unavailable")
