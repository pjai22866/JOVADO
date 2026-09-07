// VCP / Volatility Contraction Pattern, Daily (2026-09-01) -- direct
// port of TAOS's SCANNER_REGISTRY["VCP (Daily)"]. Same rule set as VCP
// (Weekly) but on daily bars: uptrend stack (EMA13 > EMA26 > SMA50,
// rising SMA40) plus a 4-day contracting range.
export interface VcpDailyRow {
  symbol: string;
  close: number;
  ema13: number;
  sma50: number;
  last_range: number;
}

export interface VcpDailyResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: VcpDailyRow[];
}
