from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

from PIL import Image

from app.domains.technical_screener.ohlc import Candle
from app.services.market_data_freshness import INDIA_TIME
from app.services.stock_price_action_alert import _evaluate, due_digest
from app.services.stock_price_action_image import render_stock_price_action


def test_regular_session_digest_windows():
    opened = datetime(2026,11,17,9,15,tzinfo=INDIA_TIME)
    session = SimpleNamespace(opens_at=opened,closes_at=opened+timedelta(hours=6,minutes=15))
    assert due_digest(session,opened+timedelta(minutes=16)) is None
    slots = {slot.strftime("%H:%M") for offset in range(375)
             if (slot:=due_digest(session,opened+timedelta(minutes=offset)))}
    assert slots == {"09:30","10:15","11:00","11:45","12:30","13:15","14:00","14:45"}
    assert due_digest(session,session.closes_at) is None


def test_watchlist_event_requires_close_and_does_not_repeat_while_above():
    def candle(opened, closed):
        return Candle(*map(Decimal,(opened,max(opened,closed),min(opened,closed),closed)),100)
    quote = {"price":103,"change_pct":3,"relative_volume":1.1}
    watch = {"high":102,"low":97}
    bars = [candle(100,101),candle(101,103)]
    assert _evaluate("TEST",quote,bars,watch)["event"] == "watch:high"
    assert _evaluate("TEST",quote,[*bars,candle(103,104)],watch)["event"] is None
    assert _evaluate("TEST",quote,[bars[0],None],watch)["event"] is None


def test_opening_image_uses_approved_palette():
    report = {"through":"2026-11-17T09:30:00+05:30","opening":True,"checked":1,"total":2,"confirmed":1,
              "up":1,"down":0,"flat":0,"leaders":[],"weak":[],"active":[],"gainers":[],"losers":[],
              "changes":[],"watch":[],"baseline":"2026-11-16"}
    image = Image.open(BytesIO(render_stock_price_action(report,{})))
    assert image.size == (1500,1620)
    assert image.getpixel((0,0)) == (248,243,234)
