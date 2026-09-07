export type DeliveryState = "high" | "mid" | "low" | "-";
export type ObvTrend = "Rising" | "Falling" | "-";
export type Divergence = "NONE" | "BULLISH" | "BEARISH";

export interface IndexConstituentRow {
  symbol: string;
  ltp: number;
  chg_pct: number | null;
  sector: string | null;
  industry: string | null;
  rsi: number | null;
  sma50_pct: number | null;
  high_52w: number | null;
  low_52w: number | null;
  deliv_pct: number | null;
  deliv_avg_20d: number | null;
  deliv_state: DeliveryState;
  obv_trend: ObvTrend;
  divergence: Divergence;
  seasonality_return: number | null;
  seasonality_win_rate: number | null;
  seasonality_years: number;
}

export interface IndexConstituentsResponse {
  index_name: string;
  category: string | null;
  ticker: string | null;
  constituent_count: number;
  stocks: IndexConstituentRow[];
}

// Candle SIZE, not a date window -- redesigned 2026-08-21 to match
// PriceChart/TradingView's own convention (continuous, pannable/zoomable
// history per size) instead of the earlier "1d=today-only,
// 1w=last-7-days" model. See quicklook_chart.py for the depth-per-size
// table this maps to.
// "15m" replaced "5m" as the finest exposed size (2026-08-22) -- matches
// trend_analyzer.py's own _TIMEFRAMES 1:1, which the cross-timeframe S/R
// confluence overlay in QuickLookChart depends on.
export type QuicklookTimeframe = "15m" | "1h" | "1d" | "1w" | "1m";

export interface QuicklookBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  // Rendered by QuickLookChart's optional Volume histogram pane (stock
  // only, 2026-08-22) and reused by trend_analyzer.py's volume-
  // confirmation check off the same fetch layer. May be null for an
  // index (no meaningful volume of its own).
  volume?: number | null;
  // Stock responses only (indices don't get these -- see quicklook_chart.py).
  ema_9?: number | null;
  ema_20?: number | null;
  ema_50?: number | null;
  ema_200?: number | null;
  vwap?: number | null;
  bb_upper?: number | null;
  bb_mid?: number | null;
  bb_lower?: number | null;
}

// Shared response shape for both the index and stock quicklook-chart
// endpoints (backend/app/engines/research/quicklook_chart.py) -- never
// an exception for "no data", so a candle size with nothing available
// renders as an honest faded/disabled toggle state, not an error.
export interface QuicklookChartResponse {
  available: boolean;
  bars?: QuicklookBar[];
  source?: "upstox_live" | "prices";
  reason?: "not_connected" | "not_available";
}
