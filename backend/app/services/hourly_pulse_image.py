"""Render the four Hourly Pulse Telegram pages from a single saved report."""
from datetime import datetime, timedelta
from io import BytesIO

from PIL import Image, ImageDraw

from app.services.hourly_pulse import INDEX_FUTURES, IST, MAJOR_INDICES, OPTION_INDICES, POSITION_LABELS, move
from app.services.morning_brief_image import AMBER, GREEN, HEIGHT, MUTED, RED, TEXT, WIDTH, _font

BG, PANEL, LINE, ACCENT = "#171c23", "#252e3a", "#465467", "#d2dce8"

LEFT, RIGHT = 44, WIDTH - 44
CONTENT = RIGHT - LEFT
HALF = (CONTENT - 16) // 2


def _color(value):
    return GREEN if value and value > 0 else RED if value and value < 0 else MUTED


def _pct(value):
    return f"{value:+.2f}%".replace("-", "−") if value is not None else "—"


def _num(value, digits=2):
    return f"{value:,.{digits}f}" if value is not None else "—"


def _oi(value, signed=False):
    sign = "+" if signed else ","
    return f"{value/100000:{sign}.2f}L".replace("-", "−") if value is not None else "—"


def _sector(name):
    return name.removeprefix("Nifty ")


class Page:
    def __init__(self, number, title, boundary, start):
        self.image = Image.new("RGB", (WIDTH, HEIGHT), BG)
        self.draw = ImageDraw.Draw(self.image)
        self.text(LEFT, 29, "TradON   /   HOURLY PULSE", 23, ACCENT, True)
        self.text(RIGHT, 29, f"{number} / 4", 22, MUTED, True, "rt")
        self.text(LEFT, 73, title, 52, TEXT, True)
        self.text(RIGHT, 82, f"{boundary:%d %b %Y}  ·  {boundary:%H:%M} IST", 23, TEXT, True, "rt")
        self.text(RIGHT, 119, f"{start:%H:%M}–{boundary:%H:%M} IST", 20, MUTED, anchor="rt")
        self.rule(LEFT, 154, RIGHT)

    def text(self, x, y, value, size=25, color=TEXT, bold=False, anchor="lt", limit=None):
        font = _font(size, bold)
        if limit:
            while size > 16 and self.draw.textlength(value, font=font) > limit:
                size -= 1
                font = _font(size, bold)
            if self.draw.textlength(value, font=font) > limit:
                while value and self.draw.textlength(value + "…", font=font) > limit:
                    value = value[:-1]
                value += "…"
        self.draw.text((x, y), value, font=font, fill=color, anchor=anchor)

    def card(self, x, y, width, height):
        self.draw.rounded_rectangle((x, y, x + width, y + height), radius=16, fill=PANEL, outline=LINE)

    def rule(self, x, y, end):
        self.draw.line((x, y, end, y), fill=LINE, width=2)

    def hero(self, heading, lines, accent=ACCENT):
        self.card(LEFT, 180, CONTENT, 165)
        self.draw.rounded_rectangle((LEFT, 180, LEFT + 6, 345), radius=3, fill=accent)
        self.text(72, 205, heading, 48, TEXT, True, limit=CONTENT - 60)
        for row, line in enumerate(lines):
            self.text(74, 272 + row * 34, line, 26, MUTED, limit=CONTENT - 74)

    def table(self, y, title, columns, rows, *, step=48, left_columns=(0,)):
        self.card(LEFT, y, CONTENT, 105 + step * max(1, len(rows)))
        self.text(LEFT + 22, y + 20, title, 29, TEXT, True)
        for index, (label, offset) in enumerate(columns):
            anchor = "lt" if index in left_columns else "rt"
            self.text(LEFT + offset, y + 65, label, 21, MUTED, True, anchor)
        for row_index, row in enumerate(rows or [("Comparable data unavailable",)]):
            yy = y + 107 + row_index * step
            self.rule(LEFT + 21, yy - 10, RIGHT - 21)
            for index, (value, (_, offset)) in enumerate(zip(row, columns)):
                value, color = value if isinstance(value, tuple) else (value, TEXT)
                anchor = "lt" if index in left_columns else "rt"
                self.text(LEFT + offset, yy, value, 24, color, index == 0, anchor)

    def note(self, x, y, width, height, title, lines):
        self.card(x, y, width, height)
        self.text(x + 21, y + 20, title, 27, TEXT, True)
        for index, (line, color) in enumerate(lines):
            self.text(x + 21, y + 65 + index * 34, line, 23, color, limit=width - 42)

    def finish(self, note):
        self.rule(LEFT, 1546, RIGHT)
        self.text(LEFT, 1571, note, 20, MUTED, limit=CONTENT)
        output = BytesIO()
        self.image.save(output, format="PNG", optimize=True)
        return output.getvalue()


