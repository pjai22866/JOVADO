"""Deterministic Telegram photo for the approved teal Morning Brief."""
from datetime import datetime
from functools import lru_cache
from io import BytesIO

from app.services.market_data_freshness import INDIA_TIME
from app.services.morning_brief_data import CUE_NAMES, INDEX_TILES

BG, PANEL, LINE = "#071d23", "#102c32", "#28616a"
TEXT, MUTED = "#eff9fc", "#a9c6cc"
TEAL, GREEN, RED, AMBER = "#51e3d1", "#73efb8", "#ff94a9", "#f7ca84"
WIDTH, HEIGHT, MARGIN = 1500, 1620, 30
INNER = WIDTH - MARGIN * 2
GAP = 12


@lru_cache(maxsize=24)
def _font(size, bold):
    from PIL import ImageFont

    paths = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold
        else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    ]
    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def _number(value, decimals=2):
    return f"{value:,.{decimals}f}" if value is not None else "Unavailable"


def _pct(value):
    return f"{value:+.2f}%" if value is not None else "Unavailable"


def _tone(value):
    return GREEN if value is not None and value > 0 else RED if value is not None and value < 0 else MUTED


def _quote(row, now, *, show_date=True):
    if row.get("price") is None or row.get("status") in ("STALE", "UNAVAILABLE"):
        return "Unavailable", "", AMBER
    try:
        timestamp = datetime.fromisoformat(row["as_of"]).astimezone(INDIA_TIME)
        age = (now - timestamp).total_seconds()
        if age < 0 or age > 4 * 86400:
            return "Unavailable", "", AMBER
    except (KeyError, TypeError, ValueError):
        return "Unavailable", "", AMBER
    status = "Delayed" if row.get("status") == "DELAYED_SNAPSHOT" else "Last session" if timestamp.date() != now.date() else "Snapshot"
    value = _number(row["price"], 3 if row["name"] == "Silver futures" else 2)
    change = _pct(row["change_pct"]) if row.get("change_pct") is not None else ""
    timestamp_label = timestamp.strftime("%d %b %H:%M" if show_date else "%H:%M")
    return value, f"{change}  {timestamp_label} · {status}".strip(), _tone(row.get("change_pct"))


