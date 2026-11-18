"""Four-page Hourly Pulse presentation using the existing card renderer."""
from datetime import datetime
from math import ceil

from app.services import hourly_pulse_config as config
from app.services.hourly_pulse_insights import alerts, bias, chain_totals, active_futures
from app.services.hourly_pulse_image import (
    Page, LEFT, RIGHT, CONTENT, HALF, ACCENT, LINE, TEXT, MUTED, AMBER, GREEN, RED,
    _num, _pct, _oi, _color, _opening_position, _market_read, _candle_card,
)
from app.services.hourly_pulse import OPTION_INDICES, MAJOR_INDICES, IST

BLUE=config.POSITION_COLORS["Short covering"]
ORANGE=config.POSITION_COLORS["Long unwinding"]


def _breadth_line(item):
    latest=(item or {}).get("latest")
    return f"{latest['up']} up / {latest['down']} down" if item and item.get("matched") and latest else "Coverage pending"


def _spark(p,x,y,width,height,values,color=ACCENT):
    present=[v for v in values if isinstance(v,(float,int))]
    if not present:
        p.text(x,y,"History pending",18,MUTED)
        return
    lo,hi=min(present),max(present)
    last=None
    for i,value in enumerate(values):
        if value is None:
            last=None
            continue
        point=(x+int(i*width/max(1,len(values)-1)),
               y+height-int((value-lo)*height/(hi-lo)) if hi>lo else y+height//2)
        if last:
            p.draw.line((last,point),fill=color,width=3)
        else:
            p.draw.ellipse((point[0]-2,point[1]-2,point[0]+2,point[1]+2),fill=color)
        last=point


def _timeline(report):
    return report.get("day_timeline") or []


def market_page(report,boundary,start):
    p=Page(1,"Market View",boundary,start)
    b=report.get("bias") or bias(report)
    p.card(LEFT,177,CONTENT,119)
    p.text(LEFT+20,191,_market_read(report)[0],34,TEXT,True,limit=CONTENT-40)
    direction=GREEN if b["score"]>0 else RED if b["score"]<0 else ACCENT
    p.text(LEFT+20,236,"Bias: "+b["label"],27,direction,True)
    p.text(LEFT+20,270," · ".join(b["reasons"]) or "Factor coverage pending",20,MUTED,limit=CONTENT-40)
    fired=report.get("alerts") if "alerts" in report else alerts(report)
    height=40+ceil(len(fired)/2)*20 if fired else 51
    p.card(LEFT,307,CONTENT,height)
    if not fired:
        p.text(LEFT+19,323,"No major change this hour",23,MUTED)
    for i,row in enumerate(fired):
        x=LEFT+18+(i%2)*(HALF+8)
        y=321+(i//2)*20
        color={"up":GREEN,"down":RED}.get(row["color"],ACCENT)
        p.text(x,y,"• "+row["text"],17,color,True,limit=HALF-28)
    top=max(410,307+height+12)
    p.card(LEFT,top,CONTENT,250)
    p.text(LEFT+20,top+14,"Today so far · since previous close",27,TEXT,True)
    cols=[LEFT+20,LEFT+340,LEFT+525,LEFT+720,LEFT+925,RIGHT-20]
    for x,label in zip(cols,("Time IST","Nifty %","Bank %","Nifty PCR","Bank PCR","Nifty 500 since 09:15")):
        p.text(x,top+58,label,18,MUTED,True,"lt" if x==cols[0] else "rt")
    timeline=_timeline(report)
    if not timeline:
        p.text(LEFT+20,top+102,"Earlier snapshots unavailable; history starts with saved observations.",22,MUTED)
    for i,row in enumerate(timeline[-6:]):
        yy=top+88+i*21
        values=(datetime.fromisoformat(row["boundary"]).strftime("%H:%M"),_pct(row.get("nifty")),_pct(row.get("bank")),
                _num(row.get("nifty_pcr"),3),_num(row.get("bank_pcr"),3),
                f"{row['breadth']['up']}/{row['breadth']['down']}" if row.get("breadth") else "Pending")
        for j,(x,value) in enumerate(zip(cols,values)):
            p.text(x,yy,value,20,TEXT,j==0,"lt" if j==0 else "rt")
    p.text(LEFT+20,top+220,"Nifty price",17,MUTED)
    p.text(LEFT+HALF+35,top+220,"Nifty PCR",17,MUTED)
    _spark(p,LEFT+145,top+215,490,25,[r.get("nifty_price") for r in timeline])
    current_expiry=(report.get("options_latest",{}).get("Nifty 50") or {}).get("expiry")
    _spark(p,LEFT+HALF+153,top+215,490,25,
           [r.get("nifty_pcr") if r.get("nifty_expiry")==current_expiry else None for r in timeline],BLUE)
    y=top+262
    p.card(LEFT,y,CONTENT,130)
    p.text(LEFT+20,y+13,"Major indices · latest hour / since 10:15",25,TEXT,True)
    for i,name in enumerate(MAJOR_INDICES):
        row=report["index"].get(name,{})
        yy=y+47+i*20
        anchor=report.get("anchor_index",{}).get(name,{}).get("close")
        from app.services.opening_pulse import move
        p.text(LEFT+20,yy,name,20,TEXT,True)
        p.text(LEFT+530,yy,_num(row.get("close")),21,TEXT,True,"rt")
        p.text(LEFT+820,yy,_pct(row.get("move"))+" / hour",20,_color(row.get("move")),True,"rt")
        delta=move(row.get("close"),anchor)
        p.text(RIGHT-20,yy,_pct(delta)+" since 10:15" if anchor else "10:15 baseline pending",20,MUTED,anchor="rt")
    # Existing session and hourly candles stay in the same visual format.
    for i,name in enumerate(OPTION_INDICES):
        row=report["index"].get(name,{})
        _candle_card(p,LEFT+i*(HALF+16),name,row,row.get("session_bar") or (row if report.get("first_hour") else None),start,boundary)
    opening=report.get("opening_range",{})
    y=1125
    p.card(LEFT,y,CONTENT,235)
    p.text(LEFT+20,y+13,"Key levels in one place",27,TEXT,True)
    p.text(LEFT+20,y+51,"Index / Spot",19,MUTED,True)
    p.text(LEFT+380,y+51,"Opening range / Prior day H-L",19,MUTED,True)
    p.text(LEFT+895,y+51,"OI support / resistance / max pain",19,MUTED,True)
    for i,name in enumerate(OPTION_INDICES):
        row=report["index"].get(name,{})
        chain=report.get("options_latest",{}).get(name) or {}
        metrics=(report.get("option_metrics") or {}).get(name) or chain_totals(chain) or {}
        prev=report.get("previous_day_levels",{}).get(name,{})
        op=opening.get(name,{})
        yy=y+88+i*60
        spot=row.get("close")
        p.text(LEFT+20,yy,name+"  "+_num(spot),22,TEXT,True)
        p.text(LEFT+380,yy,_num(op.get("low"),0)+"–"+_num(op.get("high"),0)+" · "+str(_opening_position(op,spot) or "Pending"),20,ACCENT)
        p.text(LEFT+380,yy+26,"Prev H/L "+_num(prev.get("high"),0)+" / "+_num(prev.get("low"),0),19,MUTED)
        p.text(LEFT+895,yy,"Put "+_num(chain.get("support_strike"),0)+" · Call "+_num(chain.get("resistance_strike"),0),20,ACCENT)
        p.text(LEFT+895,yy+26,"Pain "+_num(metrics.get("max_pain"),0)+" · Spot distance "+_num(metrics.get("pain_distance")),19,MUTED)
    n=report["index"].get("Nifty 50",{})
    prev=opening.get("Nifty 50",{}).get("previous")
    estimate=report.get("estimated_vix_points")
    p.text(LEFT+20,y+212,"Nifty VIX-implied range "+(f"{prev-estimate:,.0f}–{prev+estimate:,.0f}" if prev and estimate else "pending"),
           19,MUTED)
    p.card(LEFT,1373,CONTENT,162)
    hour=report.get("breadth",{}).get("Nifty 500",{})
    day=report.get("breadth_day",{}).get("Nifty 500",{})
    anchor=report.get("anchor_breadth_1015") or {}
    p.text(LEFT+20,1385,"Nifty 500 latest hour · "+_breadth_line(hour)+" | Since 09:15 · "+_breadth_line(day),21,TEXT,True,limit=CONTENT-40)
    p.text(LEFT+20,1415,"Since 10:15 · "+_breadth_line(anchor),20,MUTED)
    vix=report["index"].get("India VIX",{})
    ext=report.get("new_extremes",{})
    note=f"VIX {_num(vix.get('close'))} · {_pct(vix.get('move'))} / hour"
    if ext.get("coverage"):
        note+=f" · Nifty 200 new intraday highs {len(ext['highs'])} / lows {len(ext['lows'])}"
    if boundary.hour>=14:
        gap=report.get("opening_gap")
        note+=" · Gap "+("filled" if gap and gap["filled"] else "unfilled" if gap else "pending")
        note+=" · GIFT open "+_num((report.get("gift_nifty_open") or {}).get("price"))
    p.text(LEFT+20,1444,note,20,MUTED,limit=CONTENT-40)
    if boundary.hour>=14:
        zone=_opening_position(opening.get("Nifty 50",{}),n.get("close")) or "unverified"
        p.text(LEFT+20,1474,"Closing view so far: "+zone+" opening range · watch listed OI levels next session; refresh expiry.",19,ACCENT,limit=CONTENT-40)
    else:
        gap=report.get("opening_gap")
        p.text(LEFT+20,1474,"Cash gap "+("filled" if gap and gap["filled"] else "unfilled" if gap else "unverified")+
               " · GIFT at open "+_num((report.get("gift_nifty_open") or {}).get("price")),19,MUTED)
    flow=report.get("previous_cash_flows")
    if flow:
        p.text(LEFT+20,1504,f"Cash flows {flow['date']} · FII {flow['fii']:+,.0f} cr · DII {flow['dii']:+,.0f} cr",19,MUTED)
    return p.finish("Bias uses configured heuristics; factor coverage is partial when inputs are missing. OI levels can be crossed.")


def _moneyness(strike,atm,spot,leg):
    if atm is None or spot is None:
        return "?"
    return "ATM" if strike==atm else ("ITM" if (strike<spot if leg=="call" else strike>spot) else "OTM")


def options_page(report,boundary,start):
    p=Page(3,"Options & OI",boundary,start)
    latest=report.get("options_latest",{})
    fired=[a for a in (report.get("alerts") or alerts(report)) if a["kind"] in ("support_strike","resistance_strike")]
    p.card(LEFT,177,CONTENT,138)
    p.text(LEFT+20,194,fired[0]["text"] if fired else "OI levels: no verified strike shift this hour",34,TEXT,True,limit=CONTENT-40)
    for i,item in enumerate(fired[1:4]):
        p.text(LEFT+20,244+i*23,item["text"],21,GREEN if item["color"]=="up" else RED,True,limit=CONTENT-40)
    for i,name in enumerate(OPTION_INDICES):
        x=LEFT+i*(HALF+16);y=332
        p.card(x,y,HALF,483)
        p.text(x+20,y+16,name,32,TEXT,True)
        chain=latest.get(name) or {}
        metrics=(report.get("option_metrics") or {}).get(name) or chain_totals(chain) or {}
        if not chain.get("strikes"):
            p.text(x+20,y+75,"Current expiry chain unavailable",22,AMBER)
            continue
        spot=chain.get("spot")
        future=next((r for r in report.get("futures_current",{}).values()
                     if r["name"]==("NIFTY" if i==0 else "BANKNIFTY")),{})
        p.text(x+20,y+61,f"Spot {_num(spot)} · Futures {_num(future.get('price'))}",23,TEXT)
        p.text(x+20,y+93,f"ATM {_num(metrics.get('atm'),0)} · Expiry {chain['expiry']} · {len(chain['strikes'])} strikes",19,MUTED,limit=HALF-40)
        pair=report.get("option_hour",{}).get(name)
        for j,(label,key) in enumerate((("Max Put OI","support_strike"),("Max Call OI","resistance_strike"),("PCR","pcr"))):
            yy=y+140+j*38
            current=chain.get(key)
            old=(pair or {}).get("previous",{}).get(key)
            digits=3 if key=="pcr" else 0
            p.text(x+20,yy,label,23,TEXT)
            value=(_num(old,digits)+" → " if old is not None else "")+_num(current,digits)
            p.text(x+HALF-20,yy,value,24,ACCENT,True,"rt")
        p.text(x+20,y+262,"Max pain "+_num(metrics.get("max_pain"),0)+" · Spot distance "+_num(metrics.get("pain_distance")),22,ACCENT,True)
        anchor=report.get("option_anchor",{}).get(name)
        if anchor:
            base=anchor["previous"]
            p.text(x+20,y+291,f"10:15 · Put {_num(base.get('support_strike'),0)} · Call {_num(base.get('resistance_strike'),0)} · PCR {_num(base.get('pcr'),3)}",17,MUTED,limit=HALF-40)
        timeline=_timeline(report)
        key="nifty_pcr" if i==0 else "bank_pcr";expirykey="nifty_expiry" if i==0 else "bank_expiry"
        p.text(x+20,y+314,"PCR · saved snapshots, current expiry",18,MUTED)
        _spark(p,x+20,y+337,HALF-40,35,
               [r.get(key) if r.get(expirykey)==chain.get("expiry") else None for r in timeline],BLUE)
        delta=report.get("option_hour",{}).get(name)
        call=sum(r["call"] for r in delta["strikes"]) if delta else None
        put=sum(r["put"] for r in delta["strikes"]) if delta else None
        position=next((r["position"] for r in report.get("futures",{}).values()
                       if r["name"]==("NIFTY" if i==0 else "BANKNIFTY")),None)
        interpretation=[]
        if call is not None:
            interpretation.append("Call OI "+("rose " if call>0 else "fell " if call<0 else "held ")+_oi(call,True))
        if put is not None:
            interpretation.append("Put OI "+("rose " if put>0 else "fell " if put<0 else "held ")+_oi(put,True))
        p.text(x+20,y+400," · ".join(interpretation) or "Comparable hourly OI unavailable",20,TEXT,limit=HALF-40)
        text={"Long buildup":"Price and open positions increased.","Short buildup":"Price fell as open positions increased.",
              "Short covering":"Price rose as open positions reduced.","Long unwinding":"Price fell as open positions reduced."}.get(position,"Index futures comparison pending.")
        p.text(x+20,y+433,text,20,config.POSITION_COLORS.get(position,MUTED),limit=HALF-40)
        p.text(x+20,y+460,"OI retrieval "+str(chain.get("observed_at",""))[11:19]+" · provider delay possible",17,MUTED)
    # Keep the existing strongest additions AND reductions for each leg.
    for i,name in enumerate(OPTION_INDICES):
        x=LEFT+i*(HALF+16);y=829
        p.card(x,y,HALF,238)
        p.text(x+20,y+16,name+" · Strike activity",25,TEXT,True)
        pair=report.get("option_hour",{}).get(name)
        chain=latest.get(name) or {};metrics=chain_totals(chain) or {}
        p.text(x+20,y+56,"Leg / strike / moneyness",18,MUTED,True)
        p.text(x+HALF-20,y+56,"OI Δ (1h)",19,MUTED,True,"rt")
        if not pair:
            p.text(x+20,y+103,"Previous-hour chain or matched strikes unavailable",20,AMBER,limit=HALF-40)
            continue
        from app.services.hourly_pulse_image import _selected_oi_marks
        row_index=0
        for leg in ("call","put"):
            for item in _selected_oi_marks(pair["strikes"],leg):
                if not item:
                    continue
                yy=y+91+row_index*31;row_index+=1
                tag=_moneyness(item["strike"],metrics.get("atm"),chain.get("spot"),leg)
                p.text(x+20,yy,f"{leg.title()} {item['strike']:,.0f} · {tag}",22,TEXT,True)
                p.text(x+HALF-20,yy,_oi(item[leg],True),22,_color(item[leg]),True,"rt")
    p.card(LEFT,1082,CONTENT,242)
    p.text(LEFT+20,1098,"Chain totals · current OI and verified changes",27,TEXT,True)
    cols=[LEFT+20,LEFT+475,LEFT+755,LEFT+1050,RIGHT-20]
    has_totals = any(chain_totals(latest.get(name)) for name in OPTION_INDICES)
    has_changes = any(report.get("option_hour",{}).get(name) for name in OPTION_INDICES)
    headings = ("Index / baseline", "Call OI", "Call Δ (1h)" if has_changes else "",
                "Put OI", "Put Δ (1h)" if has_changes else "")
    for x,label in zip(cols,headings if has_totals else ()):
        if label:
            p.text(x,1140,label,19,MUTED,True,"lt" if x==cols[0] else "rt")
    if not has_totals:
        p.text(LEFT+20,1150,"Paired option-chain coverage unavailable",23,AMBER)
    for i,name in enumerate(OPTION_INDICES):
        yy=1179+i*65
        metrics=chain_totals(latest.get(name)) or {}
        hour=report.get("option_hour",{}).get(name)
        if not has_totals:
            continue
        p.text(cols[0],yy,name,23,TEXT,True)
        vals=[_oi(metrics.get("call_oi")),_oi(sum(r["call"] for r in hour["strikes"]),True) if hour else ("Pending" if has_changes else ""),
              _oi(metrics.get("put_oi")),_oi(sum(r["put"] for r in hour["strikes"]),True) if hour else ("Pending" if has_changes else "")]
        for x,value in zip(cols[1:],vals):
            p.text(x,yy,value,22,TEXT,anchor="rt")
        day=report.get("option_day",{}).get(name)
        if day:
            text=(f"Since 09:15 · Call {_oi(sum(r['call'] for r in day['strikes']),True)} · "
                  f"Put {_oi(sum(r['put'] for r in day['strikes']),True)} · PCR {_num(day['previous'].get('pcr'),3)} → {_num(day['latest'].get('pcr'),3)}")
        else:
            anchor=report.get("option_anchor",{}).get(name)
            text=("09:15 baseline unavailable" + (f" · since 10:15: Call {_oi(sum(r['call'] for r in anchor['strikes']),True)} / Put {_oi(sum(r['put'] for r in anchor['strikes']),True)}" if anchor else ""))
        p.text(cols[0],yy+29,text,18,MUTED,limit=CONTENT-40)
    p.card(LEFT,1339,CONTENT,131)
    p.text(LEFT+20,1351,"Index futures · latest hour",25,TEXT,True)
    for i,name in enumerate(("NIFTY","BANKNIFTY")):
        yy=1384+i*40
        row=next((r for r in report.get("futures",{}).values() if r["name"]==name),None)
        if row:
            p.text(LEFT+20,yy,name,22,TEXT,True)
            p.text(LEFT+265,yy,"Px "+_pct(row["price_pct"])+" · OI "+_pct(row["oi_pct"]),21,TEXT)
            p.text(LEFT+825,yy,row["position"],23,config.POSITION_COLORS.get(row["position"],MUTED),True)
            anchor=report.get("futures_anchor",{}).get(row.get("instrument_key"))
            if anchor:
                p.text(LEFT+265,yy+24,"Since 10:15 · Px "+_pct(anchor["price_pct"])+" · OI "+_pct(anchor["oi_pct"]),16,MUTED)
        else:
            p.text(LEFT+20,yy,name+" · comparable snapshot pending",21,MUTED)
    p.text(LEFT,1488,f"PCR heuristic: <{config.PCR_LOW} bearish · {config.PCR_LOW}–{config.PCR_HIGH} neutral · >{config.PCR_HIGH} bullish",20,MUTED)
    p.text(LEFT,1518,"Call OI up: resistance watch · Put OI up: support watch · L = lakh · Max pain is minimum writer payout.",19,MUTED)
    return p.finish("OI concentrations and PCR are context. Expiry and strike coverage must match for changes.")


def futures_page(report,boundary,start):
    p=Page(4,"F&O Stocks · Latest hour",boundary,start)
    rows=report.get("active_futures") if "active_futures" in report else active_futures(report)
    names=("Long buildup","Short buildup","Short covering","Long unwinding")
    groups={name:sorted((r for r in rows if r["position"]==name),key=lambda r:(-abs(r["oi_pct"]),r["name"])) for name in names}
    dominant=max(names,key=lambda name:len(groups[name]))
    observed = [r for r in report.get("futures",{}).values() if r["name"] not in config.INDEX_FUTURE_NAMES]
    measured = [r for r in observed if r.get("hour_volume") is not None and r.get("current_oi") is not None]
    unavailable = len(observed)-len(measured)
    empty_title = "Hourly F&O volume baseline unavailable" if observed and not measured else "No stocks pass the hourly activity filters" if measured else "Matched hourly F&O coverage pending"
    p.hero((f"{dominant} leads · {len(groups[dominant])} of {len(rows)} active stocks" if rows else empty_title),
           [" · ".join(f"{name} {len(groups[name])}" for name in names),
            f"Same contract and expiry · {start:%H:%M} → {boundary:%H:%M} IST · {len(measured)} evaluated / {unavailable} volume pending"])
    for i,name in enumerate(names):
        x,y=LEFT+i%2*(HALF+16),367+i//2*370
        color=config.POSITION_COLORS[name]
        p.card(x,y,HALF,353)
        p.text(x+20,y+18,name,29,color,True)
        if groups[name]:
            p.text(x+20,y+61,"Stock",20,MUTED,True)
            for xx,label in ((x+333,"Price Δ%"),(x+495,"OI Δ%"),(x+HALF-20,"Price")):
                p.text(xx,y+61,label,19,MUTED,True,"rt")
        for j,row in enumerate(groups[name][:config.TOP_FUTURES_ROWS]):
            yy=y+101+j*47
            p.rule(x+20,yy-7,x+HALF-20)
            p.text(x+20,yy,row["name"],22,TEXT,True,limit=190)
            p.text(x+333,yy,_pct(row["price_pct"]),21,_color(row["price_pct"]),True,"rt")
            p.text(x+495,yy,_pct(row["oi_pct"]),21,color,True,"rt")
            p.text(x+HALF-20,yy,_num(row.get("price")),21,TEXT,anchor="rt")
            if row.get("since_open_oi_pct") is not None:
                p.text(x+20,yy+24,f"OI since {row['oi_baseline_time']} {_pct(row['since_open_oi_pct'])}",17,MUTED)
        if not groups[name]:
            p.text(x+20,y+108,"No verified matches pass the filters",22,MUTED)
    for i,(title,sign) in enumerate((("F&O top gainers",1),("F&O top losers",-1))):
        x,y=LEFT+i*(HALF+16),1122
        p.card(x,y,HALF,283)
        p.text(x+20,y+18,title,28,GREEN if sign>0 else RED,True)
        ranking=sorted((r for r in rows if r["price_pct"]*sign>0),key=lambda r:-sign*r["price_pct"])[:5]
        for j,row in enumerate(ranking):
            yy=y+66+j*37
            p.text(x+20,yy,row["name"],24,TEXT,True,limit=250)
            p.text(x+HALF-20,yy,_pct(row["price_pct"]),24,_color(row["price_pct"]),True,"rt")
        if not ranking:
            p.text(x+20,y+76,"No verified matches",23,MUTED)
    p.text(LEFT,1432,f"Filters · OI ≥ {config.MIN_FUTURES_OI:,} · Hour volume ≥ {config.MIN_FUTURES_HOUR_VOLUME:,}",21,MUTED)
    p.text(LEFT,1469,f"Activity · |price| ≥ {config.MIN_FUTURES_PRICE_MOVE_PCT:.2f}% OR |OI| ≥ {config.MIN_FUTURES_OI_MOVE_PCT:.2f}%",21,MUTED)
    p.text(LEFT,1506,"Near-month equity futures; same-contract comparisons. First observation establishes a baseline.",20,MUTED)
    return p.finish("OI compares hourly snapshots of current-month futures. Upstox OI may update with delay.")
