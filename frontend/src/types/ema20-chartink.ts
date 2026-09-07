// 20 EMA Pullback / Chartink (2026-09-01) -- direct port of TAOS's
// SCANNER_REGISTRY["20 EMA Pullback (Chartink)"]. TAOS substitutes a
// turnover + delivery-% floor for the original Chartink formula's
// buyer/seller-initiated-trades order-flow filter (tick data unavailable) --
// TAOS's own proxy, preserved as-is.
export interface Ema20ChartinkRow {
  symbol: string;
  close: number;
  ema20: number;
  chg_pct: number;
  deliv_pct: number;
  turnover_cr: number;
}

export interface Ema20ChartinkResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: Ema20ChartinkRow[];
}
