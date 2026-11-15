import type { MarketSessionWindow } from "./chart-intelligence";

export type ResearchTimeframe = "M" | "W" | "D" | "1H" | "15m";
export type DataStatus = "READY" | "STALE" | "INSUFFICIENT_DATA" | "UNAVAILABLE" | "INVALID";
export type SnapshotStatus = "COMPLETE" | "PARTIAL" | "UNAVAILABLE";
export type SectionCoverage = "COMPLETE" | "PARTIAL" | "UNAVAILABLE" | "NOT_PROVIDED";
export type NumericValue = number | string;

export interface TimeframeCoverage {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  confirmed_candles: number;
  confirmed_through: string | null;
  has_developing_candle: boolean;
  developing_completion_ratio: NumericValue | null;
  provider: string | null;
  reason: string | null;
  quality_flags: string[];
}

export interface ResearchSectionSummary {
  name: string;
  coverage: SectionCoverage;
  report_status: string | null;
  engine_version: string;
  reason: string | null;
  quality_flags: string[];
}

export interface TrendTimeframe {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  confirmed_through: string | null;
  state: string;
  phase: string;
  strength: string;
  metrics: {
    close: NumericValue;
    ema20: NumericValue;
    ema50: NumericValue | null;
    ema200: NumericValue | null;
    adx14: NumericValue;
    plus_di14: NumericValue;
    minus_di14: NumericValue;
    atr_pct: NumericValue;
  } | null;
  health: { state: string; summary: string } | null;
  developing_pulse: { pressure: string; completion_ratio: NumericValue | null; message: string } | null;
  reason: string | null;
}

export interface RsiTimeframe {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  rsi14: NumericValue | null;
  regime: string | null;
  direction: string | null;
  momentum_state: string | null;
  wave: { character: string; direction: string; summary: string } | null;
  developing_pulse: { preview_rsi14: NumericValue; completion_ratio: NumericValue | null; message: string } | null;
  reason: string | null;
}

export interface VelocityTimeframe {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  direction: string | null;
  pace: string | null;
  change: string | null;
  path_quality: string | null;
  velocity_atr_per_bar: NumericValue | null;
  developing_pulse: { direction: string; completion_ratio: NumericValue | null; message: string } | null;
  reason: string | null;
}

export interface StructureTimeframe {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  internal: { state: string } | null;
  external: { state: string } | null;
  developing_probes: Array<{ state: string; layer: string; message: string }>;
  reason: string | null;
}

export interface CanonicalLevelZone {
  zone_id: string;
  timeframe: ResearchTimeframe;
  lower: NumericValue;
  upper: NumericValue;
  center: NumericValue;
  current_role: "SUPPORT" | "RESISTANCE";
  hierarchy: string;
  lifecycle: string;
  strong_reactions: number;
  independent_reactions: number;
  invalidation_close: NumericValue | null;
  breakout_acceptance_close: NumericValue | null;
  distance_from_spot_pct: NumericValue;
  confluence_timeframes: ResearchTimeframe[];
  live_probe?: { state: string } | null;
  sources?: Array<{
    kind: string;
    timeframe: ResearchTimeframe;
    price: NumericValue;
    swing_layer?: string | null;
  }>;
  reactions?: Array<{
    kind: string;
    favorable_excursion_atr: NumericValue;
    adverse_penetration_atr: NumericValue;
    volume_ratio?: NumericValue | null;
  }>;
  valid_reactions?: number;
  weak_reactions?: number;
  failed_reactions?: number;
  wick_sweep_reclaims?: number;
  weakening_evidence?: string[];
}

export interface SupportResistanceReport {
  status: SnapshotStatus;
  spot: NumericValue | null;
  spot_timeframe: ResearchTimeframe | null;
  timeframes: Array<{
    timeframe: ResearchTimeframe;
    status: DataStatus;
    confirmed_through: string | null;
    zones: CanonicalLevelZone[];
    selected: {
      nearest_support: CanonicalLevelZone | null;
      nearest_resistance: CanonicalLevelZone | null;
      next_major_support: CanonicalLevelZone | null;
      next_major_resistance: CanonicalLevelZone | null;
    };
    reason: string | null;
  }>;
  selected: {
    nearest_support: CanonicalLevelZone | null;
    nearest_resistance: CanonicalLevelZone | null;
    strongest_support: CanonicalLevelZone | null;
    strongest_resistance: CanonicalLevelZone | null;
    major_support: CanonicalLevelZone | null;
    major_resistance: CanonicalLevelZone | null;
    currently_testing: CanonicalLevelZone[];
  };
}

