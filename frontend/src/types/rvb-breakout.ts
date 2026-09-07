// RVB Breakout (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["RVB Breakout"]. A custom smoothed volatility band
// (EMA of close offset by a smoothed mean-abs-deviation) that
// contracted for 4 days before today's fresh breakout above the upper
// band. TAOS's own docstring notes the original formula's market-cap
// filter isn't replicable here (no such data) and is skipped.
export interface RvbBreakoutRow {
  symbol: string;
  close: number;
  upper_band: number;
  lower_band: number;
  band_width_pct: number;
}

export interface RvbBreakoutResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: RvbBreakoutRow[];
}
