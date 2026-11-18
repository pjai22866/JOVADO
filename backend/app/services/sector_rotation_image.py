"""Sky Linen Telegram album for a confirmed Sector Rotation event."""
from collections import defaultdict
from io import BytesIO

from PIL import Image, ImageDraw

from app.engines.data.upstox.quotes import quote_timestamp
from app.services.home_radar import FILTERS
from app.services.market_data_freshness import INDIA_TIME
from app.services.morning_brief_image import BG, HEIGHT, LINE, PANEL, TEXT, WIDTH, _font

SECTOR_BG, SECTOR_PANEL = "#EEF2F4", "#FCFDFD"
SECTOR_UP, SECTOR_DOWN, SECTOR_ACCENT, SECTOR_TEXT = "#2A8570", "#C8423F", "#2F6F9F", "#1F2A30"
SECTOR_LINE = "#D5E0E6"

LEFT, RIGHT = 52, WIDTH - 52
INNER = RIGHT - LEFT
GAP = 16


def rotation_sectors(rows):
    """Keep the same three leaders and three laggards as the text alert."""
    leaders = sorted((r for r in rows if r["label"] == "LEADING"), key=lambda r: -r["relative_pp"])
    laggards = sorted((r for r in rows if r["label"] == "WEAK"), key=lambda r: r["relative_pp"])
    return leaders[:3] + laggards[:3]


def _tone(value):
    return SECTOR_UP if value > 0 else SECTOR_DOWN if value < 0 else SECTOR_TEXT


def _number(value, unit="%"):
    return f"{value:+.2f}{unit}".replace("-", "−")


class Page:
    def __init__(self, *, background=BG, panel=PANEL, line=LINE):
        self.panel = panel
        self.rule_color = line
        self.image = Image.new("RGB", (WIDTH, HEIGHT), background)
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

    def box(self, x, y, width, height, fill=None):
        self.draw.rounded_rectangle((x, y, x+width, y+height), radius=16, fill=self.panel if fill is None else fill, outline=self.rule_color)

    def line(self, x, y, end):
        self.draw.line((x, y, end, y), fill=self.rule_color, width=2)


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


def _page(snapshot, title, subtitle, number=None):
    page = Page(background=SECTOR_BG, panel=SECTOR_PANEL, line=SECTOR_LINE)
    stamp = quote_timestamp(snapshot["quote_as_of"]).astimezone(INDIA_TIME)
    page.text(LEFT,37,"TradON",26,SECTOR_ACCENT,True)
    if number:
        page.text(RIGHT,40,f"PAGE {number} OF 3",20,SECTOR_ACCENT,True,"rt")
    page.text(LEFT,79,title,53,SECTOR_TEXT,True)
    page.text(RIGHT,88,f"{stamp:%H:%M IST}",31,SECTOR_TEXT,True,"rt")
    page.text(LEFT,150,subtitle,22,SECTOR_TEXT)
    nifty = snapshot["nifty_change_pct"]
    page.text(RIGHT,150,"Nifty 50  "+_number(nifty),24,_tone(nifty),True,"rt")
    page.line(LEFT,188,RIGHT)
    return page


def _footer(page, note):
    page.line(LEFT,1535,RIGHT)
    page.text(LEFT,1554,"Session % vs previous close · pp = percentage points vs Nifty",20,SECTOR_TEXT)
    if note:
        page.text(LEFT,1583,note,19,SECTOR_TEXT,limit=INNER)
    output = BytesIO()
    page.image.save(output,format="PNG",optimize=True)
    return output.getvalue()


def _time(value):
    stamp = quote_timestamp(value)
    return stamp.astimezone(INDIA_TIME).strftime("%H:%M") if stamp else "—"


def _name(value):
    return value.removeprefix("Nifty ") if value != "Nifty 50" else value


def _has_event(event):
    return event not in (None, "—")


def _momentum(row):
    direction = row.get("streak")
    color = SECTOR_UP if direction == "3 Green" else SECTOR_DOWN if direction == "3 Red" else SECTOR_TEXT
    return direction or "Pending", color


