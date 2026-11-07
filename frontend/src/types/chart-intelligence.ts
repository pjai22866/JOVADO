export type ChartTimeframe = "M" | "W" | "D" | "1H" | "15m";
export type ChartProvider = "upstox" | "quantora_db" | "nse" | "yahoo";
export type ProviderRole = "primary" | "secondary" | "fallback" | "enrichment";
export type SeriesStatus = "ready" | "unavailable" | "stale" | "invalid";
export type ReportStatus = "complete" | "partial" | "unavailable";
export type TradeAction = "WAIT" | "NO_TRADE" | "UNAVAILABLE";

export interface ProviderSelection {
  provider: ChartProvider;
  role: ProviderRole;
}

export interface TimeframePolicy {
  timeframe: ChartTimeframe;
  minimum_bars: number;
  providers: ProviderSelection[];
  closed_candles_required: boolean;
}

export interface ProviderCapability {
  provider: ChartProvider;
  connection_state: "not_configured" | "configured_unverified" | "code_available_unverified";
  purpose: string;
  credentials_required: boolean;
}

export interface ChartIntelligenceConfig {
  provider_policy_version: string;
  live_analysis_enabled: boolean;
  provider_calls_performed: boolean;
  message: string;
  timeframes: TimeframePolicy[];
  providers: ProviderCapability[];
}

export interface FrozenAnalysisInput {
  instrument: {
    instrument_id: string;
    symbol: string;
    exchange: string;
    instrument_type: string;
  };
  as_of: string;
  provider_policy_version: string;
  series: unknown[];
}

export interface ChartAnalysisReport {
  run_id: string;
  report_status: ReportStatus;
  analysis_as_of: string;
  generated_at: string;
  input_fingerprint: string;
  engine_version: string;
  rule_version: string;
  provider_policy_version: string;
  timeframes: Array<{
    timeframe: ChartTimeframe;
    data_status: SeriesStatus;
    candle_count: number;
    latest_closed_at: string | null;
    trend: { state: string; basis: string };
    structure: { state: string; basis: string };
    evidence_ids: string[];
  }>;
  trade_map: {
    action: TradeAction;
    reason: string;
    required_next_conditions: string[];
    entry: string | null;
    stop_or_invalidation: string | null;
    targets: string[];
    risk_reward: string | null;
  };
  warnings: string[];
}

export interface LegacyCriterion {
  status: string;
  detail: string;
  confidence: string;
  [key: string]: unknown;
}

export interface ChartCandle {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number | null;
  state?: "CONFIRMED" | "DEVELOPING";
  calendar_start_date?: string;
  calendar_end_date?: string;
}

export interface LiveCandlePulse {
  schema_version: "research-v2.live-candle.v1";
  symbol: string;
  timeframe: "M" | "W" | "D" | "1H" | "15m";
  status: "DEVELOPING" | "MARKET_CLOSED" | "UNAVAILABLE";
  as_of: string;
  source: string | null;
  period: {
    calendar_start_date: string;
    calendar_end_date: string;
    actual_first_session: string | null;
    actual_latest_session: string | null;
    expected_close_at: string | null;
  } | null;
  developing_candle: ChartCandle | null;
  quality_flags: string[];
  message: string;
}

export interface MarketSessionWindow {
  trading_date: string;
  opens_at: string;
  continuous_close: string;
  daily_final_at: string;
  cas_eligible: boolean | null;
  policy_version: string;
  membership_source: string;
}

