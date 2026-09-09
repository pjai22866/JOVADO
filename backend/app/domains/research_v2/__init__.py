"""Clean-room JOVADO Research v2 domain.

This package owns the new versioned analysis contracts.  It must not import
the inherited Quantora analyzers or perform provider/database I/O inside
calculation modules.
"""

from app.domains.research_v2.contracts import (
    AdjustmentMode,
    CandleState,
    CanonicalCandle,
    CanonicalInstrument,
    CanonicalMarketSnapshot,
    DataStatus,
    MarketTimeframe,
    ProviderKind,
    SnapshotStatus,
    TimeframeSnapshot,
)
from app.domains.research_v2.aggregation import (
    build_confirmed_higher_timeframe_candle,
    build_developing_higher_timeframe_candle,
)
from app.domains.research_v2.calendar import ExchangeCalendar, ExchangeSession, PeriodWindow
from app.domains.research_v2.snapshot import build_canonical_snapshot
from app.domains.research_v2.nse_calendar import (
    NseCalendarManifest,
    build_nse_capital_market_calendar,
    nse_capital_market_manifest,
)
from app.domains.research_v2.live_candles import (
    LiveCandleResponse,
    LivePulseStatus,
    build_higher_timeframe_live_response,
    build_intraday_live_response,
)
from app.domains.research_v2.trend import (
    BiasScope,
    DEFAULT_TREND_CONFIG,
    HistoryTier,
    MultiTimeframeTrend,
    TimeframeTrendAssessment,
    TrendConfig,
    TrendHealthAssessment,
    TrendHealthMetrics,
    TrendHealthState,
    TrendReport,
    TrendState,
    analyze_timeframe_trend,
    analyze_trend,
)

__all__ = [
    "AdjustmentMode",
    "CandleState",
    "CanonicalCandle",
    "CanonicalInstrument",
    "CanonicalMarketSnapshot",
    "DataStatus",
    "MarketTimeframe",
    "ProviderKind",
    "SnapshotStatus",
    "TimeframeSnapshot",
    "ExchangeCalendar",
    "ExchangeSession",
    "PeriodWindow",
    "build_canonical_snapshot",
    "build_confirmed_higher_timeframe_candle",
    "build_developing_higher_timeframe_candle",
    "LiveCandleResponse",
    "LivePulseStatus",
    "build_higher_timeframe_live_response",
    "build_intraday_live_response",
    "NseCalendarManifest",
    "build_nse_capital_market_calendar",
    "nse_capital_market_manifest",
    "DEFAULT_TREND_CONFIG",
    "BiasScope",
    "HistoryTier",
    "MultiTimeframeTrend",
    "TimeframeTrendAssessment",
    "TrendConfig",
    "TrendHealthAssessment",
    "TrendHealthMetrics",
    "TrendHealthState",
    "TrendReport",
    "TrendState",
    "analyze_timeframe_trend",
    "analyze_trend",
]
