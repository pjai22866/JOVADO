from datetime import date

import pandas as pd

from app.engines.research.stock_profile import sanitize_imported_price_history


def test_exact_carry_forward_market_row_is_removed() -> None:
    frame = pd.DataFrame(
        [
            {"DATE": date(2026, 9, 11), "open": 100, "high": 105, "low": 99, "close": 104, "volume": 1_000, "deliv_pct": 55.0},
            {"DATE": date(2026, 9, 14), "open": 100, "high": 105, "low": 99, "close": 104, "volume": 1_000, "deliv_pct": 55.0},
            {"DATE": date(2026, 9, 15), "open": 104, "high": 106, "low": 102, "close": 103, "volume": 1_100, "deliv_pct": 54.0},
        ]
    )

    cleaned = sanitize_imported_price_history(frame)

    assert cleaned["DATE"].tolist() == [date(2026, 9, 11), date(2026, 9, 15)]
    assert cleaned.attrs["dropped_duplicate_market_rows"] == 1


def test_same_close_alone_does_not_remove_a_real_session() -> None:
    frame = pd.DataFrame(
        [
            {"DATE": date(2026, 9, 10), "open": 100, "high": 105, "low": 99, "close": 104, "volume": 1_000, "deliv_pct": 55.0},
            {"DATE": date(2026, 9, 11), "open": 102, "high": 106, "low": 101, "close": 104, "volume": 1_250, "deliv_pct": 56.0},
        ]
    )

    assert len(sanitize_imported_price_history(frame)) == 2
