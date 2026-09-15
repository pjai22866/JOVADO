from app.engines.research.chart_drawings import normalize_drawing_symbol, normalize_drawing_timeframe


def test_drawing_symbol_is_canonical_across_provider_formats():
    assert normalize_drawing_symbol(" nse:HDFCBANK ") == "HDFCBANK"
    assert normalize_drawing_symbol("hdfcbank.ns") == "HDFCBANK"


def test_drawing_timeframe_aliases_share_one_scope():
    assert normalize_drawing_timeframe("Daily") == "1d"
    assert normalize_drawing_timeframe("1D") == "1d"
    assert normalize_drawing_timeframe("60m") == "1h"
    assert normalize_drawing_timeframe("Monthly") == "1m"
