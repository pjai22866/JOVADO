"""One-screen Telegram image for a confirmed Sector Rotation event."""
from collections import defaultdict
from io import BytesIO

from PIL import Image, ImageDraw

from app.engines.data.upstox.quotes import quote_timestamp
from app.services.home_radar import FILTERS
from app.services.market_data_freshness import INDIA_TIME
from app.services.morning_brief_image import AMBER, BG, GREEN, HEIGHT, LINE, MUTED, PANEL, RED, TEAL, TEXT, WIDTH, _font

LEFT, RIGHT = 52, WIDTH - 52
INNER = RIGHT - LEFT
GAP = 16


def rotation_sectors(rows):
    """Keep the same three leaders and three laggards as the text alert."""
    leaders = sorted((r for r in rows if r["label"] == "LEADING"), key=lambda r: -r["relative_pp"])
    laggards = sorted((r for r in rows if r["label"] == "WEAK"), key=lambda r: r["relative_pp"])
    return leaders[:3] + laggards[:3]


def _tone(value):
    return GREEN if value > 0 else RED if value < 0 else MUTED


def _number(value, unit="%"):
    return f"{value:+.2f}{unit}".replace("-", "−")


class Page:
    def __init__(self):
        self.image = Image.new("RGB", (WIDTH, HEIGHT), BG)
        self.draw = ImageDraw.Draw(self.image)

    def text(self, x, y, value, size=24, color=TEXT, bold=False, anchor="lt", *, limit=None):
        font = _font(size, bold)
        if limit:
            while size > 17 and self.draw.textlength(value, font=font) > limit:
                size -= 1
                font = _font(size, bold)
            if self.draw.textlength(value, font=font) > limit:
                while value and self.draw.textlength(value + "…", font=font) > limit:
                    value = value[:-1]
                value += "…"
        self.draw.text((x, y), value, font=font, fill=color, anchor=anchor)

    def box(self, x, y, width, height, fill=PANEL):
        self.draw.rounded_rectangle((x, y, x+width, y+height), radius=16, fill=fill, outline=LINE)

    def line(self, x, y, end):
        self.draw.line((x, y, end, y), fill=LINE, width=2)


def _transitions(changes):
    groups = defaultdict(list)
    for change in changes:
        prior, current = change.get("from"), change["to"]
        titles = {"LEADING": "Leading", "WEAK": "Weak", "INLINE": "Inline"}
        end = titles[current]
        title = f"{titles[prior]} → {end}" if prior and prior != current else f"Now {end}"
        groups[title].append(change["name"].removeprefix("Nifty "))
    lines = [f"{label} · {', '.join(names)}" for label, names in groups.items()]
    if len(lines) > 3:
        lines = ["  |  ".join(lines[:2]), "  |  ".join(lines[2:4]), "  |  ".join(lines[4:])]
    return [line for line in lines if line]


def _bars(p, sectors, y):
    p.text(LEFT, y, "Sector rotation", 30, TEXT, True)
    y += 42
    if not sectors:
        p.box(LEFT, y, INNER, 72)
        p.text(LEFT+22, y+22, "No verified leaders or laggards in this snapshot", 24, MUTED)
        return y+96
    height = 54 + len(sectors)*42
    p.box(LEFT, y, INNER, height)
    for x, label, anchor in ((77,"SECTOR","lt"),(677,"VS NIFTY · PP","mt"),
                              (1109,"SESSION MOVE","rt"),(1421,"VS NIFTY","rt")):
        p.text(x,y+15,label,20,MUTED,True,anchor)
    center = 676
    p.draw.line((center,y+45,center,y+height-13),fill=LINE,width=2)
    ceiling = max(abs(row["relative_pp"]) for row in sectors)
    for index, row in enumerate(sectors):
        yy = y+47+index*42
        relative, change = row["relative_pp"], row["change_pct"]
        color = _tone(relative)
        p.text(77,yy,row["name"].removeprefix("Nifty "),25,TEXT,True,limit=294)
        if ceiling and relative:
            end = center + round(238*relative/ceiling)
            p.draw.rounded_rectangle((min(center,end),yy+5,max(center,end),yy+20),radius=7,fill=color)
        p.text(1109,yy,_number(change),25,_tone(change),True,"rt")
        p.text(1421,yy,_number(relative," pp"),25,color,True,"rt")
    return y+height+23


