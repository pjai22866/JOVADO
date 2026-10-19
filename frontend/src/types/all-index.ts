export type DeliveryState = "high" | "mid" | "low" | "-";
export type ObvTrend = "Rising" | "Falling" | "-";
export type Divergence = "NONE" | "BULLISH" | "BEARISH";

export interface IndexConstituentRow {
  symbol: string;
  ltp: number;
  chg_pct: number | null;
  sector: string | null;
  industry: string | null;
  rsi: number | null;
  sma50_pct: number | null;
  high_52w: number | null;
  low_52w: number | null;
  deliv_pct: number | null;
  deliv_avg_20d: number | null;
  deliv_state: DeliveryState;
  obv_trend: ObvTrend;
  divergence: Divergence;
  seasonality_return: number | null;
  seasonality_win_rate: number | null;
  seasonality_years: number;
}

/** One stored daily breadth record, shared by Index, Stock Research and GCD. */
export interface IndexParticipationSnapshot {
  index_name: string;
  status: "COMPLETE" | "PARTIAL" | "UNAVAILABLE";
  data_as_of: string | null;
  source_price_date: string | null;
  constituent_count: number;
  coverage: Record<"price" | "delivery" | "obv" | "volume" | "seasonality", { covered: number; total: number }>;
  breadth: Record<"delivery_rising" | "obv_rising" | "volume_expansion" | "seasonality_positive", { count: number; covered: number; pct: number | null }>;
  reason: string | null;
}

export interface IndexConstituentsResponse {
  index_name: string;
  category: string | null;
  ticker: string | null;
  constituent_count: number;
  stocks: IndexConstituentRow[];
  participation?: IndexParticipationSnapshot;
}

export type GfsBandStage =
  | "PULLBACK_FORMING"
  | "FORTY_ZONE_BASE"
  | "DIRECT_BOUNCE"
  | "PULLBACK_COMPLETED"
  | "RALLY_FORMING"
  | "SIXTY_ZONE_BASE"
  | "DIRECT_REJECTION"
  | "RALLY_COMPLETED"
  | "NO_SEQUENCE"
  | "INSUFFICIENT_DATA";

export interface GfsBandRead {
  timeframe: "1m" | "1w" | "1d" | "1h" | "15m";
  side: "BULLISH" | "BEARISH" | "NEUTRAL";
  stage: GfsBandStage;
  pattern: string;
  rsi: number | null;
  rsi_low: number | null;
  price: number | null;
  ema20: number | null;
  ema50: number | null;
  ma_context: string;
  trigger_level: number | null;
  invalidation_level: number | null;
  support_respected: boolean;
  green_response: boolean;
  bullish_divergence: boolean;
  reason: string;
  as_of: string | null;
}

export interface IndexGfsCandidate {
  symbol: string;
  status: "READY_BULLISH" | "WATCHING_BULLISH" | "READY_BEARISH" | "WATCHING_BEARISH" | "DATA_PENDING";
  reason: string;
  monthly: GfsBandRead;
  weekly: GfsBandRead;
  daily: GfsBandRead;
}

export interface IndexGfsCandidatesResponse {
  index_name: string;
  category: string | null;
  template: "POSITIONAL_M_W_D";
  source: string;
  as_of: string | null;
  universe_count: number;
  analysed_count: number;
  unavailable_count: number;
  data_pending_count: number;
  candidates: IndexGfsCandidate[];
}

export interface IndexGfsMembership {
  index_name: string;
  category: string | null;
}

export interface AllIndexGfsCandidate extends IndexGfsCandidate {
  index_memberships: IndexGfsMembership[];
}

export interface AllIndexGfsRadarResponse {
  template: "POSITIONAL_M_W_D";
  source: string;
  as_of: string | null;
  index_count: number;
  universe_count: number;
  analysed_count: number;
  unavailable_count: number;
  data_pending_count: number;
  candidates: AllIndexGfsCandidate[];
}

export interface TrendSupportRead {
  timeframe: "1m" | "1w" | "1d" | "1h";
  state: string;
  rsi: number | null;
  ema20: number | null;
  ema50: number | null;
  reason: string;
  as_of: string | null;
}

