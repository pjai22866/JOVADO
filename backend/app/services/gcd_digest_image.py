"""Cream Paper GCD digest pages with delivery-based comparison badges."""
from collections import Counter
from datetime import date
from io import BytesIO

from app.services.sector_rotation_image import INNER, LEFT, RIGHT, Page

BG, PANEL, UP, DOWN, GOLD, INK = "#F6F1E7","#FFFAF0","#2F7D4F","#C0392B","#B8860B","#2B2418"


def _value(value):
    return str(value or "Unavailable").replace("_"," ").title()


def _tone(value):
    return UP if str(value).upper() in ("ALIGNED","RISING","BULLISH") else DOWN if str(value).upper() in ("FALLING","BEARISH","CONFLICTING") else GOLD


def _date(value):
    try:
        return date.fromisoformat(str(value)).strftime("%d-%m-%y")
    except ValueError:
        return "Pending"


def render_gcd_digest(title, candidates, as_of, *, focus):
    """Focus is date-first; Quick groups sector cards into two columns."""
    if focus:
        return _render_focus_table(title, candidates, as_of)
    return _render_quick_cards(title, candidates, as_of)


def _render_focus_table(title, candidates, as_of):
    """Keep the approved date-first rows and repeat labelled columns per date."""
    from collections import defaultdict
    groups = defaultdict(list)
    for row in sorted(candidates,key=lambda r:str((r.get("cycle") or {}).get("anchor_date",""))):
        groups[str((row.get("cycle") or {}).get("anchor_date",""))].append(row)
    columns = [LEFT+16,LEFT+220,LEFT+552,LEFT+740,LEFT+966,LEFT+1170]
    pages=[]
    def new_page():
        p=Page(background=BG,panel=PANEL,line="#E2D8C5")
        p.text(LEFT,35,"TradON",28,GOLD,True)
        p.text(LEFT,80,title,54,INK,True)
        p.text(RIGHT,104,f"{len(candidates)} cycles",28,INK,True,"rt")
        p.text(LEFT,153,"Data as of "+_date(as_of),24,INK)
        p.line(LEFT,195,RIGHT)
        p.box(LEFT,215,INNER,79)
        p.text(LEFT+18,229,"CYCLES CLOSE TO THEIR WINDOW",22,GOLD,True)
        p.text(LEFT+18,263,"Review cycle direction, technical alignment and participation before the live chart.",22,INK)
        return p
    def finish(p):
        p.line(LEFT,1462,RIGHT)
        p.text(LEFT,1484,"Historical cycle evidence · calendar anchors require verified exchange-session alignment.",20,INK)
        p.text(LEFT,1519,"New / Moved to Focus / Changed compare the previous successfully delivered digest.",20,INK)
        p.text(LEFT,1554,"Research alert only. Review the live chart and your own risk before acting.",21,INK)
        out=BytesIO();p.image.save(out,format="PNG",optimize=True);pages.append(out.getvalue())
    p=new_page();y=316
    for anchor,rows in groups.items():
        for i,row in enumerate(rows):
            if y+152>1328:
                finish(p);p=new_page();y=316;i=0
            if i==0:
                days=row.get("starts_in_calendar_days")
                countdown = f" · Starts in {days} calendar "+("day" if days==1 else "days") if days is not None and days>0 else " · Calendar anchor today" if days==0 else ""
                p.text(LEFT,y,f"STARTS {_date(anchor)} · {len(rows)} "+("cycle" if len(rows)==1 else "cycles")+countdown,26,GOLD,True)
                y+=40
                for x,label in zip(columns,("Stock / Cycle side","History / Validation / Window","Seasonality","Daily / Weekly","Delivery","OBV")):
                    p.text(x,y,label,17,GOLD,True)
                y+=28
            cycle=row.get("cycle") or {}
            comparison=row.get("digest_comparison") or {}
            participation=row.get("participation") or {}
            technical=row.get("technical") or {}
            validation=row.get("validation") or cycle.get("validation") or {}
            p.box(LEFT,y,INNER,84)
            p.text(columns[0],y+11,row["symbol"],23,INK,True,limit=198)
            p.text(columns[0],y+44,_value(cycle.get("direction")),20,_tone(cycle.get("direction")),True)
            win=cycle.get("win_rate_pct");rate=f"{float(win):.1f}%" if win is not None else "Pending"
            history=f"{cycle.get('sample_years','—')}Y · {rate} win · "+_value(validation.get("status"))
            p.text(columns[1],y+12,history,19,GOLD,limit=330)
            duration=cycle.get("window_sessions")
            p.text(columns[1],y+43,f"{duration} trading sessions" if duration else "Duration pending",19,INK)
            values=[(row.get("seasonality") or {}).get("status"),(participation.get("delivery") or {}).get("trend"),
                    (participation.get("obv") or {}).get("trend")]
            for x,value in zip((columns[2],columns[4],columns[5]),values):
                p.text(x,y+14,_value(value),19,_tone(value),True,limit=174)
            status=comparison.get("label","First baseline")
            prev=comparison.get("previous_as_of")
            p.text(columns[1],y+65,status+(" · vs "+_date(prev) if prev else ""),16,GOLD,True,limit=320)
            alignment="Daily "+_value((technical.get("daily") or {}).get("cycle_alignment"))+" · Weekly "+_value((technical.get("weekly") or {}).get("cycle_alignment"))
            identity=row.get("sector") or "Other qualifying cycles"
            if row.get("industry"):identity+=" / "+row["industry"]
            p.text(columns[0],y+65,identity,15,INK,limit=195)
            change=", ".join(comparison.get("changed") or [])
            daily = _value((technical.get("daily") or {}).get("cycle_alignment"))
            weekly = _value((technical.get("weekly") or {}).get("cycle_alignment"))
            p.text(columns[3],y+12,"D  "+daily,18,_tone(daily),True,limit=210)
            p.text(columns[3],y+42,"W  "+weekly,18,_tone(weekly),True,limit=210)
            if change:
                p.text(columns[2],y+65,"Changed "+change,15,GOLD,limit=INNER-570)
            y+=93
        y+=11
    sectors=Counter(row.get("sector") for row in candidates if row.get("sector"))
    industries=Counter(row.get("industry") for row in candidates if row.get("industry"))
    p.text(LEFT,y+8,"Sector / industry clusters",22,INK,True);y+=42
    for sector,count in sectors.items():
        p.text(LEFT,y,f"{sector} · {count} stocks",19,GOLD,True);y+=25
    for industry,count in industries.items():
        if count>=2:
            p.text(LEFT+18,y,f"{industry} · {count} stocks",18,INK);y+=25
    finish(p)
    return tuple(pages)


