"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { createColumnHelper, flexRender, tableFeatures, useTable, columnSizingFeature, type ColumnDef } from "@tanstack/react-table";
import { GlassCard } from "@/components/ui/GlassCard";
import { Badge } from "@/components/ui/Badge";
import { ApiError, getIndexConstituents } from "@/lib/api";
import type { IndexConstituentRow, IndexConstituentsResponse, IndexParticipationSnapshot } from "@/types/all-index";
import {
  dot,
  divergenceBadge,
  obvAccentColor,
  obvCellLabel,
  rangePosition,
  smaColor,
} from "./indicesFormat";
import {
  applyConstituentFilters,
  DEFAULT_FILTER_STATE,
  IndexConstituentFilters,
  type ConstituentFilterState,
} from "./IndexConstituentFilters";

// TanStack Table v9 -- verified against the installed type defs, not the
// widely-documented v8 API (useReactTable/getCoreRowModel don't exist in
// v9). Features are tree-shakeable and explicitly registered; the core
// row model is automatic. Only columnSizingFeature is registered -- that's
// the actual fix for the header/column-overlap bug class (column widths
// now come from a real column API instead of hand-tuned colgroup
// percentages) -- sorting/filtering stay exactly as before (plain JS on
// data.stocks in applyConstituentFilters, not a TanStack feature), since
// this migration is scoped to sizing, not a behavioral rewrite.
const features = tableFeatures({ columnSizingFeature });
const columnHelper = createColumnHelper<typeof features, IndexConstituentRow>();

// Row background as a Tailwind class (not inline style) so
// group-hover: can win the cascade at equal specificity -- an inline
// backgroundColor would always beat a Tailwind hover utility.
const CELL_BG = "bg-[var(--surface)] group-hover:bg-[color-mix(in_srgb,var(--accent-up)_6%,var(--surface))] transition-colors";

// Merged "50D SMA" + "52W range" into one column -- they were two
// separate adjacent columns with too little visual separation, which
// is what read as "merged" in the screenshot; this makes the merge
// real and gives Deliv% its own breathing room as a result. SMA%
// label sits above the bar (small, colored by sign), 52W low/high
// flank below it (unchanged), marker toned down from a 12px glow dot
// to 8px/0.85 opacity/thin border -- less visually dominant than the
// number above it.
function RangeCell({
  ltp,
  low52w,
  high52w,
  sma50Pct,
}: {
  ltp: number;
  low52w: number | null;
  high52w: number | null;
  sma50Pct: number | null;
}) {
  const pos = rangePosition(ltp, low52w, high52w);
  return (
    <div>
      <div className="text-right text-[10px] font-medium tabular-nums" style={{ color: smaColor(sma50Pct) }}>
        {sma50Pct === null ? "-" : `${sma50Pct >= 0 ? "+" : ""}${sma50Pct.toFixed(1)}%`}
      </div>
      {pos === null ? (
        <span style={{ color: "var(--text-secondary)" }}>-</span>
      ) : (
        <>
          <div className="relative mx-0.5 mt-1 h-1 rounded-full" style={{ backgroundColor: "var(--accent-dim)" }}>
            <div
              className="absolute top-1/2 h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full opacity-[0.85]"
              style={{
                left: `${pos}%`,
                backgroundColor: "var(--accent-up)",
                border: "1px solid color-mix(in srgb, var(--accent-up) 70%, var(--surface))",
              }}
            />
          </div>
          <div className="mt-1 flex justify-between text-[9px] tabular-nums" style={{ color: "var(--text-secondary)" }}>
            <span>{low52w!.toFixed(0)}</span>
            <span>{high52w!.toFixed(0)}</span>
          </div>
        </>
      )}
    </div>
  );
}

