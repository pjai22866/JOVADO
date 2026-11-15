from datetime import date, timedelta

import pytest

from app.domains.technical_screener.relative_strength import rank_relative_strength


DATES = [date(2026, 10, 1) + timedelta(days=offset) for offset in range(21)]


def closes(start, end):
    return {day: end if day == DATES[-1] else start for day in DATES}


def test_stock_and_sector_rank_use_matched_ratio_returns_and_evaluated_cutoff():
    stock = {f"S{i:02}": closes(100, 150 - i) for i in range(11)}
    stock["GAPPED"] = closes(100, 300)
    del stock["GAPPED"][DATES[5]]
    sectors = ["Energy", "Metal", "No History"]
    index = {"Nifty 50": closes(200, 220), "Energy": closes(100, 120), "Metal": closes(100, 90)}
    rows, sector_rows = rank_relative_strength(
        list(stock), sectors, {"S00": ["Energy", "No History"]}, stock, index, DATES,
    )

    assert [row["symbol"] for row in rows if row["status"] == "MATCH"] == ["S00", "S01"]
    assert rows[0]["rs_vs_nifty"] == pytest.approx((1.5 / 1.1 - 1) * 100)
    assert rows[0]["sector_rs"] == {"Energy": pytest.approx(25), "No History": None}
    assert [row["name"] for row in sector_rows] == sectors
    assert sector_rows[0]["rs_vs_nifty"] == pytest.approx((1.2 / 1.1 - 1) * 100)
    assert rows[-1]["status"] == "DATA_REQUIRED"
    assert rows[-1]["rank"] is None


def test_negative_rs_is_not_a_leader_and_missing_latest_benchmark_holds_rank():
    stock = {"A": closes(100, 105)}
    index = {"Nifty 50": closes(100, 110)}
    rows, _ = rank_relative_strength(["A"], [], {}, stock, index, DATES)
    assert rows[0]["rank"] == 1 and rows[0]["status"] == "NO_MATCH"

    del index["Nifty 50"][DATES[-1]]
    rows, _ = rank_relative_strength(["A"], [], {}, stock, index, DATES)
    assert rows[0]["rank"] is None and rows[0]["status"] == "DATA_REQUIRED"
