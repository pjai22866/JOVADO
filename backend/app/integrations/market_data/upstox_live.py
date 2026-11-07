from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.domains.chart_intelligence.contracts import Timeframe
from app.domains.research_v2.contracts import MarketTimeframe
from app.domains.research_v2.live_candles import (
    LiveCandleResponse,
    build_higher_timeframe_live_response,
    build_intraday_live_response,
)
from app.domains.research_v2.nse_calendar import build_nse_capital_market_calendar
from app.integrations.market_data.upstox import UpstoxCandleClient, UpstoxObservationBatch
from app.domains.market_data.equity_sessions import EquitySessionPolicy


LEGACY_TIMEFRAME: dict[MarketTimeframe, Timeframe] = {
    MarketTimeframe.MONTHLY: Timeframe.MONTHLY,
    MarketTimeframe.WEEKLY: Timeframe.WEEKLY,
    MarketTimeframe.DAILY: Timeframe.DAILY,
    MarketTimeframe.HOURLY: Timeframe.HOURLY,
    MarketTimeframe.FIFTEEN_MINUTES: Timeframe.FIFTEEN_MINUTES,
}
IST = ZoneInfo("Asia/Kolkata")


def _period_start(timeframe: MarketTimeframe, anchor: date) -> date:
    if timeframe == MarketTimeframe.WEEKLY:
        return anchor - timedelta(days=anchor.weekday())
    if timeframe == MarketTimeframe.MONTHLY:
        return anchor.replace(day=1)
    raise ValueError("period start supports W and M only")


def _merge_daily_batches(
    historical: UpstoxObservationBatch,
    intraday: UpstoxObservationBatch,
) -> UpstoxObservationBatch:
    """Keep provider rows intact; the domain normalizer owns date deduplication."""

    return UpstoxObservationBatch(
        rows=historical.rows + intraday.rows,
        retrieved_at=max(historical.retrieved_at, intraday.retrieved_at),
    )


class UpstoxLiveCandleService:
    """Thin provider orchestrator for display-only developing candles."""

    def __init__(self, client: UpstoxCandleClient, *, session_policy: EquitySessionPolicy | None = None):
        self._client = client
        if session_policy is None:
            from app.services.equity_session_membership import archived_session_policy
            session_policy = archived_session_policy()
        self._session_policy = session_policy

    def fetch(
        self,
        *,
        symbol: str,
        instrument_key: str,
        timeframe: MarketTimeframe,
        requested_at: datetime,
    ) -> LiveCandleResponse:
        if timeframe in {MarketTimeframe.WEEKLY, MarketTimeframe.MONTHLY}:
            anchor = requested_at.astimezone(IST).date()
            historical = self._client.fetch_historical(
                instrument_key=instrument_key,
                timeframe=Timeframe.DAILY,
                from_date=_period_start(timeframe, anchor),
                to_date=anchor,
            )
            intraday = self._client.fetch_intraday(
                instrument_key=instrument_key,
                timeframe=Timeframe.DAILY,
            )
            batch = _merge_daily_batches(historical, intraday)
            return build_higher_timeframe_live_response(
                symbol=symbol,
                instrument_key=instrument_key,
                timeframe=timeframe,
                daily_rows=batch.rows,
                observed_at=batch.retrieved_at,
                calendar=self._session_policy.calendar(symbol, build_nse_capital_market_calendar(anchor.year), daily_finality=True, instrument_type='index' if instrument_key.startswith('NSE_INDEX|') else 'equity'),
            )

        batch = self._client.fetch_intraday(
            instrument_key=instrument_key,
            timeframe=LEGACY_TIMEFRAME[timeframe],
        )
        return build_intraday_live_response(
            symbol=symbol,
            instrument_key=instrument_key,
            timeframe=timeframe,
            rows=batch.rows,
            observed_at=batch.retrieved_at,
            session_policy=self._session_policy,
        )
