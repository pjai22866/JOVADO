"""Teal Telegram card for one completed opening window."""
from io import BytesIO

from app.services.morning_brief_image import AMBER, BG, GREEN, LINE, MUTED, PANEL, RED, TEAL, TEXT, _font, _pct, _tone


def _value(value, precision=2):
    return f"{value:,.{precision}f}" if value is not None else "Unavailable"


def _verdict(nifty):
    gap, daily, change = nifty["gap"], nifty["daily"], nifty["move"]
    if gap is not None and daily is not None:
        if gap > 0 and daily <= 0:
            return "Gap-up faded", RED
        if gap < 0 and daily >= 0:
            return "Gap-down recovered", GREEN
    return ("Buying from open", GREEN) if change > 0 else ("Selling from open", RED) if change < 0 else ("Flat from open", MUTED)


def render_opening_pulse(data):
    from PIL import Image, ImageDraw

    width, height = 1200, 1860
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)

    def write(x, y, label, size=23, color=TEXT, bold=False, anchor="lt", limit=None):
        font = _font(size, bold)
        if limit:
            while draw.textlength(label, font=font) > limit and size > 15:
                size -= 1
                font = _font(size, bold)
        draw.text((x, y), label, fill=color, font=font, anchor=anchor)

    def panel(x, y, w, h, color=LINE):
        draw.rounded_rectangle((x, y, x+w, y+h), radius=15, fill=PANEL, outline=color, width=2)

    def entry(x, y, w, label, value, color=TEXT):
        write(x, y, label, 21, MUTED, limit=w*.63)
        write(x+w, y, value, 21, color, True, "rt", w*.37)

    opened, closed = data["opened"], data["closed"]
    nifty = data["bars"]["Nifty 50"]
    title, tint = _verdict(nifty)
    write(34, 28, "J O V A D O", 20, TEAL, True)
    write(34, 58, "Opening Pulse", 53, bold=True)
    write(1166, 31, f"{opened:%d %b %Y}", 22, bold=True, anchor="rt")
    write(1166, 69, f"{opened:%H:%M}–{closed:%H:%M} IST", 26, TEAL, True, "rt")
    write(1166, 102, "First 15-minute candle", 19, MUTED, anchor="rt")

    panel(34, 137, 1132, 119, tint)
    write(51, 151, "OPENING BIAS", 17, tint, True)
    write(51, 175, title, 38, bold=True)
    write(51, 224, f"Nifty gap {_pct(nifty['gap'])} · From open {_pct(nifty['move'])} · Vs previous close {_pct(nifty['daily'])}", 22, MUTED)

    panel(34, 269, 1132, 117)
    write(51, 284, f"Focus after {closed:%H:%M}", 24, TEAL, True)
    low = nifty["close"] - nifty["low"]
    high = nifty["high"] - nifty["close"]
    nearby = "low" if low <= high else "high"
    write(51, 320, f"Nifty · {_value(nifty[nearby])} opening {nearby} · {_value(min(low, high))} points away", 22, bold=True)
    if focus := data["focus"]:
        write(51, 352, f"{focus['symbol']} · {_pct(focus['move'])} from open · {focus['relative_volume']:.1f}× volume · {focus['reason']}", 21, TEAL)

    for i, name in enumerate(("Nifty 50", "Nifty Bank", "India VIX", "Nifty opening gap")):
        x = 34 + i*286
        panel(x, 401, 274, 122)
        write(x+14, 414, "Bank Nifty" if name == "Nifty Bank" else name, 20, MUTED)
        bar = data["bars"].get(name)
        if name == "Nifty opening gap":
            write(x+14, 446, _pct(nifty["gap"]), 31, _tone(nifty["gap"]), True)
            write(x+14, 484, "vs previous close", 18, MUTED)
        elif bar:
            write(x+14, 443, _value(bar["close"]), 31, _tone(bar["move"]), True)
            if name != "India VIX":
                write(x+14, 479, f"{_pct(bar['daily'])} vs previous close", 17, MUTED)
            write(x+14, 500 if name != "India VIX" else 482, f"{_pct(bar['move'])} from open", 18, _tone(bar["move"]))
        else:
            write(x+14, 453, "Unavailable", 23, AMBER)

    panel(34, 538, 1132, 139)
    write(51, 552, "Cash breadth · vs previous close", 25, bold=True)
    for x, name, scan in ((51, "Nifty 500", data["nifty500"]), (626, "Nifty 50", data["nifty50"])):
        write(x, 589, name, 22, bold=True)
        if scan["covered"]:
            for offset, key, name, color in ((0, "up", "Up", GREEN), (140, "down", "Down", RED), (292, "flat", "Flat", MUTED)):
                write(x+offset, 618, f"{scan[key]} {name}", 21, color, True)
        else:
            write(x, 618, "Opening coverage unavailable", 20, AMBER)
        write(x, 647, f"{scan['covered']}/{scan['total']} members covered", 18, MUTED)

    write(34, 697, "Major sector moves", 29, bold=True)
    sectors = sorted(data["sectors"], key=lambda r: (-r["move"], r["label"]))
    positives = sum(r["move"] > 0 for r in sectors)
    negatives = sum(r["move"] < 0 for r in sectors)
    write(1166, 705, f"{positives} up · {negatives} down · {len(sectors)}/{data['sector_total']} covered · From open", 18, MUTED, anchor="rt")
    panel(34, 735, 1132, 206)
    for i, row in enumerate(sectors):
        x = 51 + (i % 3)*370
        y = 750 + (i // 3)*30
        entry(x, y, 350, row["label"], _pct(row["move"]), _tone(row["move"]))
    if not sectors:
        write(51, 756, "Completed sector candles unavailable", 22, AMBER)

    write(34, 961, "Opening range", 29, bold=True)
    write(1166, 968, "Later candle close confirms a break", 18, MUTED, anchor="rt")
    for x, name in ((34, "Nifty 50"), (609, "Nifty Bank")):
        panel(x, 999, 557, 167)
        write(x+16, 1013, "Bank Nifty" if name == "Nifty Bank" else name, 24, bold=True)
        if bar := data["bars"].get(name):
            height_span = bar["high"] - bar["low"]
            candle_color = _tone(bar["move"])
            candle_x = x + 60
            draw.line((candle_x, 1051, candle_x, 1145), fill=candle_color, width=4)
            if height_span:
                ends = [1051 + (bar["high"]-bar[label])*94/height_span for label in ("open", "close")]
                top, bottom = sorted(ends)
                draw.rounded_rectangle((candle_x-16, top, candle_x+16, max(bottom, top+2)),
                                       radius=3, fill=candle_color)
            for i, label in enumerate(("open", "high", "low", "close")):
                entry(x+110, 1048+i*27, 426, label.title(), _value(bar[label]),
                      GREEN if label == "high" else RED if label == "low" else TEXT)
        else:
            write(x+16, 1050, "Completed candle unavailable", 20, AMBER)

    write(34, 1184, "Nifty options & index participation", 29, bold=True)
    panel(34, 1221, 557, 252)
    panel(609, 1221, 557, 252)
    write(50, 1236, "Nifty options · OI change", 24, bold=True)
    if options := data["options"]:
        a, b = options["start"], options["end"]
        first, last = (row["observed_at"][11:19] for row in (a,b))
        write(50, 1268, f"Observed {first} → {last} IST · Expiry {b['expiry']}", 17, MUTED)
        write(50, 1294, "Strike", 17, MUTED)
        write(359, 1294, "Call Δ OI", 17, MUTED, anchor="rt")
        write(572, 1294, "Put Δ OI", 17, MUTED, anchor="rt")
        for i, (strike, call, put) in enumerate(options["changes"]):
            y = 1317+i*22
            write(50, y, _value(strike, 0), 18)
            write(359, y, f"{call/100000:+.2f}L", 18, anchor="rt")
            write(572, y, f"{put/100000:+.2f}L", 18, anchor="rt")
        write(50, 1428, f"Max Call {_value(a['resistance_strike'],0)} → {_value(b['resistance_strike'],0)} · PCR {_value(a['pcr'],3)} → {_value(b['pcr'],3)}", 17, TEAL, True, limit=520)
        write(50, 1450, f"Max Put {_value(a['support_strike'],0)} → {_value(b['support_strike'],0)}", 17, TEAL, True)
    else:
        write(50, 1274, "Matched opening and closing OI snapshots unavailable", 19, AMBER, limit=520)

    write(625, 1236, "Nifty point contributors", 24, bold=True)
    if nifty["previous"]:
        write(625, 1266, f"Net {nifty['close']-nifty['previous']:+,.2f} pts vs previous close", 20, _tone(nifty["daily"]))
    write(625, 1290, "Constituent weights unavailable · Member moves vs prior close", 16, AMBER, limit=520)
    for i, (rows, color) in enumerate(((data["nifty_members_up"], GREEN), (data["nifty_members_down"], RED))):
        if rows:
            write(625, 1312+i*20, " · ".join(f"{r['symbol']} {_pct(r['daily'])}" for r in rows), 18, color)
    write(625, 1360, "Index futures · Same contract", 21, bold=True)
    for i, row in enumerate(data["futures"]):
        write(625, 1387+i*22, f"{row['name']} · {row['label']} · Price {_pct(row['price'])} · OI {_pct(row['oi'])}", 17, _tone(row["price"]), limit=520)
    if not data["futures"]:
        write(625, 1387, "Matched futures observations unavailable", 18, AMBER)
    write(625, 1440, "Cash turnover · Verified opening value unavailable", 17, MUTED, limit=520)

    write(34, 1492, "F&O stock movers", 29, bold=True)
    write(1166, 1499, f"{data['fno_covered']}/{data['fno_total']} covered · Price from open", 19, MUTED, anchor="rt")
    for x, title, rows, color in ((34, "Gainers", data["leaders"], GREEN), (609, "Losers", data["laggards"], RED)):
        panel(x, 1530, 557, 222)
        write(x+16, 1546, title, 23, color, True)
        write(x+369, 1551, "Rel. volume", 18, MUTED, anchor="rt")
        write(x+537, 1551, "Move", 18, MUTED, anchor="rt")
        for i, row in enumerate(rows):
            y = 1586+i*29
            write(x+16, y, row["symbol"], 22, limit=250)
            ratio = row["relative_volume"]
            write(x+369, y, f"{ratio:.1f}×" if ratio is not None else "—", 21, anchor="rt")
            write(x+537, y, _pct(row["move"]), 21, color, True, "rt")
        if not rows:
            write(x+16, 1586, "No verified names in covered set", 20, MUTED)

    draw.line((34, 1774, 1166, 1774), fill=LINE, width=2)
    write(34, 1790, "Relative volume uses the first 15 minutes of 20 prior verified sessions.", 20, MUTED)
    write(34, 1820, "Source · Upstox intraday candles / snapshots and JOVADO's completed-session data", 18, MUTED)
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()