/** A deliberately small chart projection of canonical structural evidence.
 * The full engine reports stay below the chart; this projection only carries
 * the one most relevant zone/event per layer so the chart remains readable.
 */
export interface CanonicalChartOverlayZone {
  lower: NumericValue;
  upper: NumericValue;
  center: NumericValue;
  label: string;
  lifecycle: string;
}

export interface CanonicalChartOverlays {
  order_blocks: CanonicalChartOverlayZone[];
  fair_value_gaps: CanonicalChartOverlayZone[];
  liquidity: CanonicalChartOverlayZone[];
}

export interface VolatilityTimeframe {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  atr_percent: NumericValue | null;
  volatility_regime: string | null;
  range_state: string | null;
  reason: string | null;
}

export interface SupplementalCompanyFacts {
  status: DataStatus;
  provider: string | null;
  provider_symbol: string | null;
  retrieved_at: string | null;
  name: string | null;
  sector: string | null;
  industry: string | null;
  market_cap: number | null;
  trailing_pe: NumericValue | null;
  price_to_book: NumericValue | null;
  dividend_yield: NumericValue | null;
  beta: NumericValue | null;
  business_summary?: string | null;
  website?: string | null;
  forward_pe?: NumericValue | null;
  peg_ratio?: NumericValue | null;
  enterprise_to_ebitda?: NumericValue | null;
  price_to_sales?: NumericValue | null;
  return_on_assets?: NumericValue | null;
  return_on_equity?: NumericValue | null;
  debt_to_equity?: NumericValue | null;
  revenue_growth?: NumericValue | null;
  earnings_growth?: NumericValue | null;
  operating_cash_flow?: NumericValue | null;
  free_cash_flow?: NumericValue | null;
  financial_period_end?: string | null;
  reason: string | null;
  quality_flags: string[];
}

export interface SupplementalSourceStatus {
  name: string;
  status: DataStatus;
  provider: string | null;
  data_through: string | null;
  retrieved_at: string | null;
  source_detail: string;
  reason: string | null;
  quality_flags: string[];
}

export interface DeliveryVolumeReport {
  status: SnapshotStatus;
  delivery: {
    status: DataStatus;
    confirmed_through: string | null;
    current_delivery_pct: NumericValue | null;
    baseline_delivery_pct: NumericValue | null;
    recent_delivery_pct: NumericValue | null;
    trend: string | null;
    participation: string | null;
    reason: string | null;
  };
}

export interface SeasonalityReport {
  status: DataStatus;
  reason: string | null;
  profiles: Array<{
    month: number;
    month_name: string;
    status: DataStatus;
    sample_tier: "INSUFFICIENT" | "PROVISIONAL" | "ESTABLISHED";
    sample_size: number;
    mean_return_pct: NumericValue | null;
    median_return_pct: NumericValue | null;
    positive_frequency_pct: NumericValue | null;
  }>;
}

export interface FnoContextReport {
  eligibility: "ELIGIBLE" | "NOT_ELIGIBLE" | "UNKNOWN";
  status: DataStatus;
  reason: string | null;
  futures: {
    status: DataStatus;
    confirmed_date: string | null;
    front_expiry?: string | null;
    buildup?: {
      status: DataStatus;
      contract_id: string | null;
      expiry: string | null;
      previous_date: string | null;
      current_date: string | null;
      futures_price_change_pct: NumericValue | null;
      open_interest_change_pct: NumericValue | null;
      positioning: string;
      evidence: string[];
      reason: string | null;
    };
    expiries: Array<{ expiry: string; open_interest: number }>;
    reason: string | null;
  };
}

export interface CanonicalContextVerdict {
  status: DataStatus;
  timeframe: ResearchTimeframe;
  confirmed_through: string | null;
  headline: string;
  summary: string;
  direction: "BULLISH" | "BEARISH" | "NEUTRAL" | "MIXED" | "UNAVAILABLE";
  trend_alignment: "CONFIRMS" | "CONTRADICTS" | "NEUTRAL" | "UNAVAILABLE";
  trend_alignment_summary: string;
  evidence: string[];
  role: string;
  trade_authorization: false;
}

