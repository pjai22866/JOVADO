export type DataHealthStatus = "READY" | "STALE" | "PARTIAL" | "UNAVAILABLE" | "PENDING" | "REVIEW" | "PASS" | "FAIL";

export interface DataHealthComponent {
  key: string;
  label: string;
  status: DataHealthStatus;
  as_of: string | null;
  detail: string;
  source: string;
}

export interface DataHealthCheck {
  key: string;
  label: string;
  status: "PASS" | "FAIL" | "REVIEW";
  detail: string;
}

export interface DataHistoryCoverage {
  key: string;
  label: string;
  from: string | null;
  to: string | null;
  years: number | null;
  symbols: number;
  rows: number;
  sessions: number | null;
  detail: string;
}

export interface DataHealthGap {
  key: string;
  label: string;
  value: string;
  status: "PASS" | "REVIEW";
  detail: string;
}

export interface DataHealthAlignment {
  key: string;
  label: string;
  reference: string | null;
  observed: string | null;
  status: "PASS" | "REVIEW";
  detail: string;
}

export interface DataRefreshHistory {
  run_id: string;
  market_date: string;
  status: string;
  completed_at: string | null;
  source: string;
  message: string | null;
}

export interface GcdHistoryCoverage {
  as_of: string;
  universe_count: number;
  analysed_count: number;
  candidate_count: number;
  insufficient_history_count: number;
  stale_data_count: number;
  no_window_count: number;
  processing_error_count: number;
  daily_history: string;
  note: string;
}

export interface DataOutputReadiness {
  key: string;
  label: string;
  status: "PASS" | "REVIEW";
  requires: string;
  detail: string;
}

export interface DataAcquisitionPlan {
  key: string;
  label: string;
  status: "AUTOMATIC" | "OPTIONAL" | "REVIEW";
  scope: string;
  detail: string;
}

export interface DataHealthResponse {
  status: "READY" | "REVIEW" | "UNAVAILABLE";
  message: string;
  reason?: string;
  checked_at?: string;
  last_completed_refresh?: {market_date:string;completed_at:string} | null;
  freshness: {
    expected_market_date: string | null;
    latest_price_date: string | null;
    fresh: boolean;
    reason: string | null;
  };
  last_refresh?: {
    market_date: string | null;
    status: string;
    started_at: string | null;
    completed_at: string | null;
  };
  components: DataHealthComponent[];
  reconciliation: { status: "PASS" | "REVIEW" | "UNAVAILABLE"; checks: DataHealthCheck[] };
  audit: {
    raw_file: { market_date?: string | null; status: "READY" | "UNAVAILABLE"; path?: string | null; sha256?: string | null; bytes?: number | null; reason?: string | null };
    backup: { status: "READY" | "PENDING" | "UNAVAILABLE"; latest: string | null; latest_at?: number | null; count: number; last_known_good?: boolean; reason?: string | null; restore_test?: {status:string;price_rows:number;sha256:string;checked_at:string}|null };
  };
  history_coverage: DataHistoryCoverage[];
  history_bands?: Record<"under_1y" | "1_to_3y" | "3_to_5y" | "5_to_7y" | "7y_plus", number>;
  gaps: DataHealthGap[];
  alignment: DataHealthAlignment[];
  run_history: DataRefreshHistory[];
  gcd_history: GcdHistoryCoverage | null;
  output_readiness: DataOutputReadiness[];
  acquisition_plan: DataAcquisitionPlan[];
}

export interface LatestCashDataRow {
  symbol: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  delivery_pct: number | null;
}

export interface LatestCashDataResponse {
  available: boolean;
  as_of: string | null;
  total: number;
  rows: LatestCashDataRow[];
  message: string;
}
