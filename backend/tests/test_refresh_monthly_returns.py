from datetime import date

from app.engines.data.jobs.refresh_monthly_returns import completed_month_starts
from app.engines.data.jobs.refresh_monthly_returns import _MONTH_ROWS_SQL


def test_completed_months_never_include_the_forming_calendar_month() -> None:
    months = completed_month_starts(date(2026, 10, 17), months_back=3)

    assert months == [date(2026, 9, 1), date(2026, 8, 1), date(2026, 7, 1)]


def test_completed_months_crosses_a_year_boundary_safely() -> None:
    months = completed_month_starts(date(2027, 1, 5), months_back=3)

    assert months == [date(2026, 12, 1), date(2026, 11, 1), date(2026, 10, 1)]


def test_monthly_return_baseline_is_before_month_not_penultimate_day():
    sql = str(_MONTH_ROWS_SQL)
    assert "p.date < :month_start" in sql
    assert "p.date < e.date" not in sql
    assert "e.date = (SELECT MAX(date)" in sql