export interface TrendPullbackLeg {
  label: string;
  state: string;
  entry: number | null;
  invalidation: number | null;
  reason: string;
}

export interface IndexTrendPullbackResponse {
  index_name: string;
  symbol: string;
  template: "TREND_PULLBACK_60_TO_40";
  trend: { monthly: TrendSupportRead; weekly: TrendSupportRead; daily: TrendSupportRead; hourly: TrendSupportRead };
  legs: TrendPullbackLeg[];
}

export interface SectorRadarLeader {
  symbol: string;
  chg_pct: number | null;
  obv_trend: ObvTrend;
  delivery_state: DeliveryState;
}

export interface SectorRadarParticipation {
  label: string;
  detail: string;
  above_sma50_count: number;
  above_sma50_pct: number | null;
  positive_count: number;
}

export interface SectorRadarFlowEvidence {
  label: string;
  detail: string;
  obv_rising_count: number;
  high_delivery_count: number;
  bullish_divergence_count: number;
}

export interface SectorRadarRow {
  index_name: string;
  value: number | null;
  change_pct: number | null;
  relative_move_pct: number | null;
  relative_move_label: string;
  constituent_count: number;
  coverage_count: number;
  participation: SectorRadarParticipation;
  flow_evidence: SectorRadarFlowEvidence;
  rotation_state: string;
  rotation_detail: string;
  leaders: SectorRadarLeader[];
}

export interface SectorRotationRadarResponse {
  as_of: string;
  benchmark: { index_name: string; change_pct: number | null };
  sectors: SectorRadarRow[];
}

export interface SectorRelativeStrengthRow {
  index_name: string;
  days: number;
  sector_return_pct: number;
  nifty_return_pct: number;
  outperformance_pct: number;
  outperform_days: number;
  outperform_streak_days: number;
}

export interface SectorRelativeStrengthResponse {
  window_days: number;
  source: string;
  sectors: SectorRelativeStrengthRow[];
}

export type IndexPerformanceCategory = "Broad" | "Sector" | "Thematic" | "Strategy";

export interface IndexRelativeStrengthRow {
  index_name: string;
  category: IndexPerformanceCategory;
  days: number;
  index_return_pct: number | null;
  nifty_return_pct: number | null;
  outperformance_pct: number | null;
  outperform_days: number;
  outperform_streak_days: number;
  history_status: "available" | "unavailable";
}

export interface IndexRelativeStrengthResponse {
  window_days: number;
  source: string;
  indices: IndexRelativeStrengthRow[];
}

export interface MarketRefreshStatus {
  available: boolean;
  message?: string;
  run_id?: string;
  market_date?: string;
  status?: "RUNNING" | "COMPLETED" | "COMPLETED_WITH_STALE_SOURCE" | "FAILED";
  started_at?: string;
  completed_at?: string | null;
  sync_ok?: boolean | null;
  error?: string | null;
}

export interface MarketReportSectorRow {
  index_name: string;
  outperformance_pct: number;
  sector_return_pct?: number;
  nifty_return_pct?: number;
  outperform_days?: number;
  outperform_streak_days?: number;
}

export interface MarketReportWindow {
  days: number;
  available: boolean;
  source: string | null;
  leaders: MarketReportSectorRow[];
  laggards: MarketReportSectorRow[];
  unavailable_count: number;
  issue: string | null;
}

export interface MarketReport {
  report_id: string;
  report_kind: "DAILY" | "WEEKLY";
  market_date: string;
  generated_at: string;
  status: "COMPLETED" | "PARTIAL" | "UNAVAILABLE";
  source_refresh_run_id: string | null;
  issue: string | null;
  basis: { primary_window_days: number; description: string };
  primary_leaders: MarketReportSectorRow[];
  primary_laggards: MarketReportSectorRow[];
  windows: MarketReportWindow[];
}

export interface MarketReportResponse {
  available: boolean;
  message?: string;
  report?: MarketReport;
}

