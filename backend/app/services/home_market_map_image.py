"""Compact closing and intraday Market Maps using the approved Telegram palette."""
from collections import Counter
from datetime import datetime
from io import BytesIO

from app.services.hourly_pulse import IST, MAJOR_INDICES
from app.services.morning_brief_image import AMBER, GREEN, LINE, MUTED, PANEL, RED, TEAL, TEXT
from app.services.sector_rotation_image import INNER, LEFT, RIGHT, Page

FUTURES_GROUPS = (
    ("LONG_BUILDUP","Long buildup"),("SHORT_BUILDUP","Short buildup"),
    ("SHORT_COVERING","Short covering"),("LONG_UNWINDING","Long unwinding"),
)


def _pct(value):
    return f"{value:+.2f}%".replace("-","−") if value is not None else "—"


def _tone(value):
    return GREEN if value and value>0 else RED if value and value<0 else MUTED


def _tiles(page, y, rows, key):
    columns, height, gap = 6, 60, 7
    width = (INNER-gap*(columns-1))//columns
    if not rows:
        page.text(LEFT,y,"Verified values unavailable",23,AMBER)
        return y+46
    cap=max(abs(row["change_pct"]) for row in rows) or 1
    for i,row in enumerate(rows):
        value=row["change_pct"]
        x=LEFT+(i%columns)*(width+gap)
        yy=y+(i//columns)*(height+gap)
        green, red = ((18,54,48),(32,113,89)), ((49,36,43),(125,53,72))
        interval=green if value>0 else red
        ratio=abs(value)/cap
        fill=tuple(round(lo+(hi-lo)*ratio) for lo,hi in zip(*interval)) if value else PANEL
        page.box(x,yy,width,height,fill)
        name=row[key].removeprefix("Nifty ") if key=="name" and row.get("category")=="Sector" else row[key]
        page.text(x+13,yy+8,name,19,TEXT,True,limit=width-26)
        page.text(x+13,yy+32,_pct(value),22,_tone(value),True)
    return y+((len(rows)+columns-1)//columns)*(height+gap)


def _futures(page,y,data):
    page.text(LEFT,y,"F&O positioning map",29,TEXT,True)
    previous=data.get("previous_session")
    if previous:
        page.text(RIGHT,y+8,"Same contract vs "+previous,20,MUTED,anchor="rt")
    rows=data["futures"]
    if not rows:
        page.box(LEFT,y+40,INNER,118)
        page.text(LEFT+18,y+59,"Current-session stock-futures comparison unavailable",23,AMBER)
        page.text(LEFT+18,y+102,"The cash-market sections are based on verified data.",20,MUTED)
    else:
        gap=12
        width=(INNER-gap*3)//4
        counts=Counter(row["group"] for row in rows)
        for i,(key,label) in enumerate(FUTURES_GROUPS):
            x=LEFT+i*(width+gap)
            page.box(x,y+40,width,118)
            page.text(x+13,y+51,label,22,TEXT,True,limit=width-69)
            page.text(x+width-13,y+54,str(counts[key]),19,TEAL,True,"rt")
            selected=max((r for r in rows if r["group"]==key and r["oi_change_pct"] is not None),
                         key=lambda r:abs(r["oi_change_pct"]),default=None)
            if selected:
                page.text(x+13,y+83,selected["symbol"],22,TEXT,True,limit=width-26)
                price,oi=(selected[k] for k in ("price_change_pct","oi_change_pct"))
                page.text(x+13,y+120,f"Price {_pct(price)}   OI {_pct(oi)}",19,_tone(price),True,limit=width-26)
            else:
                page.text(x+13,y+86,"No verified matches",18,MUTED)
        page.text(LEFT,y+170,f"Mixed {counts['MIXED']}  ·  No material change {counts['NO_MATERIAL_CHANGE']}  ·  "
                  f"Unavailable {counts['UNAVAILABLE']} / {len(rows)} covered",20,MUTED)
    contracts={r["symbol"]:r for r in data.get("index_futures",[])}
    for i,name in enumerate(("NIFTY","BANKNIFTY")):
        row=contracts.get(name)
        value=(f"Price {_pct(row['price_change_pct'])} / OI {_pct(row['oi_change_pct'])}" if row
               else "Same-contract data unavailable")
        page.text(LEFT+i*708,y+207,f"{name} futures · {value}",21,TEXT)


def render_market_map(data):
    page=Page()
    closing=data["slot"]=="close"
    seen=datetime.fromisoformat(data["observed_at"]).astimezone(IST)
    page.text(LEFT,31,"J O V A D O   /   HOME SNAPSHOT",22,TEAL,True)
    page.text(LEFT,72,"Closing Market Map" if closing else "Home Market Map",53,TEXT,True)
    page.text(RIGHT,46,f"{seen:%d %b %Y}",24,MUTED,True,"rt")
    as_of="Completed session" if closing else f"Quotes {datetime.fromisoformat(data['as_of']).astimezone(IST):%H:%M:%S} IST"
    page.text(RIGHT,89,as_of,24,TEXT,True,"rt")

    page.box(LEFT,151,INNER,164)
    benchmark=next((r["change_pct"] for r in data["indices"] if r["name"]=="Nifty 50"),None)
    breadth=data.get("breadth",{})
    page.text(LEFT+24,169,"Nifty 50  "+_pct(benchmark),43,_tone(benchmark),True)
    if breadth.get("covered") and breadth.get("advances") is not None and breadth.get("declines") is not None:
        page.text(LEFT+27,228,f"{breadth['advances']} up / {breadth['declines']} down · {breadth['covered']} stocks covered",25,TEXT)
    comparison=data.get("comparison")
    if comparison:
        prior={"1145":"11:45","1345":"13:45"}[comparison["prior_slot"]]
        line=f"Since {prior} Map · Nifty {comparison['nifty_pp']:+.2f} pp"
        if comparison.get("sector"):
            line+=f" · Biggest sector improvement {comparison['sector']} {comparison['sector_pp']:+.2f} pp" if comparison["sector_pp"]>0 else (
                f" · All compared sectors unchanged or lower")
    elif data["slot"]!="1145":
        line="Earlier same-session Map unavailable"
    else:
        line="First Map of the session"
    page.text(LEFT+27,270,line.replace("-","−"),22,MUTED,limit=INNER-54)

    page.text(LEFT,342,"Indices heatmap",30,TEXT,True)
    page.text(RIGHT,351,"Session return vs previous close",21,MUTED,anchor="rt")
    selected=(*MAJOR_INDICES,"Nifty 200","Nifty 500")
    index_map={r["name"]:r for r in data["indices"]}
    indices=[index_map[name] for name in selected if name in index_map]
    indices.extend(r for r in data["indices"] if r.get("category")=="Sector" and r["name"] not in selected)
    end=_tiles(page,383,indices[:24],"name")
    page.text(LEFT,end+8,"Stock market heatmap",30,TEXT,True)
    page.text(RIGHT,end+17,"Home top 36 by traded-value proxy · Session return",20,MUTED,anchor="rt")
    bottom=_tiles(page,end+49,data["stocks"][:36],"symbol")
    _futures(page,bottom+17,data)

    page.line(LEFT,1533,RIGHT)
    page.text(LEFT,1555,"Tile colour reflects return within each heatmap. F&O uses the verified matching expiry.",20,MUTED)
    output=BytesIO()
    page.image.save(output,format="PNG",optimize=True)
    return output.getvalue()
