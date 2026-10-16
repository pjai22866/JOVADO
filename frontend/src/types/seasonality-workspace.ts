export type SeasonalityDirection = "positive" | "negative";

export interface SeasonalityWorkspaceRow {
  symbol: string;
  company_name: string | null;
  sector: string | null;
  years: number;
  evidence_tier: "ESTABLISHED" | "USABLE" | "EMERGING" | "INSUFFICIENT";
  avg_return: number;
  median_return: number;
  win_rate: number;
  worst_return: number;
  best_return: number;
  volatility: number | null;
  price: {
    close: number;
    change_pct: number | null;
    data_as_of: string;
  } | null;
  delivery: {
    status: "READY" | "STALE" | "UNAVAILABLE";
    data_as_of: string | null;
    today_pct: number | null;
    avg_5d_pct: number | null;
    avg_20d_pct: number | null;
    baseline_trend: string;
    short_trend: string;
    volume: { vs_own_20d: number | null; label: string };
    liquidity: { today_turnover: number | null; avg_turnover_20d: number | null };
    obv: { trend: string; divergence: string };
    delivery_signal: { divergence: string; observation: string };
  } | null;
  fno: {
    status: "READY" | "UNAVAILABLE";
    eligible: boolean | null;
    data_as_of: string | null;
  };
  gcd: {
    status: "READY" | "NO_CYCLE";
    data_as_of: string | null;
    state?: string | null;
    start_date?: string | null;
    days_to_window?: number | null;
    sample_years?: number | null;
    win_rate_pct?: number | null;
    daily_alignment?: string | null;
    weekly_alignment?: string | null;
  };
  seasonal_window: Array<{
    month: number;
    month_name: string;
    years: number;
    avg_return: number | null;
    win_rate: number | null;
  }>;
}

export interface SeasonalityWorkspaceResponse {
  month: number;
  month_name: string;
  direction: SeasonalityDirection;
  filters: {
    min_years: number;
    min_win_rate: number;
    min_average_return: number;
  };
  coverage: {
    observations: number;
    symbols: number;
    first_year: number | null;
    last_year: number | null;
    history_through: string | null;
  };
  match_count: number;
  matches: SeasonalityWorkspaceRow[];
}
