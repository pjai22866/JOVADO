from decimal import Decimal
from io import BytesIO

from PIL import Image

from app.domains.technical_screener.ohlc import Candle
from app.services.home_radar import opportunity_radar
from app.services.sector_rotation_image import render_rotation_album
from app.services.sector_rotation_price_action import price_action


def candle(opened, closed, low=None, high=None):
    return Candle(*map(Decimal, (opened, high or max(opened, closed),
                                 low or min(opened, closed), closed)), 100)


def test_three_completed_bars_separate_color_from_close_progression():
    first = candle(100, 105)
    second = candle(101, 104)
    third = candle(104, 107)
    result = price_action([first, second, third], traded=True)
    assert result["streak"] == "3 Green"
    assert result["close_trend"] is None
    assert result["move_pct"] == 7
    assert result["opening"] == "OR High Break"
    assert result["level"] == 105
    assert price_action([first, None, third], traded=True)["streak"] is None
    assert price_action([first, second, candle(104, 104)], traded=True)["streak"] == "Mixed"
    red = price_action([candle(105, 104), candle(104, 103), candle(103, 102)], traded=False)
    assert (red["streak"], red["close_trend"], red["vwap"]) == ("3 Red", "Falling closes", None)


def test_failed_break_and_session_vwap_reclaim():
    bars = [candle(100, 102, high=103), candle(102, 105), candle(105, 101)]
    failed = price_action(bars, traded=True)
    assert failed["opening"] == "Failed OR High Break"
    assert failed["vwap"] == "VWAP Loss"
    recovered = price_action([*bars, candle(101, 106)], traded=True)
    assert recovered["vwap"] == "VWAP Reclaim"
    assert price_action([bars[0], None, *bars[1:]], traded=True)["vwap"] is None


def test_radar_filters_before_ranking_and_album_keeps_page_size():
    rows = [{"symbol": label, "price": 100, "turnover_proxy": 20_000_000, "change_pct": 10 - i}
            for i, label in enumerate("ABCDEFGH")]
    radar = opportunity_radar(rows, eligible=set("BCDEFGH"), limit=6)
    assert radar["Gainers"]["count"] == 7
    assert [r["symbol"] for r in radar["Gainers"]["rows"]] == list("BCDEFG")
    report = {
        "quote_as_of": "2026-11-17T10:02:00+05:30",
        "nifty_change_pct": 0.5,
        "rows": [],
        "radar": radar,
        "radar_sma": {"checked": 8, "pending": 0, "baseline": "2026-11-16"},
        "price_action": {},
        "fno_membership": {"B": True},
    }
    pages = render_rotation_album(report)
    assert len(pages) == 3
    assert all(Image.open(BytesIO(page)).size == (1500, 1620) for page in pages)
