import type {
  AnnouncementsFeedResponse,
  BreakoutRetracementResponse,
  BreakoutTimeframe,
  CandleSnapshotsResponse,
  ChartTimeframe,
  DeliveryVolumeResponse,
  DividendsSplits,
  FoOiBuildupHistory,
  FoOiPriceHistory,
  FoPcrHistory,
  FoSnapshot,
  FoStrikeOiChange,
  IndustryNewsResponse,
  MarketParticipation,
  ObvSummaryResponse,
  ObvTimeframe,
  PeersResponse,
  SeasonalityDetail,
  StockProfileChart,
  StockProfileOverview,
  SymbolSearchResult,
} from "@/types/stock-profile";
import type { PatternAlertsResponse } from "@/types/pattern-alerts";
import type { StaircaseAlertsResponse } from "@/types/staircase-alerts";
import type { InsideBarResponse } from "@/types/inside-bar";
import type { DailyBreakoutResponse } from "@/types/daily-breakout";
import type { Ema20Response } from "@/types/twenty-ema";
import type { IpoResponse } from "@/types/ipo";
import type { ShootDemandResponse } from "@/types/shoot-demand";
import type { CupPatternResponse } from "@/types/cup-pattern";
import type { BigMoversResponse } from "@/types/big-movers";
import type { Consolidation21dResponse } from "@/types/consolidation-21d";
import type { VcpWeeklyResponse } from "@/types/vcp-weekly";
import type { VcpDailyResponse } from "@/types/vcp-daily";
import type { Ema20ChartinkResponse } from "@/types/ema20-chartink";
import type { TightClose3wResponse } from "@/types/tight-close-3w";
import type { PpcResponse } from "@/types/ppc";
import type { BullishSwingResponse } from "@/types/bullish-swing";
import type { RvbBreakoutResponse } from "@/types/rvb-breakout";
import type { TightBase3wResponse } from "@/types/tight-base-3w";
import type { SetupResponse } from "@/types/setup";
import type { ShortlistResponse } from "@/types/shortlist";
import type { CssResponse } from "@/types/css";
import type { IndStrongResponse } from "@/types/ind-strong";
import type { SrSwaveResponse } from "@/types/sr-swave";
import type { AllMatchesResponse } from "@/types/scan-hub-matches";
import type {
  IndexConstituentsResponse,
  AllIndexGfsRadarResponse,
  IndexGfsCandidatesResponse,
  IndexTrendPullbackResponse,
  IndexRelativeStrengthResponse,
  MarketRefreshStatus,
  MarketReportResponse,
  SectorStockActionDeskResponse,
  IndexOfficialDealsResponse,
  IndexMembershipAudit,
  IndexMembershipSyncResult,
  SectorMembershipAuditResponse,
  IndexStockRelativeStrengthResponse,
  QuicklookChartResponse,
  QuicklookTimeframe,
  SectorRotationRadarResponse,
  SectorRelativeStrengthResponse,
} from "@/types/all-index";
import type { TrendAnalysisResponse } from "@/types/trend-analyzer";
import type { ChartContext, ChartDrawing, DrawingData, DrawingToolType } from "@/types/chart-drawings";
import type {
  AdvancedChartIntelligenceReport,
  LiveCandlePulse,
  LiveChartQuote,
  ChartAnalysisReport,
  ChartIntelligenceConfig,
  FrozenAnalysisInput,
} from "@/types/chart-intelligence";
import type { SymbolMonitorResponse, SymbolResearchResponse } from "@/types/research-v2";
import type { MarketMapMode, MarketMapResponse } from "@/types/market-maps";
import type { GcdCycleRadar, GcdCycleReport } from "@/types/gcd";
import type { SeasonalityDirection, SeasonalityWorkspaceResponse } from "@/types/seasonality-workspace";
import type { DataHealthResponse, LatestCashDataResponse } from "@/types/data-health";

// Client calls stay same-origin through the Next bridge. This prevents an
// old browser tab from keeping a previous backend port after JOVADO restarts.
// Server-side callers may still use the internal API address directly.
const API_BASE_URL = typeof window === "undefined"
  ? process.env.API_INTERNAL_BASE_URL ?? "http://localhost:8021"
  : "/api/jovado";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

function formatApiDetail(value: unknown, fallback: string): string {
  if (typeof value === "string" && value.trim()) return value;
  if (value && typeof value === "object") {
    // FastAPI validation errors are arrays of objects; keep the useful message
    // instead of letting React render the unhelpful "[object Object]" string.
    if (Array.isArray(value)) {
      const messages = value
        .map((item) => (item && typeof item === "object" && "msg" in item ? String((item as { msg: unknown }).msg) : ""))
        .filter(Boolean);
      if (messages.length) return messages.join("; ");
    }
    try {
      return JSON.stringify(value);
    } catch {
      return fallback;
    }
  }
  return fallback;
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = formatApiDetail(body.detail, detail);
    } catch {
      // response body wasn't JSON — keep statusText
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

async function scannerWorkspaceFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/scan-workspace-proxy${path}`, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = formatApiDetail(body.detail, detail);
    } catch {
      // Preserve the status text when the proxy response isn't JSON.
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export type HeatState = "green" | "amber" | "red";

export interface IndexValue {
  index_name: string;
  category: string | null;
  ticker: string | null;
  ok: boolean;
  value: number | null;
  chg_pct: number | null;
  stale: boolean;
  as_of: string | null;
  advancing_pct: number | null;
  advancing_count: number | null;
  constituent_count: number | null;
  heat_dots: HeatState[] | null;
}

export function getStockProfileOverview(symbol: string): Promise<StockProfileOverview> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}`);
}

