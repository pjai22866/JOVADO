// Inside Bar (2026-08-27) -- direct port of TAOS's
// SCANNER_REGISTRY["Inside Bar"]. today_range/prev_range are each
// day's high-low, not a signed move; volume is today's.
export interface InsideBarRow {
  symbol: string;
  close: number;
  today_range: number;
  prev_range: number;
  volume: number;
}

export interface InsideBarResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: InsideBarRow[];
}