export interface AdvancedTimeframeAnalysis {
  session_context?: {
    current_session: MarketSessionWindow | null;
    quality_flags: string[];
    excluded_rows: Array<{ provider_timestamp: string; phase: string; raw_row: Array<string | number | null> }>;
    basis: "continuous_session_only" | "reported_daily_close";
  };
  overall: string;
  timeframe_summary: LegacyCriterion;
  market_structure: LegacyCriterion;
  sr_proximity: LegacyCriterion;
  consolidation: LegacyCriterion;
  volume: LegacyCriterion;
  adx: LegacyCriterion;
  rsi_room: LegacyCriterion;
  velocity: LegacyCriterion;
  order_blocks: LegacyCriterion;
  premium_discount: LegacyCriterion;
  liquidity_sweeps: LegacyCriterion;
  price_location: LegacyCriterion;
  indicators: {
    price?: number;
    ema?: { "20": number | null; "50": number | null; "200": number | null; state: string };
    rsi?: number | null;
    directional?: { adx: number | null; di_plus: number | null; di_minus: number | null; direction: string };
    atr_14?: number | null;
    macd?: { value: number; signal: number; histogram: number } | null;
    obv?: { value: number | null; state: string };
    relative_volume?: number | null;
  };
  candlestick_patterns: Array<{
    pattern: string;
    direction: string;
    timeframe: string;
    closed_at: string;
    context_status: string;
    context_validated: boolean;
  }>;
  chart: ChartCandle[];
}

export interface ProfessionalPriceZone {
  center: number;
  lower: number;
  upper: number;
  role: "support" | "resistance";
  state: "ACTIVE" | "WATCH";
  grade: "VERY_STRONG" | "STRONG" | "VALID" | "DEVELOPING";
  hierarchy?: "MAJOR" | "TACTICAL";
  interaction_state?: "ABOVE" | "BELOW" | "TESTING";
  acceptance_state?: "ACTIVE" | "TESTING" | "ACCEPTED_BREAKOUT" | "ACCEPTED_BREAKDOWN";
  strength_score: number;
  structural_score?: number;
  priority_score: number;
  distance_pct: number;
  timeframes: string[];
  touches: number;
  strong_rejections: number;
  valid_rejections: number;
  failed_breaks: number;
  held_breaks: number;
  external_swings?: number;
  role_flip: boolean;
  order_block_confluence: boolean;
  latest_touch_bars: number;
  lifecycle?: LevelLifecycle;
  confirmation_state?: "CONFIRMED" | "DEVELOPING";
  source?: "TIMEFRAME_EXECUTION" | "STRUCTURAL_CLUSTER";
  factors: Record<string, number>;
}

interface ProfessionalLevelSide {
  strongest: ProfessionalPriceZone[];
  nearest: ProfessionalPriceZone | null;
  tactical?: ProfessionalPriceZone | null;
  major?: ProfessionalPriceZone | null;
  decision: ProfessionalPriceZone | null;
}

export type LevelTimeframe = "1m" | "1w" | "1d" | "1h" | "15m";
export type LevelLifecycle = "FRESH" | "TESTED" | "WEAKENING" | "ROLE_FLIP" | "BROKEN";
export type TimeframeTradeReadiness = "RECOMMENDED" | "WATCH_ONLY" | "NOT_RECOMMENDED" | "UNAVAILABLE";

export interface LevelQualityFactors {
  market_structure: number;
  timeframe_confluence: number;
  candle_reactions: number;
  volume_confirmation: number;
  freshness: number;
  role_flip_history: number;
  volatility_context: number;
}

export interface TimeframePriceLevel {
  id: string;
  timeframe: LevelTimeframe;
  center: number;
  lower: number;
  upper: number;
  role: "support" | "resistance";
  hierarchy: "MAJOR" | "TACTICAL" | "DEVELOPING";
  strength_score: number;
  quality_score: number;
  quality_grade: "VERY_STRONG" | "STRONG" | "VALID" | "DEVELOPING";
  lifecycle: LevelLifecycle;
  atr_buffer: number;
  invalidation_level: number;
  distance_pct: number;
  windows: number[];
  confirmations: number;
  confirmation_state: "CONFIRMED" | "DEVELOPING";
  age_bars: number;
  touches: number;
  strong_rejections: number;
  valid_rejections: number;
  role_flip: boolean;
  confluent_timeframes: LevelTimeframe[];
  factors: LevelQualityFactors;
  source: "MULTI_WINDOW_EXTREME";
}

