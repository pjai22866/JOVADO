from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.domains.research_v2.candle_formations import (
    CandleBodyClass,
    CandlePattern,
    InsideRelationship,
    analyze_candle_formations,
    analyze_timeframe_candle_formations,
)
from app.domains.research_v2.contracts import MarketTimeframe, TIMEFRAME_ORDER
from app.main import app
from tests.research_v2.helpers import frame, snapshot


def _candle(item, *, open_: str, high: str, low: str, close: str):
    return item.model_copy(
        update={
            "open": Decimal(open_),
            "high": Decimal(high),
            "low": Decimal(low),
            "close": Decimal(close),
        }
    )


def test_single_and_two_candle_registry_keeps_overlaps_but_selects_one_primary() -> None:
    item = frame(MarketTimeframe.DAILY, [100.0] * 18, half_range=0.5)
    candles = list(item.confirmed_candles)
    candles[15] = _candle(candles[15], open_="104", high="104.2", low="99.8", close="100")
    candles[16] = _candle(candles[16], open_="99.5", high="105", low="99.3", close="104.5")
    candles[17] = _candle(candles[17], open_="102", high="103", low="100", close="102.1")
    result = analyze_timeframe_candle_formations(
        item.model_copy(update={"confirmed_candles": tuple(candles)})
    )

    at_16 = [pattern for pattern in result.patterns if pattern.end_index == 16]
    assert any(pattern.pattern == CandlePattern.BULLISH_ENGULFING for pattern in at_16)
    assert sum(pattern.is_primary for pattern in at_16) == 1
    assert result.latest_anatomy is not None
    assert result.latest_anatomy.body_class in {CandleBodyClass.DOJI, CandleBodyClass.SMALL}


def test_strict_mother_bar_compression_records_exact_candle_identity() -> None:
    item = frame(MarketTimeframe.HOURLY, [100.0] * 20, half_range=0.5)
    candles = list(item.confirmed_candles)
    candles[15] = _candle(candles[15], open_="96", high="106", low="94", close="104")
    candles[16] = _candle(candles[16], open_="102", high="104", low="97", close="100")
    candles[17] = _candle(candles[17], open_="100", high="103", low="98", close="101")
    candles[18] = _candle(candles[18], open_="101", high="102.5", low="99", close="101.5")
    candles[19] = _candle(candles[19], open_="101", high="105", low="96", close="102")
    result = analyze_timeframe_candle_formations(
        item.model_copy(update={"confirmed_candles": tuple(candles)})
    )
    compression = next(
        pattern
        for pattern in result.patterns
        if pattern.pattern == CandlePattern.MOTHER_BAR_COMPRESSION
        and pattern.mother_index == 15
    )

    assert compression.inside_count == 4
    assert compression.end_index == 19
    assert compression.mother_candle_id == candles[15].candle_id
    assert compression.inside_relationship == InsideRelationship.STRICT
    assert compression.candle_ids == tuple(candle.candle_id for candle in candles[15:20])


def test_boundary_inside_bar_is_labelled_and_not_silently_called_strict() -> None:
    item = frame(MarketTimeframe.FIFTEEN_MINUTES, [100.0] * 17, half_range=0.5)
    candles = list(item.confirmed_candles)
    candles[14] = _candle(candles[14], open_="96", high="105", low="95", close="103")
    candles[15] = _candle(candles[15], open_="102", high="105", low="97", close="101")
    candles[16] = _candle(candles[16], open_="101", high="104", low="96", close="102")
    result = analyze_timeframe_candle_formations(
        item.model_copy(update={"confirmed_candles": tuple(candles)})
    )
    compression = next(
        pattern
        for pattern in result.patterns
        if pattern.pattern == CandlePattern.MOTHER_BAR_COMPRESSION
        and pattern.mother_index == 14
    )
    assert compression.inside_relationship == InsideRelationship.BOUNDARY


def test_developing_candle_patterns_are_preview_only() -> None:
    item = frame(
        MarketTimeframe.HOURLY,
        [100.0] * 18,
        half_range=0.5,
        developing_close=103,
    )
    developing = item.developing_candle.model_copy(
        update={
            "open": Decimal("97"),
            "high": Decimal("104"),
            "low": Decimal("96"),
            "close": Decimal("103"),
        }
    )
    result = analyze_timeframe_candle_formations(
        item.model_copy(update={"developing_candle": developing})
    )

    assert all(
        developing.candle_id not in pattern.candle_ids for pattern in result.patterns
    )
    assert result.developing_patterns


def test_each_timeframe_is_analyzed_independently() -> None:
    canonical = snapshot({timeframe: [100.0] * 18 for timeframe in TIMEFRAME_ORDER})
    report = analyze_candle_formations(canonical)

    assert tuple(item.timeframe for item in report.timeframes) == TIMEFRAME_ORDER
    for item in report.timeframes:
        assert all(pattern.timeframe == item.timeframe for pattern in item.patterns)


def test_api_is_deterministic_and_does_not_authorize_a_trade() -> None:
    canonical = snapshot({timeframe: [100.0] * 18 for timeframe in TIMEFRAME_ORDER})
    first = analyze_candle_formations(canonical)
    assert first == analyze_candle_formations(canonical)

    response = TestClient(app).post(
        "/api/v1/research-v2/candle-formations",
        json=canonical.model_dump(mode="json"),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_version"] == "jovado-candle-formations-1.0.0"
    assert payload["trade_authorization"] is False
    assert "score" not in str(payload).lower()


def test_clean_room_formation_module_has_no_legacy_import() -> None:
    source = (
        Path(__file__).parents[2]
        / "app/domains/research_v2/candle_formations.py"
    ).read_text(encoding="utf-8")
    assert "app.engines" not in source
    assert "app.domains.chart_intelligence" not in source
