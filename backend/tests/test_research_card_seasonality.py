import pandas as pd
from app.engines.research.seasonality_detail import _aggregate


def test_card_month_extremes_and_counts_use_the_same_observations_as_full_seasonality():
    raw = pd.DataFrame({"year": [2023, 2024, 2025, 2025], "month": [10, 10, 10, 11], "ret_pct": [-8., 0., 5., 2.]})
    result = _aggregate(raw).set_index("month")
    assert result.loc[10, "years"] == 3
    assert result.loc[10, "worst_return"] == -8
    assert result.loc[10, "best_return"] == 5
    assert result.loc[10, "median_return"] == 0
    assert result.loc[11, "worst_return"] == 2
