import type { Time } from "lightweight-charts";
import type { DrawingPoint } from "@/types/chart-drawings";

export type DrawingTimeEncoding = "business-day" | "timestamp";

const TIMEFRAME_ALIASES: Record<string, string> = {
  "15": "15m", "15min": "15m", "15minute": "15m", "15m": "15m",
  "60": "1h", "60m": "1h", "1hour": "1h", hourly: "1h", "1h": "1h",
  d: "1d", day: "1d", daily: "1d", "1d": "1d",
  w: "1w", week: "1w", weekly: "1w", "1w": "1w",
  m: "1m", month: "1m", monthly: "1m", "1mo": "1m", "1m": "1m",
};

export function normalizeDrawingTimeframe(timeframe: string): string {
  const value = timeframe.trim().toLowerCase().replaceAll(" ", "").replaceAll("_", "");
  return TIMEFRAME_ALIASES[value] ?? value;
}

export function normalizeDrawingSymbol(symbol: string): string {
  return symbol.trim().toUpperCase().replace(/^NSE:/, "").replace(/\.NS$/, "");
}

function businessDate(time: Time): string {
  if (typeof time === "number") return new Date(time * 1000).toISOString().slice(0, 10);
  if (typeof time === "string") {
    const direct = time.match(/^\d{4}-\d{2}-\d{2}/)?.[0];
    if (direct) return direct;
    return new Date(time).toISOString().slice(0, 10);
  }
  const month = String(time.month).padStart(2, "0");
  const day = String(time.day).padStart(2, "0");
  return `${time.year}-${month}-${day}`;
}

function timestamp(time: Time): number {
  if (typeof time === "number") return time;
  const date = businessDate(time);
  return Math.floor(Date.parse(`${date}T00:00:00Z`) / 1000);
}

export function toCanonicalDrawingPoints(points: DrawingPoint[], timeframe: string): DrawingPoint[] {
  const intraday = ["15m", "1h"].includes(normalizeDrawingTimeframe(timeframe));
  return points.map((point) => ({ ...point, time: (intraday ? timestamp(point.time) : businessDate(point.time)) as Time }));
}

export function toChartDrawingPoints(
  points: DrawingPoint[],
  encoding: DrawingTimeEncoding,
  timestampForBusinessDate?: (date: string) => number | null,
): DrawingPoint[] {
  return points.map((point) => ({
    ...point,
    time: (
      encoding === "timestamp"
        ? timestampForBusinessDate?.(businessDate(point.time)) ?? timestamp(point.time)
        : businessDate(point.time)
    ) as Time,
  }));
}
