import type { ResearchTimeframeChart } from "../types/research-v2.ts";
import type { LiveChartQuote } from "../types/chart-intelligence.ts";

export const finite = (value: unknown): number | null => {
  if (value == null || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
};

export function rangePosition(price: number, low: number, high: number): number | null {
  return high > low ? Math.max(0, Math.min(100, (price - low) / (high - low) * 100)) : null;
}

export function displayResearchDate(value: string | null | undefined): string {
  const match = value?.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return match ? `${match[3]}-${match[2]}-${match[1]}` : "Not supplied";
}

export function ownershipPeriod(date: string): "Quarter-end" | "Interim filing" {
  return /-(03-31|06-30|09-30|12-31)$/.test(date) ? "Quarter-end" : "Interim filing";
}

export function simpleResearchSummary(change: number | null, volumeRatio: number | null, position: number | null): string {
  const price = change == null ? "Price change unavailable" : Math.abs(change) < 0.1 ? `Price broadly flat (${change >= 0 ? "+" : ""}${change.toFixed(2)}%)` : `Price ${change > 0 ? "up" : "down"} ${Math.abs(change).toFixed(2)}%`;
  const difference = volumeRatio == null ? null : Math.round(Math.abs(volumeRatio - 1) * 100);
  const volume = difference == null ? "volume comparison unavailable" : difference < 1 ? "volume near its usual level" : `volume ${difference}% ${volumeRatio! > 1 ? "above" : "below"} its usual level`;
  const location = position == null ? "" : `; price in the ${position < 33 ? "lower" : position > 67 ? "upper" : "middle"} part of the day’s range`;
  return `${price}; ${volume}${location}.`;
}

export function snapshotMetrics(bars: ResearchTimeframeChart["bars"]) {
  const confirmed = bars.filter(b => b.state === "CONFIRMED" && Number(b.close) > 0).slice().sort((a, b) => a.date.localeCompare(b.date));
  const latest = confirmed.at(-1);
  if (!latest) return null;
  const end = new Date(latest.date);
  const start = new Date(end); start.setUTCFullYear(start.getUTCFullYear() - 1);
  const year = confirmed.filter(b => new Date(b.date).getTime() >= start.getTime());
  const low = Math.min(...year.map(b => Number(b.low)));
  const high = Math.max(...year.map(b => Number(b.high)));
  const returns = confirmed.slice(-21).slice(1).map((b, i) => Math.log(Number(b.close) / Number(confirmed.slice(-21)[i].close)));
  const mean = returns.reduce((a,b) => a+b, 0) / returns.length;
  const dailyVol = returns.length === 20 ? Math.sqrt(returns.reduce((a,b) => a+(b-mean)**2, 0) / (returns.length-1)) * 100 : null;
  const priorVolume = confirmed.slice(-21, -1).map(b => b.volume).filter((v): v is number => v != null && v > 0);
  const volumeAverage = priorVolume.length === 20 ? priorVolume.reduce((a,b)=>a+b,0)/20 : null;
  const close = Number(latest.close);
  const previous = confirmed.at(-2);
  return { latest, close, previousClose: previous ? Number(previous.close) : null, low, high,
    fullYear: confirmed[0].date.slice(0,10) <= start.toISOString().slice(0,10),
    dailyVol, annualVol: dailyVol == null ? null : dailyVol*Math.sqrt(252),
    volumeRatio: volumeAverage && latest.volume != null ? latest.volume/volumeAverage : null,
    change: previous ? (close/Number(previous.close)-1)*100 : null };
}

export function quoteSession(quote: LiveChartQuote | null, now = Date.now()) {
  const retrieved = Date.parse(quote?.retrieved_at ?? "");
  const traded = Number(quote?.last_trade_time);
  const session = Number(quote?.session_timestamp);
  const day = (ms: number) => new Date(ms + 330*60_000).toISOString().slice(0,10);
  if (!quote || quote.status !== "LIVE" || !quote.ltp || !Number.isFinite(retrieved) || retrieved > now+5000 || now-retrieved > 90_000 || !traded || !session || traded > now+5000 || day(traded)!==day(session)) return null;
  const isLive = quote.session_clock_state === "EXPECTED_OPEN" && day(traded)===day(now) && now-traded<=90_000;
  return { date: day(traded), isLive, traded };
}
