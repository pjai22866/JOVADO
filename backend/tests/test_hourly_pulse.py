from datetime import datetime, timedelta

from app.services import hourly_pulse as pulse


def test_regular_hour_and_opening_boundaries():
    opens = datetime(2026, 11, 16, 9, 15, tzinfo=pulse.IST)
    hour = opens+timedelta(hours=1)
    assert pulse.due_stage(opens+timedelta(seconds=8)) == ("derivatives",opens,opens)
    assert pulse.due_stage(opens+timedelta(minutes=15)) == ("derivatives",opens,opens+timedelta(minutes=15))
    assert pulse.due_stage(hour+timedelta(seconds=59)) == ("derivatives",opens,hour)
    assert pulse.due_stage(hour+timedelta(minutes=2)) is None
    assert pulse.due_stage(hour+timedelta(minutes=3,seconds=10)) == ("report",opens,hour)
    assert pulse.due_stage(hour+timedelta(days=8)) is None  # NSE holiday


def test_option_change_requires_exact_strikes_and_expiry():
    common = {"expiry":"2026-11-17","observed_at":"boundary","support_strike":24800,"resistance_strike":25100,"pcr":0.85}
    old = {**common,"strikes":{"25000.0":[100,75]}}
    latest = {**common,"strikes":{"25000.0":[120,70]}}
    comparison = pulse.option_change(old,latest)
    assert comparison["matched_strikes"] == 1
    assert comparison["strikes"] == [{"strike":25000,"put":-5,"call":20}]
    assert pulse.option_change(old,{**latest,"expiry":"2026-11-24"}) is None
    assert pulse.option_change(old,{**latest,"strikes":{"25100.0":[120,70]}}) is None


def test_futures_and_rotation_requires_comparable_coverage():
    old = {"a":{"name":"TEST","expiry":"2026-11-24","price":100,"oi":100}}
    now = {"a":{"name":"TEST","expiry":"2026-11-24","price":98,"oi":110}}
    assert pulse.futures_changes(old,now)["a"]["position"] == "Short buildup"
    assert pulse.futures_changes(old,{"new-contract":now["a"]}) == {}
    compare = pulse.rank_changes(["C","D","A"],["A","B"],({"A","B","C","D"},{"A","B","D"}))
    assert compare == {"new":["B"],"dropped":["D"],"unverified":["C"],"moved":{"A":2}}
    scan = pulse._breadth({"A":1,"B":-1},{"A","B","C"},{"A":-1,"C":1})
    assert scan["matched"] == 1 and scan["previous"]["down"] == 1 and scan["latest"]["up"] == 1


def test_telegram_album_uploads_all_pages_in_order(monkeypatch):
    import json

    from app.services.telegram_bot import TelegramBotClient

    bot = TelegramBotClient("test")
    def request(method, data, **kwargs):
        assert method == "sendMediaGroup"
        assert data["chat_id"] == "123"
        assert json.loads(data["media"]) == [
            {"type":"photo","media":"attach://page1","caption":"Hourly Pulse"},
            {"type":"photo","media":"attach://page2"},
            {"type":"photo","media":"attach://page3"},
        ]
        assert list(kwargs["files"]) == ["page1","page2","page3"]
        assert [f[1] for f in kwargs["files"].values()] == [b"a",b"b",b"c"]
        return [{"message_id":1},{"message_id":2},{"message_id":3}]
    monkeypatch.setattr(bot,"_request",request)
    assert bot.send_photo_album("123",(b"a",b"b",b"c"),"Hourly Pulse") == "1"


def test_first_and_later_hours_share_the_three_page_layout():
    from PIL import Image
    from io import BytesIO

    from app.services.hourly_pulse_image import render_hourly_pulse
    from app.services.morning_brief_image import HEIGHT, WIDTH

    boundary = datetime(2026,11,16,11,15,tzinfo=pulse.IST)
    data = {
        "window_open":(boundary-timedelta(hours=1)).isoformat(), "index":{"Nifty 50":{"move":1,"close":101}},
        "new_extremes":{"highs":[],"lows":[],"coverage":0}, "ranks": {f"{k}_{s}":[] for k in ("cash","futures") for s in ("up","down")},
        "rank_changes":{},"cash_relative_volume":{},"futures_relative_volume":{},"options_latest":{},
        "option_hour":{},"option_opening":{},"breadth":{"Nifty 500":{"latest":{"up":0,"down":0,"flat":0},"matched":0,"universe":501}},
        "coverage":{"cash_ohlc":0,"cash_universe":501,"futures_pairs":0},
    }
    for first in (True,False):
        pages=render_hourly_pulse({**data,"first_hour":first},boundary)
        assert len(pages)==3
        for photo in pages:
            with Image.open(BytesIO(photo)) as image:
                assert image.size == (WIDTH, HEIGHT) == (1500, 1620)



def test_session_candle_requires_every_confirmed_hour():
    first = pulse.opening_bar({"open":100,"high":105,"low":98,"close":103,"volume":10})
    latest = pulse.opening_bar({"open":103,"high":106,"low":101,"close":102,"volume":20})
    session = pulse._combine_bars([first,latest])
    assert [session[k] for k in ("open","high","low","close","volume")] == [100,106,98,102,30]
    assert pulse._combine_bars([first,None,latest]) is None
    assert pulse._combine_bars([first,{**latest,"volume":None}])["volume"] is None


def test_option_activity_uses_opposite_signed_extremes_and_leaves_missing_side_empty():
    from app.services.hourly_pulse_image import _selected_oi_marks

    strikes = [
        {"strike": 98, "call": -50, "put": 0},
        {"strike": 101, "call": 70, "put": 1},
        {"strike": 103, "call": 3, "put": 90},
    ]
    add, cut = _selected_oi_marks(strikes, "call")
    assert (add["strike"], cut["strike"]) == (101, 98)
    add, cut = _selected_oi_marks(strikes, "put")
    assert add["strike"] == 103 and cut is None
    assert _selected_oi_marks([], "put") == (None, None)


def test_market_headline_requires_both_declining_price_and_worsening_breadth():
    from app.services.hourly_pulse_image import _market_read

    breadth = {"matched": 10, "latest": {"up": 2, "down": 8}, "previous": {"up": 5, "down": 5}}
    report = {"index": {"Nifty 50": {"move": -0.2}}, "breadth": {"Nifty 500": breadth}}
    assert _market_read(report)[0] == "Selling widened in the latest hour"
    report["index"]["Nifty 50"]["move"] = 0.2
    assert _market_read(report)[0] == "Nifty rose in the latest hour"
    report["index"]["Nifty 50"]["move"] = -0.2
    breadth["matched"] = 0
    assert _market_read(report)[0] == "Nifty fell in the latest hour"