export interface TimeframeLevelGroup {
  status: string;
  levels: TimeframePriceLevel[];
  nearest_support: TimeframePriceLevel | null;
  nearest_resistance: TimeframePriceLevel | null;
}

export interface TimeframeTradePlan {
  timeframe: LevelTimeframe;
  status: "ready" | "unavailable";
  current_price?: number;
  latest_closed_at?: string | null;
  buying_zone: TimeframePriceLevel | null;
  resistance_zone: TimeframePriceLevel | null;
  invalid_below?: number | null;
  bullish_above?: number | null;
  atr_buffer?: number;
  trade_readiness: TimeframeTradeReadiness;
  trigger_state?: string;
  trigger_detail?: string;
  volume_confirmed?: boolean;
  relative_volume?: number | null;
  trend_aligned?: boolean;
  risk_reward?: number | null;
  risk_reward_passed?: boolean;
  entry_state?: "READY" | "LOCKED";
  entry_reference?: number | null;
  stop_reference?: number | null;
  target_reference?: number | null;
  action_text: string;
}

export type OrderBlockLifecycle = "FRESH" | "RETESTED" | "INVALIDATED";
export type LiquiditySweepLifecycle = "ACTIVE" | "INVALIDATED";

export interface LiquiditySweepEvent {
  direction: "bullish" | "bearish";
  side: "high" | "low";
  ref_price: number;
  recency_bars: number;
  is_equal_pool: boolean;
  lifecycle: LiquiditySweepLifecycle;
  sweep_at: string;
  confirmed_at: string;
  invalidated_at: string | null;
  penetration: number;
  penetration_pct: number;
  premium_discount: "premium" | "discount" | null;
  sweep_candle: {
    open: number;
    high: number;
    low: number;
    close: number;
    volume: number | null;
  };
  confirmation_candle: { close: number; trigger: number };
}

export interface OrderBlockPlanZone {
  direction: "bullish" | "bearish";
  timeframe: LevelTimeframe;
  source_timeframe: LevelTimeframe;
  source_kind: "HIGHER_TIMEFRAME" | "SAME_TIMEFRAME" | "BREAKOUT_ORIGIN";
  high: number;
  low: number;
  midpoint: number;
  origin_at: string;
  recency_bars: number;
  premium_discount: "premium" | "discount" | null;
  lifecycle: OrderBlockLifecycle;
  retest_count: number;
  first_retest_at: string | null;
  last_retest_at: string | null;
  invalidated_at: string | null;
  distance_pct: number;
  distance_atr?: number;
  first_reaction_level: number;
  decision_level: number;
  invalidation_level: number;
  atr_buffer: number;
  source_event: {
    type: "bos" | "choch";
    ref_price: number;
    recency_bars: number;
    confirmed_at: string;
  };
  imbalance: {
    zone_low: number;
    zone_high: number;
    filled: boolean;
    filled_recency_bars: number | null;
  } | null;
}

export interface TimeframeOrderBlockPlan {
  status: "ready" | "unavailable";
  market_mode?: "RANGE" | "TREND" | "BREAKOUT" | "PRICE_DISCOVERY" | "UNKNOWN";
  recommended_route?: "ENTRY_READY" | "WAIT_FOR_ACCEPTANCE" | "WAIT_FOR_RETEST" | "WAIT_FOR_TRIGGER" | "FAILED_BREAKOUT" | "PULLBACK_TO_DEMAND_OB" | "WAIT_FOR_STRUCTURE";
  route_detail?: string;
  breakout_phase?: "NO_STRUCTURE" | "CANDIDATE" | "ACCEPTED" | "RETEST_HELD" | "FAILED_ACCEPTANCE" | "ENTRY_READY";
  accepted_at?: string | null;
  retested_at?: string | null;
  breakout_origin: OrderBlockPlanZone | null;
  retest_demand: OrderBlockPlanZone | null;
  deep_htf_demand: OrderBlockPlanZone | null;
  nearest_htf_supply: OrderBlockPlanZone | null;
  breakout_level?: number | null;
  breakout_retest_zone?: { lower: number; upper: number } | null;
  ema20?: number | null;
  ema20_confluence?: boolean;
  demand_sr_confluence?: boolean;
  supply_sr_confluence?: boolean;
}

