// Prev 3-Week Tight Base (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["Prev 3W Tight Base"]. ratio_3w is the 3-completed-
// weeks high/low ratio (< 1.15 to qualify); range_3w_pct is that range
// as a percent of the average close. Includes a relative-strength
// check against Chartink's own frozen index constants (not live data).
export interface TightBase3wRow {
  symbol: string;
  close: number;
  ratio_3w: number;
  range_3w_pct: number;
}

export interface TightBase3wResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: TightBase3wRow[];
}