export function getMarketParticipation(symbol: string): Promise<MarketParticipation> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/market-participation`);
}

export function getStockProfileChart(
  symbol: string,
  timeframe: ChartTimeframe = "1d"
): Promise<StockProfileChart> {
  return apiFetch(
    `/api/research/stock-profile/${encodeURIComponent(symbol)}/chart?timeframe=${timeframe}`
  );
}

export function getChartDrawings(symbol: string, timeframe: string, chartContext: ChartContext): Promise<ChartDrawing[]> {
  return apiFetch(
    `/api/research/chart-drawings?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}&chart_context=${chartContext}`
  );
}

export function createChartDrawing(
  id: string,
  symbol: string,
  timeframe: string,
  chartContext: ChartContext,
  toolType: DrawingToolType,
  data: DrawingData
): Promise<ChartDrawing> {
  return apiFetch(`/api/research/chart-drawings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id, symbol, timeframe, chart_context: chartContext, tool_type: toolType, data }),
  });
}

export function updateChartDrawing(id: string, data: DrawingData): Promise<ChartDrawing> {
  return apiFetch(`/api/research/chart-drawings/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ data }),
  });
}

export function deleteChartDrawing(id: string): Promise<void> {
  return apiFetch(`/api/research/chart-drawings/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// scope defaults to "stock" -- every existing caller (Stock Profile)
// omits it entirely and gets today's stock-only behavior unchanged.
export function searchSymbols(
  prefix: string,
  scope: "stock" | "index" | "all" = "stock",
  signal?: AbortSignal
): Promise<{ results: SymbolSearchResult[] }> {
  if (!prefix.trim()) return Promise.resolve({ results: [] });
  return apiFetch(`/api/research/symbols?q=${encodeURIComponent(prefix)}&scope=${scope}`, { signal });
}

export function getChartIntelligenceConfig(): Promise<ChartIntelligenceConfig> {
  return apiFetch("/api/v1/chart-intelligence/config");
}

export function analyzeChartIntelligence(value: FrozenAnalysisInput): Promise<ChartAnalysisReport> {
  return apiFetch("/api/v1/chart-intelligence/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(value),
  });
}

export function analyzeLiveChartIntelligence(symbol: string): Promise<AdvancedChartIntelligenceReport> {
  return apiFetch("/api/v1/chart-intelligence/live", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol: symbol.trim().toUpperCase() }),
  });
}

export function getLiveChartQuote(symbol: string, full = false): Promise<LiveChartQuote> {
  return apiFetch(`/api/v1/chart-intelligence/quote${full ? "?full=true" : ""}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol: symbol.trim().toUpperCase() }),
  });
}

export interface CompanyDisclosures {
  symbol: string;
  status: string;
  source: string;
  retrieved_at: string;
  reason: string | null;
  history: Array<{ date: string; promoter_pct: number; filed_at: string | null; record_id: string }>;
}

export function getCompanyDisclosures(symbol: string): Promise<CompanyDisclosures> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/company-disclosures`);
}

export interface FinancialCoverage {
  status: string; as_of: string; note: string;
  streams: Record<string, { observed_periods: number; target_periods: number | null; latest_period: string | null; missing_periods: string[]; incomplete_metrics: Array<{period: string; metrics: string[]}>; status: string }>;
}
export interface FinancialSource {
  id: string; source: string; basis: string; currency: string; periods: number; earliest_period: string; latest_period: string; last_seen: string;
}
export function getFinancialSources(symbol: string): Promise<{symbol: string; sources: FinancialSource[]}> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/financial-sources`);
}
export interface CompanyFinancials {
  source_id?: string;
  provenance?: Array<{section: string; period: string; source_url: string; reported_on?: string | null; report_sha256: string | null; accounting_standard: string | null}>;
  history_coverage?: FinancialCoverage;
  storage?: string;
  symbol: string; status: string; source: string; retrieved_at: string; currency: string | null; basis: string; reason: string | null;
  statements: Record<string, { status: string; periods: string[]; period_metadata?: Record<string,{period_kind?:string;start_date?:string|null;eps_comparable?:boolean;withheld_metrics?:string[]}>; rows: Array<{ label: string; values: Array<number | null>; unit?: string }>; reason: string | null }>;
}

export function getCompanyFinancials(symbol: string, sourceId?: string): Promise<CompanyFinancials> {
  const query = sourceId ? `?source_id=${encodeURIComponent(sourceId)}` : "";
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/financial-statements${query}`);
}

export function getLiveChartCandle(
  symbol: string,
  timeframe: "M" | "W" | "D" | "1H" | "15m",
): Promise<LiveCandlePulse> {
  return apiFetch("/api/v1/chart-intelligence/live-candle", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol: symbol.trim().toUpperCase(), timeframe }),
  });
}

export function getIndices(): Promise<{ indices: IndexValue[] }> {
  return apiFetch(`/api/research/indices`);
}

export function getSectorRotationRadar(): Promise<SectorRotationRadarResponse> {
  return apiFetch(`/api/research/indices/sector-rotation`);
}

export function getSectorRelativeStrength(days: 5 | 10 | 20 | 60 | 120): Promise<SectorRelativeStrengthResponse> {
  return apiFetch(`/api/research/indices/sector-relative-strength?days=${days}`);
}

export function getIndexRelativeStrength(days: 5 | 10 | 20 | 60 | 120): Promise<IndexRelativeStrengthResponse> {
  return apiFetch(`/api/research/indices/index-relative-strength?days=${days}`);
}

export function getMarketRefreshStatus(): Promise<MarketRefreshStatus> {
  return apiFetch("/api/research/indices/market-refresh-status");
}

export function getDataHealth(): Promise<DataHealthResponse> {
  return apiFetch("/api/research/indices/data-health");
}

export function getLatestCashData(query = "", limit = 100): Promise<LatestCashDataResponse> {
  return apiFetch(`/api/research/indices/data-health/latest-cash?q=${encodeURIComponent(query)}&limit=${limit}`);
}

export function getMarketReport(kind: "daily" | "weekly"): Promise<MarketReportResponse> {
  return apiFetch(`/api/research/indices/market-reports/${kind}`);
}

export function getSectorStockActionDesk(days: 5 | 10 | 15 | 20): Promise<SectorStockActionDeskResponse> {
  return apiFetch(`/api/research/indices/sector-stock-action-desk?days=${days}`);
}

