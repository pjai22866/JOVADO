"""Derived Hourly Pulse evidence over saved, explicitly timed snapshots."""
from datetime import datetime
from math import isfinite

from app.domains.option_metrics import option_oi_metrics
from app.services import hourly_pulse_config as config


def numeric(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and isfinite(value)


def change(value, before):
    return 100*(value/before-1) if numeric(value) and numeric(before) and before>0 else None


def chain_totals(chain):
    strikes = (chain or {}).get("strikes") or {}
    if not strikes:
        return None
    rows=[]
    try:
        for strike, legs in strikes.items():
            if len(legs)!=2 or any(not numeric(v) or v<0 for v in legs):
                return None
            rows.append({"strike":float(strike),"call":{"oi":legs[0]},"put":{"oi":legs[1]}})
        result=option_oi_metrics(rows,identity="hourly",as_of=chain.get("observed_at"),expiry=chain.get("expiry"))
    except (TypeError,ValueError,OverflowError):
        return None
    spot=chain.get("spot")
    result["atm"] = min((r["strike"] for r in rows),key=lambda k:(abs(k-spot),k)) if numeric(spot) else None
    result["pain_distance"] = spot-result["max_pain"] if numeric(spot) and result["max_pain"] is not None else None
    return result


def option_shifts(name, pair):
    result=[]
    if not pair:
        return result
    before,now=pair["previous"],pair["latest"]
    for field,label in (("support_strike","Support"),("resistance_strike","Resistance")):
        old,new=before.get(field),now.get(field)
        if numeric(old) and numeric(new) and old!=new:
            up=new>old
            result.append({"kind":field,"text":f"{name} {label} shifted {'UP' if up else 'DOWN'} {old:,.0f} → {new:,.0f}",
                           "color":"up" if up else "down"})
    old,new=before.get("pcr"),now.get("pcr")
    if numeric(old) and numeric(new):
        for threshold in (config.PCR_LOW,config.PCR_HIGH):
            if old<threshold<=new or old>threshold>=new:
                result.append({"kind":"pcr","text":f"{name} PCR crossed {threshold:.1f} {'UP' if new>old else 'DOWN'} · {old:.2f} → {new:.2f}",
                               "color":"up" if new>old else "down"})
    return result


def alerts(report):
    items=[]
    for name in ("Nifty 50","Nifty Bank"):
        items.extend(option_shifts(name,report.get("option_hour",{}).get(name)))
    b=report.get("breadth",{}).get("Nifty 50",{})
    old,new=b.get("previous"),b.get("latest")
    if b.get("matched") and old and new and (old["up"]-old["down"])*(new["up"]-new["down"])<0:
        items.append({"kind":"breadth","text":f"Nifty 50 latest-hour breadth flipped · {old['up']}/{old['down']} → {new['up']}/{new['down']}",
                      "color":"up" if new["up"]>new["down"] else "down"})
    vix=report.get("index",{}).get("India VIX",{}).get("move")
    if numeric(vix) and abs(vix)>config.VIX_ALERT_PCT:
        items.append({"kind":"vix","text":f"India VIX moved {vix:+.2f}% in the latest hour","color":"down" if vix>0 else "up"})
    for row in report.get("futures",{}).values():
        if row["name"] in ("NIFTY","BANKNIFTY") and row.get("previous_position") and row["position"]!=row["previous_position"]:
            items.append({"kind":"futures","text":f"{row['name']} futures · {row['previous_position']} → {row['position']}",
                          "color":"up" if row["position"]=="Long buildup" else "down" if row["position"]=="Short buildup" else "neutral"})
    return items


def bias(report):
    factors=[]
    def add(key,score,reason):
        factors.append((config.BIAS_WEIGHTS[key]*score,reason))
    bar=report.get("index",{}).get("Nifty 50",{})
    price=bar.get("close")
    opening=report.get("opening_range",{}).get("Nifty 50",{})
    if numeric(price) and all(numeric(opening.get(k)) for k in ("high","low")):
        score=1 if price>opening["high"] else -1 if price<opening["low"] else 0
        add("opening_range",score,"Above opening range" if score>0 else "Below opening range" if score<0 else "Inside opening range")
    for key,field,label in (("hour_breadth","breadth","Latest-hour"),("day_breadth","breadth_day","Since-open")):
        b=report.get(field,{}).get("Nifty 500",{})
        latest=b.get("latest")
        if b.get("matched") and latest:
            delta=latest["up"]-latest["down"]
            add(key,(delta>0)-(delta<0),f"{label} breadth {latest['up']}/{latest['down']}")
    pcr=(report.get("options_latest",{}).get("Nifty 50") or {}).get("pcr")
    if numeric(pcr):
        add("pcr",1 if pcr>config.PCR_HIGH else -1 if pcr<config.PCR_LOW else 0,f"PCR {pcr:.2f}")
    future=next((r for r in report.get("futures",{}).values() if r["name"]=="NIFTY"),None)
    if future and future["position"] in ("Long buildup","Short buildup","Short covering","Long unwinding"):
        # Unwinding and covering identify closing activity; assign no directional vote.
        add("futures",1 if future["position"]=="Long buildup" else -1 if future["position"]=="Short buildup" else 0,future["position"])
    vix=report.get("index",{}).get("India VIX",{}).get("move")
    if numeric(vix):
        add("vix",1 if vix<0 else -1 if vix>0 else 0,f"VIX {vix:+.2f}% / hour")
    score=sum(value for value,_ in factors)
    if len(factors)<config.MIN_BIAS_FACTORS:
        label="Neutral"
    elif score>=config.BIAS_STRONG_SCORE:
        label="Bullish"
    elif score>=config.BIAS_MILD_SCORE:
        label="Mildly Bullish"
    elif score<=-config.BIAS_STRONG_SCORE:
        label="Bearish"
    elif score<=-config.BIAS_MILD_SCORE:
        label="Mildly Bearish"
    else:
        label="Neutral"
    reasons=[reason for _,reason in sorted(factors,key=lambda r:-abs(r[0]))[:3]]
    return {"label":label,"score":score,"factors":len(factors),"reasons":reasons}


def active_futures(report):
    result=[]
    for row in report.get("futures",{}).values():
        if row["name"] in config.INDEX_FUTURE_NAMES:
            continue
        oi,volume=row.get("current_oi"),row.get("hour_volume")
        price,oi_move=row.get("price_pct"),row.get("oi_pct")
        if not all(numeric(v) for v in (oi,volume,price,oi_move)):
            continue
        if oi<config.MIN_FUTURES_OI or volume<config.MIN_FUTURES_HOUR_VOLUME:
            continue
        if abs(price)<config.MIN_FUTURES_PRICE_MOVE_PCT and abs(oi_move)<config.MIN_FUTURES_OI_MOVE_PCT:
            continue
        result.append(row)
    return result


def timeline_row(report):
    indices=report.get("index",{})
    chains=report.get("options_latest",{})
    breadth=report.get("breadth_day",{}).get("Nifty 500",{})
    return {"boundary":report["boundary"],"nifty":indices.get("Nifty 50",{}).get("session_pct"),
            "bank":indices.get("Nifty Bank",{}).get("session_pct"),
            "nifty_price":indices.get("Nifty 50",{}).get("close"),
            "nifty_pcr":(chains.get("Nifty 50") or {}).get("pcr"),
            "bank_pcr":(chains.get("Nifty Bank") or {}).get("pcr"),
            "nifty_expiry":(chains.get("Nifty 50") or {}).get("expiry"),
            "bank_expiry":(chains.get("Nifty Bank") or {}).get("expiry"),
            "breadth":breadth.get("latest") if breadth.get("matched") else None,
            "breadth_scope":"Since 09:15"}
