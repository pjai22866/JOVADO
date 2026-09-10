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
from app.domains.research_v2.liquidity import (
    DEFAULT_LIQUIDITY_CONFIG,
    LiquidityConfig,
    LiquidityReport,
    analyze_liquidity,
)
from app.domains.research_v2.fair_value_gaps import (
    DEFAULT_FAIR_VALUE_GAP_CONFIG,
    FairValueGapConfig,
    FairValueGapReport,
    analyze_fair_value_gaps,
    analyze_timeframe_fair_value_gaps,
)
from app.domains.research_v2.order_blocks import (
    DEFAULT_ORDER_BLOCK_CONFIG,
    OrderBlockConfig,
    OrderBlockReport,
    analyze_order_blocks,
)
from app.domains.research_v2.candle_formations import (
    DEFAULT_CANDLE_FORMATION_CONFIG,
    CandleFormationConfig,
    CandleFormationReport,
    analyze_candle_formations,
    analyze_timeframe_candle_formations,
)
from app.domains.research_v2.candle_confirmation import (
    DEFAULT_CANDLE_CONFIRMATION_CONFIG,
    CandleConfirmationConfig,
    CandleConfirmationReport,
    analyze_candle_confirmation,
    detect_rsi_divergences,
)
from app.domains.research_v2.delivery_volume import (
    DEFAULT_DELIVERY_VOLUME_CONFIG,
    DeliveryObservation,
    DeliverySeries,
    DeliveryVolumeConfig,
    DeliveryVolumeReport,
    DeliveryVolumeRequest,
    analyze_delivery_volume,
    analyze_timeframe_volume,
)
from app.domains.research_v2.market_structure import (
    DEFAULT_MARKET_STRUCTURE_CONFIG,
    MarketStructureConfig,
    MarketStructureReport,
    analyze_market_structure,
    analyze_timeframe_market_structure,
)
from app.domains.research_v2.rsi_momentum import (
    DEFAULT_RSI_MOMENTUM_CONFIG,
    RsiMomentumConfig,
    RsiMomentumReport,
    analyze_rsi_momentum,
    analyze_timeframe_rsi_momentum,
    classify_rsi_wave,
)
from app.domains.research_v2.support_resistance import (
    DEFAULT_SUPPORT_RESISTANCE_CONFIG,
    SupportResistanceConfig,
    SupportResistanceReport,
    analyze_support_resistance,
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
from app.domains.research_v2.velocity import (
    DEFAULT_VELOCITY_CONFIG,
    VelocityConfig,
    VelocityReport,
    analyze_timeframe_velocity,
    analyze_velocity,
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
    "DEFAULT_LIQUIDITY_CONFIG",
    "LiquidityConfig",
    "LiquidityReport",
    "analyze_liquidity",
    "DEFAULT_FAIR_VALUE_GAP_CONFIG",
    "FairValueGapConfig",
    "FairValueGapReport",
    "analyze_fair_value_gaps",
    "analyze_timeframe_fair_value_gaps",
    "DEFAULT_ORDER_BLOCK_CONFIG",
    "OrderBlockConfig",
    "OrderBlockReport",
    "analyze_order_blocks",
    "DEFAULT_CANDLE_FORMATION_CONFIG",
    "CandleFormationConfig",
    "CandleFormationReport",
    "analyze_candle_formations",
    "analyze_timeframe_candle_formations",
    "DEFAULT_CANDLE_CONFIRMATION_CONFIG",
    "CandleConfirmationConfig",
    "CandleConfirmationReport",
    "analyze_candle_confirmation",
    "detect_rsi_divergences",
    "DEFAULT_DELIVERY_VOLUME_CONFIG",
    "DeliveryObservation",
    "DeliverySeries",
    "DeliveryVolumeConfig",
    "DeliveryVolumeReport",
    "DeliveryVolumeRequest",
    "analyze_delivery_volume",
    "analyze_timeframe_volume",
    "NseCalendarManifest",
    "build_nse_capital_market_calendar",
    "nse_capital_market_manifest",
    "DEFAULT_MARKET_STRUCTURE_CONFIG",
    "MarketStructureConfig",
    "MarketStructureReport",
    "analyze_market_structure",
    "analyze_timeframe_market_structure",
    "DEFAULT_RSI_MOMENTUM_CONFIG",
    "RsiMomentumConfig",
    "RsiMomentumReport",
    "analyze_rsi_momentum",
    "analyze_timeframe_rsi_momentum",
    "classify_rsi_wave",
    "DEFAULT_SUPPORT_RESISTANCE_CONFIG",
    "SupportResistanceConfig",
    "SupportResistanceReport",
    "analyze_support_resistance",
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
    "DEFAULT_VELOCITY_CONFIG",
    "VelocityConfig",
    "VelocityReport",
    "analyze_timeframe_velocity",
    "analyze_velocity",
]
