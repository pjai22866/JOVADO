"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { OutcomeLine } from "@/components/stock-profile/delivery/OutcomeLine";
import { formatSnapshotDate } from "@/components/stock-profile/delivery/formatSnapshotDate";
import { similarityPct, smaContextLabel, triggerLabel } from "./scanFormat";
import type { PatternAlertRow, TriggerType } from "@/types/pattern-alerts";

type SortField = "symbol" | "similarity" | "return_20d";
type SortDir = "asc" | "desc";

const FILTERS: { value: TriggerType | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "shock_ratio", label: "Shock" },
  { value: "abs_delivery", label: "Abs-delivery" },
  { value: "both", label: "Both" },
];

function sortValue(row: PatternAlertRow, field: SortField): number | string {
  if (field === "symbol") return row.symbol;
  if (field === "similarity") return similarityPct(row.distance);
  return row.outcome.return_20d ?? -Infinity;
}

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

export function PatternAlertsTable({ rows }: { rows: PatternAlertRow[] }) {
  const [filter, setFilter] = useState<TriggerType | "all">("all");
  const [sortField, setSortField] = useState<SortField>("return_20d");
  const [sortDir, setSortDir] = useState<SortDir>("desc");

  function handleSort(field: SortField) {
    if (field === sortField) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortField(field);
      setSortDir("desc");
    }
  }

  const filtered = useMemo(() => (filter === "all" ? rows : rows.filter((r) => r.trigger_type === filter)), [rows, filter]);

  const sorted = useMemo(() => {
    const copy = [...filtered];
    copy.sort((a, b) => {
      const av = sortValue(a, sortField);
      const bv = sortValue(b, sortField);
      const cmp = typeof av === "string" ? av.localeCompare(bv as string) : (av as number) - (bv as number);
      return sortDir === "desc" ? -cmp : cmp;
    });
    return copy;
  }, [filtered, sortField, sortDir]);

  if (rows.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        No qualifying alerts for this date.
      </p>
    );
  }

  return (
    <div>
      <div className="mb-3 flex gap-1 text-xs">
        {FILTERS.map((f) => (
          <button
            key={f.value}
            type="button"
            onClick={() => setFilter(f.value)}
            className="rounded-full px-3 py-1"
            style={{
              backgroundColor: filter === f.value ? "var(--accent-dim)" : "transparent",
              color: filter === f.value ? "var(--accent-up-text)" : "var(--text-secondary)",
            }}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr style={{ color: "var(--text-secondary)" }}>
              <SortHeader label="Symbol" field="symbol" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
              <th className="pb-2 text-left font-medium">Trigger</th>
              <SortHeader label="Similarity" field="similarity" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
              <th className="pb-2 text-left font-medium">Matched date</th>
              <SortHeader label="Outcome" field="return_20d" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
            </tr>
          </thead>
          <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
            {sorted.map((row) => {
              const smaLabel = smaContextLabel(row);
              return (
              <tr key={row.symbol}>
                <td
                  className="py-2 pl-2"
                  style={{ borderLeft: row.notable_recurrence ? "3px solid var(--accent-up)" : "3px solid transparent" }}
                >
                  <div className="flex items-center gap-1.5">
                    <Link
                      href={`/research/stock-profile/${row.symbol}?tab=Delivery`}
                      className="font-medium"
                      style={{ color: "var(--accent-up-text)" }}
                    >
                      {row.symbol}
                    </Link>
                    {row.notable_recurrence && (
                      <span
                        className="rounded px-1 py-0.5 text-[9px] font-medium"
                        style={{ backgroundColor: "var(--accent-dim)", color: "var(--accent-up-text)" }}
                      >
                        {row.recurrence_30d}× in 30d
                      </span>
                    )}
                  </div>
                  {smaLabel && (
                    <p className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
                      {smaLabel}
                    </p>
                  )}
                </td>
                <td className="py-2" style={{ color: "var(--text-secondary)" }}>
                  {triggerLabel(row)}
                </td>
                <td className="py-2 tabular-nums" style={{ color: "var(--text-primary)" }}>
                  {similarityPct(row.distance)}%
                </td>
                <td className="py-2" style={{ color: "var(--text-secondary)" }}>
                  {formatSnapshotDate(row.match_date)}
                </td>
                <td className="py-2">
                  <OutcomeLine outcome={row.outcome} />
                </td>
              </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
