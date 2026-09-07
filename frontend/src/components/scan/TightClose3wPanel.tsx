"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getTightClose3wAlerts } from "@/lib/api";
import type { TightClose3wResponse, TightClose3wRow } from "@/types/tight-close-3w";

function formatDateLabel(dateStr: string): string {
  const d = new Date(dateStr);
  return Number.isNaN(d.getTime()) ? dateStr : d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

type SortField = "symbol" | "close" | "close_range_3w_pct" | "vs_63d_low_pct";
type SortDir = "asc" | "desc";

function SortHeader({
  label,
  field,
  sortField,
  sortDir,
  onSort,
}: {
  label: string;
  field: SortField;
  sortField: SortField;
  sortDir: SortDir;
  onSort: (field: SortField) => void;
}) {
  const active = field === sortField;
  return (
    <th className="pb-2 text-left font-medium">
      <button
        type="button"
        onClick={() => onSort(field)}
        className="flex items-center gap-1"
        style={{ color: active ? "var(--text-primary)" : "var(--text-secondary)" }}
      >
        {label}
        {active && <span>{sortDir === "desc" ? "▾" : "▴"}</span>}
      </button>
    </th>
  );
}

// Renders inline under the "3-Week Tight Close" tile in ScanTileGrid.tsx
// -- same slot/pattern as the other live panels. Default sort is
// close_range_3w_pct ascending, matching TAOS's own
// scan_3w_tight_close() output order (tightest cluster first).
export function TightClose3wPanel() {
  const [data, setData] = useState<TightClose3wResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedDate, setSelectedDate] = useState<string | undefined>(undefined);
  const [sortField, setSortField] = useState<SortField>("close_range_3w_pct");
  const [sortDir, setSortDir] = useState<SortDir>("asc");
  const requestKeyRef = useRef("");

  useEffect(() => {
    const key = selectedDate ?? "latest";
    requestKeyRef.current = key;
    getTightClose3wAlerts(selectedDate)
      .then((res) => {
        if (requestKeyRef.current !== key) return;
        setData(res);
        setError(null);
      })
      .catch((e) => {
        if (requestKeyRef.current !== key) return;
        setError(e instanceof ApiError ? e.message : "Couldn't load 3-Week Tight Close results.");
        setData(null);
      });
  }, [selectedDate]);

  function handleSort(field: SortField) {
    if (field === sortField) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortField(field);
      setSortDir(field === "symbol" ? "asc" : "desc");
    }
  }

  const sorted = useMemo(() => {
    if (!data) return [];
    const copy = [...data.rows];
    copy.sort((a, b) => {
      const av = a[sortField];
      const bv = b[sortField];
      const cmp = typeof av === "string" ? av.localeCompare(bv as string) : (av as number) - (bv as number);
      return sortDir === "desc" ? -cmp : cmp;
    });
    return copy;
  }, [data, sortField, sortDir]);

  if (error) {
    return (
      <p className="mt-3 text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }

  if (!data) {
    return (
      <div className="mt-3 animate-pulse rounded-2xl" style={{ height: 160, backgroundColor: "var(--surface)" }} />
    );
  }

  if (!data.as_of_date) {
    return (
      <p className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>
        No 3-Week Tight Close hits recorded yet — run the daily scan to populate this tile.
      </p>
    );
  }

  const dateIdx = data.available_dates.indexOf(data.as_of_date);
  const hasPrev = dateIdx > 0;
  const hasNext = dateIdx >= 0 && dateIdx < data.available_dates.length - 1;

  return (
    <div className="mt-3 space-y-3">
      <GlassCard>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <span className="text-sm" style={{ color: "var(--text-secondary)" }}>
            <span className="font-medium" style={{ color: "var(--text-primary)" }}>
              {data.rows.length} matches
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

        {sorted.length === 0 ? (
          <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
            No 3-Week Tight Close hits for this date.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr style={{ color: "var(--text-secondary)" }}>
                  <SortHeader label="Symbol" field="symbol" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                  <SortHeader label="Close" field="close" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                  <SortHeader label="3w range" field="close_range_3w_pct" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                  <SortHeader label="vs 63d low" field="vs_63d_low_pct" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {sorted.map((row: TightClose3wRow) => (
                  <tr key={row.symbol}>
                    <td className="py-2 pl-2">
                      <Link
                        href={`/research/stock-profile/${row.symbol}?tab=Delivery`}
                        className="font-medium"
                        style={{ color: "var(--accent-up-text)" }}
                      >
                        {row.symbol}
                      </Link>
                    </td>
                    <td className="py-2 tabular-nums" style={{ color: "var(--text-primary)" }}>
                      {row.close.toFixed(2)}
                    </td>
                    <td className="py-2 tabular-nums" style={{ color: "var(--text-secondary)" }}>
                      {row.close_range_3w_pct.toFixed(2)}%
                    </td>
                    <td className="py-2 tabular-nums" style={{ color: "var(--accent-up-text)" }}>
                      +{row.vs_63d_low_pct.toFixed(2)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </GlassCard>
    </div>
  );
}