export interface CandleFormationTimeframe {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  confirmed_through: string | null;
  latest_anatomy: {
    direction: "BULLISH" | "BEARISH" | "NEUTRAL";
    body_class: string;
    body_ratio: NumericValue;
    upper_wick_ratio: NumericValue;
    lower_wick_ratio: NumericValue;
    close_location_ratio: NumericValue;
    range_atr: NumericValue | null;
  } | null;
  primary_pattern: {
    pattern: string;
    family: string;
    direction: "BULLISH" | "BEARISH" | "NEUTRAL";
    occurred_at: string;
    confirmed_at: string;
    evidence: string[];
  } | null;
  developing_patterns: string[];
  reason: string | null;
}

/** Classical price-pattern evidence. It is descriptive only and never grants a trade. */
export type ChartPatternKind =
  | "DOUBLE_TOP"
  | "DOUBLE_BOTTOM"
  | "RISING_WEDGE"
  | "FALLING_WEDGE"
  | "ASCENDING_TRIANGLE"
  | "DESCENDING_TRIANGLE"
  | "SYMMETRICAL_TRIANGLE"
  | "RECTANGLE_RANGE"
  | "BULL_FLAG"
  | "BEAR_FLAG"
  | "BULL_PENNANT"
  | "BEAR_PENNANT"
  | "CUP_WITH_HANDLE";

export type ChartPatternDirection = "BULLISH" | "BEARISH" | "NEUTRAL";
export type ChartPatternState = "FORMING" | "CONFIRMED" | "INVALIDATED";
export type DevelopingPatternState =
  | "FORMING"
  | "PROBING_BREAKOUT"
  | "PROBING_BREAKDOWN"
  | "BREAKOUT_CLOSE_PENDING"
  | "BREAKDOWN_CLOSE_PENDING"
  | "INVALIDATION_CLOSE_PENDING";

export interface ChartPatternMatch {
  pattern_id: string;
  timeframe: ResearchTimeframe;
  kind: ChartPatternKind;
  expected_direction: ChartPatternDirection;
  breakout_direction: ChartPatternDirection | null;
  state: ChartPatternState;
  start_index: number;
  end_index: number;
  pivot_ids: string[];
  pivot_candle_ids: string[];
  occurred_at: string;
  confirmed_at: string | null;
  upper_boundary: NumericValue;
  lower_boundary: NumericValue;
  breakout_above: NumericValue;
  breakdown_below: NumericValue;
  invalidation_level: NumericValue | null;
  measured_move: NumericValue;
  projection_target: NumericValue | null;
  evidence: string[];
  decision_eligible: false;
}

export interface TimeframeChartPatterns {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  candles_used: number;
  swing_layer: "INTERNAL" | "EXTERNAL" | null;
  confirmed_through: string | null;
  patterns: ChartPatternMatch[];
  primary_pattern: ChartPatternMatch | null;
  developing_preview: {
    pattern_id: string;
    kind: ChartPatternKind;
    expected_direction: ChartPatternDirection;
    state: DevelopingPatternState;
    observed_at: string;
    completion_ratio: NumericValue | null;
    price: NumericValue;
    breakout_above: NumericValue;
    breakdown_below: NumericValue;
    message: string;
    trade_authorization: false;
  } | null;
  quality_flags: string[];
  reason: string | null;
  trade_authorization: false;
}

export interface ChartPatternReport {
  report_id: string;
  engine_version: string;
  snapshot_id: string;
  structure_report_id: string;
  instrument_id: string;
  symbol: string;
  as_of: string;
  status: SnapshotStatus;
  timeframes: TimeframeChartPatterns[];
  quality_flags: string[];
  trade_authorization: false;
}

export type ContextState = "FAVOURABLE" | "WAIT_FOR_CONFIRMATION" | "AVOID" | "INSUFFICIENT_DATA";
export type ContextGateDisposition = "PASS" | "WAIT" | "BLOCK" | "UNAVAILABLE";