export function getIndexStockRelativeStrength(indexName: string, days: 5 | 10 | 20 | 60 | 120): Promise<IndexStockRelativeStrengthResponse> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/stock-relative-strength?days=${days}`);
}

export function getIndexMembershipAudit(indexName: string): Promise<IndexMembershipAudit> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/official-membership`);
}

export function syncIndexOfficialMembership(indexName: string): Promise<IndexMembershipSyncResult> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/official-membership/sync`, { method: "POST" });
}

export function getAllSectorMembershipAudits(): Promise<SectorMembershipAuditResponse> {
  return apiFetch("/api/research/indices/sector-official-membership-audit");
}

export interface UpstoxStatus {
  connected: boolean;
  email?: string | null;
  broker?: string | null;
  user_name?: string | null;
  expires_at?: string | null;
}

export function getUpstoxStatus(): Promise<UpstoxStatus> {
  return apiFetch(`/api/upstox/status`);
}

export function upstoxLoginUrl(): string {
  return `${API_BASE_URL}/api/upstox/login`;
}

export function getDeliveryVolume(symbol: string): Promise<DeliveryVolumeResponse> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/delivery-volume`);
}

export function getObvSummary(symbol: string, timeframe: ObvTimeframe = "daily"): Promise<ObvSummaryResponse> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/obv?timeframe=${timeframe}`);
}

export function getBreakoutRetracement(
  symbol: string,
  timeframe: BreakoutTimeframe = "daily"
): Promise<BreakoutRetracementResponse> {
  return apiFetch(
    `/api/research/stock-profile/${encodeURIComponent(symbol)}/breakout-retracement?timeframe=${timeframe}`
  );
}

export function getCandleSnapshots(symbol: string): Promise<CandleSnapshotsResponse> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/candle-snapshots`);
}

export function getSeasonalityDetail(symbol: string): Promise<SeasonalityDetail> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/seasonality-detail`);
}

export function getSeasonalityWorkspace(params: {
  month: number;
  direction: SeasonalityDirection;
  minYears: number;
  minWinRate: number;
  minAverageReturn: number;
  limit?: number;
}): Promise<SeasonalityWorkspaceResponse> {
  const query = new URLSearchParams({
    month: String(params.month),
    direction: params.direction,
    min_years: String(params.minYears),
    min_win_rate: String(params.minWinRate),
    min_average_return: String(params.minAverageReturn),
    limit: String(params.limit ?? 100),
  });
  return apiFetch(`/api/research/seasonality/workspace?${query.toString()}`);
}

export function getGcdCycleReport(symbol: string, cycleId?: string, reviewYear?: number): Promise<GcdCycleReport> {
  const params = new URLSearchParams();
  if (cycleId) params.set("cycle_id", cycleId);
  if (reviewYear) params.set("review_year", String(reviewYear));
  const query = params.toString();
  return apiFetch(`/api/research/gcd/${encodeURIComponent(symbol.trim().toUpperCase())}${query ? `?${query}` : ""}`);
}

export function getGcdCycleRadar(
  horizonDays = 30,
  stage: "all" | "ready" | "watch" | "cycle" = "all",
  cycleMonth?: number,
): Promise<GcdCycleRadar> {
  const query = new URLSearchParams({ horizon_days: String(horizonDays), stage });
  if (cycleMonth != null) query.set("cycle_month", String(cycleMonth));
  return apiFetch(`/api/research/gcd/radar?${query.toString()}`);
}

export function getFoSnapshot(symbol: string): Promise<FoSnapshot> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/fo-data/snapshot`);
}

export function getFoOiPriceHistory(symbol: string, days = 60): Promise<FoOiPriceHistory> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/fo-data/oi-price-history?days=${days}`);
}

export function getFoPcrHistory(symbol: string, days = 30): Promise<FoPcrHistory> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/fo-data/pcr-history?days=${days}`);
}

export function getFoOiBuildupHistory(symbol: string, days = 30): Promise<FoOiBuildupHistory> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/fo-data/oi-buildup-history?days=${days}`);
}

export function getFoStrikeOiChange(symbol: string): Promise<FoStrikeOiChange> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/fo-data/strike-oi-change`);
}

export function getCorpActionDividendsSplits(symbol: string): Promise<DividendsSplits> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/corp-action/dividends-splits`);
}

export function getCorpActionPeers(symbol: string): Promise<PeersResponse> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/corp-action/peers`);
}

export function getCorpActionAnnouncements(symbol: string, days = 10): Promise<AnnouncementsFeedResponse> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/corp-action/announcements?days=${days}`);
}

export function getCorpActionIndustryNews(symbol: string, days = 10): Promise<IndustryNewsResponse> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/corp-action/industry-news?days=${days}`);
}

// aboveSma50/aboveSma200 (2026-08-27) -- plumbing for the two Above-SMA
// filter toggles; the toggle UI itself isn't wired yet (mockup pending).
export function getPatternAlerts(date?: string, aboveSma50?: boolean, aboveSma200?: boolean): Promise<PatternAlertsResponse> {
  const params = new URLSearchParams();
  if (date) params.set("date", date);
  if (aboveSma50) params.set("above_sma_50", "true");
  if (aboveSma200) params.set("above_sma_200", "true");
  const qs = params.toString();
  return apiFetch(`/api/research/pattern-alerts${qs ? `?${qs}` : ""}`);
}

export function getStaircaseAlerts(date?: string): Promise<StaircaseAlertsResponse> {
  return apiFetch(`/api/research/staircase-alerts${date ? `?date=${date}` : ""}`);
}

export function getInsideBarAlerts(date?: string): Promise<InsideBarResponse> {
  return apiFetch(`/api/research/inside-bar${date ? `?date=${date}` : ""}`);
}

export function getDailyBreakoutAlerts(date?: string): Promise<DailyBreakoutResponse> {
  return apiFetch(`/api/research/daily-breakout${date ? `?date=${date}` : ""}`);
}

