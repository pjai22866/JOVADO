from datetime import date

from app.engines.research import nifty_official_history as history


def test_official_name_maps_jovado_sector_labels():
    assert history.official_name("Energy") == "NIFTY ENERGY"
    assert history.official_name("Oil & Gas") == "NIFTY OIL & GAS"
    assert history.official_name("Nifty 50") == "NIFTY 50"


def test_every_supported_nifty_group_has_a_formal_history_name():
    # 15 broad + 17 sector + 16 thematic + 4 strategy groups.  F&O is a
    # synthetic stock watchlist rather than an exchange index, so it is not
    # part of the Nifty-relative comparison universe.
    assert len(set(history._OFFICIAL_NAME.values())) == 52
    assert all(name.startswith("NIFTY") for name in history._OFFICIAL_NAME.values())


def test_parse_rows_reads_double_encoded_official_response():
    payload = {
        "d": '[{"HistoricalDate":"01 Jan 2026","CLOSE":"21,741.90"},'
        '{"HistoricalDate":"02 Jan 2026","CLOSE":"21780.20"}]'
    }

    assert history._parse_rows(payload) == [
        (date(2026, 1, 1), 21741.9),
        (date(2026, 1, 2), 21780.2),
    ]


def test_parse_rows_rejects_official_no_data_marker():
    assert history._parse_rows({"d": "false"}) == []
    assert history._parse_rows({"d": "[]"}) == []
