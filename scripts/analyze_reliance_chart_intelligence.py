"""Generate a read-only five-timeframe RELIANCE foundation report from Upstox."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.domains.chart_intelligence.contracts import InstrumentRef, ProviderKind  # noqa: E402
from app.domains.chart_intelligence.engine import analyze_frozen_input  # noqa: E402
from app.domains.chart_intelligence.providers import DataGateway  # noqa: E402
from app.domains.chart_intelligence.snapshot import assemble_frozen_snapshot  # noqa: E402
from app.integrations.market_data.upstox import (  # noqa: E402
    HttpUpstoxCandleClient,
    MappingInstrumentKeyResolver,
    SettingsAccessTokenSource,
    UpstoxChartIntelligenceAdapter,
)

RELIANCE_VERIFIED_INSTRUMENT_KEY = "NSE_EQ|INE002A01018"


def main() -> int:
    configuration = Settings(_env_file=BACKEND_ROOT / ".env")
    token_source = SettingsAccessTokenSource(configuration)
    if token_source.get_access_token() is None:
        print(json.dumps({"ok": False, "reason": "access_token_not_configured"}))
        return 2

    # Verified from Upstox's official NSE instrument master on 2026-09-04;
    # avoiding a second full master download keeps one analysis deterministic.
    instrument_key = RELIANCE_VERIFIED_INSTRUMENT_KEY

    instrument = InstrumentRef(
        instrument_id="NSE_EQ:RELIANCE",
        symbol="RELIANCE",
        exchange="NSE",
        instrument_type="equity",
    )
    adapter = UpstoxChartIntelligenceAdapter(
        HttpUpstoxCandleClient(token_source),
        MappingInstrumentKeyResolver({instrument.instrument_id: instrument_key}),
    )
    snapshot = assemble_frozen_snapshot(
        DataGateway({ProviderKind.UPSTOX: adapter}),
        instrument=instrument,
        as_of=datetime.now(tz=UTC),
    )
    report = analyze_frozen_input(snapshot.analysis_input)

    output = {
        "ok": True,
        "run_id": str(report.run_id),
        "report_status": report.report_status.value,
        "analysis_as_of": report.analysis_as_of.isoformat(),
        "input_fingerprint": report.input_fingerprint,
        "timeframes": [
            {
                "timeframe": item.timeframe.value,
                "data_status": item.data_status.value,
                "candle_count": item.candle_count,
                "latest_closed_at": item.latest_closed_at.isoformat() if item.latest_closed_at else None,
                "trend": item.trend.model_dump(mode="json"),
                "structure": item.structure.model_dump(mode="json"),
            }
            for item in report.timeframes
        ],
        "trade_map": report.trade_map.model_dump(mode="json"),
        "warnings": list(report.warnings),
        "acquisition": [
            {
                "timeframe": item.timeframe.value,
                "attempts": [attempt.model_dump(mode="json") for attempt in item.attempts],
            }
            for item in snapshot.acquisitions
        ],
    }
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
