from fastapi import APIRouter

from app.domains.research_v2.contracts import CanonicalMarketSnapshot
from app.domains.research_v2.market_structure import (
    MarketStructureReport,
    analyze_market_structure,
)
from app.domains.research_v2.fair_value_gaps import (
    FairValueGapReport,
    analyze_fair_value_gaps,
)
from app.domains.research_v2.liquidity import LiquidityReport, analyze_liquidity
from app.domains.research_v2.order_blocks import OrderBlockReport, analyze_order_blocks
from app.domains.research_v2.candle_formations import (
    CandleFormationReport,
    analyze_candle_formations,
)
from app.domains.research_v2.chart_patterns import (
    ChartPatternReport,
    analyze_chart_patterns,
)
from app.domains.research_v2.candle_confirmation import (
    CandleConfirmationReport,
    analyze_candle_confirmation,
)
from app.domains.research_v2.delivery_volume import (
    DeliveryVolumeReport,
    DeliveryVolumeRequest,
    analyze_delivery_volume,
)
from app.domains.research_v2.relative_strength import (
    RelativeStrengthReport,
    RelativeStrengthRequest,
    analyze_relative_strength,
)
from app.domains.research_v2.market_regime import (
    MarketRegimeReport,
    MarketRegimeRequest,
    analyze_market_regime,
)
from app.domains.research_v2.fno_context import (
    FnoContextReport,
    FnoContextRequest,
    analyze_fno_context,
)
from app.domains.research_v2.seasonality import (
    SeasonalityReport,
    SeasonalityRequest,
    analyze_seasonality,
)
from app.domains.research_v2.volatility_risk import (
    VolatilityRiskReport,
    VolatilityRiskRequest,
    analyze_volatility_risk,
)
from app.domains.research_v2.corporate_events import (
    CorporateEventReport,
    CorporateEventRequest,
    analyze_corporate_events,
)
from app.domains.research_v2.support_resistance import (
    SupportResistanceReport,
    analyze_support_resistance,
)
from app.domains.research_v2.rsi_momentum import (
    RsiMomentumReport,
    analyze_rsi_momentum,
)
from app.domains.research_v2.trend import TrendReport, analyze_trend
from app.domains.research_v2.velocity import VelocityReport, analyze_velocity
from app.domains.research_v2.orchestrator import (
    CanonicalResearchReport,
    ResearchOrchestrationRequest,
    build_canonical_research_report,
)

from app.domains.research_v2.execution_replay import ExecutionReplayRequest, ExecutionReplayResult, replay_plan

router = APIRouter(prefix="/api/v1/research-v2", tags=["research-v2"])


@router.post("/execution-replay", response_model=ExecutionReplayResult)
def execution_replay(value: ExecutionReplayRequest) -> ExecutionReplayResult:
    """Offline hypothetical replay using supplied evidence and explicit assumptions."""
    return replay_plan(value.release, value.candles)


@router.post("/report", response_model=CanonicalResearchReport)
def analyze_canonical_research_report(
    request: ResearchOrchestrationRequest,
) -> CanonicalResearchReport:
    """Compose one auditable report without fetching or inventing provider data."""

    return build_canonical_research_report(request)


@router.post("/trend", response_model=TrendReport)
def analyze_canonical_trend(snapshot: CanonicalMarketSnapshot) -> TrendReport:
    """Analyze only the caller-supplied immutable canonical snapshot."""

    return analyze_trend(snapshot)


@router.post("/rsi-momentum", response_model=RsiMomentumReport)
def analyze_canonical_rsi_momentum(snapshot: CanonicalMarketSnapshot) -> RsiMomentumReport:
    """Analyze confirmed RSI and momentum without producing a trade score."""

    return analyze_rsi_momentum(snapshot)


@router.post("/velocity", response_model=VelocityReport)
def analyze_canonical_velocity(snapshot: CanonicalMarketSnapshot) -> VelocityReport:
    """Analyze confirmed volatility-normalized price pace without a trade score."""

    return analyze_velocity(snapshot)


@router.post("/market-structure", response_model=MarketStructureReport)
def analyze_canonical_market_structure(
    snapshot: CanonicalMarketSnapshot,
) -> MarketStructureReport:
    """Analyze confirmed internal/external structure independently per timeframe."""

    return analyze_market_structure(snapshot)


@router.post("/support-resistance", response_model=SupportResistanceReport)
def analyze_canonical_support_resistance(
    snapshot: CanonicalMarketSnapshot,
) -> SupportResistanceReport:
    """Build auditable multi-timeframe zones from confirmed structure."""

    return analyze_support_resistance(snapshot)


