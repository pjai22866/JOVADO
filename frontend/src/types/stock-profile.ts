import type { IndexParticipationSnapshot } from "./all-index";

export interface PriceInfo {
  close: number;
  date: string;
  change_pct: number | null;
  open: number;
  high: number;
  low: number;
  prev_close: number | null;
  high_52w: number;
  low_52w: number;
  history_sessions?: number;
}

export interface VolumeInfo {
  today: number | null;
  avg_20d: number | null;
  ratio: number | null;
}

export interface SectorInfo {
  sector: string | null;
  industry: string | null;
}

export interface FundamentalsInfo {
  market_cap: number | null;
  market_cap_str: string | null;
  pe_ratio: number | null;
  pb_ratio: number | null;
  dividend_yield: number | null;
  beta: number | null;
}

export interface OiSparklinePoint {
  date: string;
  oi: number;
}

export interface OiSummary {
  available: boolean;
  status?: string;
  eligibility?: "ELIGIBLE" | "NOT_ELIGIBLE" | "UNKNOWN";
  reason?: string | null;
  as_of?: string;
  latest_oi?: number;
  change_5d_pct?: number | null;
  change_20d_pct?: number | null;
  sparkline?: OiSparklinePoint[];
  verdict?: ContextVerdictInfo;
}

export interface ContextVerdictInfo {
  status: string;
  timeframe: string;
  confirmed_through: string | null;
  headline: string;
  summary: string;
  direction: "BULLISH" | "BEARISH" | "NEUTRAL" | "MIXED" | "UNAVAILABLE";
  trend_alignment: "CONFIRMS" | "CONTRADICTS" | "NEUTRAL" | "UNAVAILABLE";
  trend_alignment_summary: string;
  evidence: string[];
  role: string;
}

