// CSS Scan (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["CSS Scan"]. No liquidity floor (runs on the whole
// universe); rsi5 is today's Wilder RSI(5) (must be > 30 to qualify).
export interface CssRow {
  symbol: string;
  close: number;
  rsi5: number;
  sma50: number;
}

export interface CssResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: CssRow[];
}