def _breadth(report, name):
    return report.get("breadth", {}).get(name, {})


def _opening_position(bar, price):
    if price is None or bar.get("low") is None or bar.get("high") is None:
        return None
    if price < bar["low"]:
        return "Below"
    if price > bar["high"]:
        return "Above"
    return "Inside"


def _market_read(report):
    bar = report["index"].get("Nifty 50", {})
    change = bar.get("move")
    breadth = _breadth(report, "Nifty 500")
    matched = breadth.get("matched")
    current, prior = breadth.get("latest"), breadth.get("previous")
    decline_delta = current["down"] - prior["down"] if matched and current and prior else None
    if change is None:
        title = "Nifty hourly candle unavailable"
    elif change < 0 and decline_delta is not None and decline_delta > 0:
        title = "Selling widened in the latest hour"
    elif change > 0 and decline_delta is not None and decline_delta < 0:
        title = "Participation improved in the latest hour"
    elif change:
        title = "Nifty fell in the latest hour" if change < 0 else "Nifty rose in the latest hour"
    else:
        title = "Nifty was flat in the latest hour"

    evidence = [f"Nifty {_pct(change)} this hour"] if change is not None else []
    prior_close = report.get("previous_index", {}).get("Nifty 50", {}).get("close")
    opens = report.get("opening_range", {}).get("Nifty 50", {})
    old_zone = _opening_position(opens, prior_close)
    zone = _opening_position(opens, bar.get("close"))
    if zone:
        if old_zone and old_zone != zone:
            evidence.append("re-entered its opening range" if zone == "Inside" else f"moved {zone.lower()} the opening range")
        else:
            evidence.append(f"{zone.lower()} the opening range")
    if decline_delta is not None:
        evidence.append(f"Nifty 500 decliners {prior['down']} → {current['down']}")
    elif current and matched:
        evidence.append(f"Nifty 500 · {current['up']} up / {current['down']} down")
    anchor = report.get("anchor_index", {}).get("Nifty 50", {}).get("close")
    since = move(bar.get("close"), anchor)
    session_change = bar.get("session_pct")
    comparison = []
    if not report.get("first_hour"):
        comparison.append(f"Nifty {_pct(since)} since 10:15" if since is not None else "10:15 index baseline unavailable")
    if session_change is not None:
        comparison.append(f"{_pct(session_change)} versus the previous session close")
    return title, [" · ".join(evidence) or "Hourly comparison unavailable", " · ".join(comparison)], _color(change)