export interface CanonicalContextGate {
  name: "DIRECTION" | "STRUCTURE" | "LOCATION" | "MOMENTUM" | "TRIGGER" | "PARTICIPATION" | "MARKET_CONTEXT" | "SEASONALITY" | "RISK";
  disposition: ContextGateDisposition;
  headline: string;
  evidence: string[];
}

export interface TimeframeDecisionContext {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  confirmed_through: string | null;
  bias: "BULLISH" | "BEARISH" | "NEUTRAL" | "UNAVAILABLE";
  state: ContextState;
  headline: string;
  gates: CanonicalContextGate[];
  blockers: string[];
  pending_confirmations: string[];
  supporting_evidence: string[];
  trade_authorization: false;
}

export interface MultiTimeframeContextReport {
  report_id: string;
  engine_version: string;
  status: SnapshotStatus;
  timeframes: TimeframeDecisionContext[];
  summary: string;
  methodology: string[];
  trade_authorization: false;
}

export type TradeSetupState = "UNAVAILABLE" | "WATCH" | "ARMED" | "TRIGGER_PENDING" | "ENTRY_READY" | "BLOCKED" | "INVALIDATED" | "EXPIRED";
export type SetupGateDisposition = "PASS" | "WAIT" | "BLOCK" | "UNAVAILABLE";
export type SetupEntryRoute = "NONE" | "RETEST" | "TRIGGER_HIGH_FALLBACK";

export interface TradeSetupGate {
  setup_id: string;
  engine_version: string;
  snapshot_id: string;
  strategy: "HTF_SUPPORT_1H_SWEEP_15M_RETEST";
  direction: "LONG";
  state: TradeSetupState;
  headline: string;
  reason: string;
  gates: Array<{
    name: "DATA_HEALTH" | "HTF_TREND" | "HTF_SUPPORT" | "ONE_HOUR_SWEEP_RECLAIM" | "FIFTEEN_MINUTE_ENTRY" | "NO_CHASE" | "REWARD_RISK" | "EVENT_RISK";
    disposition: SetupGateDisposition;
    headline: string;
    evidence: string[];
  }>;
  support_zone: {
    zone_id: string;
    timeframe: ResearchTimeframe;
    lower: NumericValue;
    upper: NumericValue;
    hierarchy: string;
    lifecycle: string;
    invalidation_close: NumericValue;
    distance_from_spot_pct: NumericValue;
  } | null;
  trigger: {
    event_id: string;
    reclaimed_at: string;
    trigger_candle_id: string;
    trigger_high: NumericValue;
    trigger_low: NumericValue;
    trigger_close: NumericValue;
    swept_boundary: NumericValue;
    sweep_extreme: NumericValue;
    expiry_at: string;
  } | null;
  entry: {
    route: SetupEntryRoute;
    confirmation_timeframe: "15m";
    confirmation_candle_id: string | null;
    confirmed_at: string | null;
    entry_price: NumericValue | null;
    maximum_chase_price: NumericValue | null;
    structural_invalidation_price: NumericValue | null;
    buffered_stop_price: NumericValue | null;
    target_price: NumericValue | null;
    risk_per_share: NumericValue | null;
    reward_to_risk: NumericValue | null;
    target_basis?: string | null;
  };
  blockers: string[];
  pending_confirmations: string[];
  entry_ready: boolean;
  dependency_report_ids: string[];
  methodology: string[];
  trade_authorization: false;
}

export type StrategyFamily =
  | "LIQUIDITY_SWEEP_PULLBACK"
  | "EMA_TREND_PULLBACK"
  | "BREAKOUT_RETEST"
  | "RANGE_ROTATION"
  | "HTF_REVERSAL"
  | "COMPRESSION_RELEASE"
  | "OPENING_RANGE_RETEST"
  | "VWAP_RECLAIM"
  | "PRIOR_PERIOD_LIQUIDITY";

export type StrategyDirection = "LONG" | "SHORT" | "NEUTRAL";
export type StrategyRegime = "TRENDING_BULLISH" | "TRENDING_BEARISH" | "RANGE" | "TRANSITION" | "UNAVAILABLE";
export type StrategyHorizon = "SWING" | "SHORT_SWING" | "INTRADAY";