export interface DailyCandleContextInfo {
  status: string;
  confirmed_through: string | null;
  anatomy: {
    direction: "BULLISH" | "BEARISH" | "NEUTRAL";
    body_class: string;
    body_ratio: number;
    upper_wick_ratio: number;
    lower_wick_ratio: number;
    close_location_ratio: number;
    range_atr: number | null;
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

export interface TrendInfo {
  direction: "UP" | "DOWN" | "SIDEWAYS" | null;
  ma20: number | null;
  ma50: number | null;
}

export interface InstitutionalScore {
  score: number;
  grade: "STRONG_ACCUMULATION" | "MODERATE_ACCUMULATION" | "WEAK" | "NO_ACCUMULATION" | "UNKNOWN";
  obv_trend: string;
  delivery_trend: string;
  factors: string[];
}

export interface DeliverySparklinePoint {
  date: string;
  deliv_pct: number;
}

export interface DeliveryInfo {
  status?: string;
  reason?: string | null;
  data_through?: string | null;
  today_pct: number | null;
  avg_5d: number | null;
  avg_20d: number | null;
  shock: boolean;
  sparkline: DeliverySparklinePoint[];
  institutional: InstitutionalScore;
  verdict?: ContextVerdictInfo;
}

export type MarketParticipationObservation =
  | "POTENTIAL_ACCUMULATION"
  | "ACCUMULATION_CONFIRMED"
  | "DISTRIBUTION_WARNING"
  | "RALLY_WITHOUT_PARTICIPATION"
  | "SPECULATIVE_CHURN"
  | "NEUTRAL"
  | "UNAVAILABLE";

export interface MarketParticipation {
  settlement?: { series: string | null; regime: string; data_as_of: string | null; baseline_comparable: boolean; percentage_signal_applicable: boolean; note: string } | null;
  symbol: string;
  status: string;
  reason: string | null;
  data_as_of: string | null;
  price_data_as_of: string | null;
  price: { change_20d_pct: number | null; trend: string };
  delivery: {
    today_pct: number | null;
    avg_5d_pct: number | null;
    avg_20d_pct: number | null;
    five_vs_20d: number | null;
    regular_delivery_observations?: number;
    official_prior_delivery_observations?: number;
    session_delivery_quantity_source?: "NSE" | "ESTIMATED" | null;
    weighted_delivery_5?: number | null;
    weighted_delivery_15?: number | null;
    weighted_delivery_20?: number | null;
    delivery_pct_ratio?: number | null;
    regular_quantity_ratio?: number | null;
    regular_volume_ratio?: number | null;
    trend: string;
  };
  volume: {
    today: number | null; avg_20d: number | null; vs_own_20d: number | null; label: string; day_change_pct: number | null;
    dry_up: { consecutive_days: number; is_active: boolean; threshold_ratio: number };
  };
  liquidity: { today_turnover: number | null; avg_turnover_20d: number | null };
  obv: { status: string; trend: string; divergence: string; description: string; trend_divergence: string; price_change_20d_pct: number | null };
  signal: { divergence: string; observation: MarketParticipationObservation; note: string };
  agreement: { aligned: number; total: number };
  confidence: { level: "STRONG" | "MODERATE" | "WATCH" | "INSUFFICIENT"; aligned: number; total: number };
  staircase: DeliveryStaircase;
  dry_up: { consecutive_days: number; is_active: boolean; threshold_ratio: number };
  participation_note: string;
  sparkline: DeliverySparklinePoint[];
  index_context: {
    market: IndexParticipationSnapshot;
    sector: IndexParticipationSnapshot;
  };
}

export interface SeasonalityMonth {
  month: number;
  avg_return: number;
  median_return: number;
  win_rate: number;
  years: number;
  worst_return?: number | null;
  best_return?: number | null;
  month_name: string;
  status?: string;
  sample_tier?: "INSUFFICIENT" | "PROVISIONAL" | "ESTABLISHED";
}

export type Signal = "STRONG_BUY" | "BUY" | "HOLD" | "SELL" | "STRONG_SELL";
export type ConfidenceBand = "VERY_HIGH" | "HIGH" | "MODERATE" | "LOW" | "VERY_LOW";
export type SignalType = "TRIGGER" | "SETUP_READY" | "NO_SETUP" | "NONE";

export interface TradeSetup {
  type: string;
  fit: "BEST_FIT" | "GOOD_FIT" | "MODERATE_FIT" | "NOT_SUITABLE" | "REJECTED";
  fit_score: number;
  entry: number | null;
  stop: number | null;
  target: number | null;
  rr: number | null;
  direction: "BUY" | "SELL" | "NEUTRAL" | null;
  rules_passed: string[];
  rules_failed: string[];
  signal_type: string;
}

export interface TradeSetups {
  swing: TradeSetup;
  positional: TradeSetup;
  reversal: TradeSetup;
  intraday: TradeSetup;
  best_fit: string;
  fo_available: boolean;
}

export interface StructureInfo {
  structure: string;
  bias: "BULLISH" | "BEARISH" | "NEUTRAL";
  confidence: number;
  freshness: number;
  latest_sh: number | null;
  latest_sl: number | null;
}

export interface RelativeStrength {
  rs_ratio: number | null;
  rs_grade: "STRONG" | "MODERATE" | "WEAK" | "LAGGARD" | "UNKNOWN";
  stock_return: number;
  nifty_return: number;
  outperformance: number;
}

export interface SectorRs {
  sector: string;
  sector_return: number;
  stock_return: number;
  alpha: number;
  grade: "LEADER" | "OUTPERFORMER" | "INLINE" | "LAGGARD" | "UNKNOWN";
}

export interface MarketRegime {
  trend: "BULLISH" | "BEARISH" | "NEUTRAL" | "UNKNOWN";
  nifty_above_ema: boolean | null;
  nifty_return_20d: number | null;
}

export interface Indicators {
  rsi: number | null;
  adx: number | null;
  di_plus?: number | null;
  di_minus?: number | null;
}

export interface WeeklyAnalysis {
  detail: string;
  aligned: boolean;
  weekly_trend: "BULLISH" | "BEARISH" | string;
  monthly_trend: "BULLISH" | "BEARISH" | string;
}

export interface TrendEfficiency {
  grade: "VERY_HIGH" | "HIGH" | "MODERATE" | "LOW" | "VERY_LOW" | string;
  period: number;
  direction: "UP" | "DOWN" | "SIDEWAYS" | string;
  efficiency: number;
  description: string;
}

export interface VolatilityRegime {
  regime: "LOW" | "NORMAL" | "HIGH" | "EXTREME" | string;
  vol_long: number;
  vol_ratio: number;
  vol_short: number;
  suggestion: string;
}

export interface ActionLevelBand {
  res: number | null;
  sup: number | null;
  sup_atlow: boolean;
  res_athigh: boolean;
}

export interface ActionLevels {
  price: number;
  daily: ActionLevelBand;
  weekly: ActionLevelBand;
}

// Separate from Verdict.action_levels (which lives inside the cached
// Smart Engine verdict) since these depend on a different, F&O-eligible-
// only data source (india.fo_candles) — kept out of the cached verdict
// object so that object stays a pure reflection of the Smart Engine's
// own analysis.
export interface IntradayActionLevels {
  h1: ActionLevelBand | null;
  m15: ActionLevelBand | null;
}

export interface Verdict {
  symbol: string | null;
  price: number | null;
  signal: Signal;
  signal_type: SignalType;
  score: number;
  max_score: number;
  confidence: number;
  confidence_band: ConfidenceBand;
  reasoning: string[];
  green_flags: string[];
  red_flags: string[];
  structure: StructureInfo;
  relative_strength: RelativeStrength;
  sector_rs: SectorRs;
  market_regime: MarketRegime;
  indicators: Indicators;
  trade_setups?: TradeSetups;
  action_levels?: ActionLevels;
  trend_efficiency?: TrendEfficiency;
  volatility_regime?: VolatilityRegime;
  institutional?: InstitutionalScore;
  weekly_analysis?: WeeklyAnalysis;
  [key: string]: unknown; // full_analysis() has many more analyzer fields
}

// Legacy dual-timeframe EMA/OBV/ADX system — a "second opinion" ported
// from the old dashboard's _build_verdict(), separate from the Smart
// Engine's own Verdict above. Deliberately uses its own vocabulary
// (BULLISH/CAUTIOUSLY BULLISH/NEUTRAL/CAUTIOUSLY BEARISH/BEARISH) rather
// than reusing Signal, since it's a genuinely different scoring system.
export type LegacyVerdictLabel = "BULLISH" | "CAUTIOUSLY BULLISH" | "NEUTRAL" | "CAUTIOUSLY BEARISH" | "BEARISH";

export interface LegacyVerdictSide {
  label: "Daily" | "Weekly";
  verdict: LegacyVerdictLabel;
  score: number;
  factors: Record<string, "pass" | "fail" | "neutral">;
  adx14: number | null;
  adx10: number | null;
  adx14_conf: string;
  adx10_conf: string;
  rsi: number | null;
}

export interface LegacyVerdictCombined {
  label: string;
  detail: string;
}

export interface LegacyVerdict {
  daily: LegacyVerdictSide | null;
  weekly: LegacyVerdictSide | null;
  combined: LegacyVerdictCombined;
}

export interface VerdictError {
  error: string;
}

export function isVerdictError(v: Verdict | VerdictError): v is VerdictError {
  return "error" in v;
}

export interface CachedVerdict {
  symbol: string;
  as_of_date: string;
  computed_at: string;
  engine_version: string;
  signal: Signal;
  signal_type: SignalType;
  score: number;
  max_score: number;
  confidence: number;
  confidence_band: ConfidenceBand;
  full_result: Verdict;
}

export interface StockProfileOverview {
  symbol: string;
  name: string | null;
  price: PriceInfo;
  volume: VolumeInfo;
  sector: SectorInfo;
  fundamentals: FundamentalsInfo;
  has_intraday: boolean;
  oi_summary: OiSummary;
  intraday_action_levels: IntradayActionLevels;
  hourly_trend: TrendInfo | null;
  weekly_sma_trend: TrendInfo | null;
  trend: TrendInfo;
  delivery: DeliveryInfo;
  seasonality: SeasonalityMonth[];
  verdict: Verdict | VerdictError;
  legacy_verdict: LegacyVerdict;
}

export type ChartTimeframe = "1d" | "1w" | "1m" | "15m" | "1h";

export interface ChartBar {
  // string ("yyyy-mm-dd") for 1d/1w/1m bars, number (UTC seconds) for
  // 15m/1h — lightweight-charts requires a numeric UTCTimestamp for
  // sub-daily granularity, not an arbitrary ISO datetime string.
  date: string | number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number | null;
  deliv_pct: number | null;
  rsi: number | null;
  ema_9: number | null;
  ema_20: number | null;
  ema_50: number | null;
  ema_200: number | null;
  vwap: number | null;
  bb_upper: number | null;
  bb_mid: number | null;
  bb_lower: number | null;
}

export interface StockProfileChart {
  symbol: string;
  timeframe: ChartTimeframe;
  series: ChartBar[];
}

// type added for index-scope search (2026-08-22) -- "stock" is the
// default/only value every existing caller (Stock Profile) ever sees,
// so nothing there needs updating.
export interface SymbolSearchResult {
  symbol: string;
  name: string;
  type: "stock" | "index";
}

// ---------------------------------------------------------------------------
// Seasonality tab
// ---------------------------------------------------------------------------

export type SeasonalBias = "BULLISH" | "BEARISH" | "NEUTRAL";

export interface SeasonalityCurrentMonth {
  month: number;
  month_name: string;
  bias: SeasonalBias;
  avg_return: number | null;
  win_rate: number | null;
  years: number;
  confidence_score: number;
  confidence_label: "Strong" | "Moderate" | "Weak" | "Very Weak";
  volatility_std: number | null;
  volatility_min: number | null;
  volatility_max: number | null;
}

export interface SeasonalVerdict {
  label: string;
  detail: string;
  seasonal_bias: SeasonalBias;
  weekly_trend: SeasonalBias;
  window_3m_months: string;
  window_3m_avg_return: number | null;
}

export interface MonthProgress {
  days_elapsed: number;
  days_total: number;
  days_left: number;
  progress_pct: number;
  actual_return_pct: number | null;
  expected_return_pct: number | null;
  ahead_of_pace: boolean | null;
}

export interface YearByYearPoint {
  year: number;
  ret_pct: number;
}

export interface YearByYear {
  month: number;
  month_name: string;
  years: YearByYearPoint[];
  positive_years: number;
  negative_years: number;
  recent_streak: number;
  max: number;
  min: number;
}

export type SeasonalEdge = "GENUINE" | "MARGINAL" | "NONE";

export interface NiftyRelativeMonth {
  month: number;
  month_name: string;
  stock_avg: number;
  nifty_avg: number;
  alpha: number;
  edge: SeasonalEdge;
  overlap_years: number;
}

export interface NiftyRelative {
  available: boolean;
  months: NiftyRelativeMonth[];
  genuine_count: number;
  marginal_count: number;
  avg_alpha: number | null;
}

export interface SeasonalitySummary {
  headline: string;
  sentence: string;
  tone: "up" | "down" | "neutral";
}

export interface SeasonalityDetail {
  symbol: string;
  progress_as_of?: string | null;
  /** Last completed calendar day included in every historical statistic. */
  history_through: string | null;
  months: SeasonalityMonth[];
  summary: SeasonalitySummary;
  current_month: SeasonalityCurrentMonth;
  verdict: SeasonalVerdict;
  month_progress: MonthProgress;
  best_months: SeasonalityMonth[];
  worst_months: SeasonalityMonth[];
  year_by_year: YearByYear | null;
  nifty_relative: NiftyRelative;
}

// ---------------------------------------------------------------------------
// Delivery + Volume tab
// ---------------------------------------------------------------------------

export interface RatioLabel {
  ratio: number | null;
  label: string;
}

export interface WeeklyDeliveryLabel {
  deliv_pct: number | null;
  label: string;
}

export interface DryUpInfo {
  consecutive_days: number;
  is_active: boolean;
}

export interface TrendLabel {
  trend: string;
  label: string;
}

export interface DeliveryStaircase {
  active: boolean;
  days: number;
  net_rise: number | null;
  price_change_pct: number | null;
  read: string | null;
}

export interface DeliveryVolumeKpiRow {
  today_deliv: number | null;
  avg_21d_deliv: number | null;
  delivery_shock: RatioLabel;
  weekly_deliv_pct: WeeklyDeliveryLabel;
  dry_up: DryUpInfo;
  delivery_trend_5v15: TrendLabel;
  delivery_staircase: DeliveryStaircase;
  volume_vs_21d_avg: RatioLabel;
}

export interface DeliverySummary {
  headline: string;
  sentence: string;
  obv_divergence: "NONE" | "BULLISH" | "BEARISH";
  breakout_verdict: string | null;
}

export interface AccumulationDistributionDay {
  date: string;
  price_change: number;
  deliv_pct: number;
  vol_ratio: number;
  deliv_vol_lakhs: number | null;
  signal: "Accumulation" | "Distribution" | "Weak Up" | "Weak Down" | "Neutral";
}

export interface ObvInterpretation {
  divergence: "NONE" | "BULLISH" | "BEARISH";
  description: string;
}

export interface ObvSummaryResponse extends ObvInterpretation {
  current_obv: number | null;
  pct_change: number | null;
  lookback_label: string;
}

export type ObvTimeframe = "daily" | "weekly" | "monthly";

export interface VolumeProfileBin {
  price_low: number;
  price_high: number;
  price_mid: number;
  total_volume: number;
  delivery_volume: number | null;
  is_poc: boolean;
  is_current_zone: boolean;
}

export interface VolumeProfileLevel {
  price: number;
  volume: number;
  is_poc: boolean;
  delivery_backed: boolean;
}

export interface VolumeProfile {
  bins: VolumeProfileBin[];
  support_resistance: {
    resistance: VolumeProfileLevel[];
    current: VolumeProfileLevel | null;
    support: VolumeProfileLevel[];
  };
}

export interface DeliveryHistoryDailyPoint {
  date: string;
  deliv_pct: number;
  close: number;
}

export interface DeliveryHistoryWeeklyPoint {
  week_end: string;
  deliv_pct: number | null;
}

export interface DeliveryHistoryMonthlyPoint {
  month: string;
  deliv_pct: number | null;
}

export interface BestDayThisMonth {
  date: string;
  deliv_pct: number;
}

export interface DeliveryPctHistory {
  daily_60d: DeliveryHistoryDailyPoint[];
  weekly_12w: DeliveryHistoryWeeklyPoint[];
  monthly_12m: DeliveryHistoryMonthlyPoint[];
  best_day_this_month: BestDayThisMonth | null;
}

export interface VolumeActivityDay {
  date: string;
  close: number;
  volume: number;
  classification: "spike" | "dry" | "normal";
}

export interface DeliveryVolumeResponse {
  symbol: string;
  kpi_row: DeliveryVolumeKpiRow;
  summary: DeliverySummary;
  accumulation_distribution: AccumulationDistributionDay[];
  volume_profile: VolumeProfile;
  delivery_pct_history: DeliveryPctHistory;
  volume_activity_21d: VolumeActivityDay[];
}

// ---------------------------------------------------------------------------
// Breakout-Retracement-Accumulation Detector
// ---------------------------------------------------------------------------

export type BreakoutTimeframe = "daily" | "weekly";

export interface BreakoutPhaseStats {
  avg_deliv: number | null;
  avg_dv: number | null;
  up_days: number;
  total: number;
  label: "Accumulation" | "Distribution/Weak" | "Neutral" | "—" | "Not applicable / Pending";
}

export interface BreakoutRetracementResponse {
  timeframe: BreakoutTimeframe;
  breakout: {
    start_date: string;
    gain_pct: number;
    start_price: number;
    peak_price: number;
  };
  retracement_pct: number;
  avg_deliv_base: number | null;
  phases: {
    pre_10d: BreakoutPhaseStats;
    pre_15d: BreakoutPhaseStats;
    pre_20d: BreakoutPhaseStats;
    breakout: BreakoutPhaseStats;
    retracement: BreakoutPhaseStats;
  };
  verdict: { label: string; detail: string };
  chart_series: {
    date: string;
    open: number;
    high: number;
    low: number;
    close: number;
    deliv_pct: number;
    phase: "pre_breakout" | "breakout" | "retracement";
  }[];
}

// ---------------------------------------------------------------------------
// Candle snapshot + historical similarity search
// ---------------------------------------------------------------------------

export interface OhlcBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
}

export interface SnapshotOutcome {
  return_5d: number | null;
  return_10d: number | null;
  return_20d: number | null;
  max_gain_10d: number | null;
  max_drawdown_10d: number | null;
  breakout_10d: boolean;
}

export interface SingleDaySnapshot {
  target: OhlcBar & {
    delivery_pct: number | null;
    shock_ratio: number | null;
    delivery_percentile: number | null;
    volume_ratio: number | null;
  };
  match: OhlcBar;
  outcome: SnapshotOutcome;
  distance: number;
}

export interface MultiDayWindowSnapshot {
  target: { bars: OhlcBar[]; avg_deliv_pct: number | null };
  match: { bars: OhlcBar[]; end_date: string };
  outcome: SnapshotOutcome;
  distance: number;
}

export interface CandleSnapshotsResponse {
  symbol: string;
  single_day: SingleDaySnapshot[];
  multi_day_window: MultiDayWindowSnapshot[];
}

// Raw (unpadded) date range for one side of a chart comparison.
// PriceChart pads by trading days itself once it has its own loaded
// bars to index into.
export interface ChartJumpRange {
  from: string;
  to: string;
}

// Both sides of a candle-snapshot comparison — the recent occurrence
// and its historical match. Shown as two independently-zoomed chart
// panes rather than one shared timeline, since the two ranges can be
// years apart.
export interface ChartJumpTarget {
  target: ChartJumpRange;
  match: ChartJumpRange;
}

// ---------------------------------------------------------------------------
// F&O Data tab (EOD-only, ~216 F&O-eligible symbols)
// ---------------------------------------------------------------------------

export type FoBuildupSignal = "LONG_BUILDUP" | "SHORT_BUILDUP" | "SHORT_COVERING" | "LONG_UNWINDING" | "NEUTRAL" | "MIXED" | "NO_MATERIAL_CHANGE";

export interface FoFuturesExpiry {
  expiry: string;
  close: number | null;
  oi: number | null;
  chg_oi: number | null;
  volume: number | null;
}

export interface FoFuturesBuildup {
  available: boolean;
  as_of?: string;
  previous_session?: string;
  expiry?: string;
  reason?: string;
  signal?: FoBuildupSignal;
  interpretation?: string;
  price_change_pct?: number;
  oi_change_pct?: number;
  oi?: number;
  volume?: number | null;
  expiries?: FoFuturesExpiry[];
}

export type FoPcrSignal = "OVERSOLD_BULLISH" | "OVERBOUGHT_BEARISH" | "NEUTRAL";

export interface FoOptionStrike {
  strike: number;
  oi: number;
}

export interface FoOptionsSnapshot {
  available: boolean;
  expiry?: string;
  spot?: number | null;
  pcr?: number | null;
  pcr_signal?: FoPcrSignal | null;
  as_of?: string;
  snapshot_id?: string;
  calculation_version?: string;
  coverage?: string;
  max_pain_scope?: string;
  max_pain_reason?: string | null;
  max_pain?: number | null;
  drift_to_max_pain_pct?: number | null;
  resistance_strike?: number | null;
  support_strike?: number | null;
  top_ce?: FoOptionStrike[];
  top_pe?: FoOptionStrike[];
  oi_by_strike?: { ce: FoOptionStrike[]; pe: FoOptionStrike[] };
}

export type FoRolloverSignal = "STRONG" | "NORMAL" | "WEAK" | "VERY_WEAK";

export interface FoRollover {
  available: boolean;
  rollover_pct?: number;
  signal?: FoRolloverSignal;
  current_expiry?: string;
  current_oi?: number;
  next_expiry?: string;
  next_oi?: number;
}

export interface FoSummary {
  headline: string;
  sentence: string;
  tone: "up" | "down" | "neutral";
}

export interface FoSnapshot {
  available: boolean;
  symbol: string;
  summary?: FoSummary;
  futures_buildup?: FoFuturesBuildup;
  options?: FoOptionsSnapshot;
  rollover?: FoRollover;
}

export interface FoOiPricePoint {
  date: string;
  total_oi: number | null;
  close: number | null;
}

export interface FoOiPriceHistory {
  available: boolean;
  series: FoOiPricePoint[];
}

export interface FoPcrPoint {
  date: string;
  pcr: number;
}

export interface FoPcrHistory {
  available: boolean;
  series: FoPcrPoint[];
}

export interface FoOiBuildupPoint {
  date: string;
  close: number;
  oi: number;
  price_chg_pct: number;
  oi_chg_pct: number;
  signal: FoBuildupSignal;
}

export interface FoOiBuildupHistory {
  available: boolean;
  series: FoOiBuildupPoint[];
}

export interface FoStrikeRow {
  strike: number;
  ce_oi: number;
  ce_chg_oi: number;
  pe_oi: number;
  pe_chg_oi: number;
}

export interface FoStrikeAddition {
  strike: number;
  chg_oi: number;
  oi: number;
}

export interface FoStrikeOiChange {
  available: boolean;
  expiry?: string;
  strikes?: FoStrikeRow[];
  top_ce_additions?: FoStrikeAddition[];
  top_pe_additions?: FoStrikeAddition[];
}

// ---------------------------------------------------------------------------
// Corp Action tab
// ---------------------------------------------------------------------------

export interface DividendItem {
  date: string;
  amount: number;
}

export interface SplitItem {
  date: string;
  ratio: number;
}

export interface DividendsSplits {
  dividends: DividendItem[];
  splits: SplitItem[];
}

export interface PeerRow {
  symbol: string;
  close: number | null;
  avg_volume_20d: number;
  return_1m: number | null;
  return_3m: number | null;
  return_1y: number | null;
}

export interface PeersResponse {
  data_as_of?: string | null;
  sector: string | null;
  industry: string | null;
  peers: PeerRow[];
}

// Price reaction ("impact analysis") — observed before/after close moves
// around the item's date, never a sentiment/keyword/LLM classification.
// after_1d_pct/after_5d_pct are null when there isn't enough trailing
// price history yet (a "pending" item, not a data error).
export interface PriceReaction {
  before_close: number | null;
  after_1d_pct: number | null;
  after_5d_pct: number | null;
}

export interface NseAnnouncementItem extends PriceReaction {
  source: "NSE";
  date: string;
  datetime: string;
  category: string | null;
  summary: string;
  link: string | null;
}

export interface MediaAnnouncementItem extends PriceReaction {
  source: "MEDIA";
  date: string;
  datetime: string;
  headline: string;
  publisher: string | null;
  link: string;
}

export type AnnouncementItem = NseAnnouncementItem | MediaAnnouncementItem;

export interface AnnouncementsFeedResponse {
  available: boolean;
  items: AnnouncementItem[];
}

export interface IndustryNewsItem {
  source: "MEDIA";
  date: string;
  datetime: string;
  headline: string;
  publisher: string | null;
  link: string;
  about_symbol: string;
}

export interface IndustryNewsResponse {
  available: boolean;
  industry: string | null;
  items: IndustryNewsItem[];
}
