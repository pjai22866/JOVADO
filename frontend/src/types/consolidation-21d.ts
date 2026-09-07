// 21D Consolidation BO (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["21D Consolidation BO"] (scan_21d_consolidation's
// default mode="breakout" branch; the "approaching" watchlist mode is
// a separate feature not exposed through the registry, not ported).
export interface Consolidation21dRow {
  symbol: string;
  close: number;
  high_21d: number;
  vol_x_avg: number;
  range_pct: number;
}

export interface Consolidation21dResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: Consolidation21dRow[];
}
