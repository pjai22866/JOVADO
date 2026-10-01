"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, getSymbolResearchReport } from "@/lib/api";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import type { CanonicalResearchReport, ResearchTimeframe } from "@/types/research-v2";

const TIMEFRAMES: ResearchTimeframe[] = ["M", "W", "D", "1H", "15m"];
const LABELS: Record<ResearchTimeframe, string> = { M: "1M", W: "1W", D: "1D", "1H": "1H", "15m": "15m" };

function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  return value.toLowerCase().replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function tone(value: string | null | undefined): BadgeTone {
  if (!value) return "dim";
  if (/(BULL|UP|POSITIVE|HEALTHY)/.test(value)) return "up";
  if (/(BEAR|DOWN|NEGATIVE|EXHAUSTED|REVERSAL_RISK)/.test(value)) return "down";
  if (/(TRANSITION|DEVELOPING|PULLBACK|WEAKENING|EXTENDED)/.test(value)) return "warning";
  return "neutral";
}

function SnapshotSummary({ report }: { report: CanonicalResearchReport }) {
  const trendByTf = new Map(report.reports.trend.timeframes.map((item) => [item.timeframe, item]));
  const rsiByTf = new Map(report.reports.rsi_momentum.timeframes.map((item) => [item.timeframe, item]));
  return (
    <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
      {TIMEFRAMES.map((timeframe) => {
        const trend = trendByTf.get(timeframe);
        const rsi = rsiByTf.get(timeframe);
        return (
          <div key={timeframe} className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>{LABELS[timeframe]}</span>
              <Badge tone={trend?.status === "READY" ? tone(trend.state) : "dim"}>{trend?.status === "READY" ? humanize(trend.state) : "No data"}</Badge>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Health</p>
                <p className="mt-1 text-xs" style={{ color: "var(--text-primary)" }}>{humanize(trend?.health?.state)}</p>
              </div>
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>RSI 14</p>
                <p className="mt-1 text-xs tabular-nums" style={{ color: "var(--text-primary)" }}>
                  {rsi?.rsi14 === null || rsi?.rsi14 === undefined ? "—" : Number(rsi.rsi14).toFixed(1)}
                </p>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function TechnicalOverviewCard({ symbol, initialReport }: { symbol: string; initialReport?: CanonicalResearchReport }) {
  const [report, setReport] = useState<CanonicalResearchReport | null>(initialReport ?? null);
  const [error, setError] = useState<{ symbol: string; message: string } | null>(null);
  const initialReportId = initialReport?.report_id ?? null;

  useEffect(() => {
    if (initialReportId) return;
    const controller = new AbortController();
    getSymbolResearchReport(symbol, { includeCharts: false, signal: controller.signal })
      .then((response) => {
        setReport(response.report);
        setError(null);
      })
      .catch((cause) => {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError({
          symbol,
          message: cause instanceof ApiError ? cause.message : "Technical summary is temporarily unavailable.",
        });
      });
    return () => controller.abort();
  }, [initialReportId, symbol]);

  const currentReport = report?.symbol === symbol ? report : null;
  const currentError = error?.symbol === symbol ? error.message : null;

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
              Technical snapshot
            </h2>
            {currentReport && <Badge tone={currentReport.core_status === "COMPLETE" ? "up" : "warning"}>{humanize(currentReport.core_status)}</Badge>}
          </div>
          <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
            Compact confirmed-candle context. Full evidence and levels stay on the separate Technical page.
          </p>
        </div>
        <Link
          href={`/trend-analyzer?symbol=${encodeURIComponent(symbol)}`}
          className="inline-flex min-h-11 items-center rounded-full border px-4 py-2 text-xs font-semibold"
          style={{ borderColor: "var(--border)", color: "var(--accent-up-text)" }}
        >
          Open Technical Analyzer
        </Link>
      </div>

      {!currentReport && !currentError && (
        <div aria-busy="true" aria-live="polite" className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <span className="sr-only">Loading canonical technical summary.</span>
          {TIMEFRAMES.map((timeframe) => (
            <div key={timeframe} className="h-24 animate-pulse rounded-xl" style={{ backgroundColor: "color-mix(in srgb, var(--surface) 70%, var(--border))" }} />
          ))}
        </div>
      )}

      {currentError && (
        <div role="status" className="mt-4 rounded-xl border px-4 py-3 text-xs" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
          {currentError} Research data below remains available; use “Open Technical Analyzer” to retry the full report.
        </div>
      )}

      {currentReport && <SnapshotSummary report={currentReport} />}
    </GlassCard>
  );
}