def _stock_notes(stock):
    notes = []
    if stock.get("above_vwap") is not None:
        notes.append("Above VWAP" if stock["above_vwap"] else "Below VWAP")
    if stock.get("opening_range"):
        notes.append("ORB ↑" if stock["opening_range"]=="Above" else "ORB ↓")
    if stock.get("relative_volume") is not None:
        ratio = stock["relative_volume"]
        notes.append(f"{ratio:.2f}× RVOL" + (" ↑" if ratio>=2 else ""))
    return " · ".join(notes)


def _stock_cards(p, sectors, y):
    if not sectors:
        return y
    p.text(LEFT,y,"Stocks to inspect",30,TEXT,True)
    p.text(RIGHT,y+6,"Up to six verified stocks per sector",20,MUTED,anchor="rt")
    y += 42
    columns = 3 if len(sectors)>4 else min(2,len(sectors))
    width = (INNER-(columns-1)*GAP)//columns
    largest = max((len(sector.get("stocks",[])[:6]) for sector in sectors),default=0)
    roomy = columns <= 2 and largest <= 3
    row_height = 32 if roomy else 24
    header_height = 86 if roomy else 70
    for offset in range(0,len(sectors),columns):
        row = sectors[offset:offset+columns]
        heights = [header_height + max(1,len(sector.get("stocks",[])[:6]))*row_height for sector in row]
        for i,(sector,height) in enumerate(zip(row,heights)):
            x = LEFT+i*(width+GAP)
            p.box(x,y,width,height)
            relative = sector["relative_pp"]
            p.text(x+20,y+14,sector["name"].removeprefix("Nifty "),30,TEXT,True,limit=width-142)
            p.text(x+width-20,y+18,_number(relative," pp"),24,_tone(relative),True,"rt")
            context = [_number(sector["change_pct"])+" session"]
            if sector.get("move_15m") is not None:
                context.append(_number(sector["move_15m"])+" / 15m")
            if sector.get("advances") is not None and sector.get("declines") is not None:
                context.append(f"{sector['advances']} up / {sector['declines']} down")
            p.text(x+20,y+49," · ".join(context),19,MUTED,limit=width-40)
            stocks = sector.get("stocks",[])[:6]
            if not stocks:
                p.text(x+20,y+header_height,"No verified stock matches",21,MUTED)
            for j,stock in enumerate(stocks):
                yy = y+header_height-3+j*row_height
                p.line(x+20,yy-5,x+width-20)
                change = stock["change_pct"]
                symbol = stock["symbol"]
                size = 22 if roomy else 20
                p.text(x+20,yy,symbol,size,TEXT,True,limit=164)
                symbol_width = min(164,round(p.draw.textlength(symbol,font=_font(size,True))))
                move_x = x+34+symbol_width
                price = _number(change)
                p.text(move_x,yy,price,size,_tone(change),True)
                notes = _stock_notes(stock)
                if notes:
                    notes_x = move_x + round(p.draw.textlength(price,font=_font(size,True))) + 18
                    if (limit:=x+width-18-notes_x) >= 95:
                        p.text(notes_x,yy+1,notes,17,MUTED,limit=limit)
        y += max(heights)+GAP
    return y


