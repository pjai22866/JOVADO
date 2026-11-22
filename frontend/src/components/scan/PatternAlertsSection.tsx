"use client";

import { useEffect, useRef, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getPatternAlerts } from "@/lib/api";
import { StrongMatchCard } from "./StrongMatchCard";
import { PatternAlertsTable } from "./PatternAlertsTable";
import type { PatternAlertsResponse } from "@/types/pattern-alerts";

function formatDateLabel(dateStr: string): string {
  const d = new Date(dateStr);
  return Number.isNaN(d.getTime()) ? dateStr : d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

// Above-SMA filter toggles (2026-08-27) -- a server round-trip via the
// above_sma_50/above_sma_200 query params already added to the router,
// NOT a client-side re-filter of already-fetched rows: keeps the
// close > sma_X comparison isolated to the one place it's already
// implemented (pattern_alerts.py's get_pattern_alerts_page), so
// refining that rule later never means updating two copies of it.
type SmaFilterKey = "above_sma_50" | "above_sma_200";
const SMA_FILTERS: { key: SmaFilterKey; label: string }[] = [
  { key: "above_sma_50", label: "Above 50 SMA" },
  { key: "above_sma_200", label: "Above 200 SMA" },
];

export function PatternAlertsSection() {
  const [selectedDate, setSelectedDate] = useState<string | undefined>(undefined);
  const [aboveSma50, setAboveSma50] = useState(false);
  const [aboveSma200, setAboveSma200] = useState(false);
  const [data, setData] = useState<PatternAlertsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = `${selectedDate ?? "latest"}|${aboveSma50}|${aboveSma200}`;
    requestKeyRef.current = key;
    getPatternAlerts(selectedDate, aboveSma50, aboveSma200)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load pattern alerts.");
        setData(null);
      });
  }, [selectedDate, aboveSma50, aboveSma200]);

  if (error) {
    return (
      <p className="mt-6 text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }

  if (!data) {
    return (
      <div className="mt-6 space-y-4">
        <div className="animate-pulse rounded-2xl" style={{ height: 60, backgroundColor: "var(--surface)" }} />
        <div className="animate-pulse rounded-2xl" style={{ height: 200, backgroundColor: "var(--surface)" }} />
      </div>
    );
  }

  if (!data.as_of_date) {
    return (
      <p className="mt-6 text-sm" style={{ color: "var(--text-secondary)" }}>
        No pattern alerts recorded yet — run the daily detection batch to populate this page.
      </p>
    );
  }

  const dateIdx = data.available_dates.indexOf(data.as_of_date);
  const hasPrev = dateIdx > 0;
  const hasNext = dateIdx >= 0 && dateIdx < data.available_dates.length - 1;

  return (
    <div className="mt-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="text-sm" style={{ color: "var(--text-secondary)" }}>
          <span className="font-medium" style={{ color: "var(--text-primary)" }}>
            {data.tier1.length + data.tier2.length} alerts
          </span>{" "}
          ·{" "}
          <span className="font-medium" style={{ color: "var(--accent-up-text)" }}>
            {data.tier2.length} strong
          </span>{" "}
          · as of {formatDateLabel(data.as_of_date)}
        </span>
        <div className="flex gap-1 text-xs">
          <button
            type="button"
            disabled={!hasPrev}
            onClick={() => setSelectedDate(data.available_dates[dateIdx - 1])}
            className="rounded-full px-3 py-1"
            style={{ color: "var(--text-secondary)", opacity: hasPrev ? 1 : 0.35, cursor: hasPrev ? "pointer" : "not-allowed" }}
          >
            ← Prev day
          </button>
          <button
            type="button"
            disabled={!hasNext}
            onClick={() => setSelectedDate(data.available_dates[dateIdx + 1])}
            className="rounded-full px-3 py-1"
            style={{ color: "var(--text-secondary)", opacity: hasNext ? 1 : 0.35, cursor: hasNext ? "pointer" : "not-allowed" }}
          >
            Next day →
          </button>
        </div>
      </div>

      <div className="flex gap-1 text-xs">
        {SMA_FILTERS.map(({ key, label }) => {
          const active = key === "above_sma_50" ? aboveSma50 : aboveSma200;
          const toggle = key === "above_sma_50" ? () => setAboveSma50((v) => !v) : () => setAboveSma200((v) => !v);
          return (
            <button
              key={key}
              type="button"
              onClick={toggle}
              className="rounded-full px-3 py-1"
              style={{
                backgroundColor: active ? "var(--accent-dim)" : "transparent",
                color: active ? "var(--accent-up-text)" : "var(--text-secondary)",
              }}
            >
              {label}
            </button>
          );
        })}
      </div>

      {data.tier2.length > 0 && (
        <div>
          <div className="mb-2 text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Strong matches
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {data.tier2.map((row) => (
              <StrongMatchCard key={row.symbol} row={row} />
            ))}
          </div>
        </div>
      )}

      {data.calculation_note && <p className="text-xs" style={{ color: "var(--text-secondary)" }}>{data.calculation_note}</p>}
      <GlassCard>
        <h3 className="mb-4 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          All qualifying alerts
        </h3>
        <PatternAlertsTable rows={data.tier1} />
      </GlassCard>
      {!!data.legacy_reference?.length && <details className="rounded-xl border p-4" style={{ borderColor: "var(--border)" }}><summary className="cursor-pointer text-sm" style={{ color: "var(--text-secondary)" }}>Earlier calculation reference · {data.legacy_reference.length} records</summary><p className="my-3 text-xs" style={{ color: "var(--text-secondary)" }}>These historical records used the previous calculation. They are retained for review and are not current weighted-delivery confirmations.</p><PatternAlertsTable rows={data.legacy_reference} /></details>}
    </div>
  );
}
