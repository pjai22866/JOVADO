export type GcdDirection = "bullish" | "bearish";
export type GcdState = "ACTIVE" | "UPCOMING";
export type GcdOutcome = "CLEAN" | "RECOVERED" | "FAILED";

export interface GcdCycleCandidate {
  cycle_id: string;
  direction: GcdDirection;
  anchor_date: string;
  calendar_anchor: string;
  window_sessions: number;
  state: GcdState;
  days_to_window: number;
  sample_years: number;
  win_rate_pct: number;
  median_return_pct: number;
  average_return_pct: number;
  recovered_years: number;
  clean_years: number;
  failed_years: number;
  score: number;
  validation?: GcdValidation;
  risk_profile?: GcdRiskProfile;
}

export interface GcdValidation {
  status: "VALIDATED" | "WEAK" | "UNPROVEN";
  training_years: number;
  test_years: number;
  test_win_rate_pct: number | null;
  test_median_return_pct: number | null;
  test_average_return_pct: number | null;
  test_worst_return_pct: number | null;
  reason: string;
}

export interface GcdRiskProfile {
  status: "CONTAINED" | "VARIABLE" | "HIGH_VARIATION" | "UNAVAILABLE";
  median_adverse_pct: number | null;
  worst_adverse_pct: number | null;
  worst_directional_return_pct: number | null;
  median_sessions_to_peak: number | null;
  note: string;
}

export interface GcdBenchmarkRegime {
  status: "SUPPORTIVE" | "NEUTRAL" | "AGAINST" | "UNAVAILABLE";
  index_name: string | null;
  close: number | null;
  ma20: number | null;
  ma50: number | null;
  /** Completed local closes currently available for this benchmark. */
  history_observations?: number;
  /** Regime needs this many closes before the MA50 read is shown. */
  required_observations?: number;
  data_as_of?: string | null;
  reason: string;
}

export interface GcdMarketRegime {
  overall: "SUPPORTIVE" | "NEUTRAL" | "AGAINST";
  market: GcdBenchmarkRegime;
  sector: GcdBenchmarkRegime;
  note: string;
}

export interface GcdAnnualResult {
  year: number;
  entry_date: string;
  exit_date: string;
  return_pct: number;
  intended_return_pct: number;
  maximum_adverse_pct: number;
  sessions_to_peak?: number;
  cycle_stress: boolean;
  outcome: GcdOutcome;
}

export interface GcdUnavailableYear {
  year: number;
  reason: string;
}

export interface GcdCandle {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number | null;
}

export interface GcdReview {
  year: number;
  entry_date: string;
  exit_date: string;
  entry_price: number;
  exit_price: number;
  outcome: GcdOutcome;
  return_pct: number;
  maximum_adverse_pct: number;
  cycle_stress: boolean;
  candles: GcdCandle[];
}

export interface GcdSeasonalityMonth {
  month: number;
  month_name: string;
  years: number;
  average_return_pct: number;
  median_return_pct: number;
  win_rate_pct: number;
}

export interface GcdSeasonalityConfirmation {
  status: "ALIGNED" | "PARTIAL" | "CONFLICTING" | "INSUFFICIENT";
  months: GcdSeasonalityMonth[];
  summary: string;
}

export type GcdTechnicalAlignment = "ALIGNED" | "MIXED" | "CONFLICTING" | "UNAVAILABLE";

export interface GcdTechnicalTimeframe {
  status: "READY" | "INSUFFICIENT_HISTORY";
  close: number | null;
  rsi14: number | null;
  rsi_band: "STRENGTH_BAND" | "SUPPORT_TO_STRENGTH" | "BELOW_SUPPORT" | "UNAVAILABLE";
  ma20: number | null;
  ma50: number | null;
  trend: "UP" | "DOWN" | "SIDEWAYS" | null;
  cycle_alignment: GcdTechnicalAlignment;
}