export function getEma20Alerts(date?: string): Promise<Ema20Response> {
  return apiFetch(`/api/research/20-ema${date ? `?date=${date}` : ""}`);
}

export function getIpoAlerts(date?: string): Promise<IpoResponse> {
  return apiFetch(`/api/research/ipo${date ? `?date=${date}` : ""}`);
}

export function getShootDemandAlerts(date?: string): Promise<ShootDemandResponse> {
  return apiFetch(`/api/research/shoot-demand${date ? `?date=${date}` : ""}`);
}

export function getCupPatternAlerts(date?: string): Promise<CupPatternResponse> {
  return apiFetch(`/api/research/cup-pattern${date ? `?date=${date}` : ""}`);
}

export function getBigMoversAlerts(date?: string): Promise<BigMoversResponse> {
  return apiFetch(`/api/research/big-movers${date ? `?date=${date}` : ""}`);
}

export function getConsolidation21dAlerts(date?: string): Promise<Consolidation21dResponse> {
  return apiFetch(`/api/research/consolidation-21d${date ? `?date=${date}` : ""}`);
}

export function getVcpWeeklyAlerts(date?: string): Promise<VcpWeeklyResponse> {
  return apiFetch(`/api/research/vcp-weekly${date ? `?date=${date}` : ""}`);
}

export function getVcpDailyAlerts(date?: string): Promise<VcpDailyResponse> {
  return apiFetch(`/api/research/vcp-daily${date ? `?date=${date}` : ""}`);
}

export function getEma20ChartinkAlerts(date?: string): Promise<Ema20ChartinkResponse> {
  return apiFetch(`/api/research/20-ema-chartink${date ? `?date=${date}` : ""}`);
}

export function getTightClose3wAlerts(date?: string): Promise<TightClose3wResponse> {
  return apiFetch(`/api/research/tight-close-3w${date ? `?date=${date}` : ""}`);
}

export function getPpcAlerts(date?: string): Promise<PpcResponse> {
  return apiFetch(`/api/research/ppc${date ? `?date=${date}` : ""}`);
}

export function getBullishSwingAlerts(date?: string): Promise<BullishSwingResponse> {
  return apiFetch(`/api/research/bullish-swing${date ? `?date=${date}` : ""}`);
}

export function getRvbBreakoutAlerts(date?: string): Promise<RvbBreakoutResponse> {
  return apiFetch(`/api/research/rvb-breakout${date ? `?date=${date}` : ""}`);
}

export function getTightBase3wAlerts(date?: string): Promise<TightBase3wResponse> {
  return apiFetch(`/api/research/tight-base-3w${date ? `?date=${date}` : ""}`);
}

export function getSetupAlerts(date?: string): Promise<SetupResponse> {
  return apiFetch(`/api/research/setup${date ? `?date=${date}` : ""}`);
}

export function getShortlistAlerts(date?: string): Promise<ShortlistResponse> {
  return apiFetch(`/api/research/shortlist${date ? `?date=${date}` : ""}`);
}

export function getCssAlerts(date?: string): Promise<CssResponse> {
  return apiFetch(`/api/research/css${date ? `?date=${date}` : ""}`);
}

export function getIndStrongAlerts(date?: string): Promise<IndStrongResponse> {
  return apiFetch(`/api/research/ind-strong${date ? `?date=${date}` : ""}`);
}

export function getSrSwaveAlerts(date?: string): Promise<SrSwaveResponse> {
  return apiFetch(`/api/research/sr-swave${date ? `?date=${date}` : ""}`);
}

export function getAllMatches(): Promise<AllMatchesResponse> {
  return apiFetch(`/api/research/scan-hub/all-matches`);
}

export function getIndexConstituents(indexName: string): Promise<IndexConstituentsResponse> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/constituents`);
}

export function getIndexGfsCandidates(indexName: string, signal?: AbortSignal): Promise<IndexGfsCandidatesResponse> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/gfs-candidates`, { signal });
}

export function getAllIndexGfsRadar(signal?: AbortSignal): Promise<AllIndexGfsRadarResponse> {
  return apiFetch("/api/research/indices/gfs-radar", { signal });
}

export function getMarketMap(mode: MarketMapMode, days: 5 | 20 | 60 = 20, signal?: AbortSignal): Promise<MarketMapResponse> {
  return apiFetch(`/api/research/indices/market-maps?mode=${mode}&days=${days}`, { signal, cache: "no-store" });
}

export function getIndexTrendPullback(indexName: string, symbol: string, signal?: AbortSignal): Promise<IndexTrendPullbackResponse> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/constituents/${encodeURIComponent(symbol)}/trend-pullback`, { signal });
}

export function getIndexOfficialDeals(indexName: string): Promise<IndexOfficialDealsResponse> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/official-deals`);
}

export function getIndexQuicklookChart(
  indexName: string,
  timeframe: QuicklookTimeframe = "1d",
  signal?: AbortSignal
): Promise<QuicklookChartResponse> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/quicklook-chart?timeframe=${timeframe}`, { signal });
}

export function getStockQuicklookChart(
  symbol: string,
  timeframe: QuicklookTimeframe = "1d",
  signal?: AbortSignal
): Promise<QuicklookChartResponse> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/quicklook-chart?timeframe=${timeframe}`, { signal });
}

export function getIndexOverview(indexName: string): Promise<IndexValue> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/overview`);
}

export function getIndexTrendAnalysis(indexName: string): Promise<TrendAnalysisResponse> {
  return apiFetch(`/api/research/indices/${encodeURIComponent(indexName)}/trend-analysis`);
}

export function getTrendAnalysis(symbol: string): Promise<TrendAnalysisResponse> {
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/trend-analysis`);
}

