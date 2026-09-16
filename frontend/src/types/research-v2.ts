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
    expiries: Array<{ expiry: string; open_interest: number }>;
    reason: string | null;
  };
}

export interface CanonicalResearchReport {
  schema_version: string;
  report_id: string;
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
    velocity: { status: SnapshotStatus; timeframes: VelocityTimeframe[] };
    market_structure: { status: SnapshotStatus; timeframes: StructureTimeframe[] };
    support_resistance: SupportResistanceReport;
    delivery_volume: DeliveryVolumeReport;
    fno_context: FnoContextReport | null;
    seasonality: SeasonalityReport | null;
    volatility_risk: { status: SnapshotStatus; timeframes: VolatilityTimeframe[] };
  };
  trade_setup: { state: "LOCKED"; reason: string; trade_authorization: false };
  quality_flags: string[];
  trade_authorization: false;
}

export interface ResearchTimeframeAcquisition {
  timeframe: ResearchTimeframe;
  attempts: Array<{ provider: string; role: string; status: DataStatus; reason: string }>;
}

export interface ResearchTimeframeChart {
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

export interface SymbolResearchResponse {
  report: CanonicalResearchReport;
  supplemental: {
    company: SupplementalCompanyFacts;
    sources: SupplementalSourceStatus[];
  };
  acquisitions: ResearchTimeframeAcquisition[];
  charts: ResearchTimeframeChart[];
  confirmed_candle_analysis_only: true;
  live_quote_included: false;
}