def render_morning_brief(data, now):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)

    def write(x, y, value, size=22, color=TEXT, bold=False, max_width=None, anchor="lt"):
        font = _font(size, bold)
        value = str(value)
        if max_width and draw.textlength(value, font=font) > max_width:
            while value and draw.textlength(value + "…", font=font) > max_width:
                value = value[:-1]
            value = value.rstrip() + "…"
        draw.text((x, y), value, font=font, fill=color, anchor=anchor)

    def panel(x, y, w, h, title=None, border=LINE, fill=PANEL):
        draw.rounded_rectangle((x, y, x+w, y+h), radius=10, fill=fill, outline=border, width=1)
        if title:
            write(x+14, y+12, title, 22, bold=True, max_width=w-28)

    def row(x, y, w, name, value, tint=TEXT, size=19):
        write(x, y, name, size, max_width=w*0.57)
        write(x+w, y, value, size, tint, anchor="rt", max_width=w*0.47)

    def columns(count, x=MARGIN, width=INNER):
        w = (width - (count-1)*GAP) // count
        return [(x+i*(w+GAP), w) for i in range(count)]

    def entries(x, y, w, values):
        for i, (name, value, tint) in enumerate(values):
            row(x, y+i*25, w, name, value, tint)

    def stock_names(sector, weak=False):
        rows = (reversed(data["stocks"]) if weak else iter(data["stocks"]))
        return " · ".join([r["symbol"] for r in rows if sector in r["sector_rs"]][:2])

    nifty = data["indices"].get("Nifty 50", {})
    options = data["options"].get("Nifty 50", {})
    gift, gift_stamp, gift_color = _quote(data["quotes"].get("GIFT NIFTY", {}), now)
    vix, vix_stamp, vix_color = _quote(data["quotes"].get("India VIX", {}), now)
    write(MARGIN, 24, "J O V A D O", 20, TEAL, True)
    write(MARGIN, 54, "Morning market brief", 46, bold=True)
    write(WIDTH-MARGIN, 38, f"{data['report_date']:%d %b %Y · %A}", 23, bold=True, anchor="rt")
    write(WIDTH-MARGIN, 69, f"NSE data · {data['as_of']:%d %b close}", 19, MUTED, anchor="rt")
    draw.line((MARGIN, 111, WIDTH-MARGIN, 111), fill=TEAL, width=2)

    panel(MARGIN, 125, 540, 172, "Market mood")
    write(MARGIN+14, 162, data["mood"], 43, TEAL, True)
    guidance = data["guidance"].split(". ")[0].rstrip(".") + "."
    write(MARGIN+14, 215, guidance, 18, max_width=512)
    write(MARGIN+14, 252, "Completed sector leadership", 18, MUTED)
    sma20, sma50, nifty20 = data["index_means"]
    nifty_note = _pct(nifty.get("change_pct")) + (f" · 20D {_pct(nifty20)}" if nifty20 is not None else "")
    cards = [
        ("GIFT Nifty", gift, gift_stamp, gift_color), ("India VIX", vix, vix_stamp, vix_color),
        ("Nifty last close", _number(nifty.get("price")), nifty_note, _tone(nifty.get("change_pct"))),
        ("Nifty OI PCR", _number(options.get("pcr"), 3), f"Expiry {options['expiry']}" if options.get("expiry") else "", TEAL),
        ("FII net cash", _number(data["flow"].get("fii_net")) + " Cr" if data["flow"].get("fii_net") is not None else "Unavailable", "NSE cash report", _tone(data["flow"].get("fii_net"))),
        ("DII net cash", _number(data["flow"].get("dii_net")) + " Cr" if data["flow"].get("dii_net") is not None else "Unavailable", "NSE cash report", _tone(data["flow"].get("dii_net"))),
    ]
    for i, (label, value, note, color) in enumerate(cards):
        x, w = columns(3, MARGIN+552, INNER-552)[i%3]
        y = 125 + (i//3)*90
        panel(x,y,w,82)
        write(x+12,y+8,label,18,MUTED)
        write(x+12,y+30,value,25,color,True,max_width=w-24)
        write(x+12,y+60,note,15,MUTED,max_width=w-24)

    for i, (name, label) in enumerate(INDEX_TILES):
        x, w = columns(6)[i%6]
        y = 310 + (i//6)*64
        value = data["indices"].get(name, {}).get("change_pct")
        panel(x,y,w,57)
        write(x+12,y+7,label,18,MUTED)
        write(x+12,y+29,_pct(value),22,_tone(value),True)

    [(lx,lw), (gx,gw), (bx,bw)] = columns(3)
    panel(lx,445,lw,229,"Nifty levels · OI")
    entries(lx+14,485,lw-28,[
        ("Max Call OI", _number(options.get("resistance_strike"), 0), RED),
        ("Last close", _number(nifty.get("price")), TEAL),
        ("Max Pain", _number(options.get("max_pain"), 0), TEXT),
        ("Max Put OI", _number(options.get("support_strike"), 0), GREEN),
        ("20 DMA / 50 DMA", f"{_number(sma20,0)} / {_number(sma50,0)}", MUTED),
        ("Nifty OI PCR", _number(options.get("pcr"), 3), TEAL),
        ("Nifty expiry", options.get("expiry") or "Unavailable", MUTED),
    ])
    panel(gx,445,gw,229,"Global cues & commodities")
    for i, (name, label) in enumerate(CUE_NAMES):
        w = (gw-37)//2
        x = gx+12 + (i//5)*(w+13)
        y = 481 + (i%5)*37
        value, note, tone = _quote(data["quotes"].get(name, {}), now, show_date=False)
        write(x,y,label,16,MUTED,max_width=w)
        write(x+w,y,value,16,tone,True,anchor="rt",max_width=w*0.59)
        write(x,y+17,note,13,MUTED,max_width=w)
    panel(bx,445,bw,134,"Market breadth · vs Nifty")
    ahead, behind = data["ahead"], data["behind"]
    if ahead is not None and behind is not None:
        total = ahead + behind
        if total:
            angle = 360*ahead/total-90
            draw.arc((bx+15,487,bx+85,557),-90,angle,fill=GREEN,width=8)
            draw.arc((bx+15,487,bx+85,557),angle,270,fill=RED,width=8)
        write(bx+101,484,f"{ahead} indices ahead · {behind} behind",20,TEAL,True)
        write(bx+101,513,f"Last session · {data['index_coverage']} aligned indices",17,MUTED)
        breadth=data["cash_breadth"]
        write(bx+101,542,f"Stocks · {breadth['advances']:,} up · {breadth['declines']:,} down",17,MUTED)
    else:
        write(bx+14,490,"Aligned index closes unavailable",20,AMBER)
    panel(bx,590,bw,84,"52-week high / low")
    range_52w = data["range_52w"]
    if range_52w:
        for i, (key, label, tint) in enumerate((("highs", "High", GREEN), ("lows", "Low", RED))):
            values = range_52w[key]
            x = bx+14 + i*(bw//2)
            write(x,626,f"{label} ({len(values)})",19,tint,True)
            write(x,651," · ".join(values[:3]) or "None",16,MUTED,max_width=bw//2-20)
    else:
        write(bx+14,631,"Exchange report unavailable in this brief",17,AMBER)

    write(MARGIN,692,"Sector heatmap · 20-session RS vs Nifty",26,bold=True)
    for offset, (key, title, tint, fill) in enumerate([
        ("strong_sectors", "Leading sectors", GREEN, "#123c3d"),
        ("weak_sectors", "Weak sectors", RED, "#392d3a"),
    ]):
        y = 731+offset*126
        write(MARGIN,y,title,20,tint,True)
        for i, (x,w) in enumerate(columns(3)):
            sector = data[key][i] if i < len(data[key]) else None
            panel(x,y+25,w,86,border=tint,fill=fill)
            if sector:
                write(x+13,y+34,sector["name"],21, bold=True,max_width=w-27)
                write(x+13,y+59,_pct(sector["rs_vs_nifty"]),27,tint,True)
                write(x+13,y+89,stock_names(sector["name"],weak=offset==1),16,MUTED,max_width=w-26)
            else:
                write(x+13,y+48,"No verified result",20,MUTED)

    (x,w),(r,rw) = columns(2)
    panel(x,986,w,202,"Stocks · 20-session RS vs Nifty")
    for i, (title, stocks, tint) in enumerate([
        ("Top 5 strong", [r for r in data["stocks"] if r["rs_vs_nifty"]>0][:5], GREEN),
        ("Top 5 weak", [r for r in reversed(data["stocks"]) if r["rs_vs_nifty"]<0][:5], RED),
    ]):
        start=x+13+i*(w//2)
        write(start,1024,title,19,tint,True)
        entries(start,1050,w//2-28,[(r["symbol"],_pct(r["rs_vs_nifty"]),tint) for r in stocks])
        if not stocks:
            write(start,1050,"No verified names",18,MUTED)
    panel(r,986,rw,98,"Bulk & block deals")
    if data["deals"]:
        for i, deal in enumerate(data["deals"][:2]):
            shares = _number(deal["quantity"],0) + " shares" if deal.get("quantity") is not None else "Quantity unavailable"
            write(r+14,1024+i*22,f"{deal['side']} · {deal['symbol']} · {shares}",19,max_width=rw-28)
    else:
        write(r+14,1027,"No dated deals available for this session",19,AMBER)
    panel(r,1095,rw,93,"F&O ban / MWPL")
    restriction = data["restrictions"]
    if restriction.get("ban_available"):
        banned = [row["symbol"] for row in restriction["rows"] if row["ban_status"]=="IN_BAN"]
        near = [f"{row['symbol']} {_number(row['utilization_pct'],1)}%"
                for row in restriction["rows"] if row["watch"]=="NEAR_ENTRY"]
        write(r+14,1131,"In ban · " + (" · ".join(banned) or "None"),19,RED,max_width=rw-28)
        write(r+14,1156,"Near entry · " + (" · ".join(near[:4]) or ("None" if restriction["mwpl_available"] else "MWPL unavailable")),17,AMBER,max_width=rw-28)
    else:
        write(r+14,1136,"Current trade-date ban file unavailable",19,AMBER)

    write(MARGIN,1205,"F&O activity · same contract price and OI",25,bold=True)
    for (x,w),(group,title,tint) in zip(columns(4),[
        ("LONG_BUILDUP","Long buildup",GREEN),("SHORT_BUILDUP","Short buildup",RED),
        ("SHORT_COVERING","Short covering",GREEN),("LONG_UNWINDING","Long unwinding",RED),
    ]):
        panel(x,1240,w,131,title,border=tint)
        rows = sorted([r for r in data["futures"] if r["group"]==group],key=lambda r:-abs(r["oi_change_pct"]))[:3]
        entries(x+13,1280,w-26,[(r["symbol"],"OI "+_pct(r["oi_change_pct"]),tint) for r in rows])
        if not rows:
            write(x+13,1280,"No verified names",18,MUTED)

    (x,w),(r,rw) = columns(2)
    panel(x,1383,w,174,"Double confirmation")
    write(x+14,1422,"F&O buildup · delivery quantity ≥ 1.5× 20D",17,MUTED,max_width=w-28)
    entries(x+14,1449,w-28,[(v["symbol"],
        f"{'Long' if v['group']=='LONG_BUILDUP' else 'Short'} · {_number(v['delivery_quantity_ratio'])}×",
        GREEN if v["group"]=="LONG_BUILDUP" else RED) for v in data["double"]])
    if not data["double"]:
        write(x+14,1449,"No same-session matches available",18,MUTED)
    panel(r,1383,rw,174,"High delivery & volume · Daily bullish",border=TEAL)
    write(r+14,1419,"Close above SMA 20 and 50 · RSI 14 ≥ 55",17,GREEN,max_width=rw-28)
    widths = (0, rw*0.23, rw*0.43, rw*0.61, rw*0.77)
    for i, name in enumerate(("Stock","Delivery qty","Volume","RSI 14","OBV")):
        write(r+14+widths[i],1443,name,16,MUTED)
    for i,v in enumerate(data["high_delivery"]):
        values = (v["symbol"],_number(v["delivery_quantity_ratio"])+"×",_number(v["volume_shock"])+"×",
                  _number(v["rsi"],1),data["obv"].get(v["symbol"]) or "Unavailable")
        for j,value in enumerate(values):
            write(r+14+widths[j],1464+i*21,value,17,GREEN if j in (0,3) else TEXT,max_width=rw*0.17)
    if not data["delivery_available"]:
        write(r+14,1464,"Same-session delivery data unavailable",18,AMBER)
    elif not data["high_delivery"]:
        write(r+14,1464,"No verified bullish matches",18,MUTED)
    if data["delivery_unverified"]:
        write(r+14,1541,f"Daily history unavailable for {data['delivery_unverified']} candidates",14,AMBER)
    draw.line((MARGIN,1574,WIDTH-MARGIN,1574),fill=LINE,width=1)
    write(MARGIN,1586,"Research context · Stock RS uses unadjusted closes · Global snapshot times in IST · Silver in USD per troy oz",16,MUTED)
    output = BytesIO()
    image.save(output,format="PNG",optimize=True)
    return output.getvalue()
