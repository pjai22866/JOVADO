"use client";

import { Fragment, useMemo, useState } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { QuickLookChart } from "@/components/indices/QuickLookChart";
import type { AllMatchesRow } from "@/types/scan-hub-matches";

type SortField = "symbol" | "ltp" | "chg_pct" | "matched_count" | "sector" | "rsi" | "deliv_pct" | "seasonality_return";
type SortDir = "asc" | "desc";

const COLUMN_COUNT = 9;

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

function obvColor(trend: string | null): string {
  if (trend === "Rising") return "var(--accent-up-text)";
  if (trend === "Falling") return "var(--down-text)";
  return "var(--text-secondary)";
}

function delivColor(state: string | null): string {
  if (state === "high") return "var(--accent-up-text)";
  if (state === "low") return "var(--down-text)";
  return "var(--text-secondary)";
}

function chgColor(chg: number | null): string {
  if (chg == null) return "var(--text-secondary)";
  return chg >= 0 ? "var(--accent-up-text)" : "var(--down-text)";
}

// Sorted by scanners-matched count descending by default, per the
// approved mockup. OBV/Deliv/Season columns reuse the same coloring
// convention Indices' constituent table already uses for these exact
// fields (Rising/high = up-tinted, Falling/low = down-tinted).
//
// Row click (2026-09-03, approved mockup): opens an inline candlestick
// chart directly below the clicked row, reusing QuickLookChart as-is
// (same component Indices' drilldown and Trend Analyzer already use --
// not rebuilt). Single-panel-open convention: clicking the same row
// again collapses it; clicking a different row swaps to it. Mirrors
// ScanTileGrid.tsx's own `openTile === X` pattern, just scoped to one
// table instead of the whole tile grid. No navigation anywhere in this
// table (2026-09-02) -- Symbol was a Link to Stock Profile, removed;
// the whole row including Symbol now only toggles the chart.
export function AllMatchesTable({ rows, scannersRun }: { rows: AllMatchesRow[]; scannersRun: number }) {
  const [sortField, setSortField] = useState<SortField>("matched_count");
  const [sortDir, setSortDir] = useState<SortDir>("desc");
  const [openSymbol, setOpenSymbol] = useState<string | null>(null);

  function handleSort(field: SortField) {
    if (field === sortField) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortField(field);
      setSortDir(field === "symbol" || field === "sector" ? "asc" : "desc");
    }
  }

  const sorted = useMemo(() => {
    const copy = [...rows];
    copy.sort((a, b) => {
      const av = a[sortField];
      const bv = b[sortField];
      const cmp =
        typeof av === "string" || typeof bv === "string"
          ? (av ?? "").toString().localeCompare((bv ?? "").toString())
          : (av ?? -Infinity) - ((bv as number | null) ?? -Infinity);
      return sortDir === "desc" ? -cmp : cmp;
    });
    return copy;
  }, [rows, sortField, sortDir]);

  if (sorted.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        No matches for the current filters.
      </p>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead>
          <tr style={{ color: "var(--text-secondary)" }}>
            <SortHeader label="Symbol" field="symbol" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
            <SortHeader label="Price" field="ltp" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
            <SortHeader label="%Chg" field="chg_pct" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
            <SortHeader label="Matched" field="matched_count" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
            <SortHeader label="Sector" field="sector" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
            <SortHeader label="RSI" field="rsi" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
            <th className="pb-2 text-left font-medium">OBV</th>
            <SortHeader label="Deliv 21d" field="deliv_pct" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
            <SortHeader label="Season" field="seasonality_return" sortField={sortField} sortDir={sortDir} onSort={handleSort} />
          </tr>
        </thead>
        <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
          {sorted.map((row) => {
            const isOpen = openSymbol === row.symbol;
            return (
              <Fragment key={row.symbol}>
                <tr
                  onClick={() => setOpenSymbol(isOpen ? null : row.symbol)}
                  className="cursor-pointer"
                  style={{ backgroundColor: isOpen ? "var(--surface)" : "transparent" }}
                >
                  <td className="py-2 pl-2 font-medium" style={{ color: "var(--accent-up-text)" }}>
                    {row.symbol}
                  </td>
                  <td className="py-2 tabular-nums" style={{ color: "var(--text-primary)" }}>
                    {row.ltp != null ? row.ltp.toFixed(2) : "-"}
                  </td>
                  <td className="py-2 tabular-nums" style={{ color: chgColor(row.chg_pct) }}>
                    {row.chg_pct != null ? `${row.chg_pct >= 0 ? "+" : ""}${row.chg_pct.toFixed(2)}%` : "-"}
                  </td>
                  <td className="py-2 tabular-nums" style={{ color: "var(--text-primary)" }}>
                    {row.matched_count} / {scannersRun}
                  </td>
                  <td className="py-2" style={{ color: "var(--text-secondary)" }}>
                    {row.sector ?? "-"}
                  </td>
                  <td className="py-2 tabular-nums" style={{ color: "var(--text-secondary)" }}>
                    {row.rsi != null ? row.rsi.toFixed(0) : "-"}
                  </td>
                  <td className="py-2 tabular-nums" style={{ color: obvColor(row.obv_trend) }}>
                    {row.obv_trend ?? "-"}
                  </td>
                  <td className="py-2 tabular-nums" style={{ color: delivColor(row.deliv_state) }}>
                    {row.deliv_pct != null ? `${row.deliv_pct.toFixed(1)}%` : "-"}
                    {row.deliv_state && row.deliv_state !== "-" ? ` (${row.deliv_state})` : ""}
                  </td>
                  <td className="py-2 tabular-nums" style={{ color: "var(--text-secondary)" }}>
                    {row.seasonality_return != null
                      ? `${row.seasonality_return >= 0 ? "+" : ""}${row.seasonality_return.toFixed(1)}% / ${row.seasonality_win_rate?.toFixed(0)}% win`
                      : "-"}
                  </td>
                </tr>
                {isOpen && (
                  <tr>
                    <td colSpan={COLUMN_COUNT} className="pb-4 pt-2">
                      <GlassCard>
                        <QuickLookChart
                          kind="stock"
                          name={row.symbol}
                          statLabel="RSI"
                          statValue={row.rsi == null ? "—" : row.rsi.toFixed(0)}
                        />
                      </GlassCard>
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
