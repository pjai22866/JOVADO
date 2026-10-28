"""Bridge verification must allow independently refreshed canonical F&O."""
import importlib.util
from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3
import sys

import pytest


@pytest.fixture(scope="module")
def bridge():
    path = Path(__file__).resolve().parents[2] / "scripts" / "sync_sqlite_daily.py"
    spec = importlib.util.spec_from_file_location("jovado_test_sync_bridge", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class PgCursor:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql):
        self.table = sql.rsplit("FROM india.", 1)[1]

    def fetchone(self):
        return self.rows[self.table]


class PgConnection:
    def __init__(self, rows):
        self.rows = rows

    def cursor(self):
        return PgCursor(self.rows)


@pytest.fixture
def sources():
    source = sqlite3.connect(":memory:")
    for table, column, value in (
        ("prices", "date", "2026-10-23"),
        ("fo_candles", "ts", "2026-10-23T09:00:00+00:00"),
        ("fo_oi", "date", "2026-10-23"),
        ("fii_dii", "date", "2026-10-23"),
    ):
        source.execute(f"CREATE TABLE {table} ({column} TEXT)")
        source.execute(f"INSERT INTO {table} VALUES (?)", (value,))
    rows = {name: (date(2026, 10, 23), 1) for name in ("prices", "fo_oi", "fii_dii")}
    rows["fo_candles"] = (datetime(2026, 10, 23, 9, tzinfo=timezone.utc), 1)
    yield source, PgConnection(rows)
    source.close()


def test_official_fno_reference_ahead_of_legacy_is_not_a_sync_gap(bridge, sources, capsys):
    source, destination = sources
    destination.rows["fo_oi"] = (date(2026, 10, 26), 40976)
    assert bridge.verify(source, destination, skip_monthly_returns=True)
    assert "OK (NSE NEWER)" in capsys.readouterr().out


@pytest.mark.parametrize("watermark", [date(2026, 10, 22), None])
def test_missing_or_behind_postgres_fno_still_reports_gap(bridge, sources, watermark, capsys):
    source, destination = sources
    destination.rows["fo_oi"] = (watermark, 0)
    assert not bridge.verify(source, destination, skip_monthly_returns=True)
    assert "[GAP]" in capsys.readouterr().out


def test_empty_legacy_fno_does_not_reject_canonical_nse_rows(bridge, sources):
    source, destination = sources
    source.execute("DELETE FROM fo_oi")
    destination.rows["fo_oi"] = (date(2026, 10, 26), 40976)
    assert bridge.verify(source, destination, skip_monthly_returns=True)


@pytest.mark.parametrize("table", ["prices", "fii_dii"])
def test_other_table_verification_keeps_exact_date_requirement(bridge, sources, table):
    source, destination = sources
    destination.rows[table] = (date(2026, 10, 26), 1)
    assert not bridge.verify(source, destination, skip_monthly_returns=True)


def test_upstox_candle_ahead_behavior_is_preserved(bridge, sources, capsys):
    source, destination = sources
    destination.rows["fo_candles"] = (datetime(2026, 10, 26, 9, tzinfo=timezone.utc), 2)
    assert bridge.verify(source, destination, skip_monthly_returns=True)
    assert "OK (UPSTOX NEWER)" in capsys.readouterr().out