export interface PullbackSupportAnchor {
  source: "TIMEFRAME_SUPPORT" | "MAJOR_STRUCTURAL_SUPPORT";
  timeframe: LevelTimeframe | "1m+1w";
  location: "AT_SUPPORT" | "NEAR_SUPPORT";
  lower: number;
  upper: number;
  center: number;
  invalidation_level: number | null;
  atr_buffer: number;
  quality_score: number | null;
  quality_grade: string | null;
  lifecycle: string | null;
  distance_pct: number | null;
}

export interface PullbackModel {
  strategy_version: string;
  style: "LONG_ONLY_HTF_SUPPORT_PULLBACK";
  state: "AVOID_SIDEWAYS" | "NO_FRESH_ENTRY" | "WAIT_FOR_HTF_TREND" | "WAIT_FOR_PULLBACK" | "WAIT_FOR_DAILY_REVERSAL" | "WAIT_FOR_1H_SWEEP" | "WAIT_FOR_VOLUME" | "WAIT_FOR_1H_STRUCTURE" | "REWARD_TOO_SMALL" | "MISSED_ENTRY_DO_NOT_CHASE" | "ENTRY_READY" | "WATCH";
  action: string;
  fresh_entry_allowed: boolean;
  closed_candles_only: boolean;
  route: "UPTREND_PULLBACK" | "MAJOR_SUPPORT_REVERSAL" | "UNQUALIFIED";
  current_price: number;
  anchor: PullbackSupportAnchor | null;
  gates: {
    htf_uptrend: { passed: boolean; monthly: boolean; weekly: boolean };
    htf_support: { passed: boolean };
    not_sideways: { passed: boolean; market_mode: string | null };
    fresh_1h_bullish_sweep: { passed: boolean; max_recency_bars: number };
    volume: { passed: boolean; relative_volume: number | null; minimum: number };
    hourly_structure: { passed: boolean; status: string | null };
    reward_risk: { passed: boolean; minimum: number };
  };
  hourly_sweep: LiquiditySweepEvent | null;
  entry_plan: {
    state: "READY" | "LOCKED";
    entry_after_1h_close: number | null;
    maximum_chase_price: number | null;
    trade_stop: number | null;
    thesis_invalidation: number | null;
    targets: Array<{ price: number; source: string; risk_reward: number | null }>;
  };
  management_plan: {
    state: "TRAIL_ON_DAILY_CLOSE" | "WAIT_FOR_DAILY_CONFIRMATION";
    daily_sweep: LiquiditySweepEvent | null;
    maximum_sweep_recency_bars: number;
    rule: string;
  };
  existing_trade_note: string;
}

export interface MarketPlaybook {
  engine_version: string;
  closed_candles_only: boolean;
  market_mode: "RANGE" | "TREND" | "BREAKOUT" | "PRICE_DISCOVERY" | "UNKNOWN";
  market_mode_reason?: string | null;
  order_block_map: Record<LevelTimeframe, TimeframeOrderBlockPlan>;
  liquidity_event_map: Record<LevelTimeframe, {
    status: "available" | "unavailable";
    events: LiquiditySweepEvent[];
    active_count: number;
  }>;
  pullback_model: PullbackModel;
}