export interface StrategyCandidate {
  candidate_id: string;
  family: StrategyFamily;
  setup_timeframe: "D" | "1H" | "15m";
  context_timeframes: ResearchTimeframe[];
  confirmation_timeframe: ResearchTimeframe;
  horizon: StrategyHorizon;
  regime: StrategyRegime;
  direction: StrategyDirection;
  state: TradeSetupState;
  headline: string;
  reason: string;
  gates: Array<{
    name: string;
    disposition: SetupGateDisposition;
    headline: string;
    evidence: string[];
  }>;
  plan: {
    entry_price: NumericValue | null;
    structural_invalidation_price: NumericValue | null;
    buffered_stop_price: NumericValue | null;
    target_price: NumericValue | null;
    risk_per_share: NumericValue | null;
    reward_to_risk: NumericValue | null;
    target_basis?: string | null;
  };
  blockers: string[];
  pending_confirmations: string[];
  evidence: string[];
  confirmed_through: string | null;
  entry_ready: boolean;
  trade_authorization: false;
}

export interface TimeframeStrategyLane {
  timeframe: "D" | "1H" | "15m";
  horizon: StrategyHorizon;
  regime: StrategyRegime;
  status: DataStatus;
  candidates: StrategyCandidate[];
  preferred_candidate_id: string | null;
  focus_candidate_id: string | null;
  ready_count: number;
  conflict: boolean;
  summary: string;
}

export interface MultiStrategySetupReport {
  report_id: string;
  engine_version: string;
  snapshot_id: string;
  symbol: string;
  as_of: string;
  status: SnapshotStatus;
  lanes: TimeframeStrategyLane[];
  overall_preferred_candidate_id: string | null;
  total_ready: number;
  summary: string;
  methodology: string[];
  trade_authorization: false;
  personal_profile?: {
    name: string;
    preferred_families: string[];
    anchor_timeframes: ResearchTimeframe[];
    confirmation_timeframe: ResearchTimeframe;
    entry_timeframe: ResearchTimeframe;
    entry_mode: string;
    allow_short_intraday_or_fno: boolean;
    minimum_reward_to_risk: NumericValue;
    target_policy: string;
    stop_buffer_atr: NumericValue;
    setup_expiry_bars: number;
    require_volume_confirmation_for_breakout: boolean;
    require_confirmed_candle: boolean;
  };
}

export type MonitorTransitionKind = "INITIALIZED" | "NO_CHANGE" | "STATE_CHANGED" | "SETUP_CHANGED";

export interface SetupMonitorLaneState {
  confirmed_through?: string | null;
  timeframe: "D" | "1H" | "15m";
  family: string | null;
  candidate_id: string | null;
  direction: string | null;
  state: TradeSetupState;
  entry_ready: boolean;
  entry_price: NumericValue | null;
  stop_price: NumericValue | null;
  target_price: NumericValue | null;
  next_confirmation: string | null;
  headline: string | null;
}

export interface SetupMonitorObservation {
  symbol: string;
  report_id: string;
  snapshot_id: string;
  as_of: string;
  observed_at: string;
  status: SnapshotStatus;
  overall_candidate_id: string | null;
  overall_family: string | null;
  overall_timeframe: "D" | "1H" | "15m" | null;
  overall_direction: string | null;
  overall_state: TradeSetupState;
  entry_ready: boolean;
  alert_eligible: boolean;
  fingerprint: string;
  lanes: SetupMonitorLaneState[];
  next_confirmation: string | null;
  summary: string;
  profile_name?: string | null;
  confirmation_timeframe?: ResearchTimeframe | null;
  entry_timeframe?: ResearchTimeframe | null;
  entry_mode?: string | null;
  trade_authorization: false;
}

export interface SetupMonitorTransition {
  observed_at?: string | null;
  analysis_as_of?: string | null;
  lane_changes?: {
    timeframe: string;
    previous: SetupMonitorLaneState | null;
    current: SetupMonitorLaneState;
    kind: string;
    reason: string;
  }[];
  transition_id: string;
  symbol: string;
  kind: MonitorTransitionKind;
  previous_report_id: string | null;
  report_id: string;
  previous_state: TradeSetupState | null;
  current_state: TradeSetupState;
  changed: boolean;
  alert_eligible: boolean;
  message: string;
  trade_authorization: false;
}

