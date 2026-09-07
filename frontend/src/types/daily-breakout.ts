// Daily Breakout (2026-08-31) -- direct port of TAOS's
// SCANNER_REGISTRY["Daily Breakout"]. high_20d is the 20-trading-day
// close high BEFORE today; vol_x_avg is today's volume / the same
// 20-day average volume (both excluding today).
export interface DailyBreakoutRow {
  symbol: string;
  close: number;
  high_20d: number;
  vol_x_avg: number;
}

export interface DailyBreakoutResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: DailyBreakoutRow[];
}