export function getSymbolResearchReport(
  symbol: string,
  options: { includeCharts?: boolean; includeComparison?: boolean; signal?: AbortSignal } = {}
): Promise<SymbolResearchResponse> {
  return apiFetch("/api/v1/research-v2/symbol-report", {
    method: "POST",
    cache: "no-store",
    signal: options.signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      symbol: symbol.trim().toUpperCase(),
      include_charts: options.includeCharts ?? true,
      include_comparison: options.includeComparison ?? false,
    }),
  });
}

export function getSymbolSetupMonitor(
  symbol: string,
  signal?: AbortSignal,
): Promise<SymbolMonitorResponse> {
  return apiFetch("/api/v1/research-v2/symbol-monitor", {
    method: "POST",
    cache: "no-store",
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol: symbol.trim().toUpperCase(), include_charts: false }),
  });
}

export interface ScannerCatalogItem {
  scanner_id: string;
  label: string;
  source_type: "native_engine" | "chartink_snapshot" | "user_formula";
  timeframe: string;
  source_url: string | null;
  purpose: string;
  duplicate_of: string | null;
  requires: string[];
  latest_run: {
    as_of_date: string;
    status: string;
    source_count: number;
    data_required_count: number;
    coverage: "READY" | "PARTIAL" | "MISSING_SOURCE_DATA" | "UNKNOWN";
    missing_requirements: string[];
    imported_at: string;
  } | null;
}

export interface ScannerWorkspaceCatalog {
  total_scanners: number;
  native_scanners: number;
  source_scanners: number;
  formula_scanners: number;
  scanners: ScannerCatalogItem[];
}

export interface ScannerWorkspaceResult {
  scanner: Omit<ScannerCatalogItem, "latest_run">;
  run: { run_id: string; as_of_date: string; status: string; source_count: number; imported_at: string; metadata: Record<string, unknown> } | null;
  memberships: {
    symbol: string;
    status: string;
    evidence: Record<string, unknown>;
    quote: {
      as_of_date: string;
      open: number | null;
      high: number | null;
      low: number | null;
      close: number | null;
      previous_close: number | null;
      change_pct: number | null;
      volume: number | null;
    } | null;
  }[];
  message?: string;
}

export interface ScannerValidation {
  available: boolean;
  ready?: boolean;
  message?: string;
  calculated_scanner_id?: string;
  reference_scanner_id?: string;
  calculated_date?: string;
  reference_date?: string;
  calculated_count?: number;
  reference_count?: number;
  matched?: string[];
  missing?: string[];
  extra?: string[];
}

export interface RadarSymbol {
  symbol: string;
  source_scanners: string[];
  source_count: number;
}

export interface StrategyMembershipItem {
  membership_id: string;
  symbol: string;
  strategy_key: string;
  status: string;
  invalidation_timeframe: string;
  invalidation_level: number | null;
  evidence: Record<string, unknown>;
  entered_at: string;
  updated_at: string;
}

export interface StrategyListItem {
  key: string;
  label: string;
  description: string;
  invalidation_timeframe: string;
  memberships: StrategyMembershipItem[];
}

export interface WatchlistItem {
  symbol: string;
  notes: string | null;
  flags: { key: string; label: string; color: string }[];
}

export function getScannerWorkspaceCatalog(): Promise<ScannerWorkspaceCatalog> {
  return scannerWorkspaceFetch("/catalog");
}

export function getScannerWorkspaceResults(scannerId: string): Promise<ScannerWorkspaceResult> {
  return scannerWorkspaceFetch(`/scanners/${encodeURIComponent(scannerId)}/results`);
}

export function importScannerSnapshot(scannerId: string, asOfDate: string, symbols: string[]): Promise<{ source_count: number }> {
  return scannerWorkspaceFetch("/source-snapshots", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ scanner_id: scannerId, as_of_date: asOfDate, symbols }),
  });
}

export function runUserFormulaScanners(): Promise<{ status: string; as_of_date?: string; evaluated_symbols?: number }> {
  return scannerWorkspaceFetch("/formula-runs", { method: "POST" });
}

export function runOneScanner(scannerId: string): Promise<{ status: string; as_of_date?: string; runs?: { scanner_id: string; status?: string; matches?: number }[] }> {
  return scannerWorkspaceFetch(`/scanners/${encodeURIComponent(scannerId)}/run`, { method: "POST" });
}

export function getScannerValidation(scannerId: string): Promise<ScannerValidation> {
  return scannerWorkspaceFetch(`/scanners/${encodeURIComponent(scannerId)}/validation`);
}

export type TelegramRecipient = {
  recipient_id: string;
  label: string;
  chat_id: string;
  recipient_type: "PERSONAL" | "GROUP";
  enabled: boolean;
  subscriptions: Record<string, boolean>;
  created_at: string | null;
};

export type TelegramDelivery = {
  delivery_id: string;
  recipient_id: string;
  category: string;
  status: "QUEUED" | "SENT" | "FAILED";
  message_preview: string;
  error_message: string | null;
  created_at: string | null;
};

export type TelegramResearchPolicy = {
  policy_key: string;
  enabled: boolean;
  personal_enabled: boolean;
  group_enabled: boolean;
  monthly_plan_enabled: boolean;
  upcoming_enabled: boolean;
  focus_enabled: boolean;
  active_priority_enabled: boolean;
  schedule: Record<string, string>;
  gate: Record<string, string>;
};

export type TelegramStatus = {
  configured: boolean;
  mode: "MANUAL_TEST_ONLY" | "GCD_AUTOMATION";
  automatic_alerts_enabled: boolean;
  gcd_policy: TelegramResearchPolicy;
  routing_policy: {
    family_group: { mode: string; allows: string[]; never_allows: string[] };
    personal: { mode: string; allows: string[] };
  };
  recipients: TelegramRecipient[];
  recent_deliveries: TelegramDelivery[];
  next_step: string;
};

export function getTelegramStatus(): Promise<TelegramStatus> {
  return apiFetch("/api/notifications/telegram");
}