export interface GcdDecisionContext {
  /** One compact, data-derived orientation line. It is research context, not a trade call. */
  summary: string;
  /** The same current checks in a compact, labelled form for at-a-glance review. */
  research_summary?: GcdResearchSummary;
  plan: {
    posture: "ACTIVE_REVIEW" | "PREPARE";
    summary: string;
    technical_alignment: GcdTechnicalAlignment;
    entry_review: string;
    hold_review: string;
    exit_review: string;
    note: string;
  };
  technical: {
    data_as_of: string;
    daily: GcdTechnicalTimeframe;
    weekly: GcdTechnicalTimeframe;
    note: string;
  };
  sector: {
    sector: string | null;
    industry: string | null;
    nifty_relative: GcdRelativeStrength;
    sector_relative: GcdRelativeStrength;
    market_participation: GcdIndexParticipationSnapshot;
    sector_participation: GcdIndexParticipationSnapshot;
    note: string;
  };
  validation: GcdValidation;
  risk_profile: GcdRiskProfile;
  market_regime: GcdMarketRegime;
  confirmation: GcdConfirmationScorecard;
  participation: {
    delivery: GcdDeliveryContext;
    pre_cycle_delivery: GcdPreCycleDeliveryContext;
    volume: GcdVolumeContext;
    liquidity: GcdLiquidityContext;
  };
  fno: GcdFnoContext;
}

export interface GcdConfirmationCheck {
  key: "historical" | "seasonality" | "technical" | "participation" | "market_regime";
  label: string;
  status: "SUPPORTING" | "CAUTION" | "CONFLICTING";
  detail: string;
}

export interface GcdConfirmationScorecard {
  status: "CONFIRMED" | "BUILDING" | "CAUTION";
  supporting_checks: number;
  caution_checks: number;
  conflicting_checks: number;
  checks: GcdConfirmationCheck[];
  note: string;
}

export interface GcdResearchSummary {
  status: "CONFIRMED" | "BUILDING" | "CAUTION";
  supporting_checks: number;
  total_checks: number;
  seasonality: GcdSeasonalityConfirmation["status"];
  daily_alignment: GcdTechnicalAlignment;
  weekly_alignment: GcdTechnicalAlignment;
  participation: "SUPPORTING" | "CAUTION" | "CONFLICTING";
  market_regime: GcdMarketRegime["overall"];
  outcome: "READY" | "WAITING" | GcdTrackedOutcome["status"];
  posture: "ACTIVE_REVIEW" | "PREPARE";
}

export interface GcdTrackedOutcome {
  window_year: number;
  calendar_anchor: string;
  direction: GcdDirection;
  window_sessions: number;
  status: "SCHEDULED" | "TRACKING" | "COMPLETED" | "INCOMPLETE";
  source_as_of: string;
  entry_date: string | null;
  exit_date: string | null;
  entry_close: number | null;
  exit_close: number | null;
  raw_return_pct: number | null;
  directed_return_pct: number | null;
  maximum_adverse_pct: number | null;
  outcome: GcdOutcome | null;
}

export interface GcdOutcomeTracking {
  status: "READY" | "WAITING";
  current: GcdTrackedOutcome | null;
  recent: GcdTrackedOutcome[];
  note: string;
}

export interface GcdIndexParticipationSnapshot {
  index_name: string;
  status: "COMPLETE" | "PARTIAL" | "UNAVAILABLE";
  data_as_of: string | null;
  source_price_date: string | null;
  constituent_count: number;
  coverage: Record<"price" | "delivery" | "obv" | "volume" | "seasonality", { covered: number; total: number }>;
  breadth: Record<"delivery_rising" | "obv_rising" | "volume_expansion" | "seasonality_positive", { count: number; covered: number; pct: number | null }>;
  reason: string | null;
}

export interface GcdRelativeStrength {
  status: "READY" | "UNAVAILABLE";
  index_name: string | null;
  sessions: number;
  stock_return_pct: number | null;
  index_return_pct: number | null;
  outperformance_pct: number | null;
}

export interface GcdDeliveryContext {
  status: "READY" | "UNAVAILABLE";
  data_as_of?: string | null;
  today_pct: number | null;
  avg_5d_pct: number | null;
  avg_15d_pct?: number | null;
  avg_20d_pct: number | null;
  vs_own_20d: number | null;
  trend: "RISING" | "FALLING" | "STABLE" | "INSUFFICIENT_HISTORY" | "UNAVAILABLE";
  reason: string | null;
}