export interface LiveChartQuote {
  symbol: string;
  status: "CONNECTING" | "LIVE" | "TOKEN_REQUIRED" | "TOKEN_INVALID" | "UNAVAILABLE";
  session_clock_state?: "EXPECTED_OPEN" | "EXPECTED_CLOSED" | "UNKNOWN";
  ltp?: number | null;
  previous_close?: number | null;
  change?: number | null;
  change_pct?: number | null;
  last_traded_quantity?: number | null;
  volume?: number | null;
  retrieved_at?: string | null;
  source?: string | null;
  open?: number | null;
  high?: number | null;
  low?: number | null;
  lower_circuit?: number | null;
  upper_circuit?: number | null;
  reference_price?: number | null;
  last_trade_time?: string | null;
  session_timestamp?: number | null;
  message: string;
}

export interface ProfessionalLevelMap {
  status: string;
  engine_version: string;
  method?: string;
  closed_candles_only?: boolean;
  cluster_tolerance_pct?: number;
  support?: ProfessionalLevelSide;
  resistance?: ProfessionalLevelSide;
  timeframe_levels?: Record<LevelTimeframe, TimeframeLevelGroup>;
  timeframe_trade_map?: Record<LevelTimeframe, TimeframeTradePlan>;
  price_plan?: {
    status: string;
    current_price: number;
    location: string;
    market_mode?: "RANGE" | "TREND" | "BREAKOUT" | "PRICE_DISCOVERY";
    market_mode_reason?: string;
    current_test_zone?: ProfessionalPriceZone | null;
    support_zone: ProfessionalPriceZone | null;
    resistance_zone: ProfessionalPriceZone | null;
    execution_support_zone?: ProfessionalPriceZone | null;
    execution_resistance_zone?: ProfessionalPriceZone | null;
    backup_support_zone?: ProfessionalPriceZone | null;
    backup_resistance_zone?: ProfessionalPriceZone | null;
    major_support_zone?: ProfessionalPriceZone | null;
    major_resistance_zone?: ProfessionalPriceZone | null;
    bullish_invalidation: number | null;
    breakout_acceptance: number | null;
    projection_targets?: Array<{
      price: number;
      atr_multiple: number;
      kind: "VOLATILITY_PROJECTION";
      is_resistance: false;
    }>;
    guidance: string[];
  };
}

export interface AdvancedChartIntelligenceReport {
  schema_version: "chart-intelligence.advanced.v1";
  engine_version: string;
  rule_version: string;
  foundation: ChartAnalysisReport & {
    instrument: { instrument_id: string; symbol: string; exchange: string; instrument_type: string };
    lineage: Array<{
      timeframe: ChartTimeframe;
      provider: ChartProvider | null;
      latest_closed_at: string | null;
      candle_count: number;
      quality_flags: string[];
    }>;
  };
  timeframes: Record<"1m" | "1w" | "1d" | "1h" | "15m", AdvancedTimeframeAnalysis>;
  top_down_summary: LegacyCriterion & {
    htf_bias: { status: string; detail: string; basis: string | null };
    current_phase: { status: string; detail: string };
    key_location: { status: string; detail: string };
    entry_trigger: { timeframe: string | null; raw_tag: string; detail: string };
  };
  professional_levels: ProfessionalLevelMap;
  market_playbook: MarketPlaybook;
  smart_legacy: Record<string, unknown> & {
    score?: number;
    max_score?: number;
    signal?: string;
    signal_type?: string;
    confidence?: number;
    confidence_band?: string;
    green_flags?: string[];
    red_flags?: string[];
    reasoning?: string[];
  };
  setups: Record<string, unknown> & { best_fit?: string };
  trade_map: {
    status: string;
    action: "BUY" | "SELL" | "WAIT";
    direction: string | null;
    best_fit: string;
    entry: number | null;
    stop: number | null;
    targets: number[];
    risk_reward: number | null;
    rules_passed: string[];
    rules_failed: string[];
    reasons: string[];
    missing_confirmation: string[];
  };
  supplemental: Record<string, { status: string; reason: string }>;
}
