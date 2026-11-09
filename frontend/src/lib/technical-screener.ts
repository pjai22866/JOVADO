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
