import { apiFetch } from "@/lib/api";

export { SMA_PERIODS } from "./sma-cards";
export const SMA_CONDITIONS = [
  ["above", "Price above SMA"], ["below", "Price below SMA"],
  ["cross_above", "Price crosses above SMA"], ["cross_below", "Price crosses below SMA"],
  ["near_above", "Price just above SMA"], ["near_below", "Price just below SMA"],
  ["ma_cross_above", "Short SMA crosses above long SMA"],
  ["ma_cross_below", "Short SMA crosses below long SMA"],
] as const;
export type SmaCondition = typeof SMA_CONDITIONS[number][0];
export type SmaTimeframe = "1D" | "1H";
export type SmaSettings = { timeframe?: SmaTimeframe; condition: SmaCondition; period: number; long_period: number; proximity_pct: number; index_name: string };
export type SmaRow = { symbol: string; name: string | null; as_of_date: string; as_of_time?: string | null; previous_time?: string | null; status: "MATCH" | "NO_MATCH" | "DATA_REQUIRED"; reason: string | null; close?: number; prev_close?: number | null; previous_date?: string | null; change?: number | null; change_pct?: number | null; lhs?: number; rhs?: number; distance_pct?: number; previous_lhs?: number | null; previous_rhs?: number | null };
export type SmaResponse = { as_of_date: string | null; expected_date?: string | null; as_of_time?: string | null; as_of_duration_minutes?: number | null; checked_at?: string; status: string; universe: string; rows: SmaRow[]; coverage: { total: number; evaluated: number; needs_data: number; matches: number }; source?: string };
export function getSmaResults(settings: SmaSettings, signal?: AbortSignal): Promise<SmaResponse> {
  return apiFetch(`/api/technical-screener/sma?${new URLSearchParams(Object.entries(settings).filter(([key, value]) => key !== "index_name" || value !== "").map(([key, value]) => [key, String(value)]))}`, { signal });
}

export type SmaOperand = { kind: "price" | "sma" | "fixed"; value?: number };
export type SmaOperator = Exclude<SmaCondition, "ma_cross_above" | "ma_cross_below">;
export type SmaRule = { left: SmaOperand; operator: SmaOperator; right: SmaOperand; proximity_pct: number };
export type CustomSmaSettings = {
  timeframe: SmaTimeframe;
  index_name: string;
  base: SmaRule | null;
  filters: SmaRule[];
  filter_mode: "AND" | "OR";
  trigger: SmaRule | null;
};
export type RuleResult = { matched: boolean | null; lhs: number | null; rhs: number | null; previous_lhs: number | null; previous_rhs: number | null };
export type CustomSmaResponse = Omit<SmaResponse, "rows"> & { rows: (SmaRow & { rules: RuleResult[] })[] };
export function getCustomSmaResults(settings: CustomSmaSettings, signal: AbortSignal): Promise<CustomSmaResponse> {
  return apiFetch("/api/technical-screener/sma/custom", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(settings), signal,
  });
}

export type RelativeStrengthScan = {
  expected_date: string | null;
  as_of_date: string | null;
  start_date: string | null;
  latest_benchmark_date: string | null;
  latest_stock_date: string | null;
  reason: string | null;
  coverage: SmaResponse["coverage"] & { sectors_evaluated: number };
  sectors: { name: string; rs_vs_nifty: number | null; reason: string | null }[];
  rows: {
    symbol: string;
    rank: number | null;
    rs_vs_nifty: number | null;
    sector_rs: Record<string, number | null>;
    status: SmaRow["status"];
    reason: string | null;
  }[];
};

export function getRelativeStrengthScan(signal: AbortSignal): Promise<RelativeStrengthScan> {
  return apiFetch("/api/technical-screener/relative-strength", { signal });
}

export type DailyMode = "AND" | "OR";
export type DailyRule = {
  family: string;
  condition: string;
  period?: number;
  long_period?: number;
  proximity_pct?: number;
  threshold?: number;
  eq_only?: boolean;
};
export type DailyGroup = { mode: DailyMode; rules: DailyRule[] };
export type CustomDailySettings = { mode: DailyMode; groups: DailyGroup[]; index_name: string };
export type DailyCondition = {
  id: string; title?: string; label?: string; description?: string; parameter?: "rsi" | "relative";
};
export type DailyCatalog = { periods: number[]; families: { id: string; label: string; conditions: DailyCondition[] }[] };
type DailyStatus = SmaRow["status"];
export type RuleCheck = [DailyStatus, string | null, Record<string, string | number>];
export type CustomDailyResult = Omit<SmaResponse, "universe" | "status" | "rows"> & {
  latest_stored_date: string | null;
  reason: string | null;
  rows: { symbol: string; status: DailyStatus; checks: RuleCheck[] }[];
};

export function getCustomDailyCatalog(signal: AbortSignal): Promise<DailyCatalog> {
  return apiFetch("/api/technical-screener/custom/daily/catalog", { signal });
}

export function getCustomDailyResults(settings: CustomDailySettings, signal: AbortSignal): Promise<CustomDailyResult> {
  return apiFetch("/api/technical-screener/custom/daily", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(settings), signal,
  });
}