@router.post("/liquidity", response_model=LiquidityReport)
def analyze_canonical_liquidity(snapshot: CanonicalMarketSnapshot) -> LiquidityReport:
    """Detect confirmed sweep/reclaim lifecycles without issuing a trade signal."""

    return analyze_liquidity(snapshot)


@router.post("/fair-value-gaps", response_model=FairValueGapReport)
def analyze_canonical_fair_value_gaps(snapshot: CanonicalMarketSnapshot) -> FairValueGapReport:
    """Detect confirmed three-candle imbalance lifecycles independently per timeframe."""

    return analyze_fair_value_gaps(snapshot)


@router.post("/order-blocks", response_model=OrderBlockReport)
def analyze_canonical_order_blocks(snapshot: CanonicalMarketSnapshot) -> OrderBlockReport:
    """Link confirmed structure breaks to auditable origin zones and retest evidence."""

    return analyze_order_blocks(snapshot)


@router.post("/candle-formations", response_model=CandleFormationReport)
def analyze_canonical_candle_formations(
    snapshot: CanonicalMarketSnapshot,
) -> CandleFormationReport:
    """Detect raw confirmed-candle formations without issuing a trade signal."""

    return analyze_candle_formations(snapshot)


@router.post("/chart-patterns", response_model=ChartPatternReport)
def analyze_canonical_chart_patterns(
    snapshot: CanonicalMarketSnapshot,
) -> ChartPatternReport:
    """Detect confirmed, structure-backed classical patterns without issuing a trade."""

    structure = analyze_market_structure(snapshot)
    return analyze_chart_patterns(snapshot, structure)


@router.post("/candle-confirmation", response_model=CandleConfirmationReport)
def analyze_canonical_candle_confirmation(
    snapshot: CanonicalMarketSnapshot,
) -> CandleConfirmationReport:
    """Qualify candle formations against clean-room market context."""

    return analyze_candle_confirmation(snapshot)


@router.post("/delivery-volume", response_model=DeliveryVolumeReport)
def analyze_canonical_delivery_volume(
    request: DeliveryVolumeRequest,
) -> DeliveryVolumeReport:
    """Analyze confirmed volume and explicitly supplied NSE delivery evidence."""

    return analyze_delivery_volume(request.snapshot, request.delivery)


@router.post("/relative-strength", response_model=RelativeStrengthReport)
def analyze_canonical_relative_strength(
    request: RelativeStrengthRequest,
) -> RelativeStrengthReport:
    """Compare confirmed stock performance with explicit market and sector benchmarks."""

    return analyze_relative_strength(
        request.snapshot,
        request.market_benchmark,
        request.sector_benchmark,
    )


@router.post("/market-regime", response_model=MarketRegimeReport)
def analyze_canonical_market_regime(
    request: MarketRegimeRequest,
) -> MarketRegimeReport:
    """Classify confirmed market trend, volatility, breadth, and top-down context."""

    return analyze_market_regime(
        request.market_snapshot,
        request.breadth,
        request.india_vix_snapshot,
    )


@router.post("/fno-context", response_model=FnoContextReport)
def analyze_canonical_fno_context(
    request: FnoContextRequest,
) -> FnoContextReport:
    """Interpret explicit futures/options observations without issuing a trade call."""

    return analyze_fno_context(request.snapshot, request.derivatives)


@router.post("/seasonality", response_model=SeasonalityReport)
def analyze_canonical_seasonality(
    request: SeasonalityRequest,
) -> SeasonalityReport:
    """Summarize explicit confirmed monthly-return history without a trade call."""

    return analyze_seasonality(request.snapshot, request.history)


@router.post("/volatility-risk", response_model=VolatilityRiskReport)
def analyze_canonical_volatility_risk(
    request: VolatilityRiskRequest,
) -> VolatilityRiskReport:
    """Measure confirmed volatility and explicit scenario risk without approving a trade."""

    return analyze_volatility_risk(request.snapshot, request.scenarios)


@router.post("/corporate-events", response_model=CorporateEventReport)
def analyze_canonical_corporate_events(
    request: CorporateEventRequest,
) -> CorporateEventReport:
    """Assess official exchange/regulator events without interpreting unofficial news."""

    return analyze_corporate_events(
        request.snapshot,
        request.exchange_calendar,
        request.corporate_events,
    )