def _candle_card(p, x, name, bar, session, start, boundary):
    y = 906
    p.card(x, y, HALF, 205)
    p.text(x + 22, y + 17, name, 29, TEXT, True)
    candles = [(f"09:15–{boundary:%H:%M}", session), (f"{start:%H:%M}–{boundary:%H:%M}", bar)]
    complete = [b for _, b in candles if b and all(b.get(k) is not None for k in ("open", "high", "low", "close"))]
    low = min((b["low"] for b in complete), default=0)
    high = max((b["high"] for b in complete), default=0)

    def position(value):
        return y + 89 + round(96 * (high - value) / (high - low)) if high > low else y + 137

    for index, (label, b) in enumerate(candles):
        left = x + 21 + index * (HALF // 2 - 4)
        p.text(left, y + 59, label, 23, ACCENT, True)
        if b not in complete:
            p.text(left, y + 98, "Candle unavailable", 22, AMBER)
            continue
        xx = left + 14
        color = _color(b["close"] - b["open"])
        p.draw.line((xx, position(b["high"]), xx, position(b["low"])), fill=color, width=3)
        top, bottom = sorted((position(b["open"]), position(b["close"])))
        p.draw.rectangle((xx - 7, top, xx + 7, max(top + 3, bottom)), fill=color)
        for row, key in enumerate(("open", "high", "low", "close")):
            p.text(left + 37, y + 89 + row * 25, f"{key[0].upper()}  {_num(b[key])}", 21,
                   TEXT if key == "close" else MUTED, key == "close")


def _market_page(report, boundary, start):
    p = Page(1, "Market View", boundary, start)
    first = report.get("first_hour")
    indices = report["index"]
    n, bank = (indices.get(name, {}) for name in OPTION_INDICES)
    breadth = _breadth(report, "Nifty 500")
    count = breadth.get("matched")
    current = breadth.get("latest") or {}
    p.hero(*_market_read(report))
    tiles = [
        ("Nifty 50", _num(n.get("close")), f"{_pct(n.get('move'))} latest hour", _color(n.get("move"))),
        ("Bank Nifty", _num(bank.get("close")), f"{_pct(bank.get('move'))} latest hour", _color(bank.get("move"))),
        ("Nifty 500 breadth", f"{current['up']} up / {current['down']} down" if count else "Unavailable",
         f"{current['flat']} flat · {count} stocks covered" if count else "Comparable stock candles missing", _color(current.get("up", 0)-current.get("down", 0))),
    ]
    for i, (title, value, subtitle, color) in enumerate(tiles):
        x = LEFT + i * 476
        p.card(x, 368, 460, 145)
        p.text(x + 21, 387, title, 26, MUTED, True)
        p.text(x + 21, 425, value, 43, color, True, limit=418)
        p.text(x + 21, 482, subtitle, 21, MUTED)
    rows = []
    for name in MAJOR_INDICES:
        now = indices.get(name, {})
        before = report.get("previous_index", {}).get(name, {}).get("move")
        baseline = report.get("anchor_index", {}).get(name, {}).get("close")
        measures = [now.get("move")] if first else [before, now.get("move"), move(now.get("close"), baseline)]
        rows.append((name, *((_pct(value), _color(value)) for value in measures)))
    columns = (("Index", 22), (f"{start:%H:%M}–{boundary:%H:%M}", 1388)) if first else (
        ("Index", 22), ("Previous hour", 776), (f"{start:%H:%M}–{boundary:%H:%M}", 1060), ("Since 10:15", 1388))
    p.table(538, "Index movement", columns, rows)
    p.text(LEFT, 864, "Candle detail", 28, TEXT, True)
    p.text(RIGHT, 865, "Session so far  /  Latest hour", 22, MUTED, anchor="rt")
    for i, (name, bar) in enumerate(zip(OPTION_INDICES, (n, bank))):
        _candle_card(p, LEFT + i*(HALF+16), name, bar, bar.get("session_bar") or (bar if first else None), start, boundary)
    opening = report.get("opening_range", {})
    levels = []
    for name, bar in zip(OPTION_INDICES, (n, bank)):
        opening_bar = opening.get(name, {})
        pos = _opening_position(opening_bar, bar.get("close"))
        levels.append((f"{name} · {_num(opening_bar['low'],0)}–{_num(opening_bar['high'],0)} · {pos}"
                       if pos else f"{name} · Range unavailable", RED if pos == "Below" else ACCENT if pos else AMBER))
    gap = report.get("opening_gap")
    status = ("Filled" if gap["filled"] else "Unfilled") if gap else "Fill status unavailable"
    levels.append((f"Nifty cash gap {_pct(opening.get('Nifty 50',{}).get('gap'))} · {status}", MUTED))
    p.note(LEFT, 1133, HALF, 199, "Opening range · 09:15–09:30", levels)
    extremes = report.get("new_extremes", {})
    anchor = report.get("anchor_breadth_1015") or {}
    vix = indices.get("India VIX", {})
    participation = [
        (f"{len(extremes['highs'])} new highs / {len(extremes['lows'])} new lows · Nifty 200"
         if extremes.get("coverage") else "Comparable new highs/lows unavailable", MUTED),
    ]
    if not first:
        participation.append((f"Nifty 500 since 10:15 · {anchor['latest']['up']} up / {anchor['latest']['down']} down"
                              if anchor.get("matched") else "10:15 breadth baseline unavailable", MUTED))
    participation.append((f"India VIX {_num(vix.get('close'))} · {_pct(vix.get('move'))} this hour", MUTED))
    p.note(LEFT+HALF+16, 1133, HALF, 199, "Participation & volatility", participation)
    previous = opening.get("Nifty 50", {}).get("previous") or n.get("session_bar", {}).get("previous_close")
    estimate = report.get("estimated_vix_points")
    daily_range = f"{_num(previous-estimate,0)}–{_num(previous+estimate,0)}" if previous and estimate else "unavailable"
    gift = report.get("gift_nifty_open")
    gift_text = f"GIFT Nifty at open {_num(gift.get('price'))} · {_pct(gift.get('change_pct'))}" if gift else "Opening GIFT Nifty quote unavailable."
    p.note(LEFT, 1354, CONTENT, 135, "Levels to keep in view", [
        (f"Nifty opening low {_num(opening.get('Nifty 50',{}).get('low'))} · VIX-implied daily range {daily_range}", TEXT),
        (gift_text, MUTED),
    ])
    return p.finish("Hour-on-hour breadth uses matched stocks. VIX-implied range is an estimate.")


def _sector_read(sectors):
    if not sectors:
        return "Sector comparison unavailable", ["No confirmed sector-index candles for this hour."]
    strongest, weakest = sectors[0], sectors[-1]
    if strongest["move"] > 0:
        headline = f"{_sector(strongest['name'])} led"
    else:
        headline = f"{_sector(strongest['name'])} held up best"
    if weakest["name"] != strongest["name"]:
        headline += f"; {_sector(weakest['name'])} lagged"
    down = sum(s["move"] < 0 for s in sectors)
    up = sum(s["move"] > 0 for s in sectors)
    context = f"{len(sectors)} covered sectors · {up} up / {down} down / {len(sectors)-up-down} flat."
    relative = strongest.get("relative_pp")
    if relative is not None:
        context += f"  {_sector(strongest['name'])} vs Nifty {relative:+.2f} pp."
    against = [s for s in sectors if s.get("against_morning_plan")]
    details = []
    for sector in against:
        expected = "lead" if sector.get("morning_plan") == "LEADING" else "lag"
        actual = "lagged" if sector.get("relative_pp",0)<0 else "led"
        details.append(f"Morning plan expected {_sector(sector['name'])} to {expected}; it {actual} Nifty ({sector['relative_pp']:+.2f} pp, latest hour).")
    return headline, [context, " ".join(details)]


def _sectors(p, sectors):
    p.card(LEFT, 368, CONTENT, 390)
    p.text(66, 391, "Sector rotation · Relative to Nifty", 30, TEXT, True)
    if not sectors:
        p.text(65, 481, "Confirmed sector moves unavailable", 24, AMBER)
        return
    covered = [s for s in sectors if s.get("relative_pp") is not None]
    ranked = covered or sectors
    visible = ranked[:3] + ranked[max(3, len(ranked)-3):]
    scale = max((abs(s.get("relative_pp") or 0) for s in visible), default=0)
    for label, x in (("Sector", 65), ("vs Nifty", 1010), ("Latest hour", 1255), ("Since 10:15", 1432)):
        p.text(x, 436, label, 21, MUTED, True, "lt" if x == 65 else "rt")
    for index, sector in enumerate(visible):
        y = 481 + index * 40
        if index == 3:
            p.rule(65, y-9, 1432)
        relative = sector.get("relative_pp")
        color = _color(relative)
        p.text(65, y, _sector(sector["name"]), 25, TEXT, True, limit=340)
        x = 655
        p.draw.line((x, y-2, x, y+22), fill=LINE, width=2)
        if scale and relative:
            end = x + round(230 * relative / scale)
            p.draw.rounded_rectangle((min(x, end), y+5, max(x, end)+1, y+16), radius=5, fill=color)
        p.text(1010, y, f"{relative:+.2f} pp".replace("-", "−") if relative is not None else "—", 24, color, True, "rt")
        for value, col in ((sector["move"],1255),(sector.get("since_anchor"),1432)):
            p.text(col, y, _pct(value), 24, _color(value), True, "rt")
    leaders = ranked[0].get("leaders", [])
    if leaders:
        examples = " · ".join(f"{r['symbol']} {_pct(r['move'])}" for r in leaders)
        p.text(65, 727, f"{_sector(ranked[0]['name'])} strongest covered members · {examples}", 22, MUTED, limit=CONTENT-44)


def _rank_examples(changes, name_for):
    new, dropped, moved = set(), set(), set()
    for delta in changes.values():
        new.update(name_for(code) for code in delta.get("new", []))
        dropped.update(name_for(code) for code in delta.get("dropped", []))
        moved.update(name_for(code) for code in delta.get("moved", {}))
    examples = []
    for key, label in (("new", "new"), ("dropped", "dropped"), ("moved", "rank changed")):
        for group in ("cash_up","cash_down","futures_up","futures_down"):
            delta = changes.get(group, {})
            names = delta.get(key, [])
            if names:
                code = next(iter(names))
                detail = f" {names[code]:+d}" if key=="moved" else ""
                examples.append(f"{name_for(code)} {label}{detail}")
                break
    return len(new),len(dropped),len(moved)," · ".join(examples)


def _movers_page(report, boundary, start):
    p = Page(2, "Sectors & Stock Focus", boundary, start)
    sectors = sorted(report.get("sector_rotation", []), key=lambda s: -s["move"])
    p.hero(*_sector_read(sectors))
    _sectors(p, sectors)
    futures = report.get("futures", {})
    futures_labels = report.get("futures_symbols", {})
    cash = report.get("cash_movers", {})
    ranks = report.get("ranks", {})
    changes = report.get("rank_changes", {})
    volume = report.get("futures_relative_volume", {})
    coverage = report.get("coverage", {})

    def name_for(code):
        return futures_labels.get(code, futures.get(code, {}).get("name", code))

    for i, (name, key, color) in enumerate((
        ("Cash gainers","cash_up",GREEN),("Cash losers","cash_down",RED),
        ("Futures gainers","futures_up",GREEN),("Futures losers","futures_down",RED),
    )):
        x = LEFT + i*357
        p.card(x, 785, 342, 239)
        p.text(x+18, 805, name, 26, color, True)
        is_cash = key.startswith("cash")
        values = [(name_for(code), cash.get(code) if is_cash else futures.get(code, {}).get("price_pct"))
                  for code in ranks.get(key, [])[:5]]
        if not values:
            scope = "cash_ohlc" if is_cash else "futures_pairs"
            label = "No matches in covered universe" if coverage.get(scope) else "Hourly coverage unavailable"
            p.text(x+18, 849, label, 20, MUTED if coverage.get(scope) else AMBER, limit=304)
        for j, (symbol, change) in enumerate(values):
            p.text(x+18, 849+j*31, symbol, 23, TEXT, True, limit=195)
            p.text(x+323, 849+j*31, _pct(change), 23, _color(change), True, "rt")

    p.card(LEFT, 1037, CONTENT, 243)
    p.text(65,1055,"Futures positioning · full hourly stock view on page 4",27,TEXT,True)
    from app.services.hourly_pulse_insights import active_futures
    from app.services.hourly_pulse_config import POSITION_COLORS
    active = report.get("active_futures") if "active_futures" in report else active_futures(report)
    for index, group in enumerate(POSITION_LABELS.values()):
        count = sum(row["position"]==group for row in active)
        p.text(65+index%2*710,1101+index//2*38,f"{group} · {count}",24,POSITION_COLORS[group],True)
    p.text(65,1188,"Hidden relative strength / weakness · latest hour",22,TEXT,True)
    hidden = report.get("hidden_strength_weakness",[])[:2]
    for index, row in enumerate(hidden):
        p.text(65,1222+index*24,f"{row['symbol']} {_pct(row['move'])} while {_sector(row['sector'])} {_pct(row['sector_move'])}",
               20,MUTED,limit=CONTENT-45)
    p.card(LEFT, 1298, CONTENT, 123)
    p.text(65, 1310, "What changed on the lists", 27, TEXT, True)
    if changes:
        new, dropped, moved, examples = _rank_examples(changes, name_for)
        p.text(65, 1350, f"{new} New   ·   {dropped} Dropped   ·   {moved} Rank moved", 30, ACCENT, True)
        p.text(65, 1388, examples or "No confirmed changes in covered lists", 23, MUTED, limit=CONTENT-45)
    else:
        message = "First-hour baseline · Rank comparisons start next hour" if report.get("first_hour") else "Prior list comparison unavailable"
        p.text(65, 1350, message, 26, MUTED)
    volumes = []
    for name, entries in (("cash",report.get("cash_relative_volume", {})),("futures",volume)):
        top = max(entries.items(),key=lambda item: item[1]["ratio"],default=None)
        if top:
            volumes.append(f"{name_for(top[0])} {name} {top[1]['ratio']:.2f}×")
    p.card(LEFT,1430,CONTENT,104)
    p.text(65,1441,"Participation & Interest",24,ACCENT,True)
    volume_breadth = report.get("volume_breadth") or {}
    if volume_breadth.get("covered"):
        total = volume_breadth["up"]+volume_breadth["down"]
        up_share = 100*volume_breadth["up"]/total if total else 0
        text = f"Latest-hour up-volume {up_share:.1f}% / down-volume {100-up_share:.1f}% · {volume_breadth['covered']} Nifty 500 stocks"
    else:
        text = "Hourly volume standouts · "+"   ·   ".join(volumes) if volumes else "Comparable latest-hour volume unavailable"
    p.text(65,1470,text,20,TEXT,limit=CONTENT-45)
    evidence = []
    for row in report.get("participation",[]):
        stamp = datetime.fromisoformat(row["as_of"]).astimezone(IST)
        pressure = (row.get("pressure") or "").replace("_"," ").title()
        if pressure and pressure not in ("Unavailable","Unclassified"):
            line = f"{row['symbol']} {pressure} {stamp:%H:%M}"
        else:
            line = f"{row['symbol']} {stamp:%H:%M}"
        if row.get("relative_volume") is not None:
            line += f" · {row['relative_volume']:.2f}× live RVOL"
        dated = "/".join(str(row[k]).title() for k in ("delivery","obv") if row.get(k))
        if dated and row.get("daily_as_of"):
            day = str(row["daily_as_of"])
            label = "today" if day == boundary.date().isoformat() else "yesterday" if day == (boundary.date()-timedelta(days=1)).isoformat() else "dated "+day
            line += f" · {dated} ({label})"
        evidence.append(line)
    p.text(65,1501,"   |   ".join(evidence) or "Aligned Home pressure and dated Delivery / OBV unavailable for this report.",
           18,MUTED,limit=CONTENT-45)
    return p.finish("Moves use the latest hour unless marked otherwise. Relative volume compares the same hour over 20 sessions.")


def _selected_oi_marks(strikes, leg):
    highest = max(strikes,key=lambda r: r[leg],default=None)
    lowest = min(strikes,key=lambda r: r[leg],default=None)
    return (highest if highest and highest[leg]>0 else None, lowest if lowest and lowest[leg]<0 else None)


def _option_read(report, latest, hourly, anchor):
    pairs = [(name,hourly[name]) for name in OPTION_INDICES if hourly.get(name)]
    fields = ("support_strike","resistance_strike")
    if pairs and all(all(pair["latest"].get(k) is not None and pair["previous"].get(k) is not None for k in fields) for _,pair in pairs):
        changed = [name for name,pair in pairs if any(pair["latest"][k] != pair["previous"][k] for k in fields)]
        if len(pairs) == 2:
            title = "Main OI levels held on both indices" if not changed else (
                "Main OI levels shifted on both indices" if len(changed)==2 else f"Main OI levels shifted in {changed[0]}")
        else:
            title = f"{pairs[0][0]} main OI levels {'shifted' if changed else 'held'}"
    elif any(latest.values()):
        title = "First-hour OI levels" if report.get("first_hour") else "Current OI levels"
    else:
        title = "Option snapshots unavailable"
    summaries = [f"{name} PCR {_num(pair['previous'].get('pcr'),3)} → {_num(pair['latest'].get('pcr'),3)}" for name,pair in pairs]
    missing = [name for name in OPTION_INDICES if not anchor.get(name)]
    matched_futures = {row["name"] for row in report.get("futures_anchor", {}).values()}
    if not INDEX_FUTURES <= matched_futures:
        missing.append("index futures")
    if report.get("first_hour"):
        return title, ["The 10:15 snapshots provide the baseline for subsequent reports."]
    comparison = ("10:15 coverage incomplete · " + ", ".join(missing)
                  if missing else "10:15 OI comparisons use the same expiry and strike coverage.")
    return title, [" · ".join(summaries) or "Hourly OI comparison unavailable", comparison]


def _oi_card(p,x,name,chain,hour,base,first,prior):
    y = 368
    p.card(x, y, HALF, 327)
    p.text(x+21, y+20, name, 34, TEXT, True)
    if not chain or not chain.get("strikes"):
        p.text(x+21, y+83, "Confirmed option snapshot unavailable", 23, AMBER)
        return
    matched = hour["matched_strikes"] if hour else len(chain["strikes"])
    coverage = "matched strikes" if hour else "strikes in current snapshot"
    p.text(x+21, y+66, f"Expiry {chain['expiry']}  ·  {matched} {coverage}", 22, MUTED)
    if hour:
        label = "Previous hour → Now"
    elif first:
        label = "Current reported levels"
    elif not prior:
        label = "Previous-hour snapshot missing"
    else:
        label = "Expiry changed" if prior.get("expiry") != chain["expiry"] else "Strike coverage differs"
    p.text(x+21, y+99, label, 21, MUTED)
    for j, (label,field) in enumerate((("Max Put OI","support_strike"),("Max Call OI","resistance_strike"),("PCR","pcr"))):
        yy = y + 149 + j*48
        p.rule(x+21, yy-9, x+HALF-21)
        digits = 3 if field=="pcr" else 0
        value = _num(chain.get(field),digits)
        if hour and not first:
            value = _num(hour["previous"].get(field),digits)+"  →  "+value
        p.text(x+21, yy, label, 24, TEXT)
        p.text(x+HALF-21, yy, value, 28, ACCENT, True, "rt")
    stamp = chain.get("observed_at")
    time = datetime.fromisoformat(stamp).astimezone(IST).strftime("%H:%M:%S")+" IST" if stamp else "unavailable"
    if base and not first:
        at_open = base["previous"]
        p.text(x+21, y+278, f"10:15 · Put {_num(at_open.get('support_strike'),0)} · Call {_num(at_open.get('resistance_strike'),0)} · PCR {_num(at_open.get('pcr'),3)}", 19, MUTED)
    p.text(x+21, y+302, "Snapshot "+time, 20, MUTED)


def _comparison_page(report, boundary, start):
    p = Page(3, "Options & OI", boundary, start)
    first = report.get("first_hour")
    latest = report.get("options_latest", {})
    hourly = report.get("option_hour", {}) if not first else {}
    anchor = report.get("option_anchor", {})
    p.hero(*_option_read(report,latest,hourly,anchor))
    rows, totals = [], []
    previous = report.get("option_baselines", {}).get("previous", {})
    for i, name in enumerate(OPTION_INDICES):
        chain, hour, base = latest.get(name), hourly.get(name), anchor.get(name)
        _oi_card(p,LEFT+i*(HALF+16),name,chain,hour,base,first,previous.get(name))
        if hour:
            for leg in ("call","put"):
                add, cut = _selected_oi_marks(hour["strikes"],leg)
                rows.append((f"{name} · {leg.title()}", _num(add["strike"],0) if add else "—",
                             (_oi(add[leg],True),GREEN) if add else "—",_num(cut["strike"],0) if cut else "—",
                             (_oi(cut[leg],True),RED) if cut else "—"))
        if chain and chain.get("strikes"):
            values = chain["strikes"].values()
            call_delta = sum(r["call"] for r in hour["strikes"]) if hour else None
            put_delta = sum(r["put"] for r in hour["strikes"]) if hour else None
            totals.append((name,_oi(sum(v[0] for v in values)),(_oi(call_delta,True),_color(call_delta)),
                           _oi(sum(v[1] for v in values)),(_oi(put_delta,True),_color(put_delta))))
    p.table(721,"Strike activity · Largest OI addition and reduction",(
        ("Index / leg",22),("Added at",656),("OI added",868),("Reduced at",1112),("OI reduced",1388)),rows,step=52)
    if not first and any(anchor.get(name) for name in OPTION_INDICES):
        notes = []
        for name in OPTION_INDICES:
            snapshot = anchor.get(name)
            if snapshot:
                call = sum(r["call"] for r in snapshot["strikes"])
                put = sum(r["put"] for r in snapshot["strikes"])
                notes.append(f"{name} Call {_oi(call,True)} / Put {_oi(put,True)}")
        p.text(65,1040,"Since 10:15 · "+"   ·   ".join(notes),20,MUTED,limit=CONTENT-45)
    p.table(1074,"Chain totals · Current OI and hourly change",(
        ("Index",22),("Call OI",643),("Call Δ",874),("Put OI",1120),("Put Δ",1388)),totals,step=46)
    futures = report.get("futures", {})
    from_anchor = report.get("futures_anchor", {})
    futures_rows = []
    for name in ("NIFTY","BANKNIFTY"):
        row = next((r for r in futures.values() if r["name"] == name and name in INDEX_FUTURES),None)
        if row:
            base = from_anchor.get(row["instrument_key"])
            since = f"{_pct(base['price_pct'])} / {_pct(base['oi_pct'])}" if base else "—"
            futures_rows.append((name,(_pct(row["price_pct"]),_color(row["price_pct"])),
                                 (_pct(row["oi_pct"]),_color(row["oi_pct"])),row["position"],since))
    p.table(1293,"Index futures · Latest hour",(
        ("Contract",22),("Price Δ",381),("OI Δ",611),("Position",1072),("10:15 Price / OI",1388)),futures_rows,step=46)
    return p.finish("L = lakh. OI compares matched snapshots. A price can trade through an OI concentration.")


def render_hourly_pulse(report, boundary):
    start = datetime.fromisoformat(report["window_open"]).astimezone(IST)
    from app.services.hourly_pulse_pages import market_page, options_page, futures_page
    pages = []
    for render in (market_page, _movers_page, options_page, futures_page):
        try:
            pages.append(render(report,boundary,start))
        except (KeyError, TypeError, ValueError, ArithmeticError):
            import logging
            logging.getLogger(__name__).exception("Hourly report page unavailable")
            page = Page(len(pages)+1, ("Market View","Sectors & Stock Focus","Options & OI","F&O Stocks")[len(pages)], boundary,start)
            page.note(LEFT,180,CONTENT,150,"Section data unavailable", [("Other pages retain their verified observations.",MUTED)])
            pages.append(page.finish("Review Data Health for this dated report."))
    return tuple(pages)