export function updateGcdTelegramPolicy(payload: Omit<TelegramResearchPolicy, "policy_key" | "schedule" | "gate">): Promise<TelegramStatus["gcd_policy"]> {
  return apiFetch("/api/notifications/telegram/gcd-policy", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function saveTelegramBotToken(botToken: string): Promise<{ configured: boolean; message: string }> {
  return apiFetch("/api/notifications/telegram/bot-token", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ bot_token: botToken }),
  });
}

export function verifyTelegramBot(): Promise<{ connected: boolean; bot_name: string }> {
  return apiFetch("/api/notifications/telegram/verify-bot", { method: "POST" });
}

export function configureTelegramCommandMenu(): Promise<{ status: "READY"; commands: { command: string; description: string }[] }> {
  return apiFetch("/api/notifications/telegram/configure-command-menu", { method: "POST" });
}

export function discoverTelegramChats(): Promise<{ chats: { chat_id: string; label: string; recipient_type: "PERSONAL" | "GROUP" }[]; note: string }> {
  return apiFetch("/api/notifications/telegram/discover-chats", { method: "POST" });
}

export function processTelegramGcdCommands(): Promise<{ status: "READY"; updates: number; replied: number; ignored: number; failed: number }> {
  return apiFetch("/api/notifications/telegram/process-gcd-commands", { method: "POST" });
}

export function addTelegramRecipient(payload: { label: string; chat_id: string; recipient_type: "PERSONAL" | "GROUP" }): Promise<TelegramRecipient> {
  return apiFetch("/api/notifications/telegram/recipients", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateTelegramRecipient(recipientId: string, payload: { label?: string; enabled?: boolean; subscriptions?: Record<string, boolean> }): Promise<TelegramRecipient> {
  return apiFetch(`/api/notifications/telegram/recipients/${encodeURIComponent(recipientId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function sendTelegramTest(recipientId: string): Promise<{ status: "SENT"; recipient: string; delivery: TelegramDelivery }> {
  return apiFetch("/api/notifications/telegram/test-message", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ recipient_id: recipientId }),
  });
}

export type TelegramResearchAlert = {
  symbol: string;
  status: string;
  sources: string;
  reason: string;
  review_zone?: string | null;
  invalidation?: string | null;
  context?: string | null;
  as_of?: string | null;
  recipient_types: ("PERSONAL" | "GROUP")[];
};

export function sendTelegramResearchAlert(payload: TelegramResearchAlert): Promise<{ message: string; sent: { recipient: string; recipient_type: "PERSONAL" | "GROUP" }[]; failed: { recipient: string; error: string }[] }> {
  return apiFetch("/api/notifications/telegram/research-alert", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function runAllLocalScanners(): Promise<{ status: string; native: { status: string; native_scanners?: number; completed?: number; failed?: number }; formulas: { status: string; evaluated_symbols?: number } }> {
  return scannerWorkspaceFetch("/run-all-local", { method: "POST" });
}

export function getCombinedRadar(): Promise<{ symbols: RadarSymbol[]; source_scanner_count: number; message?: string; integrity: string }> {
  return scannerWorkspaceFetch("/combined-radar");
}

export function getStrategyLists(): Promise<{ strategies: StrategyListItem[] }> {
  return scannerWorkspaceFetch("/strategies");
}

export function getStrategyHistory(): Promise<{ events: { event_id: string; symbol: string; strategy_key: string; current_status: string; reason: string; occurred_at: string }[] }> {
  return scannerWorkspaceFetch("/strategies/history");
}

export function getPersonalFilterOptions(): Promise<{ options: Record<string, string[]>; default: { universe: string; conditions: Record<string, unknown> }; note: string }> {
  return scannerWorkspaceFetch("/personal-filter/options");
}

export function savePersonalFilter(name: string, universe: string, conditions: Record<string, unknown>): Promise<{ filter_id: string }> {
  return scannerWorkspaceFetch("/personal-filters", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, universe, conditions }),
  });
}

export function getManualWatchlist(): Promise<{ items: WatchlistItem[]; available_flags: { key: string; label: string; color: string }[] }> {
  return scannerWorkspaceFetch("/watchlist");
}

export function saveManualWatchlistItem(symbol: string, notes: string | null, flags: string[]): Promise<{ symbol: string }> {
  return scannerWorkspaceFetch("/watchlist", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol, notes, flags }),
  });
}

export function removeManualWatchlistItem(symbol: string): Promise<void> {
  return scannerWorkspaceFetch(`/watchlist/${encodeURIComponent(symbol)}`, { method: "DELETE" });
}

export interface WatchlistDeskItem extends WatchlistItem {
  lists: { list_id: string; name: string; source: string }[];
  last_close: number | null;
  last_close_as_of: string | null;
  created_at: string;
  updated_at: string;
}

export type TrackerValue = string | number | null;
export type TrackerRow = Record<string, TrackerValue>;

export interface TradingTrackerSnapshot {
  positions: TrackerRow[];
  partial_exits: TrackerRow[];
  trade_journal: TrackerRow[];
  watchlist: TrackerRow[];
  risk_settings: Record<string, TrackerValue>;
  charges: Record<string, TrackerValue>;
  performance: Record<string, TrackerValue>;
  warnings: string[];
}

export interface WatchlistDeskData {
  lists: { list_id: string; name: string; sort_order: number }[];
  items: WatchlistDeskItem[];
  available_flags: { key: string; label: string; color: string }[];
  risk_plans: { plan_id: string; symbol: string; direction: "LONG" | "SHORT"; capital_available: number; max_loss: number; entry_price: number; stop_loss: number; target_price: number | null; quantity: number; notes: string | null; created_at: string }[];
  positions: { position_id: string; symbol: string; direction: "LONG" | "SHORT"; opened_on: string; entry_price: number; quantity: number; stop_loss: number; target_price: number | null; notes: string | null; last_close: number | null; last_close_as_of: string | null }[];
  tracker_import: { import_id: string; source_filename: string; imported_at: string; snapshot: TradingTrackerSnapshot } | null;
}

export function getWatchlistDesk(): Promise<WatchlistDeskData> {
  return scannerWorkspaceFetch("/desk");
}

export function createDeskWatchlist(name: string): Promise<{ list_id: string; name: string; sort_order: number }> {
  return scannerWorkspaceFetch("/desk/lists", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function saveDeskWatchlistItem(payload: { symbol: string; notes: string | null; flags: string[]; list_id: string; source?: string }): Promise<{ symbol: string; list_id: string }> {
  return scannerWorkspaceFetch("/desk/items", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
}

export interface RiskPlanInput { symbol: string; direction: "LONG" | "SHORT"; sizing_mode: "QUANTITY" | "FIXED_CAPITAL" | "MAX_LOSS"; sizing_value: number; entry_price: number; stop_loss: number; target_price: number | null; instrument_type: "EQUITY" | "INDEX" | "FUTURE" | "STOCK_OPTION" | "INDEX_OPTION" | "OTHER"; expiry_date: string | null; strike_price: number | null; option_side: "CALL" | "PUT" | null; lot_size: number; setup: string | null; thesis: string | null; notes: string | null; }

export function saveRiskPlan(payload: RiskPlanInput): Promise<{ plan_id: string; symbol: string; quantity: number; risk_per_share: number; capital_required: number; maximum_loss: number; reward_risk: number | null }> {
  return scannerWorkspaceFetch("/desk/risk-plans", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
}

export function savePositionRecord(payload: Omit<RiskPlanInput, "sizing_mode" | "sizing_value"> & { opened_on: string; quantity: number }): Promise<{ position_id: string; symbol: string }> {
  return scannerWorkspaceFetch("/desk/positions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
}

export interface PortfolioProfile { portfolio_id: string; name: string; created_at?: string; }
export interface PortfolioOverview {
  portfolio: { portfolio_id: string; name: string; initial_capital: number };
  summary: { capital: number; deployed: number; free_cash: number; open_risk: number; open_pnl: number; booked_pnl: number; position_count: number };
  positions: (WatchlistDeskData["positions"][number] & { unrealised_pnl: number | null; maximum_loss: number; capital_deployed: number; booked_pnl: number; total_sold_quantity: number; average_exit_price: number | null; additions: { addition_id: string; added_on: string; quantity: number; entry_price: number; charges: number; notes: string | null }[]; exits: { exit_id: string; exited_on: string; quantity: number; exit_price: number; cost_basis: number; gross_pnl: number; charges: number; notes: string | null; realised_pnl: number }[] })[];
}

function portfolioHeaders(token: string) { return { "Content-Type": "application/json", "x-jovado-portfolio-session": token }; }

export function getPortfolioTelegramSharing(id: string, token: string): Promise<{enabled:boolean; recipient_id:string|null}> {
  return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(id)}/telegram-sharing`, {headers:portfolioHeaders(token)});
}
export function savePortfolioTelegramSharing(id:string, token:string, payload:{enabled:boolean;recipient_id:string|null}): Promise<{enabled:boolean;recipient_id:string|null}> {
  return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(id)}/telegram-sharing`, {method:"PUT",headers:portfolioHeaders(token),body:JSON.stringify(payload)});
}

export function getPortfolios(): Promise<{ portfolios: PortfolioProfile[] }> {
  return scannerWorkspaceFetch("/portfolios");
}

export function createPortfolio(payload: { name: string; password: string; initial_capital: number }): Promise<{ portfolio: PortfolioProfile; session_token: string; expires_at: string }> {
  return scannerWorkspaceFetch("/portfolios", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
}

export function unlockPortfolio(portfolioId: string, password: string): Promise<{ portfolio: PortfolioProfile; session_token: string; expires_at: string }> {
  return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/unlock`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) });
}

