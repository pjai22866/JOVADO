// 20 EMA (2026-08-31) -- direct port of TAOS's
// SCANNER_REGISTRY["20 EMA"]. ema20 is the 20-period EMA of close
// (EWM span=20, adjust=False, over full history); chg_pct is today's
// close vs. yesterday's close; volume is today's.
export interface Ema20Row {
  symbol: string;
  close: number;
  ema20: number;
  chg_pct: number;
  volume: number;
}

export interface Ema20Response {
  as_of_date: string | null;
  available_dates: string[];
  rows: Ema20Row[];
}
