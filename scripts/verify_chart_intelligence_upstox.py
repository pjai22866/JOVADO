"""Read-only Upstox validation for the Chart Intelligence adapter.

This command never prints credentials or candle prices, never writes market
data, and never places an order. It verifies instrument identity plus closed
15m/1H candle shape before a live application route is allowed to use the
adapter.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.domains.chart_intelligence.contracts import (  # noqa: E402
    InstrumentRef,
    MarketDataRequest,
    SeriesStatus,
    Timeframe,
)
from app.domains.chart_intelligence.rules import TREND_WINDOWS  # noqa: E402
from app.engines.data.upstox.instruments import fetch_nse_equity_instruments  # noqa: E402
from app.integrations.market_data.upstox import (  # noqa: E402
    HttpUpstoxCandleClient,
    MappingInstrumentKeyResolver,
    SettingsAccessTokenSource,
    UpstoxChartIntelligenceAdapter,
)


def _summary(series) -> dict:
    closed_times = [candle.closed_at for candle in series.candles]
    unique = len(closed_times) == len(set(closed_times))
    ordered = closed_times == sorted(closed_times)
    all_closed = all(candle.is_closed for candle in series.candles)
    return {
        "timeframe": series.timeframe.value,
        "status": series.status.value,
        "reason": series.reason,
        "provider": series.provider.value if series.provider else None,
        "provider_symbol": series.provider_symbol,
        "closed_bars": len(series.candles),
        "minimum_bars": TREND_WINDOWS[series.timeframe].minimum_bars,
        "earliest_closed_at": closed_times[0].isoformat() if closed_times else None,
        "latest_closed_at": closed_times[-1].isoformat() if closed_times else None,
        "ordered": ordered,
        "unique": unique,
        "all_marked_closed": all_closed,
        "quality_flags": list(series.quality_flags),
    }


def main() -> int:
    configuration = Settings(_env_file=BACKEND_ROOT / ".env")
    token_source = SettingsAccessTokenSource(configuration)
    if token_source.get_access_token() is None:
        print(json.dumps({"ok": False, "reason": "access_token_not_configured"}))
        return 2

    instruments = fetch_nse_equity_instruments()
    instrument_key = instruments.get("RELIANCE")
    if instrument_key is None:
        print(json.dumps({"ok": False, "reason": "reliance_instrument_key_not_found"}))
        return 3

    instrument = InstrumentRef(
        instrument_id="NSE_EQ:RELIANCE",
        symbol="RELIANCE",
        exchange="NSE",
        instrument_type="equity",
    )
    as_of = datetime.now(tz=UTC)
    adapter = UpstoxChartIntelligenceAdapter(
        HttpUpstoxCandleClient(token_source),
        MappingInstrumentKeyResolver({instrument.instrument_id: instrument_key}),
    )

    results = []
    for timeframe in (Timeframe.FIFTEEN_MINUTES, Timeframe.HOURLY):
        series = adapter.fetch_closed_series(
            MarketDataRequest(
                instrument=instrument,
                timeframe=timeframe,
                as_of=as_of,
                minimum_bars=TREND_WINDOWS[timeframe].minimum_bars,
            )
        )
        results.append(_summary(series))

    ok = all(
        result["status"] == SeriesStatus.READY.value
        and result["closed_bars"] >= result["minimum_bars"]
        and result["ordered"]
        and result["unique"]
        and result["all_marked_closed"]
        for result in results
    )
    print(
        json.dumps(
            {
                "ok": ok,
                "instrument": "RELIANCE",
                "instrument_key_verified": True,
                "as_of": as_of.isoformat(),
                "series": results,
            },
            indent=2,
        )
    )
    return 0 if ok else 4


if __name__ == "__main__":
    raise SystemExit(main())
