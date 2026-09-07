// PPC / Power Candle (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["PPC Scan"]. close_pos is where today's close sits
// within the day's range (0-1, >0.65 required); vol_x_avg is today's
// volume vs. its 20-day average; turnover_cr is 50-day average
// turnover in crores.
export interface PpcRow {
  symbol: string;
  close: number;
  close_pos: number;
  vol_x_avg: number;
  turnover_cr: number;
}

export interface PpcResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: PpcRow[];
}
