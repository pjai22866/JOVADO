"use client";

import { useEffect, useMemo, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getAllMatches } from "@/lib/api";
import type { AllMatchesResponse } from "@/types/scan-hub-matches";
import {
  AllMatchesFilters,
  applyAllMatchesFilters,
  DEFAULT_ALL_MATCHES_FILTER_STATE,
  type AllMatchesFilterState,
} from "./AllMatchesFilters";
import { AllMatchesTable } from "./AllMatchesTable";

function formatDateLabel(dateStr: string): string {
  const d = new Date(dateStr);
  return Number.isNaN(d.getTime()) ? dateStr : d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

function StatBlock({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-[9px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-secondary)" }}>
        {label}
      </p>
      <p className="text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
        {value}
      </p>
    </div>
  );
}

// Scan Hub "All Matches" (2026-09-02) -- unified, symbol-first view
// aggregating all 20 scanners' latest results, toggle-switched with the
// existing By-Scanner tile grid (see ScanHubSection.tsx). Deliberately
// NOT a composite/weighted score -- "Matched X / 20" is a transparent
// count of independent scanner hits, no blended ranking number.
export function AllMatchesView() {
  const [data, setData] = useState<AllMatchesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filters, setFilters] = useState<AllMatchesFilterState>(DEFAULT_ALL_MATCHES_FILTER_STATE);

  useEffect(() => {
    getAllMatches()
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((e) => {
        setError(e instanceof ApiError ? e.message : "Couldn't load All Matches results.");
        setData(null);
      });
  }, []);

  const filteredRows = useMemo(() => {
    if (!data) return [];
    return applyAllMatchesFilters(data.rows, filters);
  }, [data, filters]);

  if (error) {
    return (
      <p className="mt-3 text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }

  if (!data) {
    return (
      <div className="mt-3 space-y-4">
        <div className="animate-pulse rounded-2xl" style={{ height: 90, backgroundColor: "var(--surface)" }} />
        <div className="animate-pulse rounded-2xl" style={{ height: 300, backgroundColor: "var(--surface)" }} />
      </div>
    );
  }

  if (!data.as_of_date) {
    return (
      <p className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>
        No scanner results recorded yet — run the daily scan pipeline to populate this view.
      </p>
    );
  }

  return (
    <div className="mt-3 space-y-4">
      <GlassCard>
        <div className="mb-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>
          As of {formatDateLabel(data.as_of_date)}
        </div>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatBlock label="Total Hits" value={String(data.total_hits)} />
          <StatBlock label="Most Matches" value={`${data.most_matches} / ${data.scanners_run}`} />
          <StatBlock label="Scanners Run" value={String(data.scanners_run)} />
          <StatBlock label="Active Scanners" value={`${data.active_scanners} / ${data.scanners_run}`} />
        </div>
      </GlassCard>

      <GlassCard>
        <AllMatchesFilters state={filters} onChange={setFilters} scannersRun={data.scanners_run} />
        <div className="mb-2 text-xs" style={{ color: "var(--text-secondary)" }}>
          <span className="font-medium" style={{ color: "var(--text-primary)" }}>
            {filteredRows.length}
          </span>{" "}
          of {data.total_hits} matched stocks shown
        </div>
        <AllMatchesTable rows={filteredRows} scannersRun={data.scanners_run} />
      </GlassCard>
    </div>
  );
}
