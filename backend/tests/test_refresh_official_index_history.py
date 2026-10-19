import pandas as pd

from app.engines.data.jobs import refresh_official_index_history as job


def _series(count: int) -> pd.Series:
    return pd.Series(range(count), index=pd.date_range("2026-01-01", periods=count, freq="B"), dtype=float)


def test_refresh_reports_ready_and_incomplete_index_histories(monkeypatch):
    def fake_history(index_name: str, _required: int) -> pd.Series:
        return _series(61 if index_name == "Nifty 50" else 12)

    monkeypatch.setattr(job, "get_official_close_history", fake_history)

    summary = job.refresh_official_index_history(
        ["Nifty 50", "Energy"], required_sessions=60, max_workers=1
    )

    assert summary["status"] == "READY"
    assert summary["requested"] == 2
    assert summary["ready"] == 1
    assert summary["incomplete"] == 1
    assert summary["failed"] == 0
    assert summary["indices"][0]["index_name"] == "Energy"
    assert summary["indices"][1]["data_as_of"] == "2026-03-26"


def test_refresh_skips_cleanly_when_the_catalogue_is_empty(monkeypatch):
    monkeypatch.setattr(job, "_eligible_index_names", lambda: [])

    summary = job.refresh_official_index_history()

    assert summary["status"] == "SKIPPED"
    assert summary["requested"] == 0


def test_eligible_names_cover_seeded_nifty_labels_but_not_the_synthetic_watchlist(monkeypatch):
    class _Connection:
        def execute(self, *_args, **_kwargs):
            return self

        def scalars(self):
            return self

        def all(self):
            return ["Nifty 50", "Nifty Bank", "Nifty IT", "F&O Stocks"]

    class _Connect:
        def __enter__(self):
            return _Connection()

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(job.engine, "connect", lambda: _Connect())

    assert job._eligible_index_names() == ["Nifty 50", "Nifty Bank", "Nifty IT"]


def test_refresh_reports_catalogue_connection_failure(monkeypatch):
    monkeypatch.setattr(job, "_eligible_index_names", lambda: (_ for _ in ()).throw(RuntimeError("database offline")))

    summary = job.refresh_official_index_history()

    assert summary["status"] == "UNAVAILABLE"
    assert "database offline" in summary["reason"]