def _focus(snapshot):
    action = snapshot.get("price_action",{}).get("stocks",{})
    shown = {r["symbol"]:(sector,r) for sector in snapshot["rows"] for r in sector.get("stocks",[])}
    choices = []
    for symbol, (sector, stock) in shown.items():
        evidence = action.get(symbol,{})
        direction = evidence.get("streak")
        opening, vwap = evidence.get("opening"), evidence.get("vwap")
        if direction not in ("3 Green","3 Red") and not any(map(_has_event,(opening,vwap))):
            continue
        leading = sector["label"] == "LEADING"
        aligned = (direction == ("3 Green" if leading else "3 Red")
                   or vwap == ("VWAP Reclaim" if leading else "VWAP Loss")
                   or opening == ("OR High Break" if leading else "OR Low Break"))
        ratio = stock.get("relative_volume") or 0
        score = (aligned and ratio >= 1.5, aligned, ratio, abs(stock.get("relative_pp",0)))
        choices.append((score,sector,stock,evidence))
    return [(sector,stock,evidence) for _,sector,stock,evidence in
            sorted(choices,key=lambda r:r[0],reverse=True)[:3]]


def _rotation_context(page, snapshot, width):
    changes_y = 456
    page.box(LEFT,changes_y,width,330)
    page.text(LEFT+18,changes_y+14,"Since last alert",27,SECTOR_TEXT,True)
    previous = snapshot.get("previous_rotation") or {}
    current = snapshot.get("comparison") or {}
    detail = f"{_time(previous['as_of'])} → {_time(current.get('as_of'))} IST" if previous else "No prior alert available this session"
    page.text(LEFT+18,changes_y+50,detail,20,SECTOR_ACCENT)
    if previous:
        original = previous["sectors"]
        names = list(dict.fromkeys([*(r["name"] for r in snapshot.get("changes",[])),
                                    *(r["name"] for r in snapshot["rows"])]))
        for i,name in enumerate(names[:6]):
            yy = changes_y+85+i*38
            page.line(LEFT+18,yy-4,LEFT+width-18)
            old,new = original.get(name),current.get("sectors",{}).get(name)
            page.text(LEFT+18,yy,_name(name),20,SECTOR_TEXT,True,limit=155)
            values = "Comparison unavailable"
            if old and new:
                change = old["rank"]-new["rank"]
                rank = (" ↑"+str(change) if change > 0 else " ↓"+str(-change) if change < 0 else "")
                values = f"{_number(old['pp'],'')} → {_number(new['pp'],' pp')}{rank}"
            page.text(LEFT+width-18,yy,values,19,_tone(new["pp"]) if old and new else SECTOR_TEXT,True,"rt",limit=width-180)
    else:
        for i,line in enumerate(_transitions(snapshot.get("changes",[]))):
            page.text(LEFT+18,changes_y+92+i*39,line,20,SECTOR_TEXT,limit=width-36)

    y = 802
    page.box(LEFT,y,width,270)
    page.text(LEFT+18,y+14,"Strength through the day",26,SECTOR_TEXT,True)
    page.text(LEFT+18,y+51,"Observed checkpoints · vs Nifty (pp)",20,SECTOR_ACCENT)
    checkpoints = snapshot.get("checkpoints") or []
    if not checkpoints:
        page.text(LEFT+18,y+89,"Checkpoint coverage pending",20,SECTOR_TEXT)
    for i,item in enumerate(checkpoints):
        page.text(LEFT+width-18-(len(checkpoints)-1-i)*92,y+83,_time(item["as_of"]),18,SECTOR_ACCENT,True,"rt")
    for j,row in enumerate(snapshot["rows"][:6]):
        yy = y+113+j*23
        page.line(LEFT+18,yy-3,LEFT+width-18)
        page.text(LEFT+18,yy,_name(row["name"]),17,SECTOR_TEXT,True,limit=width-306)
        for i,item in enumerate(checkpoints):
            value = item["sectors"].get(row["name"],{}).get("pp")
            page.text(LEFT+width-18-(len(checkpoints)-1-i)*92,yy,
                      _number(value,"") if value is not None else "—",18,
                      _tone(value) if value is not None else SECTOR_TEXT,True,"rt")

    y = 1088
    page.box(LEFT,y,width,192)
    page.text(LEFT+18,y+14,"Nifty 50 member movers",26,SECTOR_TEXT,True)
    movers = snapshot.get("member_movers") or {}
    page.text(LEFT+18,y+50,f"{movers['covered']} member quotes · Weighted points pending" if movers else
              "Current member quotes unavailable",19,SECTOR_ACCENT)
    lane = (width-44)//2
    for i,key in enumerate(("gainers","losers")):
        for j,row in enumerate(movers.get(key,[])):
            x, yy = LEFT+18+i*lane,y+84+j*29
            page.text(x,yy,row["symbol"],18,SECTOR_TEXT,True,limit=lane-95)
            page.text(x+lane-13,yy,_number(row["change_pct"]),19,_tone(row["change_pct"]),True,"rt")

    y = 1296
    page.box(LEFT,y,width,121)
    page.text(LEFT+18,y+13,"Inspect first",25,SECTOR_ACCENT,True)
    names = " · ".join(stock["symbol"] for _,stock,_ in _focus(snapshot))
    page.text(LEFT+18,y+55,names or "No verified setup to highlight",21,SECTOR_TEXT,True,limit=width-36)
    page.text(LEFT+18,y+87,"Stock evidence and levels on page 2",18,SECTOR_TEXT)


