import type { DeliveryState, Divergence, ObvTrend } from "./all-index";

// Scan Hub "All Matches" (2026-09-02, columns redesigned 2026-09-03) --
// unified, symbol-first view aggregating all 20 scanners' latest
// results. Deliberately NOT a composite/weighted score: matched_count
// is a transparent count of independent scanner hits ("X / 20").
// `scanners` (which scanner names matched) is still returned by the API
// -- comes free from the same GROUP BY that produces matched_count --
// but per the approved redesign the table itself no longer renders it
// as a column.
//
// ltp/chg_pct/rsi (2026-09-03): EOD close, not a live intraday quote --
// confirmed with Jaimin, keeps this consistent with every other
// once-daily precomputed field on this page (see
// compute_scan_hub_context.py's docstring).
export interface AllMatchesRow {
  symbol: string;
  matched_count: number;
  scanners: string[];
  ltp: number | null;
  chg_pct: number | null;
  rsi: number | null;
  sector: string | null;
  obv_trend: ObvTrend | null;
  divergence: Divergence | null;
  deliv_pct: number | null;
  deliv_avg_20d: number | null;
  deliv_state: DeliveryState | null;
  seasonality_return: number | null;
  seasonality_win_rate: number | null;
  seasonality_years: number | null;
}

export interface AllMatchesResponse {
  as_of_date: string | null;
  scanners_run: number;
  active_scanners: number;
  total_hits: number;
  most_matches: number;
  rows: AllMatchesRow[];
}
