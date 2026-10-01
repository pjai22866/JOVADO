"use client";

import { useEffect, useMemo, useState } from "react";
import { AnalysisCandlestickChart, type CanonicalChartZone } from "@/app/chart-intelligence/_components/AnalysisCandlestickChart";
import { getLiveChartCandle, getLiveChartQuote, getSymbolResearchReport } from "@/lib/api";
import type { ChartCandle, LiveChartQuote } from "@/types/chart-intelligence";
import type { ResearchTimeframe, SymbolResearchResponse } from "@/types/research-v2";
import { GlassCard } from "@/components/ui/GlassCard";
import { usePageVisibility } from "@/hooks/usePageVisibility";

const frames: ResearchTimeframe[] = ["M", "W", "D", "1H", "15m"];
const labels: Record<ResearchTimeframe, string> = { M: "Monthly", W: "Weekly", D: "Daily", "1H": "Hourly", "15m": "15m" };
const chartLevelTimeframe: Record<ResearchTimeframe, "1m" | "1w" | "1d" | "1h" | "15m"> = { M: "1m", W: "1w", D: "1d", "1H": "1h", "15m": "15m" };
const levelSourceFrames: Record<ResearchTimeframe, ResearchTimeframe[]> = {
  M: ["M"],
  W: ["W", "M"],
  D: ["D", "W"],
  "1H": ["1H", "D"],
  "15m": ["15m", "1H"],
};
const timeframeLegend: Array<{ timeframe: ResearchTimeframe; label: string; color: string }> = [
  { timeframe: "M", label: "M", color: "var(--chart-level-monthly)" },
  { timeframe: "W", label: "W", color: "var(--chart-level-weekly)" },
  { timeframe: "D", label: "D", color: "var(--chart-level-daily)" },
  { timeframe: "1H", label: "1H", color: "var(--chart-level-hourly)" },
  { timeframe: "15m", label: "15m", color: "var(--chart-level-intraday)" },
];
const text = (value: string) => value.replaceAll("_", " ");