export interface SymbolMonitorResponse {
  monitor: {
    observation: SetupMonitorObservation;
    transition: SetupMonitorTransition;
    latest_report_id: string;
    refreshed_report: boolean;
    trade_authorization: false;
  };
  recent_events: SetupMonitorTransition[];
  confirmed_candle_analysis_only: true;
  live_quote_included: false;
}

export interface SimpleSupportResistanceZone {
  zone_id: string;
  timeframe: ResearchTimeframe;
  role: "SUPPORT" | "RESISTANCE";
  lower: string;
  upper: string;
  established_at: string;
  turning_point_ids: string[];
  state: "ESTABLISHED" | "FLIPPED" | "AWAITING_RETEST" | "RETIRED";
  break_at: string | null;
  retest_at: string | null;
  crosses: number;
}
export interface SimpleSupportResistanceFrame {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  confirmed_through: string | null;
  last_close: string | null;
  bars_used: number;
  zones: SimpleSupportResistanceZone[];
  support: SimpleSupportResistanceZone | null;
  resistance: SimpleSupportResistanceZone | null;
  reason: string | null;
}

export interface RelativeStrengthTimeframe {
  timeframe: ResearchTimeframe;
  status: DataStatus;
  reason: string | null;
  quality_flags: string[];
  daily_line?: Array<{ date: string; value: NumericValue }>;
}

export interface RelativeStrengthBenchmark {
  benchmark_symbol: string;
  timeframes: RelativeStrengthTimeframe[];
}

export interface RelativeStrengthReport {
  market: RelativeStrengthBenchmark;
  sector: RelativeStrengthBenchmark | null;
}

export interface CanonicalResearchReport {
  simple_support_resistance?: { version: string; snapshot_id: string; source: string; timeframes: SimpleSupportResistanceFrame[] } | null;
  level_validation?: {
    version: string;
    snapshot_id: string;
    level_report_id: string;
    input_sha256: string;
    settings_sha256: string;
    external_indicator_parity: "NOT_VERIFIED";
    scope: string;
    timeframes: Array<{ timeframe: ResearchTimeframe; status: "CHECKS_PASSED" | "REVIEW_REQUIRED" | "FAILED" | "UNAVAILABLE"; zones_checked: number; source_candles_checked: number; errors: string[]; warnings: string[] }>;
  } | null;
  schema_version: string;
  report_id: string;
  snapshot_id: string;
  symbol: string;
  as_of: string;
  exchange_session_date: string;
  market_session_state: string;
  core_status: SnapshotStatus;
  timeframe_coverage: TimeframeCoverage[];
  sections: ResearchSectionSummary[];
  reports: {
    trend: {
      status: SnapshotStatus;
      timeframes: TrendTimeframe[];
      multi_timeframe: {
        bias: string;
        bias_scope: string;
        anchor_timeframe: ResearchTimeframe | null;
        confirmation_timeframe: ResearchTimeframe | null;
        context: string;
        higher_timeframe_alignment: string;
        summary: string;
      };
    };
    rsi_momentum: { status: SnapshotStatus; timeframes: RsiTimeframe[] };
    relative_strength?: RelativeStrengthReport | null;
    velocity: { status: SnapshotStatus; timeframes: VelocityTimeframe[] };
    market_structure: { status: SnapshotStatus; timeframes: StructureTimeframe[] };
    support_resistance: SupportResistanceReport;
    candle_formations: { status: SnapshotStatus; timeframes: CandleFormationTimeframe[] };
    chart_patterns: ChartPatternReport;
    delivery_volume: DeliveryVolumeReport;
    fno_context: FnoContextReport | null;
    seasonality: SeasonalityReport | null;
    volatility_risk: { status: SnapshotStatus; timeframes: VolatilityTimeframe[] };
    context_verdicts: {
      report_id: string;
      engine_version: string;
      delivery: CanonicalContextVerdict;
      fno: CanonicalContextVerdict;
      trade_authorization: false;
    };
    multi_timeframe_context: MultiTimeframeContextReport;
    order_blocks: {
      status: SnapshotStatus;
      timeframes: Array<{
        timeframe: ResearchTimeframe;
        blocks: Array<{
          direction: string;
          validation: string;
          lifecycle: string;
          confirmed_at: string;
          full_lower: NumericValue;
          full_upper: NumericValue;
          midpoint: NumericValue;
        }>;
      }>;
    };
    fair_value_gaps: {
      status: SnapshotStatus;
      timeframes: Array<{
        timeframe: ResearchTimeframe;
        gaps: Array<{
          direction: string;
          lifecycle: string;
          confirmed_at: string;
          lower: NumericValue;
          upper: NumericValue;
          midpoint: NumericValue;
        }>;
      }>;
    };
    liquidity: {
      status: SnapshotStatus;
      timeframes: Array<{
        timeframe: ResearchTimeframe;
        pools: Array<{
          side: string;
          lifecycle: string;
          confirmed_at: string;
          lower: NumericValue;
          upper: NumericValue;
          reference_price: NumericValue;
          event: { direction: string; lifecycle: string; swept_at: string } | null;
        }>;
      }>;
    };
  };
  trade_setup: TradeSetupGate;
  /** Optional while an already-running v4 backend is being restarted. */
  strategy_registry?: MultiStrategySetupReport;
  quality_flags: string[];
  trade_authorization: false;
}

