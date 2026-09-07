// Cup Pattern / 52w High (2026-08-31) -- direct port of TAOS's
// SCANNER_REGISTRY["Cup Pattern (52w High)"]. high_52w is the 252-day
// (or full-history, if shorter) rolling high; below_high_pct is how far
// today's close sits below it; vol_x_avg is today's volume / the prior
// 20-day average.
export interface CupPatternRow {
  symbol: string;
  close: number;
  high_52w: number;
  below_high_pct: number;
  vol_x_avg: number;
}

export interface CupPatternResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: CupPatternRow[];
}
