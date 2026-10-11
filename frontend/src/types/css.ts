// Updated CSS Scan — user-verified Chartink rule. It records prior-day
// RSI(7) and 20-day turnover, the evidence used by the scanner.
export interface CssRow {
  symbol: string;
  close: number;
  rsi7_yesterday: number;
  turnover_cr: number;
}

export interface CssResponse {
  as_of_date: string | null;
  available_dates: string[];
  rows: CssRow[];
}
