import type { ChartBar, ChartTimeframe, DailyCandleContextInfo, StockProfileOverview } from "@/types/stock-profile";
import type { NumericValue, ResearchTimeframe, SymbolResearchResponse } from "@/types/research-v2";

export type ResearchPageOverview = Pick<
  StockProfileOverview,
  "symbol" | "name" | "price" | "sector" | "fundamentals" | "has_intraday" | "delivery" | "seasonality" | "oi_summary"
> & { daily_candle_context: DailyCandleContextInfo | null };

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

function optionalNumeric(value: NumericValue | null): number | null {
  return value === null ? null : numeric(value);
}

function formatMarketCap(value: number | null): string | null {
  if (value === null) return null;
  const crore = value / 10_000_000;
  if (crore >= 100_000) return `₹${(crore / 100_000).toFixed(2)}L Cr`;
  return `₹${crore.toLocaleString("en-IN", { maximumFractionDigits: 0 })} Cr`;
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
  const company = response.supplemental.company;
  const delivery = response.report.reports.delivery_volume.delivery;
  const deliverySource = response.supplemental.sources.find((source) => source.name === "DELIVERY");
  const seasonality = response.report.reports.seasonality;
  const fno = response.report.reports.fno_context;
  const fnoSource = response.supplemental.sources.find((source) => source.name === "FNO");
  const contextVerdicts = response.report.reports.context_verdicts;
  const dailyFormation = response.report.reports.candle_formations.timeframes.find((frame) => frame.timeframe === "D");
  const expiryOpenInterest = fno?.status === "READY"
    ? fno.futures.expiries.reduce((sum, expiry) => sum + expiry.open_interest, 0)
    : null;

  return {
    symbol: response.report.symbol,
    name: company.name,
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
    sector: { sector: company.sector, industry: company.industry },
    fundamentals: {
      market_cap: company.market_cap,
      market_cap_str: formatMarketCap(company.market_cap),
      pe_ratio: optionalNumeric(company.trailing_pe),
      pb_ratio: optionalNumeric(company.price_to_book),
      dividend_yield: optionalNumeric(company.dividend_yield),
      beta: optionalNumeric(company.beta),
    },
    has_intraday: response.charts.some((frame) => (frame.timeframe === "1H" || frame.timeframe === "15m") && frame.available),
    delivery: {
      status: delivery.status,
      reason: delivery.reason,
      data_through: deliverySource?.data_through ?? null,
      today_pct: optionalNumeric(delivery.current_delivery_pct),
      avg_5d: optionalNumeric(delivery.recent_delivery_pct),
      avg_20d: optionalNumeric(delivery.baseline_delivery_pct),
      shock: false,
      sparkline: [],
      institutional: {
        score: 0,
        grade: "UNKNOWN",
        obv_trend: "UNAVAILABLE",
        delivery_trend: "UNAVAILABLE",
        factors: [],
      },
      verdict: contextVerdicts.delivery,
    },
    seasonality: (seasonality?.profiles ?? []).flatMap((profile) => {
      if (
        profile.mean_return_pct === null ||
        profile.median_return_pct === null ||
        profile.positive_frequency_pct === null
      ) return [];
      return [{
        month: profile.month,
        avg_return: numeric(profile.mean_return_pct),
        median_return: numeric(profile.median_return_pct),
        win_rate: numeric(profile.positive_frequency_pct),
        years: profile.sample_size,
        month_name: profile.month_name,
        status: profile.status,
        sample_tier: profile.sample_tier,
      }];
    }),
    oi_summary: {
      available: expiryOpenInterest !== null,
      status: fno?.status ?? "UNAVAILABLE",
      eligibility: fno?.eligibility ?? "UNKNOWN",
      reason: fno?.reason ?? fno?.futures.reason ?? "F&O context was not provided",
      as_of: fno?.futures.confirmed_date ?? fnoSource?.data_through ?? undefined,
      latest_oi: expiryOpenInterest ?? undefined,
      verdict: contextVerdicts.fno,
    },
    daily_candle_context: dailyFormation
      ? {
          status: dailyFormation.status,
          confirmed_through: dailyFormation.confirmed_through,
          anatomy: dailyFormation.latest_anatomy
            ? {
                direction: dailyFormation.latest_anatomy.direction,
                body_class: dailyFormation.latest_anatomy.body_class,
                body_ratio: numeric(dailyFormation.latest_anatomy.body_ratio),
                upper_wick_ratio: numeric(dailyFormation.latest_anatomy.upper_wick_ratio),
                lower_wick_ratio: numeric(dailyFormation.latest_anatomy.lower_wick_ratio),
                close_location_ratio: numeric(dailyFormation.latest_anatomy.close_location_ratio),
                range_atr: optionalNumeric(dailyFormation.latest_anatomy.range_atr),
              }
            : null,
          primary_pattern: dailyFormation.primary_pattern,
          developing_patterns: dailyFormation.developing_patterns,
          reason: dailyFormation.reason,
        }
      : null,
  };
}
