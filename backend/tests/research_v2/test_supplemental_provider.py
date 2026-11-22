from datetime import UTC, datetime
from types import SimpleNamespace

from app.domains.research_v2.contracts import DataStatus, MarketTimeframe
from app.domains.research_v2.fno_context import FnoEligibility
from app.integrations.market_data.research_v2_supplemental import (
    _build_delivery,
    _build_fno,
    _build_seasonality,
)

from .helpers import snapshot


def _long_snapshot():
    return snapshot(
        {
            MarketTimeframe.MONTHLY: [100 + index for index in range(18)],
            MarketTimeframe.WEEKLY: [100 + index * 0.5 for index in range(80)],
            MarketTimeframe.DAILY: [100 + index * 0.1 for index in range(300)],
            MarketTimeframe.HOURLY: [100 + index * 0.05 for index in range(80)],
            MarketTimeframe.FIFTEEN_MINUTES: [100 + index * 0.02 for index in range(80)],
        }
    )


class _RowsResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _DeliveryDb:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, _query):
        return _RowsResult(self._rows)


def test_delivery_rows_are_aligned_to_canonical_daily_candle_ids() -> None:
    value = _long_snapshot()
    daily = next(frame for frame in value.timeframes if frame.timeframe == MarketTimeframe.DAILY)
    rows = [
        SimpleNamespace(date=candle.trading_date, volume=candle.volume, deliv_pct=42.5)
        for candle in daily.confirmed_candles[-30:]
    ]

    result = _build_delivery(value, _DeliveryDb(rows), datetime.now(tz=UTC))

    assert result.status == DataStatus.READY
    assert len(result.observations) == 30
    assert result.observations[-1].daily_candle_id == daily.confirmed_candles[-1].candle_id


def test_seasonality_is_derived_only_from_completed_canonical_daily_months() -> None:
    value = _long_snapshot()
    result = _build_seasonality(value)

    assert result.status == DataStatus.READY
    assert result.observations
    assert all(item.state.value == "CONFIRMED" for item in result.observations)
    assert all((item.year, item.month) < (value.as_of.year, value.as_of.month) for item in result.observations)
    assert "derived_from_canonical_confirmed_daily_closes" in result.quality_flags


def test_non_fno_symbol_is_explicit_and_does_not_query_derivatives_table() -> None:
    value = _long_snapshot()

    result, data_through = _build_fno(
        value,
        db=object(),
        now=datetime.now(tz=UTC),
        eligible_symbols={"RELIANCE"},
    )

    assert result.eligibility == FnoEligibility.NOT_ELIGIBLE
    assert result.status == DataStatus.UNAVAILABLE
    assert data_through is None
    assert "not in the current Upstox NSE F&O" in (result.reason or "")


def test_delivery_bridge_carries_exact_nse_quantity_and_dated_series():
    value = _long_snapshot()
    daily = next(frame for frame in value.timeframes if frame.timeframe == MarketTimeframe.DAILY)
    rows = [SimpleNamespace(date=candle.trading_date, volume=candle.volume, deliv_pct=42.5, deliv_qty=int(candle.volume*.25),series="EQ") for candle in daily.confirmed_candles[-30:]]
    result = _build_delivery(value, _DeliveryDb(rows), datetime.now(tz=UTC))
    assert result.observations[-1].deliverable_quantity == rows[-1].deliv_qty
    assert result.observations[-1].settlement_series == "EQ"
    assert result.settlement_series == "EQ"
    assert result.settlement_as_of == rows[-1].date
