import type { SnapshotOutcome } from "./stock-profile";

export type TriggerType = "shock_ratio" | "abs_delivery" | "both";

export interface PatternAlertRow {
  symbol: string;
  trigger_type: TriggerType;
  shock_ratio: number | null;
  delivery_pct: number | null;
  match_date: string;
  distance: number;
  // Above-SMA filters (2026-08-27) -- raw values, not a precomputed
  // boolean; the close > sma_X comparison lives in the backend's
  // read-time query (get_pattern_alerts_page), not here. null sma_50/
  // sma_200 means the symbol doesn't have 50/200 bars of history yet.
  close: number;
  sma_50: number | null;
  sma_200: number | null;
  // Scan Recurrence Tracking (2026-08-27) -- distinct days this symbol
  // has appeared in Pattern Alerts within the trailing 30 days
  // (inclusive of this row's own date). notable_recurrence is the
  // backend's own threshold (>= 5, calibrated against the real
  // distribution -- see pattern_alerts.py's RECURRENCE_NOTABLE_THRESHOLD),
  // not something the frontend should re-derive.
  recurrence_30d: number;
  notable_recurrence: boolean;
  outcome: SnapshotOutcome;
}

export interface PatternAlertsResponse {
  legacy_reference?: PatternAlertRow[];
  calculation_note?: string;
  engine_version?: string;
  as_of_date: string | null;
  available_dates: string[];
  tier1: PatternAlertRow[];
  tier2: PatternAlertRow[];
}
