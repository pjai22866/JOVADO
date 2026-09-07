// IPO / New Listings (2026-08-31) -- direct port of TAOS's
// SCANNER_REGISTRY["IPO / New Listings"]. days_listed is the symbol's
// total trading-day history length (fewer than 120 = recent listing).
export interface IpoRow {
  symbol: string;
  close: number;
  days_listed: number;
}

export interface IpoResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: IpoRow[];
}
