import type { SmaCondition, SmaRow, SmaSettings, SmaTimeframe } from "./technical-screener.ts";

export const SMA_PERIODS = [5, 10, 15, 20, 50, 65, 100, 200] as const;
export const HOURLY_SMA_PERIODS = [10, 20, 50, 100, 200] as const;
export const SMA_GROUPS = [
  { id: "cross_above", label: "Price Cross Above SMA", signal: "Bullish", description: "Price moves from at/below the SMA to above it on the latest completed daily candle." },
  { id: "cross_below", label: "Price Cross Below SMA", signal: "Bearish", description: "Price moves from at/above the SMA to below it on the latest completed daily candle." },
  { id: "near_above", label: "Price Just Above SMA", signal: "Bullish", description: "Price is above and within your selected percentage of the SMA." },
  { id: "near_below", label: "Price Just Below SMA", signal: "Bearish", description: "Price is below and within your selected percentage of the SMA." },
  { id: "above", label: "Price Above SMA", signal: "Bullish", description: "Closing price is above the SMA. A new crossover is not required." },
  { id: "below", label: "Price Below SMA", signal: "Bearish", description: "Closing price is below the SMA. A new crossover is not required." },
  { id: "ma_cross_above", label: "SMA Bullish Crossover", signal: "Bullish", description: "Two averages: the shorter SMA crosses from at/below the longer SMA to above it." },
  { id: "ma_cross_below", label: "SMA Bearish Crossover", signal: "Bearish", description: "Two averages: the shorter SMA crosses from at/above the longer SMA to below it." },
] as const;
export type SmaCard = { timeframe: SmaTimeframe; id: string; condition: SmaCondition; period: number; longPeriod: number; title: string; description: string; signal: string };
function buildCards(timeframe: SmaTimeframe): SmaCard[] {
  const periods: readonly number[] = timeframe === "1H" ? HOURLY_SMA_PERIODS : SMA_PERIODS;
  return SMA_GROUPS.flatMap(group => {
    const pairs = group.id.startsWith("ma_")
      ? periods.flatMap(period => periods.filter(long => long > period).map(longPeriod => ({ period, longPeriod })))
      : periods.map(period => ({ period, longPeriod: 200 }));
    return pairs.map(({ period, longPeriod }) => ({
      timeframe, id: `${timeframe}:${group.id}:${period}:${longPeriod}`, condition: group.id, period, longPeriod,
      title: group.id.startsWith("ma_")
        ? `${period} SMA Cross ${group.id.endsWith("above") ? "Above" : "Below"} ${longPeriod} SMA`
        : `${group.label.replace(/ SMA$/, "")} ${period} SMA`,
      description: timeframe === "1H" ? group.description.replace("daily candle", "hourly candle") : group.description, signal: group.signal,
    }));
  });
}
export const SMA_CARDS = buildCards("1D");
export const HOURLY_SMA_CARDS = buildCards("1H");
export function cardsForTimeframe(timeframe: SmaTimeframe) {
  return timeframe === "1H" ? HOURLY_SMA_CARDS : SMA_CARDS;
}
export function cardForSettings(s: SmaSettings): SmaCard | undefined {
  return cardsForTimeframe(s.timeframe ?? "1D").find(c => c.condition === s.condition && c.period === s.period && (!c.condition.startsWith("ma_") || c.longPeriod === s.long_period));
}
export type SortKey = "symbol" | "close" | "change_pct" | "prev_close" | "lhs" | "rhs";
export function filterSortSmaRows(rows: SmaRow[], query: string, status: string, sortKey: SortKey, descending: boolean): SmaRow[] {
  return rows.filter(row => (status === "ALL" || row.status === status) && `${row.symbol} ${row.name ?? ""}`.toLowerCase().includes(query.toLowerCase())).sort((a, b) => {
    const left = a[sortKey], right = b[sortKey];
    if (left == null && right == null) return a.symbol.localeCompare(b.symbol);
    if (left == null) return 1;
    if (right == null) return -1;
    const delta = typeof left === "number" && typeof right === "number" ? left - right : String(left).localeCompare(String(right));
    return (descending ? -delta : delta) || a.symbol.localeCompare(b.symbol);
  });
}
