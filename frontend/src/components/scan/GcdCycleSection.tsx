"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { CandlestickSeries, createChart, createSeriesMarkers, HistogramSeries, LineSeries, LineStyle, type IChartApi, type Time } from "lightweight-charts";
import { ApiError, getGcdCycleReport, searchSymbols } from "@/lib/api";
import { formatDisplayDate } from "@/lib/date-format";
import { GcdCycleRadar } from "@/components/scan/GcdCycleRadar";
import type { GcdAnnualResult, GcdBenchmarkRegime, GcdCandle, GcdCycleCandidate, GcdCycleReport, GcdDecisionContext, GcdOutcome, GcdReview, GcdTechnicalAlignment, GcdTechnicalTimeframe, GcdUnavailableYear } from "@/types/gcd";
import type { SymbolSearchResult } from "@/types/stock-profile";

function toneForOutcome(value: GcdOutcome) {
  return value === "FAILED" ? "var(--down-text)" : value === "RECOVERED" ? "var(--warning-text)" : "var(--accent-up-text)";
}

function toneForSeasonality(value: GcdCycleReport["seasonality_confirmation"]["status"]) {
  if (value === "ALIGNED") return "var(--accent-up-text)";
  if (value === "CONFLICTING") return "var(--down-text)";
  return "var(--warning-text)";
}

function dateLabel(value: string) {
  return formatDisplayDate(value);
}

function chartDateLabel(time: Time) {
  if (typeof time === "string") return dateLabel(time);
  if (typeof time === "number") return formatDisplayDate(new Date(time * 1000));
  return formatDisplayDate(`${time.year}-${String(time.month).padStart(2, "0")}-${String(time.day).padStart(2, "0")}`);
}

