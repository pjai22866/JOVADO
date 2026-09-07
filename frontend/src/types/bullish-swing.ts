// Bullish Swing Trading (2026-09-01) -- direct port of the replicable
// parts of TAOS's SCANNER_REGISTRY["Bullish Swing Trading"]. TAOS's own
// docstring: market-cap and F&O-group filters from the original
// Chartink formula aren't replicable (no such data), so more
// small-caps appear than the real Chartink screen would show -- TAOS's
// documented limitation, preserved as-is.
export interface BullishSwingRow {
  symbol: string;
  close: number;
  pct_of_250d_high: number;
  ema10: number;
  ema50: number;
}

export interface BullishSwingResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: BullishSwingRow[];
}
