from app.engines.research.market_maps import _positioning


def test_positioning_uses_material_price_and_oi_thresholds():
    assert _positioning(1.2, 5.0) == "LONG_BUILDUP"
    assert _positioning(-1.2, 5.0) == "SHORT_BUILDUP"
    assert _positioning(1.2, -5.0) == "SHORT_COVERING"
    assert _positioning(-1.2, -5.0) == "LONG_UNWINDING"
    assert _positioning(0.1, 5.0) == "NO_MATERIAL_CHANGE"
    assert _positioning(1.0, 1.0) == "NO_MATERIAL_CHANGE"
    assert _positioning(None, 3.0) == "UNAVAILABLE"