// RSI removed as a column (2026-08-21 -- redundant with the RSI dot
// already shown elsewhere, and freed width the range bar and Deliv%
// badly needed). Its freed 80px split 50/30 into range (needs the most
// room -- SMA% number + bar + low/high labels) and deliv_pct (its own
// clear column, not crowded against the range bar): symbol 170, ltp 90,
// chg_pct 80, range 200 (was 150), deliv_pct 190 (was 160), obv 100,
// season 170 -- still sums to 1000, TanStack's column API is the source
// of truth for widths (see header.getSize() below), not a hand-written
// percentage; minSize is a floor so no column can be squeezed below a
// readable width regardless of content.
// Deliberately no explicit array type here (e.g. `: ColumnDef<...,
// unknown>[]`) -- each columnHelper.accessor() call infers a different
// value type (string for symbol, number for ltp, etc.), and forcing a
// widened `unknown`-valued annotation makes every individual column def
// structurally unassignable (header/footer templates take TValue
// contravariantly, so a `HeaderContext<string>`-accepting def isn't a
// `HeaderContext<unknown>`-accepting one -- verified directly, this
// isn't a style choice). Left un-annotated, TypeScript infers the
// precise heterogeneous tuple and useTable's own generics resolve it
// correctly -- the same pattern TanStack's own usage always follows.
// Per-column header alignment, matching each column's own cell content
// alignment (Symbol/Range/Deliv%/Season are left-aligned like their
// cells, LTP/Chg% are right-aligned numerics, OBV is centered) -- keyed
// by column id/accessorKey since TanStack's `meta` typing needs
// declaration merging for strict typing we don't need for one lookup.
const HEADER_ALIGN: Record<string, "left" | "right" | "center"> = {
  symbol: "left",
  ltp: "right",
  chg_pct: "right",
  range: "left",
  deliv_pct: "left",
  obv: "center",
  season: "left",
};

function snapshotDate(value: string | null) {
  if (!value) return "—";
  const [year, month, day] = value.split("-");
  return year && month && day ? `${day}-${month}-${year.slice(-2)}` : value;
}

function breadthLabel(item: { count: number; covered: number; pct: number | null }, label: string) {
  return item.covered ? `${item.count}/${item.covered} ${label}` : "Not covered";
}

function IndexParticipationSummary({ snapshot }: { snapshot: IndexParticipationSnapshot }) {
  const tone = snapshot.status === "COMPLETE" ? "up" : snapshot.status === "PARTIAL" ? "warning" : "dim";
  const unavailable = snapshot.status === "UNAVAILABLE";
  return (
    <section className="mb-5 rounded-xl border p-4" aria-label="Stored index constituent participation" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[10px] font-bold tracking-[.14em]" style={{ color: "var(--text-secondary)" }}>STORED CONSTITUENT EVIDENCE</p>
          <div className="mt-1 flex flex-wrap items-center gap-2"><h4 className="text-sm font-bold" style={{ color: "var(--text-primary)" }}>Index participation snapshot</h4><Badge tone={tone}>{snapshot.status}</Badge></div>
        </div>
        <p className="text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>Data through {snapshotDate(snapshot.data_as_of)}</p>
      </div>
      {unavailable ? <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{snapshot.reason}</p> : <>
        <div className="mt-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
          <SnapshotMetric label="Delivery rising" value={breadthLabel(snapshot.breadth.delivery_rising, "rising")} coverage={snapshot.coverage.delivery} />
          <SnapshotMetric label="OBV rising" value={breadthLabel(snapshot.breadth.obv_rising, "rising")} coverage={snapshot.coverage.obv} />
          <SnapshotMetric label="Volume expanded" value={breadthLabel(snapshot.breadth.volume_expansion, "expanded")} coverage={snapshot.coverage.volume} />
          <SnapshotMetric label="Seasonality positive" value={breadthLabel(snapshot.breadth.seasonality_positive, "positive")} coverage={snapshot.coverage.seasonality} />
        </div>
        {snapshot.reason ? <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{snapshot.reason}</p> : null}
      </>}
    </section>
  );
}

function SnapshotMetric({ label, value, coverage }: { label: string; value: string; coverage: { covered: number; total: number } }) {
  return <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><p className="text-[10px] font-semibold uppercase tracking-[.1em]" style={{ color: "var(--text-secondary)" }}>{label}</p><p className="mt-1 text-sm font-bold tabular-nums" style={{ color: "var(--text-primary)" }}>{value}</p><p className="mt-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>{coverage.covered}/{coverage.total} covered</p></div>;
}

