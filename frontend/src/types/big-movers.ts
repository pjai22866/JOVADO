// Big Movers (2026-08-31) -- direct port of TAOS's
// SCANNER_REGISTRY["Big Movers"]. x_from_low is close / 126-day low
// (>1.7 to qualify); turnover_cr is the 50-day average turnover in
// crores of rupees.
export interface BigMoversRow {
  symbol: string;
  close: number;
  low_126d: number;
  x_from_low: number;
  turnover_cr: number;
}

export interface BigMoversResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: BigMoversRow[];
}
