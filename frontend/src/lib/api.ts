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
import type { IndexConstituentsResponse, QuicklookChartResponse, QuicklookTimeframe } from "@/types/all-index";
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
import type { SymbolResearchResponse } from "@/types/research-v2";

const PUBLIC_API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8020";
const API_BASE_URL = typeof window === "undefined"
  ? process.env.API_INTERNAL_BASE_URL ?? PUBLIC_API_BASE_URL
  : PUBLIC_API_BASE_URL;

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      // response body wasn't JSON — keep statusText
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

export function getLiveChartQuote(symbol: string): Promise<LiveChartQuote> {
  return apiFetch("/api/v1/chart-intelligence/quote", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol: symbol.trim().toUpperCase() }),
  });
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
  options: { includeCharts?: boolean; signal?: AbortSignal } = {}
): Promise<SymbolResearchResponse> {
  return apiFetch("/api/v1/research-v2/symbol-report", {
    method: "POST",
    cache: "no-store",
    signal: options.signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      symbol: symbol.trim().toUpperCase(),
      include_charts: options.includeCharts ?? true,
    }),
  });
}