const columns = [
  columnHelper.accessor("symbol", {
    header: "Symbol",
    size: 170,
    minSize: 120,
    cell: (info) => {
      const r = info.row.original;
      return (
        <>
          <div className="truncate">
            <Link href={`/research/stock-profile/${r.symbol}?tab=Overview`} className="font-medium" style={{ color: "var(--accent-up-text)" }}>
              {r.symbol}
            </Link>
          </div>
          {r.sector && (
            <div className="mt-1">
              <Badge tone="dim">{r.sector}</Badge>
            </div>
          )}
        </>
      );
    },
  }),
  columnHelper.accessor("ltp", {
    header: "LTP",
    size: 90,
    minSize: 60,
    cell: (info) => (
      <span style={{ color: "var(--text-primary)" }}>{info.getValue().toLocaleString("en-IN", { maximumFractionDigits: 1 })}</span>
    ),
  }),
  columnHelper.accessor("chg_pct", {
    header: "Chg%",
    size: 80,
    minSize: 56,
    cell: (info) => {
      const chgPct = info.getValue();
      const up = (chgPct ?? 0) >= 0;
      return (
        <span style={{ color: chgPct === null ? "var(--text-secondary)" : up ? "var(--accent-up-text)" : "var(--down-text)" }}>
          {chgPct === null ? "-" : `${up ? "+" : ""}${chgPct.toFixed(2)}%`}
        </span>
      );
    },
  }),
  columnHelper.display({
    id: "range",
    header: "50D SMA / 52W range",
    size: 200,
    minSize: 140,
    cell: (info) => {
      const r = info.row.original;
      return <RangeCell ltp={r.ltp} low52w={r.low_52w} high52w={r.high_52w} sma50Pct={r.sma50_pct} />;
    },
  }),
  columnHelper.accessor("deliv_pct", {
    header: "Deliv%",
    size: 190,
    minSize: 130,
    cell: (info) => {
      const r = info.row.original;
      return (
        <span className="block truncate" style={{ color: "var(--text-secondary)" }}>
          {r.deliv_pct === null
            ? `${dot("na")} -`
            : `${dot(r.deliv_state)} ${r.deliv_pct.toFixed(2)}%${r.deliv_avg_20d !== null ? ` (weighted 20D ${r.deliv_avg_20d.toFixed(2)}%)` : ""}`}
        </span>
      );
    },
  }),
  columnHelper.display({
    id: "obv",
    header: "OBV",
    size: 100,
    minSize: 72,
    cell: (info) => {
      const r = info.row.original;
      const badge = divergenceBadge(r.divergence);
      return (
        <span className="whitespace-nowrap" style={{ color: "var(--text-secondary)" }}>
          {obvCellLabel(r.obv_trend)}
          {badge && (
            <span className="ml-1" style={{ color: badge.color }} title={badge.label}>
              {badge.icon}
            </span>
          )}
        </span>
      );
    },
  }),
  columnHelper.display({
    id: "season",
    header: "Season",
    size: 170,
    minSize: 110,
    cell: (info) => {
      const r = info.row.original;
      if (r.seasonality_return === null) {
        return <span style={{ color: "var(--text-secondary)" }}>-</span>;
      }
      return (
        <span className="block truncate" style={{ color: r.seasonality_return >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
          {r.seasonality_return >= 0 ? "+" : ""}
          {r.seasonality_return.toFixed(1)}%
          {r.seasonality_win_rate !== null && (
            <span style={{ color: "var(--text-secondary)" }}> · {r.seasonality_win_rate.toFixed(0)}% win</span>
          )}
        </span>
      );
    },
  }),
];

export function IndexConstituentsTable({
  indexName,
  onRowClick,
  selectedSymbol,
  prefetchedData,
}: {
  indexName: string;
  onRowClick?: (symbol: string, rsi: number | null) => void;
  selectedSymbol?: string | null;
  /** Sector drill-down already loads this same snapshot for its evidence groups. */
  prefetchedData?: IndexConstituentsResponse;
}) {
  const [data, setData] = useState<IndexConstituentsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filters, setFilters] = useState<ConstituentFilterState>(DEFAULT_FILTER_STATE);

  useEffect(() => {
    if (prefetchedData) return;
    let cancelled = false;
    getIndexConstituents(indexName)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof ApiError ? e.message : "Couldn't load constituents.");
      });
    return () => {
      cancelled = true;
    };
  }, [indexName, prefetchedData]);

  const resolvedData = prefetchedData ?? data;

  const availableSectors = useMemo(() => {
    if (!resolvedData) return [];
    const set = new Set<string>();
    for (const r of resolvedData.stocks) if (r.sector) set.add(r.sector);
    return Array.from(set).sort();
  }, [resolvedData]);

  const filtered = useMemo(() => (resolvedData ? applyConstituentFilters(resolvedData.stocks, filters) : []), [resolvedData, filters]);

  // Cast (not annotate) at the call site: each columnHelper.accessor()
  // return type is individually typed by its own accessor value (string
  // for symbol, number for ltp, etc.), and useTable's `columns` option
  // expects a single `unknown`-valued ColumnDef type. A plain assignment
  // fails structurally (HeaderContext's `column` field takes TValue
  // contravariantly, so e.g. a string-column def isn't assignable to an
  // unknown-column slot) even though this is the exact heterogeneous-
  // columns pattern TanStack Table is built around -- verified directly
  // against the installed v9 types, this cast is a known/necessary
  // escape hatch for that variance mismatch, not a way to silence a
  // real bug.
  const table = useTable({
    features,
    columns: columns as ColumnDef<typeof features, IndexConstituentRow, unknown>[],
    data: filtered,
  });

  if (error) {
    return (
      <p className="text-sm" style={{ color: "var(--down-text)" }}>
        {error}
      </p>
    );
  }

  if (!resolvedData) {
    return <div className="animate-pulse rounded-2xl" style={{ height: 240, backgroundColor: "var(--surface)" }} />;
  }

  const totalSize = table.getTotalSize();

  return (
    <GlassCard>
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          {resolvedData.index_name}
        </h3>
        <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
          Showing {filtered.length} of {resolvedData.constituent_count} stocks
        </span>
      </div>

      {resolvedData.participation ? <IndexParticipationSummary snapshot={resolvedData.participation} /> : null}

      <IndexConstituentFilters state={filters} onChange={setFilters} availableSectors={availableSectors} />

      {filtered.length === 0 ? (
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
          No stocks match the filters.
        </p>
      ) : (
        <div className="overflow-x-auto overflow-y-auto" style={{ maxHeight: 1180 }}>
          {/* Column widths come from TanStack's column API (size/minSize on
              each columnHelper def above), converted to percentages of the
              table's total size -- the structural fix for columns silently
              renegotiating width from their content. That alone doesn't
              guarantee visual separation, though: border-spacing is "0 6px"
              (zero HORIZONTAL gap between columns, by design, for the
              floating-pill row look), so adjacent header/cell text had
              nothing but its own padding keeping it apart -- and only the
              first/last column ever got any (pl-3/pr-3). Every column now
              gets uniform px-3, which is the actual fix for the recurring
              "columns read as merged" bug -- correct widths were never the
              missing piece, horizontal breathing room per column was. */}
          <table className="w-full border-separate text-xs" style={{ borderSpacing: "0 6px", tableLayout: "fixed" }}>
            <colgroup>
              {table.getFlatHeaders().map((header) => (
                <col key={header.id} style={{ width: `${(header.getSize() / totalSize) * 100}%` }} />
              ))}
            </colgroup>
            <thead>
              {table.getHeaderGroups().map((headerGroup) => (
                <tr key={headerGroup.id} style={{ color: "var(--text-secondary)" }}>
                  {headerGroup.headers.map((header) => {
                    const align = HEADER_ALIGN[header.column.id] ?? "left";
                    return (
                      <th
                        key={header.id}
                        className={`sticky top-0 z-10 px-3 pb-2 pt-1 font-medium ${align === "right" ? "text-right" : align === "center" ? "text-center" : "text-left"}`}
                        style={{ backgroundColor: "var(--surface)" }}
                      >
                        {flexRender(header.column.columnDef.header, header.getContext())}
                      </th>
                    );
                  })}
                </tr>
              ))}
            </thead>
            <tbody>
              {table.getRowModel().rows.map((row) => {
                const r = row.original;
                const isSelected = selectedSymbol === r.symbol;
                return (
                  <tr
                    key={row.id}
                    className={`group ${onRowClick ? "cursor-pointer" : ""}`}
                    onClick={(e) => {
                      if (!onRowClick) return;
                      if ((e.target as HTMLElement).closest("a")) return;
                      onRowClick(r.symbol, r.rsi);
                    }}
                  >
                    {row.getAllCells().map((cell, i) => {
                      const isFirst = i === 0;
                      const isLast = i === columns.length - 1;
                      const align = HEADER_ALIGN[cell.column.id] ?? "left";
                      const numeric = align === "right"; // LTP/Chg% -- the only right-aligned columns are numeric
                      return (
                        <td
                          key={cell.id}
                          className={`${CELL_BG} px-3 py-2 align-middle ${isFirst ? "rounded-l-lg" : ""} ${isLast ? "rounded-r-lg" : ""} ${
                            align === "right" ? "text-right" : align === "center" ? "text-center" : ""
                          } ${numeric ? "tabular-nums" : ""}`}
                          style={{
                            ...(isFirst ? { borderLeft: `3px solid ${obvAccentColor(r.obv_trend)}` } : undefined),
                            ...(isSelected ? { backgroundColor: "color-mix(in srgb, var(--accent-up) 10%, var(--surface))" } : undefined),
                          }}
                        >
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <p className="mt-3 text-[10px]" style={{ color: "var(--text-secondary)" }}>
        52-week range uses raw historical prices — corporate actions like stock splits aren&apos;t adjusted for, so a
        recently-split stock&apos;s range may look off.
      </p>
    </GlassCard>
  );
}
