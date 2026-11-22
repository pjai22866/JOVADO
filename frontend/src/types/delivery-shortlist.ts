export type DeliveryShortlistCategory = "BULLISH" | "BEARISH" | "EARLY_WATCH" | "MIXED_PENDING";
export interface DeliveryShortlistCheck {
  key: string;
  label: string;
  status: "PASS" | "FAIL" | "PENDING";
  detail: string;
}
export interface DeliveryShortlistRow {
  windows: Record<string, DeliveryWindow>;
  blocks: DeliveryWindow[];
  continuity: DeliveryContinuity;
  price_returns: Record<string, number | null>;
  delivery_chart: { date: string; [key: string]: number | string | null }[];
  review_category: string;
  sector: string;
  seasonality: { month: number; status: string; average_return?: number | null; years: number; win_rate?: number | null; last_year?: number };
  daily_structure?: string | null;
  weekly_trend?: string | null;
  weekly_as_of?: string | null;
  symbol: string;
  name: string | null;
  as_of?: string | null;
  category: DeliveryShortlistCategory;
  label: string;
  direction: string;
  data_status: string;
  reasons: string[];
  close?: number | null;
  change_pct?: number | null;
  sma20?: number | null;
  sma50?: number | null;
  bullish_price?: boolean | null;
  bearish_price?: boolean | null;
  quantity_ratio?: number | null;
  volume_ratio?: number | null;
  delivery_pct?: number | null;
  delivery_quantity?: number | null;
  quantity_source?: string | null;
  weighted_20d_pct?: number | null;
  turnover_cr?: number | null;
  average_turnover_cr?: number | null;
  obv_trend?: string | null;
  divergence?: string | null;
  divergence_note?: string | null;
  series?: string | null;
  regime?: string;
  bullish_checks: DeliveryShortlistCheck[];
  bearish_checks: DeliveryShortlistCheck[];
  matched_checks: string[];
  remaining_checks: string[];
}
export interface DeliveryShortlistResponse {
  engine_version: string;
  status: string;
  as_of: string | null;
  expected_session: string | null;
  generated_at: string;
  universe: string;
  universes?: string[];
  delivery_rotation?: { previous_session: string | null; sectors: {sector: string; change_pp: number | null; rotation: string; previous_sustained: number | null; previous_evaluated: number | null}[]; note: string };
  sector_radar?: { sector: string; total: number; evaluated: number; sustained: number; pending: number }[];
  scope: string;
  message: string;
  labels: Record<DeliveryShortlistCategory, string>;
  counts: Record<string, number>;
  coverage: { total?: number; evaluated?: number; pending?: number; stale?: number; not_applicable?: number };
  rows: DeliveryShortlistRow[];
}
export interface DeliveryWindow { start: string | null; end: string | null; sessions: number; available: number; weighted_pct: number | null; average_quantity: number | null; average_volume: number | null; estimated_sessions: number; status: string }
export interface DeliveryContinuity { label: string; short_trend: string; long_trend: string; above_baseline_days: number; checked_days: number; required_days: number; largest_day_share_pct: number | null; recent_volume_ratio: number | null; note: string }
