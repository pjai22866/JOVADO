// SR Trading / S Wave (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["SR Trading (S Wave)"]. Multi-timeframe RSI(9)
// confluence: daily, weekly, and monthly RSI(9) all above their own
// WMA(21)-of-RSI, all rising, all above 50.
export interface SrSwaveRow {
  symbol: string;
  close: number;
  rsi9_daily: number;
  rsi9_weekly: number;
  rsi9_monthly: number;
}

export interface SrSwaveResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: SrSwaveRow[];
}