def _radar(p, radar, y):
    p.box(LEFT,y,INNER,203)
    p.text(LEFT+20,y+14,"Liquid Opportunity Radar",24,TEAL,True)
    p.text(RIGHT-20,y+18,"Home snapshot · market-wide",18,MUTED,anchor="rt")
    width=(INNER-54)//2
    for i,label in enumerate(FILTERS):
        x=LEFT+20+(i%2)*(width+14)
        yy=y+47+(i//2)*37
        item=(radar or {}).get(label)
        p.line(x,yy-4,x+width)
        p.text(x,yy,label,20,TEXT,True)
        if item is None or not item.get("checked"):
            value="Verified data unavailable"
        else:
            unit="×" if label=="Unusual volume" else "%"
            entries=" · ".join(f"{r['symbol']} {r['value']:.2f}×" if unit=="×" else
                               f"{r['symbol']} {_number(r['value'])}" for r in item["rows"])
            value=f"{item['count']} · {entries}" if entries else "0 matches"
        p.text(x+width,yy+1,value,18,MUTED,anchor="rt",limit=width-171)
    return y+203


def render_sector_rotation(snapshot):
    """Render stored, aligned observations. Missing stock rows are collapsed."""
    p = Page()
    stamp = quote_timestamp(snapshot["quote_as_of"]).astimezone(INDIA_TIME)
    change = snapshot["nifty_change_pct"]
    p.text(LEFT,34,"J O V A D O",23,TEAL,True)
    p.text(LEFT,75,"Sector Rotation Alert",58,TEXT,True)
    p.text(RIGHT,34,f"{stamp:%d %b %Y}",22,MUTED,True,"rt")
    p.text(RIGHT,77,f"{stamp:%H:%M:%S} IST",29,TEXT,True,"rt")
    p.text(RIGHT,114,f"NIFTY 50   {_number(change)}",22,_tone(change),True,"rt")
    p.line(LEFT,158,RIGHT)
    lines = _transitions(snapshot.get("changes",[])) or ["Confirmed sector rotation update"]
    p.box(LEFT,180,INNER,146,"#133b3f")
    p.text(76,198,"WHAT CHANGED",21,TEAL,True)
    for i,line in enumerate(lines):
        p.text(76,231+i*29,line,28 if i==0 else 24,TEXT,i==0,limit=INNER-48)
    rows = snapshot["rows"]
    conflicts = snapshot.get("against_morning_plan")
    if conflicts is None:
        conflicts = [r["name"] for r in rows if r.get("morning") and r["morning"] != r["label"]]
    if conflicts:
        plan = ", ".join(name.removeprefix("Nifty ") for name in conflicts)
    else:
        plan = "No confirmed conflicts" if snapshot.get("morning_plan") else "Morning baseline unavailable"
    p.box(LEFT,344,INNER,54,"#3b3530" if conflicts else PANEL)
    p.text(76,360,"Against morning plan",23,AMBER if conflicts else MUTED,True)
    p.text(340,360,plan,23,TEXT,limit=RIGHT-363)

    sectors = rotation_sectors(rows)
    y = _bars(p,sectors,421)
    y = _stock_cards(p,sectors,y)
    y = _radar(p,snapshot.get("radar"),y+8)
    breadth = snapshot.get("breadth") or {}
    if breadth.get("covered") and breadth.get("advances") is not None and breadth.get("declines") is not None:
        p.text(LEFT,max(y+4,1482),f"Covered breadth · {breadth['advances']} up / {breadth['declines']} down · {breadth['covered']} stocks",
               21,MUTED)
    p.line(LEFT,1532,RIGHT)
    hint = " · Partial quote coverage" if snapshot.get("issues") else ""
    p.text(LEFT,1553,"Session move vs previous close · pp = percentage points vs Nifty"+hint,21,MUTED)
    if snapshot.get("daily_as_of") and snapshot["daily_as_of"]!="None":
        p.text(LEFT,1583,"Completed Delivery/OBV and liquidity reference · "+snapshot["daily_as_of"],20,MUTED)
    output = BytesIO()
    p.image.save(output,format="PNG",optimize=True)
    return output.getvalue()