def _render_quick_cards(title, candidates, as_of):
    from collections import defaultdict
    from app.services.morning_brief_image import _font

    groups = defaultdict(list)
    for row in candidates:
        groups[row.get("sector") or "Other qualifying cycles"].append(row)
    pages = []

    def new_page():
        page = Page(background=BG,panel=PANEL,line="#E2D8C5")
        page.text(LEFT,35,"TradON",28,GOLD,True)
        page.text(LEFT,80,title,54,INK,True)
        page.text(RIGHT,106,f"{len(candidates)} cycles",28,INK,True,"rt")
        page.text(LEFT,155,"Data as of "+_date(as_of),24,INK)
        page.line(LEFT,195,RIGHT)
        page.box(LEFT,214,INNER,80)
        page.text(LEFT+18,230,"APPROACHING CYCLES",22,GOLD,True)
        page.text(LEFT+18,265,"Add qualifying cycles to your review list. Check current confirmation.",22,INK)
        return page

    def finish(page):
        page.line(LEFT,1470,RIGHT)
        page.text(LEFT,1490,"Calendar anchors require verified exchange-session alignment.",21,INK)
        page.text(LEFT,1525,"Historical cycle evidence. Review the live chart and your own risk.",21,INK)
        page.text(LEFT,1560,"Research alert only. Comparison uses the previous successfully delivered digest.",20,INK)
        out=BytesIO()
        page.image.save(out,format="PNG",optimize=True)
        pages.append(out.getvalue())

    page=new_page()
    ends=[317,317]
    width=(INNER-16)//2
    for sector,rows in groups.items():
        position=0
        while position<len(rows):
            column=0 if ends[0]<=ends[1] else 1
            capacity=int((1440-ends[column]-52)//135)
            if capacity<1:
                finish(page)
                page=new_page()
                ends=[317,317]
                continue
            selected=rows[position:position+capacity]
            x=LEFT+column*(width+16)
            y=ends[column]
            page.box(x,y,width,52+len(selected)*135)
            page.text(x+17,y+14,sector+f" · {len(rows)} stocks",24,GOLD,True,limit=width-34)
            for i,row in enumerate(selected):
                yy=y+53+i*135
                cycle=row.get("cycle") or {}
                comparison=row.get("digest_comparison") or {}
                direction=_value(cycle.get("direction"))
                page.line(x+17,yy-5,x+width-17)
                page.text(x+17,yy,row["symbol"],25,INK,True,limit=210)
                page.text(x+width-17,yy+4,direction+" · "+comparison.get("label","First baseline"),
                          18,_tone(direction),True,"rt",limit=width-250)
                days=row.get("starts_in_calendar_days")
                count=f"In {days} calendar days" if days is not None else "Countdown pending"
                page.text(x+17,yy+32,"Starts "+_date(cycle.get("anchor_date"))+" · "+count,20,INK)
                win=cycle.get("win_rate_pct")
                rate=f"{float(win):.1f}%" if win is not None else "Pending"
                validation=row.get("validation") or cycle.get("validation") or {}
                history=f"{cycle.get('sample_years','—')}Y · {rate} win · "+_value(validation.get("status"))
                duration=cycle.get("window_sessions")
                history+=f" · {duration} sessions" if duration else " · Duration pending"
                page.text(x+17,yy+59,history,19,GOLD,True,limit=width-34)
                participation=row.get("participation") or {}
                fields=[("Seasonality",(row.get("seasonality") or {}).get("status")),
                        ("Delivery",(participation.get("delivery") or {}).get("trend")),
                        ("OBV",(participation.get("obv") or {}).get("trend"))]
                xx=x+17
                for label,value in fields:
                    message=label+" "+_value(value)
                    page.text(xx,yy+86,message,17,_tone(value),True)
                    xx+=page.draw.textlength(message,font=_font(17,True))+18
                technical=row.get("technical") or {}
                context="Daily "+_value((technical.get("daily") or {}).get("cycle_alignment"))
                context+=" · Weekly "+_value((technical.get("weekly") or {}).get("cycle_alignment"))
                if row.get("industry"):
                    context+=" · "+row["industry"]
                page.text(x+17,yy+111,context,16,INK,limit=width-34)
            ends[column]=y+52+len(selected)*135+16
            position+=len(selected)
    finish(page)
    return tuple(pages)
