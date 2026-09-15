import type { ChartBar, ChartTimeframe, StockProfileOverview } from "@/types/stock-profile";
import type { NumericValue, ResearchTimeframe, SymbolResearchResponse } from "@/types/research-v2";

export type ResearchPageOverview = Pick<
  StockProfileOverview,
  "symbol" | "name" | "price" | "sector" | "fundamentals" | "has_intraday" | "delivery" | "seasonality" | "oi_summary"
>;

export type CanonicalChartSeries = Partial<Record<ChartTimeframe, ChartBar[]>>;

const CHART_TIMEFRAME: Record<ResearchTimeframe, ChartTimeframe> = {
  M: "1m",
  W: "1w",
  D: "1d",
  "1H": "1h",
  "15m": "15m",
};

function numeric(value: NumericValue): number {
  return typeof value === "number" ? value : Number(value);
}

function ema(values: number[], period: number): Array<number | null> {
  const result: Array<number | null> = Array(values.length).fill(null);
  if (values.length < period) return result;
  let current = values.slice(0, period).reduce((sum, value) => sum + value, 0) / period;
  result[period - 1] = current;
  const alpha = 2 / (period + 1);
  for (let index = period; index < values.length; index += 1) {
    current = (values[index] * alpha) + (current * (1 - alpha));
    result[index] = current;
  }
  return result;
}

function rsi(values: number[], period = 14): Array<number | null> {
  const result: Array<number | null> = Array(values.length).fill(null);
  if (values.length <= period) return result;
  let averageGain = 0;
  let averageLoss = 0;
  for (let index = 1; index <= period; index += 1) {
    const change = values[index] - values[index - 1];
    averageGain += Math.max(change, 0);
    averageLoss += Math.max(-change, 0);
  }
  averageGain /= period;
  averageLoss /= period;
  result[period] = averageLoss === 0 ? 100 : 100 - (100 / (1 + (averageGain / averageLoss)));
  for (let index = period + 1; index < values.length; index += 1) {
    const change = values[index] - values[index - 1];
    averageGain = ((averageGain * (period - 1)) + Math.max(change, 0)) / period;
    averageLoss = ((averageLoss * (period - 1)) + Math.max(-change, 0)) / period;
    result[index] = averageLoss === 0 ? 100 : 100 - (100 / (1 + (averageGain / averageLoss)));
  }
  return result;
}

function bollinger(values: number[], period = 20) {
  const upper: Array<number | null> = Array(values.length).fill(null);
  const mid: Array<number | null> = Array(values.length).fill(null);
  const lower: Array<number | null> = Array(values.length).fill(null);
  for (let index = period - 1; index < values.length; index += 1) {
    const window = values.slice(index - period + 1, index + 1);
    const mean = window.reduce((sum, value) => sum + value, 0) / period;
    const variance = window.reduce((sum, value) => sum + ((value - mean) ** 2), 0) / period;
    const deviation = Math.sqrt(variance);
    mid[index] = mean;
    upper[index] = mean + (2 * deviation);
    lower[index] = mean - (2 * deviation);
  }
  return { upper, mid, lower };
}

export function buildCanonicalChartSeries(response: SymbolResearchResponse): CanonicalChartSeries {
  const result: CanonicalChartSeries = {};
  for (const frame of response.charts) {
    const raw = frame.bars.map((bar) => ({
      date: frame.timeframe === "1H" || frame.timeframe === "15m"
        ? Math.floor(new Date(bar.date).getTime() / 1000)
        : bar.date,
      open: numeric(bar.open),
      high: numeric(bar.high),
      low: numeric(bar.low),
      close: numeric(bar.close),
      volume: bar.volume,
    }));
    const closes = raw.map((bar) => bar.close);
    const ema9 = ema(closes, 9);
    const ema20 = ema(closes, 20);
    const ema50 = ema(closes, 50);
    const ema200 = ema(closes, 200);
    const rsi14 = rsi(closes);
    const bands = bollinger(closes);
    let cumulativeTypicalVolume = 0;
    let cumulativeVolume = 0;

    result[CHART_TIMEFRAME[frame.timeframe]] = raw.map((bar, index) => {
      if (bar.volume !== null) {
        cumulativeTypicalVolume += (((bar.high + bar.low + bar.close) / 3) * bar.volume);
        cumulativeVolume += bar.volume;
      }
      return {
        ...bar,
        deliv_pct: null,
        rsi: rsi14[index],
        ema_9: ema9[index],
        ema_20: ema20[index],
        ema_50: ema50[index],
        ema_200: ema200[index],
        vwap: cumulativeVolume > 0 ? cumulativeTypicalVolume / cumulativeVolume : null,
        bb_upper: bands.upper[index],
        bb_mid: bands.mid[index],
        bb_lower: bands.lower[index],
      };
    });
  }
  return result;
}

export function buildResearchPageOverview(response: SymbolResearchResponse): ResearchPageOverview {
  const daily = response.charts.find((frame) => frame.timeframe === "D")?.bars ?? [];
  const recent = daily.slice(-252);
  const latest = recent.at(-1);
  if (!latest) throw new Error("Canonical Research snapshot has no Daily price bar.");
  const previous = recent.at(-2);
  const close = response.report.reports.support_resistance.spot === null
    ? numeric(latest.close)
    : numeric(response.report.reports.support_resistance.spot);
  const previousClose = previous ? numeric(previous.close) : null;
  const high52w = Math.max(...recent.map((bar) => numeric(bar.high)));
  const low52w = Math.min(...recent.map((bar) => numeric(bar.low)));

  return {
    symbol: response.report.symbol,
    name: null,
    price: {
      close,
      date: response.report.exchange_session_date,
      change_pct: previousClose === null ? null : ((close - previousClose) / previousClose) * 100,
      open: numeric(latest.open),
      high: numeric(latest.high),
      low: numeric(latest.low),
      prev_close: previousClose,
      high_52w: high52w,
      low_52w: low52w,
      history_sessions: daily.length,
    },
    sector: { sector: null, industry: null },
    fundamentals: {
      market_cap: null,
      market_cap_str: null,
      pe_ratio: null,
      pb_ratio: null,
      dividend_yield: null,
      beta: null,
    },
    has_intraday: response.charts.some((frame) => (frame.timeframe === "1H" || frame.timeframe === "15m") && frame.available),
    delivery: {
      today_pct: null,
      avg_5d: null,
      avg_20d: null,
      shock: false,
      sparkline: [],
      institutional: {
        score: 0,
        grade: "UNKNOWN",
        obv_trend: "UNAVAILABLE",
        delivery_trend: "UNAVAILABLE",
        factors: [],
      },
    },
    seasonality: [],
    oi_summary: { available: false },
  };
}