export function getPortfolioOverview(portfolioId: string, token: string): Promise<PortfolioOverview> {
  return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/overview`, { headers: portfolioHeaders(token) });
}

export function savePortfolioPosition(portfolioId: string, token: string, payload: Omit<RiskPlanInput, "sizing_mode" | "sizing_value"> & { opened_on: string; quantity: number }): Promise<{ position_id: string; symbol: string; portfolio_id: string }> {
  return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/positions`, { method: "POST", headers: portfolioHeaders(token), body: JSON.stringify(payload) });
}

export function recordPortfolioPartialExit(portfolioId: string, positionId: string, token: string, payload: { exited_on: string; quantity: number; exit_price: number; charges: number; exit_reason: string | null; notes: string | null }): Promise<{ exit_id: string; position_id: string; remaining_quantity: number; status: string; gross_pnl: number; charges: number; realised_pnl: number }> {
  return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/positions/${encodeURIComponent(positionId)}/partial-exits`, { method: "POST", headers: portfolioHeaders(token), body: JSON.stringify(payload) });
}

export function addPortfolioPositionShares(portfolioId: string, positionId: string, token: string, payload: { added_on: string; quantity: number; entry_price: number; charges: number; notes: string | null }): Promise<{ addition_id: string; position_id: string; quantity: number; average_entry_price: number }> {
  return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/positions/${encodeURIComponent(positionId)}/additions`, { method: "POST", headers: portfolioHeaders(token), body: JSON.stringify(payload) });
}

