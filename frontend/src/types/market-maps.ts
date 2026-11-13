export type MarketMapMode = "market" | "fno" | "delivery";

export interface OfficialIndexMembership {
  index_name: string;
  category: string | null;
}

export interface MarketMapAvailability {
  key: "prices" | "fo_oi" | "fo_candles" | "fii_dii";
  label: string;
  as_of: string | null;
  rows: number;
  symbols: number | null;
  available: boolean;
}

interface SharedMapRow {
  symbol: string;
  as_of: string;
  close: number | null;
  volume: number;
  memberships: OfficialIndexMembership[];
  primary_group: string;
}

export interface MarketMapPriceRow extends SharedMapRow {
  return_pct: number | null;
  turnover: number;
  delivery_pct: number | null;
  delivery_volume: number | null;
  delivery_value: number | null;
  delivery_average_5d: number | null;
  delivery_average_10d: number | null;
  delivery_average_20d: number | null;
  delivery_quantity_ratio?: number | null;
  delivery_shock: number | null;
  delivery_consistency: "RISING" | "FALLING" | "MIXED" | "INSUFFICIENT_HISTORY";
  delivery_observation_days: number;
  volume_average_20d: number | null;
  volume_shock: number | null;
  turnover_average_20d: number | null;
}

export interface MarketMapFnoRow extends SharedMapRow {
  expiry: string;
  open_interest: number | null;
  open_interest_change: number | null;
  price_change_pct: number | null;
  open_interest_change_pct: number | null;
  positioning: "LONG_BUILDUP" | "SHORT_BUILDUP" | "SHORT_COVERING" | "LONG_UNWINDING" | "NO_MATERIAL_CHANGE" | "UNAVAILABLE";
}

export type MarketMapRow = MarketMapPriceRow | MarketMapFnoRow;

export interface MarketMapResponse {
  mode: MarketMapMode;
  days: number | null;
  as_of: string | null;
  source: string;
  universe_count: number;
  row_count: number;
  summary: Record<string, number>;
  availability: MarketMapAvailability[];
  rows: MarketMapRow[];
  generated_at: string;
}
