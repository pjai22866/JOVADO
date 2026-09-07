// IND Strong Scan (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["IND Strong Scan"]. Strong, liquid uptrend stocks
// (turnover >= 50Cr), no RSI/ATR-state conditions.
export interface IndStrongRow {
  symbol: string;
  close: number;
  turnover_cr: number;
}

export interface IndStrongResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: IndStrongRow[];
}
