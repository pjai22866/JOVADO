// Shoot From Demand Zone (2026-08-31) -- direct port of TAOS's
// SCANNER_REGISTRY["Shoot From Demand Zone"]. today_gain_pct is
// today's close-to-close gain; prev_chg_pct / prev2_chg_pct are the
// prior two days' close-to-close moves (unsigned).
export interface ShootDemandRow {
  symbol: string;
  close: number;
  today_gain_pct: number;
  prev_chg_pct: number;
  prev2_chg_pct: number;
}

export interface ShootDemandResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: ShootDemandRow[];
}
