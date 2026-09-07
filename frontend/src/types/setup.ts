// Setup Scan (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["Setup Scan"]. rsi7_yesterday is yesterday's Wilder
// RSI(7) (must be < 60 to qualify); turnover_cr is 20-day average
// turnover in crores.
export interface SetupRow {
  symbol: string;
  close: number;
  rsi7_yesterday: number;
  turnover_cr: number;
}

export interface SetupResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: SetupRow[];
}
