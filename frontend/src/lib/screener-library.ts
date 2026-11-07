import type { IndexValue, ScannerCatalogItem, ScannerWorkspaceResult } from "../lib/api";

export const SCREENER_FAMILIES = [
  { id: "price", label: "Price action", detail: "Bases, breakouts & contraction" },
  { id: "averages", label: "Moving averages", detail: "EMA, SMA & trend templates" },
  { id: "momentum", label: "Momentum", detail: "Price strength & swing setups" },
  { id: "volume", label: "Volume", detail: "Participation & volume expansion" },
  { id: "candles", label: "Candlesticks", detail: "Completed-candle patterns" },
  { id: "rules", label: "Other setups", detail: "Your remaining scanner rules" },
] as const;
export type ScreenerFamily = (typeof SCREENER_FAMILIES)[number]["id"];
export function scannerFamily(scanner: Pick<ScannerCatalogItem, "label" | "purpose">): ScreenerFamily {
  const value = `${scanner.label} ${scanner.purpose}`.toLowerCase();
  if (/inside.bar|engulf|doji|candlestick/.test(value)) return "candles";
  if (/volume|delivery|participation/.test(value)) return "volume";
  if (/ema|sma|wma|moving.average|trend.template/.test(value)) return "averages";
  if (/breakout|consolidation|vcp|tight|cup|compression|base/.test(value)) return "price";
  if (/momentum|mover|swing|strength|strong|rsi|macd/.test(value)) return "momentum";
  return "rules";
}
export function groupUniverseIndices(indices: IndexValue[]) {
  const groups = new Map<string, IndexValue[]>();
  const seen = new Set<string>();
  for (const index of indices) {
    if (seen.has(index.index_name)) continue;
    seen.add(index.index_name);
    const category = index.category ?? "Other";
    groups.set(category, [...(groups.get(category) ?? []), index]);
  }
  return [...groups.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([category, entries]) => ({ category, indices: entries.sort((a, b) => a.index_name.localeCompare(b.index_name)) }));
}
export function normalizeScannerSymbol(symbol: string) { return symbol.trim().toUpperCase(); }
export function filterScreenerRows(rows: ScannerWorkspaceResult["memberships"], members: Set<string> | null, query: string, status: string) {
  const term = normalizeScannerSymbol(query);
  return rows.filter(row => (!members || members.has(normalizeScannerSymbol(row.symbol))) && normalizeScannerSymbol(row.symbol).includes(term) && (status === "ALL" || row.status === status));
}