export interface GcdVolumeContext {
  status: "READY" | "UNAVAILABLE";
  today: number | null;
  avg_20d: number | null;
  vs_own_20d: number | null;
  day_change_pct: number | null;
}

export interface GcdLiquidityContext {
  status: "READY" | "UNAVAILABLE";
  today_turnover: number | null;
  avg_turnover_20d: number | null;
  note: string;
}

export interface GcdFnoContext {
  status: "READY" | "UNAVAILABLE";
  signal: string | null;
  interpretation: string;
  price_change_pct: number | null;
  oi_change_pct: number | null;
  as_of: string | null;
}

export interface GcdCycleReport {
  symbol: string;
  data_as_of: string;
  method: {
    window_sessions: number;
    step_sessions: number;
    minimum_sample_years: number;
    minimum_win_rate_pct: number;
    review_context_before_sessions: number;
    review_context_after_sessions: number;
    note: string;
  };
  cycles: GcdCycleCandidate[];
  selected_cycle: GcdCycleCandidate;
  annual_results: GcdAnnualResult[];
  unavailable_years: GcdUnavailableYear[];
  review: GcdReview;
  seasonality_confirmation: GcdSeasonalityConfirmation;
  outcome_tracking: GcdOutcomeTracking;
  /**
   * Optional while an already-running local API is being refreshed. This lets
   * the GCD page remain usable during a zero-data-downtime desktop restart.
   */
  decision_context?: GcdDecisionContext;
}

export type GcdRadarStage = "READY_FOR_REVIEW" | "WATCH_CLOSELY" | "CYCLE_ONLY";

export interface GcdRadarCandidate {
  symbol: string;
  sector: string | null;
  industry: string | null;
  stage: GcdRadarStage;
  priority: number;
  cycle: GcdCycleCandidate;
  seasonality: GcdSeasonalityConfirmation;
  technical: {
    daily: GcdTechnicalTimeframe;
    weekly: GcdTechnicalTimeframe;
  };
  validation?: GcdValidation;
  risk_profile?: GcdRiskProfile;
  market_regime?: GcdMarketRegime;
  participation: {
    delivery: GcdDeliveryContext;
    pre_cycle_delivery: GcdPreCycleDeliveryContext;
    volume: GcdVolumeContext;
    obv: {
      status: "READY" | "UNAVAILABLE";
      trend: "RISING" | "FALLING" | "FLAT" | "UNAVAILABLE";
      divergence: "BULLISH" | "BEARISH" | "NONE";
      price_change_20d_pct: number | null;
    };
    reaction: { status: "READY" | "UNAVAILABLE"; label: "ACCUMULATION" | "DISTRIBUTION" | "NEUTRAL"; note: string };
  };
}

export interface GcdPreCycleDeliveryContext {
  status: "PRE_CYCLE_WINDOW" | "ACTIVE_WINDOW" | "NOT_YET_RELEVANT" | "NOT_REQUESTED" | "UNAVAILABLE";
  signal: "BUILDING" | "FADING" | "NEUTRAL" | "WAIT" | "UNAVAILABLE";
  reason: string;
  avg_5d_pct: number | null;
  avg_15d_pct: number | null;
  avg_20d_pct: number | null;
  five_vs_20d: number | null;
  fifteen_vs_20d: number | null;
  above_baseline_days_15: number | null;
}

export interface GcdRadarCoverage {
  universe_count: number;
  analysed_count: number;
  candidate_count: number;
  ready_count: number;
  watching_count: number;
  cycle_only_count: number;
  insufficient_history_count: number;
  stale_data_count: number;
  no_window_count: number;
  processing_error_count: number;
  issue: string | null;
  completed_at: string | null;
}

export interface GcdRadarFreshness {
  expected_market_date: string | null;
  latest_price_date: string | null;
  fresh: boolean;
  reason: string | null;
}

export interface GcdCycleRadar {
  status: "READY" | "WAITING_FOR_REFRESH" | "STALE";
  message?: string;
  note?: string;
  data_as_of?: string;
  horizon_days: number;
  candidates: GcdRadarCandidate[];
  coverage: GcdRadarCoverage | null;
  freshness?: GcdRadarFreshness;
}
