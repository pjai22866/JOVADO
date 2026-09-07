// 3-Week Tight Close (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["3-Week Tight Close"]. close_range_3w_pct is how
// tightly the last 3 weekly closes cluster; vs_63d_low_pct is the gain
// vs. the close exactly 63 trading days ago.
export interface TightClose3wRow {
  symbol: string;
  close: number;
  close_range_3w_pct: number;
  vs_63d_low_pct: number;
}

export interface TightClose3wResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: TightClose3wRow[];
}
