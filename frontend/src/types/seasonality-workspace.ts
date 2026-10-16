export type SeasonalityDirection = "positive" | "negative";

export interface SeasonalityWorkspaceRow {
  symbol: string;
  years: number;
  avg_return: number;
  median_return: number;
  win_rate: number;
  worst_return: number;
  best_return: number;
  volatility: number | null;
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
