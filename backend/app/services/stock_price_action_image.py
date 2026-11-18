"""Ivory Sand renderer for the opening and scheduled Stock Price Action image."""
from io import BytesIO

from app.engines.data.upstox.quotes import quote_timestamp
from app.services.market_data_freshness import INDIA_TIME
from app.services.sector_rotation_image import INNER, LEFT, RIGHT, Page

BG, PANEL, UP, DOWN, GOLD, TEXT = "#F8F3EA","#FFFDF7","#3B7D4A","#B8452F","#A67C2E","#2E2A20"
LINE = "#E5D9C4"


def _pct(value):
    return f"{value:+.2f}%" if value is not None else "—"


def _clock(value):
    stamp = quote_timestamp(value)
    return stamp.astimezone(INDIA_TIME).strftime("%H:%M") if stamp else "—"


def _stock_title(page, x, y, row, flags, *, limit=210):
    page.text(x,y,row["symbol"],26,TEXT,True,limit=limit)
    if flags.get(row["symbol"]):
        page.text(x+limit+10,y+3,"F&O",18,GOLD,True)


def render_stock_price_action(report, flags):
    page = Page(background=BG,panel=PANEL,line=LINE)
    time = quote_timestamp(report["through"]).astimezone(INDIA_TIME)
    page.text(LEFT,37,"TradON",26,GOLD,True)
    page.text(RIGHT,42,"OPENING FOCUS" if report["opening"] else "45M UPDATE",20,GOLD,True,"rt")
    page.text(LEFT,79,"Stock Radar",57,TEXT,True)
    page.text(RIGHT,94,f"{time:%H:%M} IST",30,TEXT,True,"rt")
    page.text(LEFT,153,f"{time:%d %b %Y} · Confirmed candles through {time:%H:%M} IST",22,TEXT)
    page.line(LEFT,192,RIGHT)
    page.box(LEFT,214,INNER,156)
    page.text(LEFT+18,230,"Liquid-stock breadth",24,TEXT,True)
    page.text(RIGHT-18,232,f"Quotes {report['checked']}/{report['total']} · Latest 15m candles {report['confirmed']}/{report['checked']}",
              20,GOLD,True,"rt")
    page.text(LEFT+18,266,f"{report['up']} up  /  {report['down']} down  /  {report['flat']} flat",28,TEXT,True)
    for y,label,rows,color in ((310,"Leading vs Nifty",report["leaders"],UP),(340,"Weak vs Nifty",report["weak"],DOWN)):
        page.text(LEFT+18,y,label,19,color,True)
        entries = " · ".join(f"{r['name'].removeprefix('Nifty ')} {r['relative_pp']:+.2f} pp" for r in rows)
        page.text(LEFT+215,y,entries or "Coverage pending",19,TEXT,limit=INNER-240)

    page.text(LEFT,392,"Inspect first",29,TEXT,True)
    cw = (INNER-28)//3
    for i,row in enumerate(report["active"][:3]):
        x = LEFT+i*(cw+14)
        page.box(x,432,cw,144)
        _stock_title(page,x+15,446,row,flags,limit=145)
        color = UP if row["change_pct"]>=0 else DOWN
        page.text(x+15,484,row["status"],23,color,True,limit=cw-32)
        level = f"Level INR {row['level']:,.2f}" if row["level"] is not None else f"15m move {_pct(row.get('bar_move'))}"
        page.text(x+15,515,level,21,TEXT)
        evidence = f"RVOL {row['rvol']:.2f}×" if row["rvol"] is not None else "RVOL pending"
        if row.get("from_watch"):
            evidence += " · From prior watchlist"
        page.text(x+15,546,evidence,19,GOLD,True,limit=cw-32)
    if not report["active"]:
        page.box(LEFT,432,INNER,104)
        page.text(LEFT+18,470,"No verified move to highlight yet",23,TEXT)

    width = (INNER-16)//2
    right = LEFT+width+16
    sections = (("Top 5 gainers",report["gainers"],LEFT,UP),("Top 5 losers",report["losers"],right,DOWN))
    for label,rows,x,color in sections:
        page.text(x,604,label,28,color,True)
        page.box(x,645,width,248)
        page.text(x+15,658,"Stock",19,GOLD,True)
        page.text(x+width-160,658,"Session",19,GOLD,True,"rt")
        page.text(x+width-15,658,"Since open",19,GOLD,True,"rt")
        for i,row in enumerate(rows):
            y = 692+i*36
            page.line(x+15,y-4,x+width-15)
            _stock_title(page,x+15,y,row,flags,limit=175)
            page.text(x+width-160,y,_pct(row["change_pct"]),21,color,True,"rt")
            page.text(x+width-15,y,_pct(row.get("from_open")),21,TEXT,anchor="rt")
        if not rows:
            page.text(x+15,701,"No verified matches",21,TEXT)

    page.text(LEFT,922,"New moves / setup changes",26,TEXT,True)
    page.text(right,922,"Watch next 1–2 sessions",26,TEXT,True)
    page.box(LEFT,966,width,451)
    page.box(right,966,width,451)
    for i,row in enumerate(report["changes"][:5]):
        y = 985+i*80
        _stock_title(page,LEFT+15,y,row,flags,limit=175)
        page.text(LEFT+width-15,y+3,row["status"],19,UP if row["change_pct"]>=0 else DOWN,True,"rt",limit=width-260)
        signs = [f"15m {_pct(row.get('bar_move'))}"]
        if row["level"] is not None:
            signs.append(f"Level INR {row['level']:,.2f}")
        if row["vs_sector"] is not None:
            signs.append(f"vs sector {row['vs_sector']:+.2f} pp")
        if row.get("from_watch"):
            signs.append("From prior watchlist")
        page.text(LEFT+15,y+33," · ".join(signs),19,TEXT,limit=width-30)
        page.line(LEFT+15,y+65,LEFT+width-15)
    if not report["changes"]:
        page.text(LEFT+15,986,"No new verified setup changes",21,TEXT)
    for i,row in enumerate(report["watch"]):
        y = 985+i*80
        _stock_title(page,right+15,y,row,flags,limit=175)
        page.text(RIGHT-15,y+4,f"DAY {row['age']} OF 2 · {row['distance']:.2f}% AWAY",18,GOLD,True,"rt")
        page.text(right+15,y+31,f"{row['low']:,.2f} / {row['high']:,.2f} · "+" + ".join(row["tags"]),
                  19,TEXT,limit=width-30)
        context = (f"{'Above' if row['above_sma'] else 'At/below'} 20D SMA · "
                   f"OBV {row['obv'] or 'pending'} · Delivery {row['delivery'] or 'pending'}")
        page.text(right+15,y+53,context,17,TEXT,limit=width-30)
        page.line(right+15,y+75,RIGHT-15)
    if not report["watch"]:
        page.text(right+15,986,"No verified setups in range",21,TEXT)
    page.line(LEFT,1466,RIGHT)
    page.text(LEFT,1485,"Universe · NSE cash · 20 completed sessions with average traded-value proxy ≥ INR 20 crore",21,TEXT)
    page.text(LEFT,1520,f"Daily baseline and flow · {report['baseline']} · F&O marks verified derivatives eligibility",20,TEXT)
    page.text(LEFT,1555,f"Setup changes vs {_clock(report.get('previous'))} IST" if report.get("previous") else
              "First report for the session",20,GOLD)
    output = BytesIO()
    page.image.save(output,format="PNG",optimize=True)
    return output.getvalue()