export function UnifiedTechnicalChart({ response }: { response: SymbolResearchResponse }) {
  const [timeframe, setTimeframe] = useState<ResearchTimeframe>("D");
  const [quote, setQuote] = useState<LiveChartQuote | null>(null);
  const [developing, setDeveloping] = useState<ChartCandle | null>(null);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [comparison, setComparison] = useState<SymbolResearchResponse["comparison"]>(null);
  const [comparing, setComparing] = useState(false);
  const [comparisonError, setComparisonError] = useState<string | null>(null);
  const isPageVisible = usePageVisibility();
  const symbol = response.report.symbol;
  useEffect(() => {
    if (!isPageVisible) return;
    let cancelled = false;
    let running = false;
    const refresh = async () => {
      if (running) return;
      running = true;
      try {
        const [q, c] = await Promise.all([getLiveChartQuote(symbol), getLiveChartCandle(symbol, timeframe)]);
        if (!cancelled) { setQuote(q); setDeveloping(c.developing_candle); setLiveError(c.status === "UNAVAILABLE" ? c.message : null); }
      } catch { if (!cancelled) { setDeveloping(null); setLiveError("Live preview unavailable. Confirmed analysis remains below."); } }
      finally { running = false; }
    };
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15_000);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [isPageVisible, symbol, timeframe]);
  const series = response.charts.find(frame => frame.timeframe === timeframe);
  const candles = useMemo(() => (series?.bars ?? []).filter(bar => bar.state === "CONFIRMED").map(bar => ({
    time: bar.date.length === 10 ? `${bar.date}T09:15:00+05:30` : bar.date,
    open: Number(bar.open), high: Number(bar.high), low: Number(bar.low), close: Number(bar.close), volume: bar.volume, state: bar.state,
  })), [series]);
  const zones = useMemo<CanonicalChartZone[]>(() => {
    const structuralFrames = levelSourceFrames[timeframe];
    const selected = structuralFrames.flatMap((sourceTimeframe) => {
      const source = response.report.reports.support_resistance.timeframes.find(frame => frame.timeframe === sourceTimeframe);
      const active = (source?.zones ?? []).filter(zone => (
        ["SUPPORT", "RESISTANCE"].includes(zone.current_role)
        && !["BROKEN", "RETIRED", "ROLE_FLIP_PENDING"].includes(zone.lifecycle)
      ));
      return ["SUPPORT", "RESISTANCE"].flatMap(role => active
        .filter(zone => zone.current_role === role)
        .sort((a, b) => Number(a.distance_from_spot_pct) - Number(b.distance_from_spot_pct))
        .slice(0, 1));
    });
    const output: CanonicalChartZone[] = selected.map(zone => ({
      id: zone.zone_id,
      label: `${zone.timeframe} ${zone.current_role === "SUPPORT" ? "support" : "resistance"}`,
      lower: Number(zone.lower),
      upper: Number(zone.upper),
      role: zone.current_role === "SUPPORT" ? "support" : "resistance",
      timeframe: chartLevelTimeframe[zone.timeframe],
    }));
    const blocks = response.report.reports.order_blocks.timeframes.find(frame => frame.timeframe === timeframe)?.blocks ?? [];
    for (const block of blocks.filter(b => b.lifecycle !== "INVALIDATED").slice(-1)) output.push({ id: `ob-${block.confirmed_at}`, label: `OB · ${block.direction}`, lower: Number(block.full_lower), upper: Number(block.full_upper), role: "orderblock" });
    return output;
  }, [response.report, timeframe]);
  const compare = async () => {
    setComparing(true); setComparisonError(null);
    try { const result = await getSymbolResearchReport(symbol, { includeCharts: false, includeComparison: true }); setComparison(result.comparison); }
    catch { setComparisonError("Comparison unavailable. Retry when the data service is ready."); }
    finally { setComparing(false); }
  };
  return <GlassCard className="p-3">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-3 text-sm">
      <span>{symbol} · {quote?.ltp != null ? `₹${quote.ltp.toLocaleString("en-IN")}` : "—"} · {liveError ? "PREVIEW UNAVAILABLE" : quote?.status ?? "CONNECTING"}</span>
      <span style={{ color: "var(--text-secondary)" }}>Live preview every 15s · decisions use confirmed candles</span>
    </div>
    {liveError && <p role="status" className="mb-2 text-sm">{liveError}</p>}
    {candles.length > 0 ? <AnalysisCandlestickChart candles={candles} symbol={symbol} label={labels[timeframe]} canonicalZones={zones} developingCandle={developing}
      toolbarLead={<div className="flex gap-1" role="group" aria-label="Chart timeframe">{frames.map(frame => <button key={frame} type="button" aria-pressed={frame === timeframe} className="min-h-11 rounded border px-3 text-sm" style={{ borderColor: frame === timeframe ? "var(--accent-up)" : "var(--border)" }} onClick={() => { setDeveloping(null); setTimeframe(frame); }}>{frame}</button>)}</div>}
      toolbarStatus={<div className="flex flex-wrap items-center gap-2 text-xs" aria-label="Support and resistance timeframe colour legend"><span>Confirmed levels · {timeframe}</span><span aria-hidden="true">•</span>{timeframeLegend.filter(item => levelSourceFrames[timeframe].includes(item.timeframe)).map(item => <span key={item.timeframe} className="inline-flex items-center gap-1"><i aria-hidden="true" className="h-2 w-2 rounded-full" style={{ backgroundColor: item.color }} /><span>{item.label}</span></span>)}</div>}
      allowDrawings={false} /> : <div><div className="flex gap-2">{frames.map(frame => <button type="button" className="min-h-11 px-3" key={frame} onClick={() => setTimeframe(frame)}>{frame}</button>)}</div><p>{series?.reason ?? "No confirmed chart history for this timeframe."}</p></div>}
    <details className="mt-4 rounded-lg border p-3" style={{ borderColor: "var(--border)" }}>
      <summary className="cursor-pointer text-sm font-semibold">Market context and data availability</summary>
      <ul className="mt-3 space-y-2 text-sm">{response.context_sources?.map(source => <li key={source.name}><strong>{source.name}</strong> · {text(source.status)}{source.reason ? ` — ${source.reason}` : ""}</li>)}</ul>
    </details>
    <details className="mt-3 rounded-lg border p-3" style={{ borderColor: "var(--border)" }}>
      <summary className="cursor-pointer text-sm font-semibold">Compare old and new analysis</summary>
      <p className="my-3 text-sm">Both methods receive the same confirmed candles. This comparison does not change your active setup.</p>
      <button type="button" disabled={comparing} className="min-h-11 rounded border px-4 text-sm" onClick={() => void compare()}>{comparing ? "Comparing…" : "Run comparison"}</button>
      {comparisonError && <p role="alert">{comparisonError}</p>}
      {comparison && <div className="mt-3 space-y-3"><p className="text-sm">{comparison.note}</p>{comparison.rows.map(row => <article key={row.timeframe} className="rounded border p-3 text-sm" style={{ borderColor: "var(--border)" }}><strong>{row.timeframe} · {row.candles} confirmed candles</strong><p>Old composite: {text(row.legacy_trend)} · New trend: {text(row.canonical_trend)}</p><p>New health: {row.canonical_health ? text(row.canonical_health) : "—"} · RSI: {row.canonical_rsi == null ? "—" : Number(row.canonical_rsi).toFixed(1)}</p><p>{row.legacy_error ?? row.legacy_evidence.timeframe_summary?.detail}</p></article>)}</div>}
    </details>
  </GlassCard>;
}
