// VCP / Volatility Contraction Pattern, Weekly (2026-09-01) -- direct
// port of TAOS's SCANNER_REGISTRY["VCP (Weekly)"]. Weekly uptrend stack
// (EMA13 > EMA26 > SMA50, rising SMA40) plus a 3-week contracting
// range; last_range is the most recent weekly high-low range.
export interface VcpWeeklyRow {
  symbol: string;
  close: number;
  ema13: number;
  sma50: number;
  last_range: number;
}

export interface VcpWeeklyResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: VcpWeeklyRow[];
}