export interface SectorStockActionRow {
  side: "BULLISH" | "BEARISH";
  sector: string;
  sector_outperformance_pct: number;
  symbol: string;
  stock_return_pct: number;
  vs_nifty_pct: number;
  vs_sector_pct: number;
  nifty_outperform_streak_days: number;
  sector_outperform_streak_days: number;
  rsi: number | null;
  obv_trend: "Rising" | "Falling" | "-";
  delivery_state: DeliveryState;
  divergence: Divergence;
  gfs_status: IndexGfsCandidate["status"] | null;
  gfs_reason: string | null;
  next_review: string;
}

export interface SectorStockActionDeskResponse {
  days: number;
  source: string;
  bullish_sector_count: number;
  bearish_sector_count: number;
  unavailable_sectors: string[];
  rows: SectorStockActionRow[];
}

export interface IndexStockRelativeStrengthRow {
  symbol: string;
  days: number;
  stock_return_pct: number;
  sector_return_pct: number;
  nifty_return_pct: number;
  vs_sector_pct: number;
  vs_nifty_pct: number;
  beat_sector_days: number;
  beat_nifty_days: number;
  sector_outperform_streak_days: number;
  nifty_outperform_streak_days: number;
}

export interface IndexStockRelativeStrengthResponse {
  index_name: string;
  window_days: number;
  source: string;
  stocks: IndexStockRelativeStrengthRow[];
}

export interface OfficialIndexConstituent {
  symbol: string;
  company_name: string | null;
  industry: string | null;
}

export interface IndexMembershipAudit {
  index_name: string;
  source_status: "available" | "unavailable";
  source_url: string;
  fetched_at: string;
  official_count: number | null;
  local_count: number;
  coverage_count: number | null;
  missing_from_local: string[];
  local_not_in_official: string[];
  official_constituents: OfficialIndexConstituent[];
}

export interface IndexMembershipSyncResult {
  synced: true;
  index_name: string;
  official_count: number;
}

export interface SectorMembershipAuditResponse {
  checked_at: string;
  total_sectors: number;
  official_sources_available: number;
  fully_matched: number;
  audits: IndexMembershipAudit[];
}

export interface OfficialNseDeal {
  symbol: string;
  trade_date: string | null;
  deal_type: string;
  side: string;
  client_name: string | null;
  quantity: number | null;
  price: number | null;
  sector: string | null;
}

export interface IndexOfficialDealsResponse {
  index_name: string;
  source_status: "available" | "unavailable";
  source_url: string;
  fetched_at: string;
  deals: OfficialNseDeal[];
}

// Candle SIZE, not a date window -- redesigned 2026-08-21 to match
// PriceChart/TradingView's own convention (continuous, pannable/zoomable
// history per size) instead of the earlier "1d=today-only,
// 1w=last-7-days" model. See quicklook_chart.py for the depth-per-size
// table this maps to.
// "15m" replaced "5m" as the finest exposed size (2026-08-22) -- matches
// trend_analyzer.py's own _TIMEFRAMES 1:1, which the cross-timeframe S/R
// confluence overlay in QuickLookChart depends on.
export type QuicklookTimeframe = "15m" | "1h" | "1d" | "1w" | "1m";

export interface QuicklookBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  // Rendered by QuickLookChart's optional Volume histogram pane (stock
  // only, 2026-08-22) and reused by trend_analyzer.py's volume-
  // confirmation check off the same fetch layer. May be null for an
  // index (no meaningful volume of its own).
  volume?: number | null;
  // Stock responses only (indices don't get these -- see quicklook_chart.py).
  ema_9?: number | null;
  ema_20?: number | null;
  ema_50?: number | null;
  ema_200?: number | null;
  vwap?: number | null;
  bb_upper?: number | null;
  bb_mid?: number | null;
  bb_lower?: number | null;
}

// Shared response shape for both the index and stock quicklook-chart
// endpoints (backend/app/engines/research/quicklook_chart.py) -- never
// an exception for "no data", so a candle size with nothing available
// renders as an honest faded/disabled toggle state, not an error.
export interface QuicklookChartResponse {
  available: boolean;
  bars?: QuicklookBar[];
  source?: "upstox_live" | "prices";
  reason?: "not_connected" | "not_available";
}