function pct(value: number) {
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}%`;
}

function price(value: number) {
  return `₹${new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)}`;
}

function compactNumber(value: number | null) {
  if (value === null) return "—";
  return new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

function maybePct(value: number | null, digits = 2) {
  return value === null ? "—" : `${value >= 0 ? "+" : ""}${value.toFixed(digits)}%`;
}

function readable(value: string | null) {
  return value ? value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase()) : "Unavailable";
}

function toneForAlignment(value: GcdTechnicalAlignment) {
  if (value === "ALIGNED") return "up" as const;
  if (value === "CONFLICTING") return "down" as const;
  return "warning" as const;
}

function seasonalityLabel(status: GcdCycleReport["seasonality_confirmation"]["status"]) {
  if (status === "ALIGNED") return "Strong confirmation";
  if (status === "PARTIAL") return "Partial confirmation";
  if (status === "CONFLICTING") return "Conflict / caution";
  return "Not enough history";
}

const months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function priorityCycles(cycles: GcdCycleCandidate[]) {
  return [...cycles].sort((left, right) => (
    right.score - left.score
    || right.win_rate_pct - left.win_rate_pct
    || right.sample_years - left.sample_years
    || right.median_return_pct - left.median_return_pct
    || left.days_to_window - right.days_to_window
  ));
}

function cyclesByMonth(cycles: GcdCycleCandidate[]) {
  return months.map((name, index) => ({
    month: index + 1,
    name,
    cycles: priorityCycles(cycles.filter((cycle) => Number(cycle.anchor_date.slice(5, 7)) === index + 1)),
  }));
}

function CycleQualityCheck({ cycle, cycles, annualResults }: { cycle: GcdCycleCandidate; cycles: GcdCycleCandidate[]; annualResults: GcdAnnualResult[] }) {
  const ranked = priorityCycles(cycles);
  const rank = ranked.findIndex((item) => item.cycle_id === cycle.cycle_id) + 1;
  const stressCount = cycle.recovered_years + cycle.failed_years;
  const stressRate = cycle.sample_years > 0 ? (stressCount / cycle.sample_years) * 100 : null;
  const adverseRows = annualResults.filter((item) => Number.isFinite(item.maximum_adverse_pct));
  const averageAdverse = adverseRows.length
    ? adverseRows.reduce((total, item) => total + Math.abs(item.maximum_adverse_pct), 0) / adverseRows.length
    : null;
  const quality = cycle.sample_years >= 5 && cycle.win_rate_pct >= 70 && cycle.median_return_pct > 0 && cycle.failed_years <= 1
    ? { label: "Proven historical evidence", tone: "up" as const, note: "Enough repeated years and a positive directed median move. Still review current context before acting." }
    : cycle.sample_years >= 4 && cycle.win_rate_pct >= 60 && cycle.median_return_pct > 0
      ? { label: "Review with caution", tone: "warning" as const, note: "The historical pattern is usable, but stress or lower consistency needs closer current-chart confirmation." }
      : { label: "Low reliability / avoid as a standalone cycle", tone: "down" as const, note: "Do not treat this date-window as sufficient evidence on its own. Keep it only as context." };
  const color = quality.tone === "up" ? "var(--accent-up-text)" : quality.tone === "down" ? "var(--down-text)" : "var(--warning-text)";
  const validation = cycle.validation;
  const risk = cycle.risk_profile;

  return <article className="rounded-2xl border p-4 sm:p-5" aria-labelledby="gcd-quality-check" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <p className="text-xs font-bold tracking-[.16em]" style={{ color: "var(--accent-up-text)" }}>CYCLE QUALITY CHECK</p>
        <h3 id="gcd-quality-check" className="mt-1 text-lg font-bold" style={{ color }}>#{rank || "—"} of {ranked.length} · {quality.label}</h3>
      </div>
      <span className="rounded-full border px-3 py-1 text-xs font-bold" style={{ borderColor: "var(--border)", color, backgroundColor: "var(--surface-raised)" }}>{cycle.score.toFixed(1)} historical score</span>
    </div>
    <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      <EvidenceLine label="Evidence" value={`${cycle.sample_years} years · ${cycle.win_rate_pct.toFixed(0)}% win`} tone={cycle.win_rate_pct >= 70 ? "up" : cycle.win_rate_pct >= 60 ? "warning" : "down"} />
      <EvidenceLine label="Directed median / average" value={`${pct(cycle.median_return_pct)} / ${pct(cycle.average_return_pct)}`} tone={cycle.median_return_pct > 0 ? "up" : "down"} />
      <EvidenceLine label="Recovered / failed years" value={`${cycle.recovered_years} / ${cycle.failed_years}`} tone={cycle.failed_years === 0 ? "up" : cycle.failed_years <= 1 ? "warning" : "down"} />
      <EvidenceLine label="Average adverse move" value={averageAdverse === null ? "Unavailable" : `−${averageAdverse.toFixed(2)}% · ${stressRate?.toFixed(0) ?? "—"}% stressed`} tone={stressRate !== null && stressRate > 50 ? "warning" : undefined} />
      <EvidenceLine label="Held-out validation" value={validation ? `${readable(validation.status)} · ${validation.test_years}Y` : "Refresh pending"} tone={validation?.status === "VALIDATED" ? "up" : validation?.status === "WEAK" ? "warning" : "down"} />
      <EvidenceLine label="Historical range" value={risk?.worst_adverse_pct === null || !risk ? "Unavailable" : `${readable(risk.status)} · worst −${risk.worst_adverse_pct.toFixed(2)}%`} tone={risk?.status === "CONTAINED" ? "up" : risk?.status === "HIGH_VARIATION" ? "down" : "warning"} />
    </div>
    <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{validation?.reason ?? quality.note} This quality label is transparent and does not change the existing GCD score, cycle order, or create an automatic trade call.</p>
  </article>;
}

type GcdChartTimeframe = "daily" | "weekly" | "hourly";
type GcdChartRange = "cycle" | "context";

type ChartCandle = GcdCandle & {
  start_date: string;
  end_date: string;
};

function toWeeklyCandles(candles: GcdCandle[]): ChartCandle[] {
  const grouped = new Map<string, GcdCandle[]>();
  for (const candle of candles) {
    const calendarDate = new Date(`${candle.date}T12:00:00Z`);
    const mondayOffset = (calendarDate.getUTCDay() + 6) % 7;
    calendarDate.setUTCDate(calendarDate.getUTCDate() - mondayOffset);
    const key = calendarDate.toISOString().slice(0, 10);
    const week = grouped.get(key) ?? [];
    week.push(candle);
    grouped.set(key, week);
  }
  return [...grouped.values()].map((week) => {
    const first = week[0];
    const last = week.at(-1)!;
    return {
      date: last.date,
      start_date: first.date,
      end_date: last.date,
      open: first.open,
      high: Math.max(...week.map((bar) => bar.high)),
      low: Math.min(...week.map((bar) => bar.low)),
      close: last.close,
      volume: week.every((bar) => bar.volume === null) ? null : week.reduce((total, bar) => total + (bar.volume ?? 0), 0),
    };
  });
}

function dailyCandles(candles: GcdCandle[]): ChartCandle[] {
  return candles.map((candle) => ({ ...candle, start_date: candle.date, end_date: candle.date }));
}

function rsiData(candles: ChartCandle[], period = 14): Array<{ time: string; value: number }> {
  if (candles.length <= period) return [];
  let averageGain = 0;
  let averageLoss = 0;
  for (let index = 1; index <= period; index += 1) {
    const change = candles[index].close - candles[index - 1].close;
    averageGain += Math.max(change, 0);
    averageLoss += Math.max(-change, 0);
  }
  averageGain /= period;
  averageLoss /= period;
  const points: Array<{ time: string; value: number }> = [];
  const append = (index: number) => {
    const value = averageLoss === 0 ? (averageGain === 0 ? 50 : 100) : 100 - 100 / (1 + averageGain / averageLoss);
    points.push({ time: candles[index].date, value });
  };
  append(period);
  for (let index = period + 1; index < candles.length; index += 1) {
    const change = candles[index].close - candles[index - 1].close;
    averageGain = (averageGain * (period - 1) + Math.max(change, 0)) / period;
    averageLoss = (averageLoss * (period - 1) + Math.max(-change, 0)) / period;
    append(index);
  }
  return points;
}

function rangeCandle(candles: ChartCandle[], target: string, edge: "entry" | "exit") {
  if (edge === "entry") return candles.find((candle) => candle.end_date >= target) ?? candles[0];
  return candles.filter((candle) => candle.start_date <= target).at(-1) ?? candles.at(-1)!;
}

function coversReviewPeriod(candles: ChartCandle[], review: GcdReview) {
  const first = candles[0];
  const last = candles.at(-1);
  return Boolean(first && last && first.start_date <= review.entry_date && last.end_date >= review.exit_date);
}

function GcdCandlestickChart({ review }: { review: GcdReview }) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [timeframe, setTimeframe] = useState<GcdChartTimeframe>("daily");
  const [range, setRange] = useState<GcdChartRange>("cycle");

  const chartCandles = timeframe === "weekly" ? toWeeklyCandles(review.candles) : dailyCandles(review.candles);

  useEffect(() => {
    if (!ref.current || !coversReviewPeriod(chartCandles, review)) return;
    const css = getComputedStyle(document.documentElement);
    const read = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback;
    const up = read("--chart-candle-up", "#34e6b8");
    const down = read("--chart-candle-down", "#f87171");
    const border = read("--border", "#14342e");
    const text = read("--text-secondary", "#a8c6c0");
    const chart = createChart(ref.current, {
      autoSize: true,
      height: 500,
      layout: { background: { color: "transparent" }, textColor: text },
      grid: { vertLines: { color: border }, horzLines: { color: border } },
      rightPriceScale: { borderColor: border },
      localization: { dateFormat: "dd-MM-yyyy", timeFormatter: chartDateLabel },
      timeScale: { borderColor: border, tickMarkFormatter: (time: Time) => chartDateLabel(time) },
    });
    chartRef.current = chart;
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false,
    });
    // lightweight-charts expects BusinessDay compatible strings here.
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    candles.setData(chartCandles.map((bar) => ({ ...bar, time: bar.date })) as any);
    const volume = chart.addSeries(HistogramSeries, { priceLineVisible: false, title: "VOLUME" }, 1);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    volume.setData(chartCandles.filter((bar) => bar.volume !== null).map((bar) => ({ time: bar.date, value: bar.volume!, color: bar.close >= bar.open ? up : down })) as any);
    const rsi = chart.addSeries(LineSeries, { color: "#a78bfa", lineWidth: 2, priceLineVisible: false, title: "RSI (14)" }, 2);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    rsi.setData(rsiData(chartCandles) as any);
    rsi.createPriceLine({ price: 60, color: "#fbbf24", lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "Upper band 60", axisLabelColor: "#fbbf24", axisLabelTextColor: "#19170a" });
    rsi.createPriceLine({ price: 40, color: "#fbbf24", lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "Lower band 40", axisLabelColor: "#fbbf24", axisLabelTextColor: "#19170a" });
    const entryColor = "#60a5fa";
    const exitColor = up;
    candles.createPriceLine({ price: review.entry_price, color: entryColor, lineWidth: 1, lineStyle: LineStyle.Dashed, lineVisible: true, axisLabelVisible: true, title: `Entry ${price(review.entry_price)}`, axisLabelColor: entryColor, axisLabelTextColor: "#071b17" });
    candles.createPriceLine({ price: review.exit_price, color: exitColor, lineWidth: 1, lineStyle: LineStyle.Dashed, lineVisible: true, axisLabelVisible: true, title: `Exit ${price(review.exit_price)}`, axisLabelColor: exitColor, axisLabelTextColor: "#071b17" });
    const entryCandle = rangeCandle(chartCandles, review.entry_date, "entry");
    const exitCandle = rangeCandle(chartCandles, review.exit_date, "exit");
    const markers = [
      { time: entryCandle.date, position: "belowBar" as const, color: entryColor, shape: "arrowUp" as const, text: `Entry · ${dateLabel(entryCandle.date)} · ${price(review.entry_price)}` },
      { time: exitCandle.date, position: "aboveBar" as const, color: exitColor, shape: "arrowDown" as const, text: `Exit · ${dateLabel(exitCandle.date)} · ${price(review.exit_price)}` },
      ...(review.cycle_stress ? [{ time: chartCandles.reduce((lowest, bar) => bar.low < lowest.low ? bar : lowest, chartCandles[0]).date, position: "belowBar" as const, color: "#fbbf24", shape: "circle" as const, text: "Stress" }] : []),
    ];
    createSeriesMarkers(candles, markers);
    chart.panes()[0]?.setStretchFactor(4);
    chart.panes()[1]?.setStretchFactor(1);
    chart.panes()[2]?.setStretchFactor(1);
    chart.timeScale().fitContent();
    if (range === "cycle") {
      const entryIndex = chartCandles.findIndex((candle) => candle.end_date >= review.entry_date);
      const exitIndex = chartCandles.findIndex((candle) => candle.end_date >= review.exit_date);
      const viewStart = chartCandles[Math.max(0, entryIndex - (timeframe === "weekly" ? 4 : 20))];
      const viewEnd = chartCandles[Math.min(chartCandles.length - 1, (exitIndex < 0 ? chartCandles.length - 1 : exitIndex) + (timeframe === "weekly" ? 4 : 20))];
      if (viewStart && viewEnd) chart.timeScale().setVisibleRange({ from: viewStart.date, to: viewEnd.date });
    }
    return () => { chart.remove(); chartRef.current = null; };
  }, [chartCandles, range, review, timeframe]);

  if (!coversReviewPeriod(chartCandles, review)) return <div className="mt-4 rounded-xl border p-4 text-sm" role="alert" style={{ borderColor: "var(--down)", backgroundColor: "var(--down-tint-bg)", color: "var(--down-text)" }}>The selected cycle’s complete candle range could not be verified, so no chart is shown.</div>;
  return <div className="mt-4">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Historical candle controls">
        {(["daily", "weekly"] as const).map((value) => <button key={value} type="button" onClick={() => setTimeframe(value)} aria-pressed={timeframe === value} className="rounded-lg border px-3 py-2 text-xs font-bold capitalize outline-none transition focus-visible:ring-2" style={{ borderColor: timeframe === value ? "var(--accent-up)" : "var(--border)", backgroundColor: timeframe === value ? "var(--accent-dim)" : "var(--surface-raised)", color: timeframe === value ? "var(--accent-up-text)" : "var(--text-primary)" }}>{value}</button>)}
        <button type="button" disabled title="Historical 1-hour candles are not stored for GCD cycle reviews." className="cursor-not-allowed rounded-lg border px-3 py-2 text-xs font-bold opacity-50" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)", color: "var(--text-secondary)" }}>1 hour unavailable</button>
        <button type="button" onClick={() => setRange("cycle")} aria-pressed={range === "cycle"} title="Show the selected cycle with nearby candles" className="rounded-lg border px-3 py-2 text-xs font-bold outline-none transition focus-visible:ring-2" style={{ borderColor: range === "cycle" ? "var(--accent-up)" : "var(--border)", backgroundColor: range === "cycle" ? "var(--accent-dim)" : "var(--surface-raised)", color: range === "cycle" ? "var(--accent-up-text)" : "var(--text-primary)" }}>Reset</button>
        <button type="button" onClick={() => setRange("context")} aria-pressed={range === "context"} title="Show all verified context candles for this selected cycle year" className="rounded-lg border px-3 py-2 text-xs font-bold outline-none transition focus-visible:ring-2" style={{ borderColor: range === "context" ? "var(--accent-up)" : "var(--border)", backgroundColor: range === "context" ? "var(--accent-dim)" : "var(--surface-raised)", color: range === "context" ? "var(--accent-up-text)" : "var(--text-primary)" }}>Zoom out</button>
      </div>
      <p className="text-xs" style={{ color: "var(--text-secondary)" }}>RSI (14) purple · upper/lower bands 60 / 40 yellow</p>
    </div>
    <div ref={ref} className="overflow-hidden rounded-xl border" aria-label={`${timeframe} candlestick chart with RSI 14`} style={{ borderColor: "var(--border)", minHeight: 500 }} />
  </div>;
}

function CycleChip({ cycle, selected, rank, onClick }: { cycle: GcdCycleCandidate; selected: boolean; rank: number; onClick: () => void }) {
  const longSide = cycle.direction === "bullish";
  const validationTone = cycle.validation?.status === "VALIDATED" ? "var(--accent-up-text)" : cycle.validation?.status === "WEAK" ? "var(--warning-text)" : "var(--text-secondary)";
  return <button type="button" onClick={onClick} className="w-full rounded-xl border p-3 text-left focus-visible:ring-2" style={{ borderColor: selected ? "var(--accent-up)" : "var(--border)", backgroundColor: selected ? "var(--accent-dim)" : "var(--surface)", color: "var(--text-primary)" }}>
    <div className="flex items-center justify-between gap-2"><b className="text-sm capitalize">#{rank} · {cycle.direction} · {dateLabel(cycle.anchor_date)}</b><span className="rounded-full px-2 py-0.5 text-[10px] font-bold" style={{ color: longSide ? "var(--accent-up-text)" : "var(--down-text)", backgroundColor: longSide ? "var(--status-ready-bg)" : "var(--down-tint-bg)" }}>{cycle.state === "ACTIVE" ? "ACTIVE" : `${cycle.days_to_window}D`}</span></div>
    <div className="mt-2 flex flex-wrap justify-between gap-x-3 gap-y-1 text-xs" style={{ color: "var(--text-secondary)" }}><span>{cycle.sample_years} years · {cycle.win_rate_pct.toFixed(0)}% win · score {cycle.score.toFixed(1)}</span><b style={{ color: longSide ? "var(--accent-up-text)" : "var(--down-text)" }}>{pct(cycle.median_return_pct)}</b></div>
    <p className="mt-1 text-[10px] font-bold tracking-wide" style={{ color: validationTone }}>Validation: {cycle.validation ? readable(cycle.validation.status) : "Refresh pending"}</p>
  </button>;
}

function MonthWiseCycleCalendar({
  groups,
  activeMonth,
  selectedCycleId,
  onMonthChange,
  onCycleChange,
}: {
  groups: ReturnType<typeof cyclesByMonth>;
  activeMonth: ReturnType<typeof cyclesByMonth>[number] | undefined;
  selectedCycleId: string;
  onMonthChange: (month: number) => void;
  onCycleChange: (cycle: GcdCycleCandidate) => void;
}) {
  return <article className="rounded-2xl border p-4 sm:p-5" aria-labelledby="gcd-month-calendar" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
    <div className="flex flex-wrap items-baseline justify-between gap-3">
      <div>
        <p className="text-xs font-bold tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>MONTH-WISE CYCLE CALENDAR</p>
        <h3 id="gcd-month-calendar" className="mt-1 text-lg font-bold">Choose a month, then review its priority cycles</h3>
      </div>
      <p className="max-w-xl text-xs leading-5" style={{ color: "var(--text-secondary)" }}>All months stay compact. Each month&apos;s cycles are sorted by score, win rate, sample years and intended return. Select a cycle to update every research panel below.</p>
    </div>
    <div className="mt-4 grid grid-cols-3 gap-2 sm:grid-cols-4 lg:grid-cols-6 xl:grid-cols-12">
      {groups.map((month) => {
        const active = month.month === activeMonth?.month;
        const hasCycles = month.cycles.length > 0;
        return <button key={month.month} type="button" disabled={!hasCycles} onClick={() => onMonthChange(month.month)} className="rounded-lg border px-2 py-2 text-left text-xs font-bold outline-none transition focus-visible:ring-2 disabled:cursor-not-allowed disabled:opacity-45" style={{ borderColor: active ? "var(--accent-up)" : "var(--border)", backgroundColor: active ? "var(--accent-dim)" : "var(--surface-raised)", color: "var(--text-primary)" }}>
          <span className="block">{month.name.slice(0, 3)}</span>
          <span className="mt-0.5 block font-mono text-[10px]" style={{ color: active ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{month.cycles.length} cycle{month.cycles.length === 1 ? "" : "s"}</span>
        </button>;
      })}
    </div>
    {activeMonth && <section className="mt-4 rounded-xl border p-3" aria-label={`${activeMonth.name} cycles`} style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}>
      <div className="mb-3 flex items-center justify-between gap-2"><h4 className="font-bold">{activeMonth.name} priority cycles</h4><span className="rounded-full px-2 py-0.5 text-[10px] font-bold" style={{ color: "var(--text-secondary)", backgroundColor: "var(--surface)" }}>{activeMonth.cycles.length} total</span></div>
      <div className="grid gap-2 lg:grid-cols-2">{activeMonth.cycles.map((cycle, index) => <CycleChip key={cycle.cycle_id} cycle={cycle} rank={index + 1} selected={cycle.cycle_id === selectedCycleId} onClick={() => onCycleChange(cycle)} />)}</div>
    </section>}
  </article>;
}

function OutcomeBadge({ outcome }: { outcome: GcdOutcome }) {
  return <span className="inline-flex rounded-full border px-2 py-1 text-[10px] font-bold tracking-wide" style={{ color: toneForOutcome(outcome), borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}>{outcome.replaceAll("_", " ")}</span>;
}

function EvidenceCard({ eyebrow, title, tone, children }: { eyebrow: string; title: string; tone?: "up" | "down" | "warning"; children: React.ReactNode }) {
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : tone === "warning" ? "var(--warning-text)" : "var(--text-primary)";
  return <section className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}>
    <p className="text-[10px] font-bold tracking-[.14em]" style={{ color: "var(--text-secondary)" }}>{eyebrow}</p>
    <h4 className="mt-1 text-sm font-bold" style={{ color }}>{title}</h4>
    <div className="mt-3">{children}</div>
  </section>;
}

function EvidenceLine({ label, value, tone }: { label: string; value: string; tone?: "up" | "down" | "warning" }) {
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : tone === "warning" ? "var(--warning-text)" : "var(--text-primary)";
  return <div className="flex items-baseline justify-between gap-3 border-t py-2 text-xs first:border-t-0 first:pt-0" style={{ borderColor: "var(--border)" }}><span style={{ color: "var(--text-secondary)" }}>{label}</span><b className="text-right font-mono" style={{ color }}>{value}</b></div>;
}

function TechnicalEvidence({ label, data }: { label: string; data: GcdTechnicalTimeframe }) {
  return <EvidenceCard eyebrow="TECHNICAL CONTEXT" title={`${label} · ${readable(data.cycle_alignment)}`} tone={toneForAlignment(data.cycle_alignment)}>
    <EvidenceLine label="Trend" value={readable(data.trend)} tone={data.trend === "UP" ? "up" : data.trend === "DOWN" ? "down" : "warning"} />
    <EvidenceLine label="RSI (14)" value={data.rsi14 === null ? "—" : `${data.rsi14.toFixed(1)} · ${readable(data.rsi_band)}`} tone={data.rsi_band === "BELOW_SUPPORT" ? "down" : data.rsi_band === "STRENGTH_BAND" ? "up" : "warning"} />
    <EvidenceLine label="MA20 / MA50" value={data.ma20 === null || data.ma50 === null ? "—" : `${price(data.ma20)} / ${price(data.ma50)}`} />
  </EvidenceCard>;
}

function IndexParticipationEvidence({ snapshot }: { snapshot: GcdDecisionContext["sector"]["sector_participation"] }) {
  const unavailable = snapshot.status === "UNAVAILABLE";
  const tone = unavailable ? "warning" : snapshot.status === "COMPLETE" ? "up" : "warning";
  const count = (item: { count: number; covered: number }, label: string) => item.covered ? `${item.count}/${item.covered} ${label}` : "Not covered";
  return <EvidenceCard eyebrow="SECTOR PARTICIPATION" title={unavailable ? "Snapshot pending" : `${snapshot.index_name} breadth`} tone={tone}>
    {unavailable ? <p className="text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{snapshot.reason}</p> : <>
      <EvidenceLine label="Delivery rising" value={count(snapshot.breadth.delivery_rising, "rising")} />
      <EvidenceLine label="OBV rising" value={count(snapshot.breadth.obv_rising, "rising")} />
      <EvidenceLine label="Volume expanded" value={count(snapshot.breadth.volume_expansion, "expanded")} />
      <EvidenceLine label="Seasonality positive" value={count(snapshot.breadth.seasonality_positive, "positive")} />
      <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>Data through {snapshot.data_as_of ?? "—"}. Coverage is shown in each ratio.</p>
      {snapshot.reason ? <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{snapshot.reason}</p> : null}
    </>}
  </EvidenceCard>;
}

function benchmarkReadiness(benchmark: GcdBenchmarkRegime) {
  if (benchmark.status === "UNAVAILABLE" && benchmark.index_name && benchmark.history_observations !== undefined && benchmark.required_observations !== undefined) {
    if (benchmark.history_observations >= benchmark.required_observations) {
      return `Awaiting same-date close · data through ${benchmark.data_as_of ? dateLabel(benchmark.data_as_of) : "—"}`;
    }
    return `Building · ${benchmark.history_observations}/${benchmark.required_observations} closes`;
  }
  return readable(benchmark.status);
}

function ResearchSummaryLine({ context }: { context: GcdDecisionContext }) {
  const summary = context.research_summary;
  if (!summary) return null;
  const tone = (status: string) => {
    if (["CONFIRMED", "SUPPORTING", "ALIGNED", "SUPPORTIVE", "READY", "COMPLETED"].includes(status)) return "up" as const;
    if (["CONFLICTING", "AGAINST", "INCOMPLETE"].includes(status)) return "down" as const;
    return "warning" as const;
  };
  const color = (status: string) => tone(status) === "up" ? "var(--accent-up-text)" : tone(status) === "down" ? "var(--down-text)" : "var(--warning-text)";
  const items = [
    { label: "GCD", value: readable(summary.status), status: summary.status },
    { label: "Checks", value: `${summary.supporting_checks}/${summary.total_checks} supporting`, status: summary.status },
    { label: "Seasonality", value: readable(summary.seasonality), status: summary.seasonality },
    { label: "Daily / Weekly", value: `${readable(summary.daily_alignment)} / ${readable(summary.weekly_alignment)}`, status: summary.daily_alignment === "CONFLICTING" || summary.weekly_alignment === "CONFLICTING" ? "CONFLICTING" : summary.daily_alignment === "ALIGNED" && summary.weekly_alignment === "ALIGNED" ? "ALIGNED" : "MIXED" },
    { label: "Participation", value: readable(summary.participation), status: summary.participation },
    { label: "Regime", value: readable(summary.market_regime), status: summary.market_regime },
    { label: "Outcome", value: readable(summary.outcome), status: summary.outcome },
  ];
  return <div className="flex flex-wrap gap-1.5" aria-label="GCD current research summary">
    {items.map((item) => <span key={item.label} className="rounded-full border px-2.5 py-1 text-xs" style={{ borderColor: color(item.status), color: "var(--text-primary)", backgroundColor: "var(--surface)" }}><span style={{ color: "var(--text-secondary)" }}>{item.label}: </span><b style={{ color: color(item.status) }}>{item.value}</b></span>)}
  </div>;
}

function GcdReviewFlag({ context }: { context: GcdDecisionContext }) {
  const { validation, technical, market_regime: regime, participation, plan } = context;
  const benchmarks = [regime.market, regime.sector];
  const building = benchmarks.filter((benchmark) => benchmark.status === "UNAVAILABLE" && benchmark.index_name && benchmark.history_observations !== undefined && benchmark.required_observations !== undefined && benchmark.history_observations < benchmark.required_observations);
  const awaitingSameDate = benchmarks.filter((benchmark) => benchmark.status === "UNAVAILABLE" && benchmark.index_name && benchmark.history_observations !== undefined && benchmark.required_observations !== undefined && benchmark.history_observations >= benchmark.required_observations);
  const blockers: string[] = [];
  if (validation.status !== "VALIDATED") blockers.push(validation.status === "WEAK" ? "held-out validation is weak" : "held-out validation needs more history");
  if (building.length) blockers.push(`benchmark history is building (${building.map((benchmark) => `${benchmark.index_name} ${benchmark.history_observations}/${benchmark.required_observations}`).join(", ")})`);
  if (awaitingSameDate.length) blockers.push(`official benchmark close is pending for the current session (${awaitingSameDate.map((benchmark) => benchmark.index_name).join(", ")})`);
  if (technical.daily.cycle_alignment !== "ALIGNED" || technical.weekly.cycle_alignment !== "ALIGNED") blockers.push(`Daily / Weekly: ${readable(technical.daily.cycle_alignment)} / ${readable(technical.weekly.cycle_alignment)}`);
  if (participation.pre_cycle_delivery?.signal === "FADING") blockers.push("pre-cycle delivery is fading");
  const clear = blockers.length === 0 && regime.overall !== "AGAINST";
  const accent = clear ? "var(--accent-up)" : regime.overall === "AGAINST" ? "var(--down)" : "var(--warning-text)";
  const tint = clear ? "var(--accent-dim)" : regime.overall === "AGAINST" ? "var(--down-tint-bg)" : "var(--warning-tint-bg)";
  const heading = clear ? "Confirmations are aligned" : regime.overall === "AGAINST" ? "Current context conflicts with the cycle" : "Current context needs confirmation";
  const posture = clear ? "Focused review" : plan.posture === "ACTIVE_REVIEW" ? "Active review" : "Watchlist review";
  return <section className="overflow-hidden rounded-2xl border" aria-label="GCD review flag" style={{ borderColor: accent, backgroundColor: tint }}>
    <div className="border-l-4 px-4 py-3 sm:px-5" style={{ borderColor: accent }}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div><p className="text-[10px] font-bold tracking-[.16em]" style={{ color: accent }}>REVIEW FLAG</p><h3 className="mt-1 text-base font-bold" style={{ color: "var(--text-primary)" }}>{heading}</h3></div>
        <span className="rounded-full border px-2.5 py-1 text-xs font-bold" style={{ borderColor: accent, color: accent, backgroundColor: "var(--surface)" }}>{posture}</span>
      </div>
      <p className="mt-2 text-sm leading-6" style={{ color: "var(--text-primary)" }}>{clear ? "The current technical, validation and benchmark checks do not show a notable conflict. Continue with the normal research checklist." : blockers.join(" · ")}</p>
    </div>
    <div className="grid border-t sm:grid-cols-[150px_minmax(0,1fr)]" style={{ borderColor: accent }}>
      <div className="px-4 py-3 text-xs font-bold tracking-[.12em] sm:px-5" style={{ color: accent }}>RESEARCH SUMMARY</div>
      <div className="border-t px-4 py-3 sm:border-l sm:border-t-0 sm:px-5" style={{ borderColor: accent }}>
        <ResearchSummaryLine context={context} />
        <p className="mt-2 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>{context.summary}</p>
      </div>
    </div>
  </section>;
}

function ConfirmationScorecard({ context }: { context: GcdDecisionContext }) {
  const confirmation = context.confirmation;
  if (!confirmation) return null;
  const tone = confirmation.status === "CONFIRMED" ? "up" : confirmation.status === "CAUTION" ? "down" : "warning";
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : "var(--warning-text)";
  const checkTone = (status: "SUPPORTING" | "CAUTION" | "CONFLICTING") => status === "SUPPORTING" ? "up" : status === "CONFLICTING" ? "down" : "warning" as const;
  return <section className="rounded-2xl border p-4 sm:p-5" aria-labelledby="gcd-confirmation-scorecard" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><p className="text-xs font-bold tracking-[.16em]" style={{ color: "var(--accent-up-text)" }}>CURRENT CONFIRMATION SCORECARD</p><h3 id="gcd-confirmation-scorecard" className="mt-1 text-lg font-bold" style={{ color }}> {readable(confirmation.status)} · {confirmation.supporting_checks}/5 supporting</h3></div>
      <span className="rounded-full border px-3 py-1 text-xs font-bold" style={{ borderColor: "var(--border)", color, backgroundColor: "var(--surface-raised)" }}>{confirmation.conflicting_checks ? `${confirmation.conflicting_checks} conflict${confirmation.conflicting_checks === 1 ? "" : "s"}` : `${confirmation.caution_checks} check${confirmation.caution_checks === 1 ? "" : "s"} waiting`}</span>
    </div>
    <div className="mt-4 grid gap-2 md:grid-cols-2 xl:grid-cols-5">
      {confirmation.checks.map((check) => <article key={check.key} className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}>
        <p className="text-[10px] font-bold tracking-[.12em]" style={{ color: "var(--text-secondary)" }}>{check.label}</p>
        <p className="mt-1 text-sm font-bold" style={{ color: checkTone(check.status) === "up" ? "var(--accent-up-text)" : checkTone(check.status) === "down" ? "var(--down-text)" : "var(--warning-text)" }}>{readable(check.status)}</p>
        <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{check.detail}</p>
      </article>)}
    </div>
    <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{confirmation.note}</p>
  </section>;
}

function LiveOutcomeTracker({ tracking }: { tracking: GcdCycleReport["outcome_tracking"] | undefined }) {
  const current = tracking?.current;
  const status = current?.status ?? "WAITING";
  const tone = status === "COMPLETED" ? "up" : status === "INCOMPLETE" ? "down" : "warning";
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : "var(--warning-text)";
  return <section className="rounded-2xl border p-4 sm:p-5" aria-labelledby="gcd-live-outcome" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
    <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-bold tracking-[.16em]" style={{ color: "var(--accent-up-text)" }}>LIVE CYCLE OUTCOME AUDIT</p><h3 id="gcd-live-outcome" className="mt-1 text-lg font-bold" style={{ color }}>{current ? `${current.window_year} window · ${readable(status)}` : "Waiting for a tracked review window"}</h3></div><span className="rounded-full border px-3 py-1 text-xs font-bold" style={{ borderColor: "var(--border)", color, backgroundColor: "var(--surface-raised)" }}>{current ? `Data through ${dateLabel(current.source_as_of)}` : "No live record yet"}</span></div>
    {current ? <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-5"><SmallMetric label="Calendar anchor" value={dateLabel(current.calendar_anchor)} /><SmallMetric label="Entry" value={current.entry_date && current.entry_close !== null ? `${dateLabel(current.entry_date)} · ${price(current.entry_close)}` : "Waiting for first session"} /><SmallMetric label="Boundary" value={current.exit_date && current.exit_close !== null ? `${dateLabel(current.exit_date)} · ${price(current.exit_close)}` : `${current.window_sessions} sessions tracking`} /><SmallMetric label="Directed result" value={current.directed_return_pct === null ? "Not complete" : pct(current.directed_return_pct)} tone={current.directed_return_pct === null ? "warning" : current.directed_return_pct >= 0 ? "up" : "down"} /><SmallMetric label="Audit outcome" value={current.outcome ? readable(current.outcome) : readable(current.status)} tone={tone} /></div> : <p className="mt-3 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>The outcome audit begins when a GCD cycle comes within 20 calendar days. It then saves only factual results from the same canonical daily-price master.</p>}
    <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{tracking?.note ?? "Outcome tracking will appear after the next completed after-market refresh."}</p>
  </section>;
}

function DecisionDesk({ symbol, context }: { symbol: string; context?: GcdDecisionContext }) {
  if (!context) {
    return <article className="rounded-2xl border p-4 sm:p-5" aria-labelledby="gcd-decision-desk" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <p className="text-xs font-bold tracking-[.16em]" style={{ color: "var(--accent-up-text)" }}>CYCLE DECISION DESK</p>
      <h3 id="gcd-decision-desk" className="mt-1 text-xl font-bold">Current evidence is waiting for the local server refresh</h3>
      <p className="mt-2 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>The cycle research remains available. Daily/Weekly technical context, sector comparison, delivery, liquidity and F&O evidence will appear here when the updated local server is running.</p>
    </article>;
  }
  const { plan, technical, sector, participation, fno, validation, risk_profile: risk, market_regime: regime } = context;
  const preCycleDelivery = participation.pre_cycle_delivery ?? {
    signal: "UNAVAILABLE",
    reason: "Pre-cycle delivery will appear after the next completed Radar refresh.",
    five_vs_20d: null,
    fifteen_vs_20d: null,
    above_baseline_days_15: null,
  };
  const deliveryTone = participation.delivery.trend === "RISING" ? "up" : participation.delivery.trend === "FALLING" ? "down" : "warning" as const;
  const fnoTone = fno.signal === "LONG_BUILDUP" || fno.signal === "SHORT_COVERING" ? "up" : fno.signal === "SHORT_BUILDUP" || fno.signal === "LONG_UNWINDING" ? "down" : "warning" as const;
  const sectorTone = sector.nifty_relative.outperformance_pct === null ? "warning" : sector.nifty_relative.outperformance_pct >= 0 ? "up" : "down";
  const validationTone = validation.status === "VALIDATED" ? "up" : validation.status === "WEAK" ? "warning" : "down";
  const regimeTone = regime.overall === "SUPPORTIVE" ? "up" : regime.overall === "AGAINST" ? "down" : "warning";
  const riskTone = risk.status === "CONTAINED" ? "up" : risk.status === "HIGH_VARIATION" ? "down" : "warning";
  const benchmarkNote = [regime.market, regime.sector]
    .filter((benchmark) => benchmark.status === "UNAVAILABLE" && benchmark.reason)
    .map((benchmark) => benchmark.reason)
    .join(" ");
  return <article className="rounded-2xl border p-4 sm:p-5" aria-labelledby="gcd-decision-desk" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div>
        <p className="text-xs font-bold tracking-[.16em]" style={{ color: "var(--accent-up-text)" }}>CYCLE DECISION DESK</p>
        <h3 id="gcd-decision-desk" className="mt-1 text-xl font-bold">Current evidence, kept separate from the cycle score</h3>
        <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>{plan.summary}</p>
      </div>
      <Link href={`/research/stock-profile/${encodeURIComponent(symbol)}`} className="inline-flex min-h-11 items-center rounded-xl border px-4 py-2 text-sm font-bold outline-none focus-visible:ring-2" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>Open full stock research</Link>
    </div>

    <div className="mt-4 grid gap-3 lg:grid-cols-3">
      <EvidenceCard eyebrow="OUT-OF-SAMPLE CHECK" title={readable(validation.status)} tone={validationTone}>
        <EvidenceLine label="Discovery / held-out" value={`${validation.training_years}Y / ${validation.test_years}Y`} />
        <EvidenceLine label="Held-out win / median" value={validation.test_win_rate_pct === null ? "Needs more history" : `${validation.test_win_rate_pct.toFixed(0)}% / ${maybePct(validation.test_median_return_pct)}`} tone={validationTone} />
        <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{validation.reason}</p>
      </EvidenceCard>
      <EvidenceCard eyebrow="MARKET & SECTOR REGIME" title={readable(regime.overall)} tone={regimeTone}>
        <EvidenceLine label={regime.market.index_name ?? "Market"} value={benchmarkReadiness(regime.market)} tone={regime.market.status === "SUPPORTIVE" ? "up" : regime.market.status === "AGAINST" ? "down" : "warning"} />
        <EvidenceLine label={regime.sector.index_name ?? "Sector benchmark"} value={benchmarkReadiness(regime.sector)} tone={regime.sector.status === "SUPPORTIVE" ? "up" : regime.sector.status === "AGAINST" ? "down" : "warning"} />
        <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{benchmarkNote || regime.note}</p>
      </EvidenceCard>
      <EvidenceCard eyebrow="HISTORICAL RISK RANGE" title={readable(risk.status)} tone={riskTone}>
        <EvidenceLine label="Median / worst adverse" value={risk.median_adverse_pct === null ? "Unavailable" : `−${risk.median_adverse_pct.toFixed(2)}% / −${risk.worst_adverse_pct?.toFixed(2) ?? "—"}%`} tone={riskTone} />
        <EvidenceLine label="Median time to peak" value={risk.median_sessions_to_peak === null ? "—" : `${risk.median_sessions_to_peak.toFixed(1)} sessions`} />
        <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{risk.note}</p>
      </EvidenceCard>
    </div>

    <div className="mt-3 grid gap-3 xl:grid-cols-3">
      <EvidenceCard eyebrow="CYCLE REVIEW PLAN" title={readable(plan.posture)} tone={toneForAlignment(plan.technical_alignment)}>
        <EvidenceLine label="Technical alignment" value={readable(plan.technical_alignment)} tone={toneForAlignment(plan.technical_alignment)} />
        <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}><b style={{ color: "var(--text-primary)" }}>Entry review:</b> {plan.entry_review}</p>
        <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}><b style={{ color: "var(--text-primary)" }}>Hold review:</b> {plan.hold_review}</p>
        <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}><b style={{ color: "var(--text-primary)" }}>Exit review:</b> {plan.exit_review}</p>
      </EvidenceCard>
      <TechnicalEvidence label="Daily" data={technical.daily} />
      <TechnicalEvidence label="Weekly" data={technical.weekly} />
    </div>

    <div className="mt-3 grid gap-3 lg:grid-cols-2 xl:grid-cols-3">
      <EvidenceCard eyebrow="SECTOR & RELATIVE" title={sector.sector ?? "Sector unavailable"} tone={sectorTone}>
        <EvidenceLine label="Industry" value={sector.industry ?? "—"} />
        <EvidenceLine label="vs Nifty 50" value={sector.nifty_relative.outperformance_pct === null ? "Unavailable" : `${maybePct(sector.nifty_relative.outperformance_pct)} over ${sector.nifty_relative.sessions}D`} tone={sectorTone} />
        <EvidenceLine label={sector.sector_relative.index_name ?? "Sector index"} value={sector.sector_relative.outperformance_pct === null ? "Unavailable" : maybePct(sector.sector_relative.outperformance_pct)} tone={sector.sector_relative.outperformance_pct !== null && sector.sector_relative.outperformance_pct >= 0 ? "up" : sector.sector_relative.outperformance_pct !== null ? "down" : "warning"} />
      </EvidenceCard>
      <EvidenceCard eyebrow="DELIVERY CONFIRMATION" title={readable(participation.delivery.trend)} tone={deliveryTone}>
        <EvidenceLine label="Session % / weighted 20D avg" value={participation.delivery.today_pct === null ? "Unavailable" : `${participation.delivery.today_pct.toFixed(1)}% / ${participation.delivery.avg_20d_pct?.toFixed(1) ?? "—"}%`} />
        <EvidenceLine label="Delivery % vs weighted 20D" value={participation.delivery.vs_own_20d === null ? "—" : `${participation.delivery.vs_own_20d.toFixed(2)}×`} tone={deliveryTone} />
        {participation.delivery.reason && <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{participation.delivery.reason}</p>}
      </EvidenceCard>
      <EvidenceCard eyebrow="PRE-CYCLE DELIVERY" title={readable(preCycleDelivery.signal)} tone={preCycleDelivery.signal === "BUILDING" ? "up" : preCycleDelivery.signal === "FADING" ? "down" : "warning"}>
        <EvidenceLine label="5D / 15D vs weighted 20D" value={preCycleDelivery.five_vs_20d === null ? "—" : `${preCycleDelivery.five_vs_20d.toFixed(2)}× / ${preCycleDelivery.fifteen_vs_20d?.toFixed(2) ?? "—"}×`} />
        <EvidenceLine label="Above normal days" value={preCycleDelivery.above_baseline_days_15 === null ? "—" : `${preCycleDelivery.above_baseline_days_15}/15`} />
        <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{preCycleDelivery.reason}</p>
      </EvidenceCard>
      <EvidenceCard eyebrow="VOLUME & LIQUIDITY" title={participation.volume.status === "READY" ? "Local participation" : "Unavailable"}>
        <EvidenceLine label="Cycle volume vs prior 20 price rows" value={participation.volume.vs_own_20d === null ? "—" : `${participation.volume.vs_own_20d.toFixed(2)}×`} tone={participation.volume.vs_own_20d !== null && participation.volume.vs_own_20d >= 1.2 ? "up" : undefined} />
        <EvidenceLine label="20D avg turnover" value={`₹${compactNumber(participation.liquidity.avg_turnover_20d)}`} />
        <EvidenceLine label="Today turnover" value={`₹${compactNumber(participation.liquidity.today_turnover)}`} />
      </EvidenceCard>
      <EvidenceCard eyebrow="F&O CONTEXT" title={fno.signal ? readable(fno.signal) : "Unavailable"} tone={fnoTone}>
        <EvidenceLine label="Price / OI change" value={fno.price_change_pct === null || fno.oi_change_pct === null ? "—" : `${maybePct(fno.price_change_pct)} / ${maybePct(fno.oi_change_pct)}`} tone={fnoTone} />
        <p className="mt-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{fno.interpretation}</p>
      </EvidenceCard>
      <IndexParticipationEvidence snapshot={sector.sector_participation} />
    </div>
    <p className="mt-4 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{plan.note} {technical.note} {sector.note}</p>
  </article>;
}

export function GcdCycleExplorer({ requested, fixedSymbol = false }: { requested: { symbol: string; cycleId?: string } | null; fixedSymbol?: boolean }) {
  const [data, setData] = useState<GcdCycleReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [symbolInput, setSymbolInput] = useState("RELIANCE");
  const [selectedMonth, setSelectedMonth] = useState<number | null>(null);
  const [symbolSuggestions, setSymbolSuggestions] = useState<SymbolSearchResult[]>([]);
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);
  const [highlightedSuggestion, setHighlightedSuggestion] = useState(0);
  const requestId = useRef(0);
  const searchContainerRef = useRef<HTMLDivElement>(null);
  const symbolInputFocused = useRef(false);

  const load = useCallback(async (symbol: string, cycleId?: string, year?: number) => {
    const id = ++requestId.current;
    setLoading(true); setError(null);
    try {
      const next = await getGcdCycleReport(symbol, cycleId, year);
      if (id === requestId.current) {
        setData(next);
        setSelectedMonth(Number(next.selected_cycle.anchor_date.slice(5, 7)));
      }
    } catch (reason) {
      if (id === requestId.current) setError(reason instanceof ApiError ? reason.message : "Couldn't load GCD cycle data.");
    } finally { if (id === requestId.current) setLoading(false); }
  }, []);

  useEffect(() => {
    const target = requested ?? { symbol: "RELIANCE", cycleId: undefined };
    const timer = window.setTimeout(() => { setSymbolInput(target.symbol); void load(target.symbol, target.cycleId); }, 0);
    return () => window.clearTimeout(timer);
  }, [load, requested]);

  useEffect(() => {
    const query = symbolInput.trim();
    if (!query) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      searchSymbols(query, "stock", controller.signal)
        .then(({ results }) => {
          setSymbolSuggestions(results);
          setSuggestionsOpen(symbolInputFocused.current && results.length > 0);
          setHighlightedSuggestion(0);
        })
        .catch(() => {
          if (!controller.signal.aborted) setSymbolSuggestions([]);
        });
    }, 200);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [symbolInput]);

  useEffect(() => {
    const closeWhenOutside = (event: MouseEvent) => {
      if (searchContainerRef.current && !searchContainerRef.current.contains(event.target as Node)) setSuggestionsOpen(false);
    };
    document.addEventListener("mousedown", closeWhenOutside);
    return () => document.removeEventListener("mousedown", closeWhenOutside);
  }, []);

  const chooseCycle = (cycle: GcdCycleCandidate) => { if (data) void load(data.symbol, cycle.cycle_id); };
  const chooseYear = (row: GcdAnnualResult) => { if (data) void load(data.symbol, data.selected_cycle.cycle_id, row.year); };
  const chooseSymbol = (symbol: string) => {
    setSymbolInput(symbol);
    setSuggestionsOpen(false);
    setSymbolSuggestions([]);
    void load(symbol);
  };
  const onSymbolKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (!suggestionsOpen || symbolSuggestions.length === 0) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setHighlightedSuggestion((current) => Math.min(current + 1, symbolSuggestions.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setHighlightedSuggestion((current) => Math.max(current - 1, 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      chooseSymbol(symbolSuggestions[highlightedSuggestion].symbol);
    } else if (event.key === "Escape") {
      setSuggestionsOpen(false);
    }
  };
  const monthGroups = data ? cyclesByMonth(data.cycles) : [];
  const activeMonth = monthGroups.find((month) => month.month === selectedMonth) ?? monthGroups[0];
  const historicalRows: Array<{ kind: "available"; row: GcdAnnualResult } | { kind: "unavailable"; row: GcdUnavailableYear }> = data
    ? [
        ...data.annual_results.map((row) => ({ kind: "available" as const, row })),
        ...data.unavailable_years.map((row) => ({ kind: "unavailable" as const, row })),
      ].sort((left, right) => left.row.year - right.row.year)
    : [];

  return <section className="mt-6 space-y-5">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div><p className="text-xs font-bold tracking-[.18em]" style={{ color: "var(--accent-up-text)" }}>CANDLE-BACKED CYCLE RESEARCH</p><h2 className="mt-1 font-[family-name:var(--font-heading)] text-2xl font-bold" style={{ color: "var(--text-primary)" }}>GCD Cycle Explorer</h2><p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>Find repeating date-windows from local daily candles. Cycle stress is observed and reviewed; it is never an automatic exit or trade call.</p></div>
      {!fixedSymbol && <form onSubmit={(event) => { event.preventDefault(); setSuggestionsOpen(false); void load(symbolInput); }} className="flex min-w-72 gap-2"><div ref={searchContainerRef} className="relative min-w-0 flex-1"><label className="sr-only" htmlFor="gcd-symbol">Search stock</label><input id="gcd-symbol" value={symbolInput} onChange={(event) => { const value = event.target.value.toUpperCase(); setSymbolInput(value); if (!value.trim()) { setSymbolSuggestions([]); setSuggestionsOpen(false); } }} onKeyDown={onSymbolKeyDown} onFocus={() => { symbolInputFocused.current = true; if (symbolSuggestions.length > 0) setSuggestionsOpen(true); }} onBlur={() => { symbolInputFocused.current = false; }} autoComplete="off" role="combobox" aria-autocomplete="list" aria-controls="gcd-symbol-suggestions" aria-expanded={suggestionsOpen} className="w-full rounded-xl border px-3 py-2.5 font-mono text-sm outline-none focus:ring-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)", color: "var(--text-primary)" }} placeholder="Search stock, e.g. RELIANCE" />{suggestionsOpen && <ul id="gcd-symbol-suggestions" role="listbox" className="absolute z-40 mt-1 max-h-64 w-full overflow-y-auto rounded-xl border shadow-lg" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>{symbolSuggestions.map((result, index) => <li key={result.symbol} role="option" aria-selected={index === highlightedSuggestion}><button type="button" onClick={() => chooseSymbol(result.symbol)} onMouseEnter={() => setHighlightedSuggestion(index)} className="flex w-full items-baseline justify-between gap-3 px-3 py-2.5 text-left text-sm outline-none focus-visible:ring-2" style={{ backgroundColor: index === highlightedSuggestion ? "var(--accent-dim)" : "transparent" }}><span className="font-mono font-bold" style={{ color: "var(--text-primary)" }}>{result.symbol}</span><span className="truncate text-xs" style={{ color: "var(--text-secondary)" }}>{result.name}</span></button></li>)}</ul>}</div><button type="submit" disabled={loading} className="rounded-xl px-4 py-2.5 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{loading ? "Loading…" : "Load"}</button></form>}
    </div>
    {error && <div className="rounded-xl border p-4 text-sm" style={{ borderColor: "var(--down)", color: "var(--down-text)", backgroundColor: "var(--down-tint-bg)" }}>{error}</div>}
    {!data && !error && <div className="h-64 animate-pulse rounded-2xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--skeleton-bg)" }} />}
    {data && <>
      <div className="grid overflow-hidden rounded-2xl border sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
        <div className="border-b p-4 lg:border-b-0 lg:border-r" style={{ borderColor: "var(--border)" }}><span className="text-xs" style={{ color: "var(--text-secondary)" }}>Symbol · data through</span><b className="mt-1 block text-lg">{data.symbol}</b><span className="text-xs" style={{ color: "var(--text-secondary)" }}>{dateLabel(data.data_as_of)}</span></div>
        <Metric label="Selected window" value={`${dateLabel(data.selected_cycle.anchor_date)} · ${data.selected_cycle.window_sessions} sessions`} />
        <Metric label="Historical evidence" value={`${data.selected_cycle.sample_years} years · ${data.selected_cycle.win_rate_pct.toFixed(0)}% win`} />
        <Metric label="Median intended move" value={pct(data.selected_cycle.median_return_pct)} tone={data.selected_cycle.direction === "bullish" ? "up" : "down"} />
        <Metric label="Cycle + seasonality" value={seasonalityLabel(data.seasonality_confirmation.status)} tone={data.seasonality_confirmation.status === "ALIGNED" ? "up" : data.seasonality_confirmation.status === "CONFLICTING" ? "down" : "warning"} />
        <Metric label="Stress → recovered" value={`${data.selected_cycle.recovered_years} years`} tone="warning" />
      </div>

      <MonthWiseCycleCalendar groups={monthGroups} activeMonth={activeMonth} selectedCycleId={data.selected_cycle.cycle_id} onMonthChange={setSelectedMonth} onCycleChange={chooseCycle} />

      {data.decision_context && <GcdReviewFlag context={data.decision_context} />}

      {data.decision_context && <ConfirmationScorecard context={data.decision_context} />}

      <CycleQualityCheck cycle={data.selected_cycle} cycles={data.cycles} annualResults={data.annual_results} />

      <LiveOutcomeTracker tracking={data.outcome_tracking} />

      <details className="rounded-2xl border" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
        <summary className="cursor-pointer list-none px-4 py-4 outline-none focus-visible:ring-2 sm:px-5"><span className="block text-xs font-bold tracking-[.16em]" style={{ color: "var(--accent-up-text)" }}>CURRENT EVIDENCE · CLICK TO OPEN</span><span className="mt-1 block text-lg font-bold">Cycle Decision Desk — technical, market, delivery, volume, OBV and F&amp;O detail</span><span className="mt-1 block text-sm" style={{ color: "var(--text-secondary)" }}>All current-context cards remain available here; they are collapsed only to keep the page fast to scan.</span></summary>
        <div className="border-t p-4 sm:p-5" style={{ borderColor: "var(--border)" }}><DecisionDesk symbol={data.symbol} context={data.decision_context} /></div>
      </details>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.45fr)_minmax(320px,.8fr)]">
        <article className="rounded-2xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
          <p className="text-xs font-bold tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>HISTORICAL CYCLE OUTCOMES</p>
          <h3 className="mt-1 text-lg font-bold">Click any available year to inspect its real candles</h3>
          <div className="mt-3 overflow-x-auto"><table className="w-full min-w-[680px] text-left text-sm"><thead style={{ color: "var(--text-secondary)" }}><tr className="border-b" style={{ borderColor: "var(--border)" }}><th className="p-2 font-medium">Year</th><th className="p-2 font-medium">Entry → boundary</th><th className="p-2 font-medium">Directional return</th><th className="p-2 font-medium">Max adverse</th><th className="p-2 font-medium">Outcome</th></tr></thead><tbody>{historicalRows.map((item) => item.kind === "available" ? <tr key={item.row.year} tabIndex={0} role="button" onClick={() => chooseYear(item.row)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); chooseYear(item.row); } }} className="cursor-pointer border-b outline-none hover:bg-[var(--surface-raised)] focus-visible:ring-2" style={{ borderColor: "var(--border)", backgroundColor: item.row.year === data.review.year ? "var(--surface-raised)" : undefined }}><td className="p-2.5 font-mono font-bold">{item.row.year}</td><td className="p-2.5 text-xs" style={{ color: "var(--text-secondary)" }}>{dateLabel(item.row.entry_date)} → {dateLabel(item.row.exit_date)}</td><td className="p-2.5 font-mono" style={{ color: item.row.intended_return_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{pct(item.row.intended_return_pct)}</td><td className="p-2.5 font-mono" style={{ color: item.row.cycle_stress ? "var(--warning-text)" : "var(--text-secondary)" }}>{item.row.cycle_stress ? pct(item.row.maximum_adverse_pct) : "No breach"}</td><td className="p-2.5"><OutcomeBadge outcome={item.row.outcome} /></td></tr> : <tr key={item.row.year} className="border-b" style={{ borderColor: "var(--border)", backgroundColor: "var(--warning-tint-bg)" }}><td className="p-2.5 font-mono font-bold">{item.row.year}</td><td className="p-2.5 text-xs" colSpan={4} style={{ color: "var(--warning-text)" }}><b>Unavailable:</b> {item.row.reason}</td></tr>)}</tbody></table></div>
          <p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>Every stored year is shown. An unavailable year is not scored because its daily-candle window is incomplete; its exact reason stays visible instead of being silently omitted.</p>
          <p className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>Directional return is aligned to the cycle’s side: a positive bearish result means the price fell during the window. The candle review below shows the actual entry-to-exit price move.</p>
          <div className="mt-4 rounded-lg border-l-2 p-3 text-xs" style={{ borderColor: "var(--warning-text)", backgroundColor: "var(--warning-tint-bg)", color: "var(--warning-text)" }}>{data.method.note}</div>
        </article>

      <article className="rounded-2xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><p className="text-xs font-bold tracking-[.14em]" style={{ color: toneForSeasonality(data.seasonality_confirmation.status) }}>INDEPENDENT SEASONALITY AUDIT</p><h3 className="mt-1 text-lg font-bold">{data.seasonality_confirmation.status.replaceAll("_", " ")}</h3><p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>{data.seasonality_confirmation.summary}</p><div className="mt-4 space-y-2">{data.seasonality_confirmation.months.map((month) => <div key={month.month} className="flex items-center justify-between gap-3 rounded-lg border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div><b>{month.month_name}</b><span className="ml-2 text-xs" style={{ color: "var(--text-secondary)" }}>{month.years} years</span></div><div className="text-right"><b className="font-mono" style={{ color: month.average_return_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{pct(month.average_return_pct)}</b><span className="ml-2 text-xs" style={{ color: "var(--text-secondary)" }}>{month.win_rate_pct.toFixed(0)}% win</span></div></div>)}</div><p className="mt-4 text-xs" style={{ color: "var(--text-secondary)" }}>This does not change the cycle score. It only shows whether the full calendar months support or conflict with the selected date-window.</p></article></div>

      <article className="rounded-2xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><div className="flex flex-wrap items-baseline justify-between gap-2"><div><p className="text-xs font-bold tracking-[.14em]" style={{ color: "var(--accent-up-text)" }}>HISTORICAL CANDLE REVIEW</p><h3 className="mt-1 text-lg font-bold">{data.review.year} · {dateLabel(data.review.entry_date)} → {dateLabel(data.review.exit_date)}</h3></div><OutcomeBadge outcome={data.review.outcome} /></div><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>The chart includes stored candles before entry and after exit. Switch between verified Daily and Weekly views; exact entry and exit close prices stay marked.</p><GcdCandlestickChart key={`${data.review.year}-${data.review.entry_date}-${data.review.exit_date}`} review={data.review} /><div className="mt-3 grid gap-2 text-sm sm:grid-cols-5"><SmallMetric label="Entry price" value={price(data.review.entry_price)} tone="up" /><SmallMetric label="Exit price" value={price(data.review.exit_price)} tone={data.review.exit_price >= data.review.entry_price ? "up" : "down"} /><SmallMetric label="Price move (entry → exit)" value={pct(data.review.return_pct)} tone={data.review.return_pct >= 0 ? "up" : "down"} /><SmallMetric label="Maximum adverse move" value={pct(data.review.maximum_adverse_pct)} tone={data.review.cycle_stress ? "warning" : undefined} /><SmallMetric label="Outcome" value={data.review.outcome} tone={data.review.outcome === "FAILED" ? "down" : "up"} /></div></article>
    </>}
  </section>;
}

export function GcdCycleSection() {
  const [view, setView] = useState<"explorer" | "radar">("explorer");
  const [requested, setRequested] = useState<{ symbol: string; cycleId: string } | null>(null);
  const openCandidate = (symbol: string, cycleId: string) => {
    setRequested({ symbol, cycleId });
    setView("explorer");
  };
  const tabStyle = (active: boolean) => ({
    backgroundColor: active ? "var(--accent-up)" : "var(--surface-raised)",
    color: active ? "var(--button-primary-text)" : "var(--text-primary)",
  });
  return <section className="mt-6">
    <div role="tablist" aria-label="GCD tools" className="inline-flex flex-wrap gap-2 rounded-2xl border p-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <button type="button" role="tab" aria-selected={view === "explorer"} onClick={() => setView("explorer")} className="rounded-xl px-4 py-2.5 text-sm font-bold" style={tabStyle(view === "explorer")}>Cycle Explorer</button>
      <button type="button" role="tab" aria-selected={view === "radar"} onClick={() => setView("radar")} className="rounded-xl px-4 py-2.5 text-sm font-bold" style={tabStyle(view === "radar")}>Cycle Radar</button>
    </div>
    {view === "explorer" ? <GcdCycleExplorer requested={requested} /> : <GcdCycleRadar onOpenCandidate={openCandidate} />}
  </section>;
}

function Metric({ label, value, tone }: { label: string; value: string; tone?: "up" | "down" | "warning" }) {
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : tone === "warning" ? "var(--warning-text)" : "var(--text-primary)";
  return <div className="border-b p-4 sm:border-r lg:border-b-0" style={{ borderColor: "var(--border)" }}><span className="block text-xs" style={{ color: "var(--text-secondary)" }}>{label}</span><b className="mt-1 block font-mono text-sm" style={{ color }}>{value}</b></div>;
}

function SmallMetric({ label, value, tone }: { label: string; value: string; tone?: "up" | "down" | "warning" }) {
  const color = tone === "up" ? "var(--accent-up-text)" : tone === "down" ? "var(--down-text)" : tone === "warning" ? "var(--warning-text)" : "var(--text-primary)";
  return <div className="rounded-lg border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><span className="block text-xs" style={{ color: "var(--text-secondary)" }}>{label}</span><b className="mt-1 block font-mono text-sm" style={{ color }}>{value}</b></div>;
}