def render_sector_rotation(snapshot, *, album=False):
    """Render market direction, sector strength and the previous alert comparison."""
    stamp = quote_timestamp(snapshot["quote_as_of"]).astimezone(INDIA_TIME)
    page = _page(snapshot,"Sector Rotation",f"{stamp:%d %b %Y} · NSE cash session",1 if album else None)
    sectors = rotation_sectors(snapshot["rows"])
    leaders = [_name(row["name"]) for row in sectors if row["label"]=="LEADING"]
    weak = [_name(row["name"]) for row in sectors if row["label"]=="WEAK"]
    market = " · ".join(filter(None,(
        "Leading vs Nifty: "+", ".join(leaders) if leaders else "",
        "Weak vs Nifty: "+", ".join(weak) if weak else "",
    ))) or "No verified sector leaders or laggards"
    page.box(LEFT,210,INNER,96)
    page.text(LEFT+20,225,"MARKET READ",19,SECTOR_ACCENT,True)
    page.text(LEFT+20,257,market,31,SECTOR_TEXT,True,limit=INNER-40)
    action = snapshot.get("price_action") or {}
    page.box(LEFT,323,INNER,114)
    page.text(LEFT+18,336,"15m momentum",24,SECTOR_ACCENT,True)
    if action.get("through"):
        start = f"{_time(action['streak_start'])} → " if action.get("streak_start") else "Through "
        page.text(RIGHT-18,339,start+_time(action["through"])+" IST",20,SECTOR_TEXT,anchor="rt")
    indices = action.get("indices",[])
    for i,row in enumerate(indices[:10]):
        x, y = LEFT+18+i%5*274, 373+i//5*26
        page.text(x,y,_name(row["name"]),17,SECTOR_TEXT,True,limit=170)
        badge, color = _momentum(row)
        page.text(x+251,y,badge,18,color,True,"rt")
    if not indices:
        page.text(LEFT+18,378,"Index candles pending",20,SECTOR_TEXT)
    left_width = 504
    _rotation_context(page,snapshot,left_width)
    x = LEFT+left_width+GAP
    width = RIGHT-x
    ceiling = max((abs(row["relative_pp"]) for row in sectors),default=1) or 1
    for i,row in enumerate(sectors):
        yy = 456+i*158
        page.box(x,yy,width,148)
        relative = row["relative_pp"]
        page.text(x+17,yy+11,_name(row["name"]),26,SECTOR_TEXT,True,limit=width-250)
        page.text(RIGHT-17,yy+11,_number(relative," pp")+" vs Nifty",24,_tone(relative),True,"rt")
        info = [_number(row["change_pct"])+" session"]
        if row.get("move_15m") is not None:
            info.append(_number(row["move_15m"])+" / 15m")
        if row.get("advances") is not None and row.get("declines") is not None:
            info.append(f"{row['advances']} up / {row['declines']} down")
        page.text(x+17,yy+42," · ".join(info),19,SECTOR_TEXT)
        middle = x+width//2
        end = middle+round((width//2-22)*relative/ceiling)
        page.draw.line((middle,yy+63,middle,yy+77),fill=SECTOR_LINE,width=2)
        page.draw.line((middle,yy+70,end,yy+70),fill=_tone(relative),width=5)
        column = (width-35)//2
        for j,stock in enumerate(row.get("stocks",[])[:6]):
            sx,sy = x+17+j%2*column,yy+81+j//2*21
            page.text(sx,sy,stock["symbol"],18,SECTOR_TEXT,True,limit=column-100)
            page.text(sx+column-16,sy,_number(stock["change_pct"]),18,_tone(stock["change_pct"]),True,"rt")
        if not row.get("stocks"):
            page.text(x+17,yy+96,"No verified stock matches",19,SECTOR_TEXT)
    if not sectors:
        page.text(x,477,"No verified sector cards",24,SECTOR_TEXT)
    conflicts = snapshot.get("against_morning_plan")
    plan = ", ".join(map(_name,conflicts or []))
    page.box(LEFT,1432,INNER,76)
    page.text(LEFT+18,1445,"Against morning plan",22,SECTOR_ACCENT,True)
    page.text(LEFT+18,1474,plan or ("No confirmed conflicts" if snapshot.get("morning_plan") else "Morning baseline unavailable"),
              19,SECTOR_TEXT,limit=INNER//2-35)
    breadth = snapshot.get("breadth") or {}
    covered = breadth.get("covered")
    summary = (f"{breadth['advances']} up / {breadth['declines']} down · {covered} covered"
               if covered and breadth.get("advances") is not None and breadth.get("declines") is not None else "Coverage pending")
    page.text(RIGHT-18,1445,"Market breadth",22,SECTOR_ACCENT,True,"rt")
    page.text(RIGHT-18,1474,summary,19,SECTOR_TEXT,anchor="rt")
    return _footer(page,"Partial quote coverage" if snapshot.get("issues") else None)


def _stock_signal(action):
    streak, color = _momentum(action)
    parts = [streak]
    if action.get("close_trend"):
        parts.append(action["close_trend"])
    if action.get("move_pct") is not None:
        parts.append(_number(action["move_pct"])+" / 45m")
    return " · ".join(parts), color


def _levels(action, *, compact=False):
    opening = action.get("opening")
    if compact and _has_event(opening):
        opening = opening.replace("OR High Break","ORH Break").replace("OR Low Break","ORL Break")
        opening = opening.replace("Failed ORH Break","Failed ORH").replace("Failed ORL Break","Failed ORL")
    level = action.get("level")
    if level is not None:
        opening = f"{opening} {level:,.2f}"
    return " · ".join(filter(_has_event,(opening,action.get("vwap"))))


def _render_price_action(snapshot):
    action = snapshot.get("price_action") or {}
    subtitle = "Inspect first · completed 15m candles"
    if action.get("through"):
        subtitle += " through "+_time(action["through"])+" IST"
    page = _page(snapshot,"Intraday Stock Focus",subtitle,2)
    members = snapshot.get("fno_membership") or {}
    focus = _focus(snapshot)
    card_width = (INNER-2*GAP)//3
    for i,(sector,stock,evidence) in enumerate(focus):
        x = LEFT+i*(card_width+GAP)
        page.box(x,210,card_width,136)
        page.text(x+16,224,stock["symbol"],26,SECTOR_TEXT,True,limit=card_width-95)
        if members.get(stock["symbol"]):
            page.text(x+card_width-16,226,"F&O",20,SECTOR_ACCENT,True,"rt")
        ratio = stock.get("relative_volume")
        sector_context = _name(sector["name"])+" "+_number(sector["relative_pp"]," pp")+" vs Nifty"
        if ratio is not None:
            sector_context += f" · {ratio:.2f}× RVOL"
        page.text(x+16,261,sector_context,19,SECTOR_TEXT,limit=card_width-32)
        signal, color = _stock_signal(evidence)
        page.text(x+16,288,signal,19,color,True,limit=card_width-32)
        page.text(x+16,316,_levels(evidence) or "Review price action in the chart",
                  18,SECTOR_ACCENT,limit=card_width-32)
    if not focus:
        page.box(LEFT,210,INNER,78)
        page.text(LEFT+18,236,"No verified price-action setup to highlight",22,SECTOR_TEXT)
    y = 363 if focus else 306
    cols = [LEFT+17,LEFT+157,LEFT+208,LEFT+300,LEFT+390,LEFT+479,LEFT+563,LEFT+747,LEFT+1043]
    labels = ("Stock","F&O","Session %","VWAP","OR status","RVOL","OBV / Delivery","15m momentum","Level / VWAP event")
    signals = action.get("stocks",{})
    for sector in snapshot["rows"][:6]:
        stocks = sector.get("stocks",[])[:6]
        height = 61 + max(1,len(stocks))*20
        page.box(LEFT,y,INNER,height)
        page.text(LEFT+17,y+9,_name(sector["name"]),22,SECTOR_TEXT,True)
        page.text(RIGHT-17,y+10,_number(sector["relative_pp"]," pp")+" vs Nifty",
                  20,_tone(sector["relative_pp"]),True,"rt")
        for x,label in zip(cols,labels):
            page.text(x,y+35,label,16,SECTOR_ACCENT,True)
        for i,stock in enumerate(stocks):
            yy = y+57+i*20
            symbol = stock["symbol"]
            price = stock["change_pct"]
            above = stock.get("above_vwap")
            ratio = stock.get("relative_volume")
            completed = stock.get("completed_flow") or {}
            evidence = signals.get(symbol,{})
            streak,color = _stock_signal(evidence)
            vwap = "Above" if above is True else "Below" if above is False else "—"
            badge = "F&O" if members.get(symbol) else "—" if symbol not in members else ""
            flow = " / ".join(str(completed.get(key) or "Pending").title() for key in ("obv","delivery"))
            values = (symbol,badge,_number(price),vwap,stock.get("opening_range") or "—",
                      f"{ratio:.2f}×" if ratio is not None else "—",flow,streak,_levels(evidence,compact=True) or "—")
            colors = (SECTOR_TEXT,SECTOR_ACCENT,_tone(price),SECTOR_TEXT,SECTOR_TEXT,
                      SECTOR_TEXT,SECTOR_TEXT,color,SECTOR_TEXT)
            page.line(LEFT+17,yy-2,RIGHT-17)
            for j,(x,value,ink) in enumerate(zip(cols,values,colors)):
                next_x = cols[j+1] if j+1 < len(cols) else RIGHT-16
                page.text(x,yy,value,16,ink,j<3,limit=next_x-x-5)
        if not stocks:
            page.text(LEFT+17,y+57,"No verified stock matches",18,SECTOR_TEXT)
        y += height+6
    date = snapshot.get("daily_as_of")
    note = "ORH/ORL = first 15m high/low · RVOL = same-time volume · F&O = derivatives eligibility"
    if date and date != "None":
        note += " · Completed OBV / delivery reference "+date
    return _footer(page,note)


def _render_radar_page(snapshot):
    page = _page(snapshot,"Liquid Opportunity Radar","Current price above 20D SMA · all seven Home filters",3)
    coverage = snapshot.get("radar_sma",{})
    base = coverage.get("baseline")
    page.text(LEFT,210,f"20 daily closes through {base} · {coverage['checked']} checked · {coverage['pending']} pending"
              if base else "20D price history coverage pending",21,SECTOR_TEXT)
    width = (INNER-GAP)//2
    members = snapshot.get("fno_membership",{})
    for i,label in enumerate(FILTERS):
        x,y = LEFT+i%2*(width+GAP), 259+i//2*296
        wide = i == len(FILTERS)-1
        card_width = INNER if wide else width
        page.box(x,y,card_width,214 if wide else 266)
        item = (snapshot.get("radar") or {}).get(label) or {}
        rows = item.get("rows",[])
        checked = item.get("checked") or (coverage.get("checked") and label in ("Gainers","Losers"))
        page.text(x+18,y+14,label,27,SECTOR_TEXT,True)
        page.text(x+card_width-18,y+18,f"{item.get('count',0)} matches" if checked else "Coverage pending",
                  21,SECTOR_ACCENT,True,"rt")
        if not rows:
            page.text(x+18,y+63,"No results with verified inputs" if checked else "Awaiting verified filter data",
                      21,SECTOR_TEXT)
        for j,row in enumerate(rows):
            lane = (card_width-36)//2
            start = x+18+(j%2*lane if wide else 0)
            right = start+lane-15 if wide else x+card_width-18
            yy = y+60+(j//2 if wide else j)*32
            page.line(start,yy-4,right)
            symbol = row["symbol"]
            page.text(start,yy,symbol,22,SECTOR_TEXT,True,limit=right-start-210)
            if members.get(symbol):
                page.text(right-152,yy,"F&O",18,SECTOR_ACCENT,True,"rt")
            near = label in ("Near day high","Near day low")
            value = (f"{abs(row['value']):.2f}% away" if near else
                     f"{row['value']:.2f}×" if wide else _number(row["value"]))
            page.text(right,yy,value,22,SECTOR_TEXT if near else _tone(row["value"]),True,"rt")
    page.text(LEFT,1394,"SMA compares current price with the previous 20 completed daily closes.",22,SECTOR_TEXT)
    page.text(LEFT,1435,"F&O is based on verified derivatives membership." if members else
              "F&O membership is pending for this session.",21,SECTOR_ACCENT)
    return _footer(page,"Stocks with insufficient closing history remain pending.")


def render_rotation_album(snapshot):
    return (render_sector_rotation(snapshot,album=True), _render_price_action(snapshot), _render_radar_page(snapshot))