export interface TradeGateData { symbol: string; as_of: string | null; last_close: number | null; technical_bias: "BULLISH" | "BEARISH" | "NEUTRAL"; trade_levels: { direction: "BULLISH" | "BEARISH" | "NEUTRAL"; entry: number | null; stop: number | null; target: number | null; support: number | null; resistance: number | null }; checks: { key: string; label: string; source: "automatic" | "manual"; status: "PASS" | "FAIL" | "NOT_CHECKED"; detail: string }[]; saved_review?: { review_id: string; setup: string | null; decision: string; checklist: Record<string, "PASS" | "FAIL" | "NOT_CHECKED">; notes: string | null; reviewed_on: string }; }
export function getPortfolioTradeGate(portfolioId: string, token: string, symbol: string): Promise<TradeGateData> { return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/trade-gate/${encodeURIComponent(symbol)}`, { headers: portfolioHeaders(token) }); }
export function savePortfolioTradeGate(portfolioId: string, token: string, payload: { symbol: string; setup: string | null; decision: "SEND_TO_TRADE_PLAN" | "WATCH" | "DO_NOT_TRADE" | "OVERRIDE"; checklist: Record<string, "PASS" | "FAIL" | "NOT_CHECKED">; notes: string | null; reviewed_on: string }): Promise<{ review_id: string; symbol: string; decision: string; reviewed_on: string }> { return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/trade-gate`, { method: "POST", headers: portfolioHeaders(token), body: JSON.stringify(payload) }); }
export interface PortfolioPerformance { summary: { realised_events: number; win_rate: number | null; net_pnl: number; average_win: number | null; average_loss: number | null; profit_factor: number | null; today_pnl: number; week_pnl: number; month_pnl: number }; calendar: { date: string; net_pnl: number; exit_count: number; categories: Record<string, number>; events: { symbol: string; category: string; instrument_type: string; setup: string; event: string; quantity: number; exit_price: number; charges: number; realised_pnl: number; exit_reason: string | null; notes: string | null }[] }[]; calendar_month: { year: number; month: number }; setup_analysis: { setup: string; trades: number; wins: number; losses: number; win_rate: number | null; net_pnl: number; average_r: number | null }[]; ledger: { event: string; symbol: string; date: string; quantity: number; instrument_type?: string; setup?: string; thesis?: string | null; entry_price?: number; exit_price?: number; gross_pnl?: number; charges: number; realised_pnl?: number; exit_reason?: string | null; r_multiple?: number | null; notes: string | null }[]; }
export function getPortfolioPerformance(portfolioId: string, token: string, year?: number, month?: number): Promise<PortfolioPerformance> { const query = year && month ? `?year=${year}&month=${month}` : ""; return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/performance${query}`, { headers: portfolioHeaders(token) }); }
export interface DailyJournalEntry { journal_id: string; entry_date: string; notes: string; }
export function getPortfolioJournal(portfolioId: string, token: string): Promise<{ entries: DailyJournalEntry[] }> { return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/journal`, { headers: portfolioHeaders(token) }); }
export function savePortfolioJournal(portfolioId: string, token: string, payload: { entry_date: string; notes: string }): Promise<DailyJournalEntry> { return scannerWorkspaceFetch(`/portfolios/${encodeURIComponent(portfolioId)}/journal`, { method: "POST", headers: portfolioHeaders(token), body: JSON.stringify(payload) }); }

export function importTradingTracker(file: File): Promise<{ import_id: string; source_filename: string; counts: { watchlist: number; positions: number; partial_exits: number; trade_journal: number } }> {
  return scannerWorkspaceFetch("/desk/tracker-import", {
    method: "POST",
    headers: {
      "Content-Type": file.type || "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "x-jovado-filename": file.name,
    },
    body: file,
  });
}

export interface FinancialHealthMetric {
  key:string; label:string; value:number|null; unit:string; formula:string; period:string|null; reason:string|null;
  inputs:Array<{label:string;value:number|null;unit:string;period:string|null;source_url?:string|null;reported_on?:string|null;review_note?:string|null}>;
}
export interface FinancialPeerScore {
  score:number|null;status:string;reason:string|null;peer_count:number;minimum_peers:number;formula:string;
  breakdown:Array<{key:string;weight:number;stock_value:number|null;peer_median:number|null;percentile:number|null;contribution:number|null}>;
  peers:Array<{symbol:string;values:Record<string,number>}>;
  excluded:Array<{symbol:string;reasons:string[]}>;
}
export interface FinancialComparison {
  version:string;source:string|null;price_date:string|null;financial_period:string|null;basis:string|null;industry:string|null;universe_count:number;
  quarter_coverage:{observed:number;required:number;periods:string[]};
  download_requirements?:{target_quarters:string[];missing_values:Record<string,string[]>;eps_review_periods:string[];annual_cagr_target_periods:string[];annual_missing_values:Record<string,string[]>;note:string};
  growth:FinancialPeerScore;valuation:FinancialPeerScore;
  tasks:Array<{key:string;title:string;reason:string;missing_periods:string[]}>;
  rules:string[];
}
export interface FinancialHealthReport {
  version:string; symbol:string; source:string|null; basis:string|null; currency:string|null; retrieved_at:string|null;
  annual_period:string|null; quarterly_period:string|null; price_period:string|null; valuation_retrieved_at:string|null;
  momentum_source?:string|null; momentum_adjustment?:string|null; model:string; sector:string|null; industry:string|null; as_of:string; summary:string; source_note:string;
  quarterly_revenue_yoy:number|null; quarterly_growth_note:string|null; price_stale:boolean; valuation_stale:boolean;
  comparison?:FinancialComparison;
  cards:Array<{key:string;title:string;score:number|null;status:string;available_inputs:number;total_inputs:number;metrics:FinancialHealthMetric[];context_metrics?:FinancialHealthMetric[];reason:string|null;score_note:string}>;
  flags:Array<{kind:"STRENGTH"|"RISK"|"REVIEW";title:string;detail:string;period:string|null}>;
  data_plan:Array<{data:string;source:string;state:string;url:string|null}>;
  methodology:{label:string;rules:string[]};
}
export function getFinancialHealth(symbol:string,sourceId?:string):Promise<FinancialHealthReport> {
  const query=sourceId?`?source_id=${encodeURIComponent(sourceId)}`:"";
  return apiFetch(`/api/research/stock-profile/${encodeURIComponent(symbol)}/financial-health${query}`);
}

export function getDeliveryShortlist(indexName = "", refresh = false, signal?: AbortSignal): Promise<import("@/types/delivery-shortlist").DeliveryShortlistResponse> {
  const query = new URLSearchParams();
  if (indexName) query.set("index_name", indexName);
  if (refresh) query.set("refresh", "true");
  return apiFetch(`/api/technical-screener/delivery-shortlist${query.size ? `?${query}` : ""}`, { signal });
}
