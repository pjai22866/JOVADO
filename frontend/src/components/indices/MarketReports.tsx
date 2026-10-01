"use client";

import { useEffect, useMemo, useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getMarketRefreshStatus, getMarketReport } from "@/lib/api";
import type { MarketRefreshStatus, MarketReport, MarketReportSectorRow } from "@/types/all-index";

type ReportKind = "daily" | "weekly";

function formatPercent(value: number): string {
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}%`;
}

function formatTimestamp(value: string | null | undefined): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-IN", {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: true,
  }).format(new Date(value));
}

function reportTone(status: MarketReport["status"] | undefined): BadgeTone {
  if (status === "COMPLETED") return "up";
  if (status === "PARTIAL") return "warning";
  return "down";
}

function freshnessLabel(refresh: MarketRefreshStatus | null): { tone: BadgeTone; text: string } {
  if (!refresh?.available) return { tone: "warning", text: "Refresh not run yet" };
  if (refresh.status === "COMPLETED") return { tone: "up", text: "Fresh completed data" };
  if (refresh.status === "COMPLETED_WITH_STALE_SOURCE") return { tone: "warning", text: "Previous data retained" };
  if (refresh.status === "RUNNING") return { tone: "neutral", text: "Refresh in progress" };
  return { tone: "down", text: "Refresh needs attention" };
}

function readableLoadError(cause: unknown): string {
  if (cause instanceof ApiError && cause.status === 404) {
    return "JOVADO’s local service is still on the previous update. Reopen JOVADO once, then select Try again.";
  }
  return cause instanceof ApiError ? cause.message : "Couldn't load the market report.";
}

function SectorList({
  title,
  rows,
  tone,
  onSelect,
}: {
  title: string;
  rows: MarketReportSectorRow[];
  tone: "up" | "down";
  onSelect: (name: string) => void;
}) {
  return (
    <section className="rounded-xl border p-3" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface)" }}>
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{title}</h3>
        <Badge tone={tone}>{rows.length}</Badge>
      </div>
      {rows.length === 0 ? (
        <p className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>No confirmed sector is in this side of the ranking.</p>
      ) : (
        <div className="mt-2 divide-y" style={{ borderColor: "var(--border-default)" }}>
          {rows.map((row, position) => (
            <button
              key={row.index_name}
              type="button"
              onClick={() => onSelect(row.index_name)}
              className="flex min-h-11 w-full items-center justify-between gap-3 py-2 text-left focus-visible:outline focus-visible:outline-2"
              style={{ outlineColor: "var(--accent-up)" }}
            >
              <span className="min-w-0 text-sm font-medium" style={{ color: "var(--text-primary)" }}>
                <span className="mr-2 text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>{position + 1}</span>
                {row.index_name.replace(/^Nifty\s+/i, "")}
              </span>
              <span className="shrink-0 text-sm font-semibold tabular-nums" style={{ color: tone === "up" ? "var(--accent-up-text)" : "var(--down-text)" }}>
                {formatPercent(row.outperformance_pct)}
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

export function MarketReports({ onSelectIndex }: { onSelectIndex: (indexName: string) => void }) {
  const [kind, setKind] = useState<ReportKind>("daily");
  const [response, setResponse] = useState<{ kind: ReportKind; report: MarketReport | null; message: string | null } | null>(null);
  const [refresh, setRefresh] = useState<MarketRefreshStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedWindow, setSelectedWindow] = useState<number | null>(null);
  const [retryVersion, setRetryVersion] = useState(0);

  useEffect(() => {
    let active = true;
    setError(null);
    setResponse(null);
    Promise.all([getMarketReport(kind), getMarketRefreshStatus()])
      .then(([marketReport, marketRefresh]) => {
        if (!active) return;
        setResponse({ kind, report: marketReport.report ?? null, message: marketReport.message ?? null });
        setRefresh(marketRefresh);
      })
      .catch((cause) => {
        if (!active) return;
        setError(readableLoadError(cause));
      });
    return () => { active = false; };
  }, [kind, retryVersion]);

  const report = response?.kind === kind ? response.report : null;
  const activeWindow = useMemo(() => {
    if (!report) return null;
    return report.windows.find((window) => window.days === selectedWindow)
      ?? report.windows.find((window) => window.days === report.basis.primary_window_days)
      ?? report.windows[0]
      ?? null;
  }, [report, selectedWindow]);
  const freshness = freshnessLabel(refresh);

  return (
    <section aria-labelledby="market-report-heading">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>After-market briefing</p>
          <h2 id="market-report-heading" className="mt-1 font-[family-name:var(--font-heading)] text-2xl font-semibold" style={{ color: "var(--text-primary)" }}>Sector Leadership Report</h2>
          <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>Start with the sector evidence. Select a sector to open its stocks, structure and levels below.</p>
        </div>
        <Badge tone={freshness.tone}>{freshness.text}</Badge>
      </div>

      <div className="mb-3 flex flex-wrap gap-2" role="tablist" aria-label="Market report period">
        {(["daily", "weekly"] as const).map((item) => (
          <button
            key={item}
            type="button"
            role="tab"
            aria-selected={kind === item}
            onClick={() => { setKind(item); setSelectedWindow(null); }}
            className="min-h-11 rounded-full px-4 text-sm font-semibold focus-visible:outline focus-visible:outline-2"
            style={{ backgroundColor: kind === item ? "var(--accent-up)" : "var(--accent-dim)", color: kind === item ? "var(--accent-contrast)" : "var(--text-primary)", outlineColor: "var(--accent-up)" }}
          >
            {item === "daily" ? "Daily" : "Weekly"}
          </button>
        ))}
      </div>

      {error ? (
        <GlassCard>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm" style={{ color: "var(--down-text)" }}>{error}</p>
            <button
              type="button"
              onClick={() => setRetryVersion((version) => version + 1)}
              className="min-h-10 rounded-lg border px-3 text-sm font-semibold focus-visible:outline focus-visible:outline-2"
              style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}
            >
              Try again
            </button>
          </div>
        </GlassCard>
      ) : !response ? (
        <div className="grid gap-3 md:grid-cols-2" aria-busy="true" aria-live="polite">
          <div className="h-44 animate-pulse rounded-2xl" style={{ backgroundColor: "var(--surface)" }} />
          <div className="h-44 animate-pulse rounded-2xl" style={{ backgroundColor: "var(--surface)" }} />
        </div>
      ) : !report ? (
        <GlassCard>
          <p className="font-semibold" style={{ color: "var(--text-primary)" }}>{kind === "daily" ? "Today’s report is waiting for the after-market refresh." : "The first weekly report will be ready on Saturday morning."}</p>
          <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{response.message ?? "No data has been guessed or replaced with an older ranking."}</p>
          <p className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>
            {kind === "daily"
              ? "Automatic refresh runs on market days at 6:45 PM, using completed-close data only. The report appears after the first successful refresh."
              : "The weekly report runs Saturday at 9:00 AM from the latest completed daily data."}
          </p>
        </GlassCard>
      ) : (
        <GlassCard className="p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="font-semibold" style={{ color: "var(--text-primary)" }}>{kind === "daily" ? "Daily sector leadership" : "Weekly sector leadership"}</p>
              <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Generated {formatTimestamp(report.generated_at)} · completed-close data only</p>
            </div>
            <Badge tone={reportTone(report.status)}>{report.status === "COMPLETED" ? "Complete" : report.status === "PARTIAL" ? "Partially available" : "Unavailable"}</Badge>
          </div>
          {report.issue ? <p className="mt-3 text-xs" style={{ color: "var(--down-text)" }}>{report.issue}</p> : null}
          <div className="mt-4 flex flex-wrap gap-2" aria-label="Report time window">
            {report.windows.map((window) => (
              <button
                key={window.days}
                type="button"
                disabled={!window.available}
                onClick={() => setSelectedWindow(window.days)}
                className="min-h-10 rounded-full px-3 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline focus-visible:outline-2"
                style={{ backgroundColor: activeWindow?.days === window.days ? "var(--accent-up)" : "var(--accent-dim)", color: activeWindow?.days === window.days ? "var(--accent-contrast)" : "var(--text-primary)", outlineColor: "var(--accent-up)" }}
              >
                {window.days}D
              </button>
            ))}
          </div>
          {activeWindow?.issue ? <p className="mt-3 text-xs" style={{ color: "var(--down-text)" }}>{activeWindow.issue}</p> : null}
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            <SectorList title={`Top 5 ahead of Nifty · ${activeWindow?.days ?? "—"}D`} rows={activeWindow?.leaders ?? []} tone="up" onSelect={onSelectIndex} />
            <SectorList title={`Top 5 behind Nifty · ${activeWindow?.days ?? "—"}D`} rows={activeWindow?.laggards ?? []} tone="down" onSelect={onSelectIndex} />
          </div>
          <p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>{report.basis.description}</p>
        </GlassCard>
      )}
    </section>
  );
}
