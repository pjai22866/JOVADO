from datetime import date

from app.engines.research import index_participation


class _Result:
    def __init__(self, row):
        self.row = row

    def mappings(self):
        return self

    def first(self):
        return self.row


class _Connection:
    def __init__(self, row):
        self.row = row
        self.parameters = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, _statement, parameters):
        self.parameters = parameters
        return _Result(self.row)


class _Engine:
    def __init__(self, row):
        self.connection = _Connection(row)

    def connect(self):
        return self.connection


def test_reader_keeps_coverage_and_breadth_in_one_stored_snapshot(monkeypatch):
    row = {
        "index_name": "Nifty Test", "date": date(2026, 10, 17), "source_price_date": date(2026, 10, 17),
        "constituent_count": 10, "price_coverage_count": 10,
        "delivery_coverage_count": 8, "delivery_rising_count": 5,
        "obv_coverage_count": 9, "obv_rising_count": 6,
        "volume_coverage_count": 10, "volume_expansion_count": 3,
        "seasonality_coverage_count": 7, "seasonality_positive_count": 4,
        "status": "PARTIAL", "reason": "delivery coverage 8/10; seasonality coverage 7/10.",
    }
    fake = _Engine(row)
    monkeypatch.setattr(index_participation, "engine", fake)

    result = index_participation.get_index_participation_snapshot("Nifty Test", as_of=date(2026, 10, 17))

    assert fake.connection.parameters == {"index_name": "Nifty Test", "as_of": date(2026, 10, 17)}
    assert result["status"] == "PARTIAL"
    assert result["coverage"]["delivery"] == {"covered": 8, "total": 10}
    assert result["breadth"]["obv_rising"] == {"count": 6, "covered": 9, "pct": 66.7}
    assert result["breadth"]["seasonality_positive"] == {"count": 4, "covered": 7, "pct": 57.1}


def test_reader_does_not_calculate_a_replacement_when_snapshot_is_absent(monkeypatch):
    monkeypatch.setattr(index_participation, "engine", _Engine(None))

    result = index_participation.get_index_participation_snapshot("Nifty Test")

    assert result["status"] == "UNAVAILABLE"
    assert result["constituent_count"] == 0
    assert "next verified daily refresh" in result["reason"]
