import type { Time } from "lightweight-charts";

// Persisted drawing tools on lightweight-charts instances -- built on
// the library's own native Plugins/Primitives API (no third-party
// drawing package; see the build brief this was scoped from).
export type DrawingToolType = "trendline" | "horizontal_line" | "rectangle" | "fib_retracement";

// "quicklook" is shared across every QuickLookChart call site (Indices
// drilldown, Trend Analyzer, Scan Hub inline row chart) since they're
// one component/data source -- a drawing placed from any of the three
// shows up in the others for the same symbol+timeframe. "stock_profile"
// is PriceChart's own bucket, kept separate (different data source,
// different pane layout). Approved 2026-09-03.
export type ChartContext = "quicklook" | "stock_profile" | "chart_intelligence";

export interface DrawingPoint {
  // Whatever coordinateToTime() returned for the series it was placed
  // on -- numeric UTCTimestamp for intraday, business-day "yyyy-mm-dd"
  // string for daily+ (QuickLookChart's own barTime() split, and how
  // PriceChart's bars are keyed). Round-tripped opaquely: never
  // constructed by hand, only read from coordinateToTime() and fed back
  // into timeToCoordinate() later.
  time: Time;
  price: number;
}

// Tool-specific fields (e.g. a future line-color override) live inside
// this same opaque bag rather than as new DB columns -- mirrors
// ChartDrawing.data being JSONB server-side.
export interface DrawingData {
  points: DrawingPoint[];
}

export interface ChartDrawing {
  id: string;
  symbol: string;
  timeframe: string;
  chart_context: ChartContext;
  tool_type: DrawingToolType;
  data: DrawingData;
  created_at: string;
  updated_at: string;
}
