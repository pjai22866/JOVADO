"""Powder Navy images for completed-session watchlist state changes."""
from io import BytesIO
from app.services.sector_rotation_image import LEFT, RIGHT, INNER, Page

BG,CARD,UP,DOWN,NAVY,INK = "#E8EEF7","#FFFFFF","#1B8A6B","#D64550","#1E3A8A","#14213D"
LABELS = {"daily":"Daily cycle alignment","weekly":"Weekly cycle alignment",
          "daily_structure":"Daily price structure","weekly_structure":"Weekly price structure",
          "delivery":"Delivery trend","obv":"OBV trend","confirmation":"Overall confirmation"}


def _label(value):
    return str(value or "Unavailable").replace("_"," ").title()


def render_watchlist_review(report):
    pages=[]
    page=None
    y=0

    def finish():
        page.line(LEFT,1468,RIGHT)
        page.text(LEFT,1490,"Completed-session research · daily cycle alignment and price structure are distinct checks.",20,INK)
        page.text(LEFT,1526,"Review the current Daily / Weekly chart, price, volume and OBV before acting.",21,INK)
        page.text(LEFT,1563,"Missing current data remains pending. All changed stocks are retained across pages.",20,NAVY)
        out=BytesIO()
        page.image.save(out,format="PNG",optimize=True)
        pages.append(out.getvalue())

    def new_page():
        p=Page(background=BG,panel=CARD,line="#CBD7EA")
        p.text(LEFT,39,"TradON",29,NAVY,True)
        p.text(LEFT,90,"Watchlist Review",60,INK,True)
        p.text(RIGHT,105,"COMPLETED DAILY UPDATE",20,NAVY,True,"rt")
        p.text(LEFT,167,"Data as of "+report["as_of"],25,INK)
        previous=sorted({row["previous_date"] for row in report["changes"]})
        p.text(RIGHT,167,"Previous check "+(", ".join(previous) if len(previous)<=2 else "varies by stock"),
               22,INK,anchor="rt")
        p.line(LEFT,211,RIGHT)
        width=(INNER-32)//3
        tiles = [(str(report["checked"])+"/"+str(report["total"]),"Stocks checked"),
                 (str(len(report["changes"])),"Stocks changed"),
                 (str(report["unchanged"]),"No tracked changes")]
        for i,(value,label) in enumerate(tiles):
            x=LEFT+i*(width+16)
            p.box(x,237,width,116)
            p.text(x+20,253,value,43,NAVY,True)
            p.text(x+20,312,label,22,INK)
        p.text(LEFT,381,"Changes to inspect",32,INK,True)
        p.text(RIGHT,392,f"{report['pending']} pending · {report['new_baselines']} new baselines",21,NAVY,anchor="rt")
        return p

    for row in report["changes"]:
        height=145+len(row["fields"])*53
        if page is None or y+height>1438:
            if page is not None:
                finish()
            page=new_page()
            y=435
        page.box(LEFT,y,INNER,height)
        page.text(LEFT+23,y+15,row["symbol"],33,INK,True)
        page.text(RIGHT-22,y+22,"Previous check "+row["previous_date"],21,NAVY,anchor="rt")
        columns=[LEFT+24,LEFT+590,LEFT+797,LEFT+896]
        for x,label in ((columns[0],"WHAT CHANGED"),(columns[1],"PREVIOUS"),(columns[3],"CURRENT")):
            page.text(x,y+65,label,18,NAVY,True)
        for i,change in enumerate(row["fields"]):
            yy=y+96+i*53
            page.line(LEFT+24,yy-9,RIGHT-24)
            page.text(columns[0],yy,LABELS.get(change["field"],change["field"]),25,INK,True)
            page.text(columns[1],yy,_label(change["before"]),25,INK)
            page.text(columns[2],yy,"→",26,NAVY,True)
            value=str(change["after"]).upper()
            color=DOWN if value in ("CONFLICTING","BEARISH","FALLING") else UP if value in ("ALIGNED","SUPPORTING","BULLISH","RISING") else NAVY
            page.text(columns[3],yy,_label(change["after"]),25,color,True)
        page.text(LEFT+24,y+height-34,"Next check: review Daily / Weekly structure and participation on the current chart.",20,INK)
        y+=height+22
    if page is not None:
        finish()
    return tuple(pages)
