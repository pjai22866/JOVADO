"use client";

import { useEffect, useRef, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { getStaircaseAlerts } from "@/lib/api";
import { AccumulationSignalCard } from "./AccumulationSignalCard";
import type { StaircaseAlertsResponse } from "@/types/staircase-alerts";

function formatDateLabel(dateStr: string): string {
  const d = new Date(dateStr);
  return Number.isNaN(d.getTime()) ? dateStr : d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

// Extracted from PatternAlertsSection.tsx into its own top-level tab
// (Scan Hub redesign, approved 2026-08-27) -- previously nested inside
// Pattern Alerts and sharing ITS selectedDate rather than having any
// prev/next control of its own. Now standalone: since the two are no
// longer simultaneously visible on screen, this always shows its own
// latest available date instead of a cross-tab-shared one that
// wouldn't mean anything once they're separate tabs. Card grid /
// loading skeleton / empty state are otherwise pixel-identical to
// before the split.
export function AccumulationSignalsSection() {
  const [data, setData] = useState<StaircaseAlertsResponse | null>(null);
  const requestKeyRef = useRef(0);

  useEffect(() => {
    const key = ++requestKeyRef.current;
    getStaircaseAlerts()
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
      })
      .catch(() => {
        if (requestKeyRef.current !== key) return;
        setData(null);
      });
  }, []);

  return (
    <GlassCard className="mt-6">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          Accumulation Signals
        </h3>
        {data?.as_of_date && (
          <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
            as of {formatDateLabel(data.as_of_date)}
          </span>
        )}
      </div>
      {!data ? (
        <div className="animate-pulse rounded-xl" style={{ height: 120, backgroundColor: "var(--surface)" }} />
      ) : data.alerts.length === 0 ? (
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
          No accumulation signals for this date.
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {data.alerts.map((row) => (
            <AccumulationSignalCard key={row.symbol} row={row} />
          ))}
        </div>
      )}
    </GlassCard>
  );
}