export interface ResearchTimeframeAcquisition {
  timeframe: ResearchTimeframe;
  attempts: Array<{ provider: string; role: string; status: DataStatus; reason: string }>;
}

export interface ResearchTimeframeChart {
  quality_flags?: string[];
  timeframe: ResearchTimeframe;
  status: DataStatus;
  available: boolean;
  bars: Array<{
    date: string;
    open: NumericValue;
    high: NumericValue;
    low: NumericValue;
    close: NumericValue;
    volume: number | null;
    state: "CONFIRMED" | "DEVELOPING";
  }>;
  reason: string | null;
}

export interface HistoricalLaneValidation {
  timeframe: ResearchTimeframe;
  family: string | null;
  direction: string | null;
  outcome: "TARGET_HIT" | "STOP_HIT" | "BOTH_TOUCHED_SAME_CANDLE" | "OPEN" | "NO_PLAN";
  bars_elapsed: number;
  note: string;
}

export interface PaperReplayHistory {
  storage: "AVAILABLE" | "UNAVAILABLE";
  note: string;
  plans: Array<{
    release: {
      plan_id: string; symbol: string; timeframe: ResearchTimeframe; family: string;
      direction: "LONG" | "SHORT"; released_at: string; signal_confirmed_at: string;
      plan: { entry_price: NumericValue; buffered_stop_price: NumericValue; target_price: NumericValue };
      assumptions?: { minimum_entry_reward_to_risk: NumericValue | null };
    };
    result: {
      state: string; actual_fill_verified: false;
      entry_price: NumericValue | null; exit_price: NumericValue | null;
      entry_at: string | null; observed_through: string | null;
      entry_reward_to_risk?: NumericValue | null;
      gross_per_share: NumericValue | null; net_per_share: NumericValue | null;
      assumed_cost_per_share: NumericValue | null;
      assumed_slippage_bps: NumericValue; assumed_all_in_cost_bps: NumericValue | null;
      note: string;
    };
  }>;
}

export interface SymbolResearchResponse {
  expected_daily_session?: string | null;
  execution_history?: PaperReplayHistory | null;
  cash_session?: MarketSessionWindow | null;
  context_sources?: { name: string; status: string; reason: string | null }[];
  comparison?: { snapshot_id: string; as_of: string; same_confirmed_candles: boolean; note: string; rows: { timeframe: string; candles: number; confirmed_through: string | null; legacy_trend: string; canonical_trend: string; canonical_health: string | null; canonical_rsi: NumericValue | null; legacy_error: string | null; legacy_evidence: { sr_proximity?: { detail?: string }; timeframe_summary?: { detail?: string } } }[] } | null;
  report: CanonicalResearchReport;
  supplemental: {
    company: SupplementalCompanyFacts;
    sources: SupplementalSourceStatus[];
  };
  acquisitions: ResearchTimeframeAcquisition[];
  charts: ResearchTimeframeChart[];
  historical_validation?: HistoricalLaneValidation[];
  confirmed_candle_analysis_only: true;
  live_quote_included: false;
}
