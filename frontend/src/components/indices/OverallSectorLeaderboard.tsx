"use client";

import { useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { ApiError, getIndexRelativeStrength, type IndexValue } from "@/lib/api";
import type { IndexPerformanceCategory, IndexRelativeStrengthRow } from "@/types/all-index";

type WindowDays = 5 | 10 | 20 | 60 | 120;
type Scope = "All" | IndexPerformanceCategory;

type RelativeRow = {
  index_name: string;
  category: IndexPerformanceCategory;
  outperformance_pct: number;
  index_return_pct: number;
  days: number;
};

const SCOPES: Scope[] = ["All", "Sector", "Thematic", "Broad", "Strategy"];

function value(number: number): string {
  return `${number >= 0 ? "+" : ""}${number.toFixed(2)}%`;
}

function readableScope(scope: Scope): string {
  if (scope === "All") return "All groups";
  if (scope === "Sector") return "Main sectors";
  if (scope === "Thematic") return "Themes";
  if (scope === "Broad") return "Broad market";
  return "Strategy";
}

function RankList({ title, rows, tone, onSelect }: { title: string; rows: RelativeRow[]; tone: "up" | "down"; onSelect: (name: string) => void }) {
  return (
    <section className="rounded-xl border p-3" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface)" }}>
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold" style={{ color: "var(--text-primary)" }}>{title}</h3>
        <Badge tone={tone}>{rows.length}</Badge>
      </div>
      <div className="mt-2 divide-y" style={{ borderColor: "var(--border-default)" }}>
        {rows.map((row, position) => (
          <button key={row.index_name} type="button" onClick={() => onSelect(row.index_name)} className="flex w-full items-center justify-between gap-3 py-2 text-left hover:opacity-80 focus-visible:outline focus-visible:outline-2" style={{ outlineColor: "var(--accent-up)" }}>
            <span className="min-w-0 truncate text-sm"><span className="mr-2 text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>{position + 1}</span><span className="font-medium" style={{ color: "var(--text-primary)" }}>{row.index_name.replace(/^Nifty\s+/i, "")}</span></span>
            <span className="whitespace-nowrap text-sm font-semibold tabular-nums" style={{ color: row.outperformance_pct >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{value(row.outperformance_pct)}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

export function OverallSectorLeaderboard({ indices, onSelectIndex }: { indices: IndexValue[]; onSelectIndex: (indexName: string) => void }) {
  const [days, setDays] = useState<WindowDays | null>(null);
  const [scope, setScope] = useState<Scope>("All");
  const [response, setResponse] = useState<{ days: WindowDays; rows: IndexRelativeStrengthRow[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (days === null) return;
    let active = true;
    getIndexRelativeStrength(days)
      .then((result) => { if (active) { setResponse({ days, rows: result.indices }); setError(null); } })
      .catch((cause) => { if (active) setError(cause instanceof ApiError ? cause.message : "Couldn't load index comparisons."); });
    return () => { active = false; };
  }, [days]);

  const rows = useMemo<RelativeRow[]>(() => {
    if (days !== null && response?.days === days) {
      return response.rows
        .filter((row) => row.history_status === "available" && row.outperformance_pct !== null && row.index_return_pct !== null)
        .map((row) => ({ index_name: row.index_name, category: row.category, outperformance_pct: row.outperformance_pct as number, index_return_pct: row.index_return_pct as number, days: row.days }));
    }
    const nifty = indices.find((index) => index.index_name === "Nifty 50")?.chg_pct;
    if (nifty === null || nifty === undefined) return [];
    return indices
      .filter((index): index is IndexValue & { category: IndexPerformanceCategory } => index.category !== "F&O" && index.category !== null && ["Broad", "Sector", "Thematic", "Strategy"].includes(index.category) && index.chg_pct !== null)
      .map((index) => ({ index_name: index.index_name, category: index.category, outperformance_pct: Number(((index.chg_pct ?? 0) - nifty).toFixed(2)), index_return_pct: index.chg_pct ?? 0, days: 1 }));
  }, [days, indices, response]);

  const scoped = rows.filter((row) => scope === "All" || row.category === scope);
  const sorted = [...scoped].sort((a, b) => b.outperformance_pct - a.outperformance_pct);
  const leaders = sorted.slice(0, 5);
  const laggards = [...sorted].reverse().slice(0, 5);
  const isLoading = days !== null && response?.days !== days;
  const unavailable = days !== null && response?.days === days ? response.rows.filter((row) => (scope === "All" || row.category === scope) && row.history_status !== "available").length : 0;

  return (
    <section aria-labelledby="overall-sector-leadership-heading">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Complete Nifty index coverage</p>
          <h2 id="overall-sector-leadership-heading" className="mt-1 font-[family-name:var(--font-heading)] text-2xl font-semibold" style={{ color: "var(--text-primary)" }}>Nifty Relative Leadership</h2>
          <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>Every main sector, theme, broad-market and strategy index is measured against Nifty 50 using the same completed-close window.</p>
        </div>
        <Badge tone="dim">{days === null ? "Today vs Nifty" : `${days}D completed closes`}</Badge>
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-2" aria-label="Index comparison group">
        <span className="mr-1 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>Group:</span>
        {SCOPES.map((item) => <button key={item} type="button" onClick={() => setScope(item)} className="min-h-9 rounded-full px-3 py-1.5 text-xs font-medium focus-visible:outline focus-visible:outline-2" style={{ backgroundColor: scope === item ? "var(--accent-up)" : "var(--accent-dim)", color: scope === item ? "var(--accent-contrast)" : "var(--text-primary)", outlineColor: "var(--accent-up)" }}>{readableScope(item)}</button>)}
      </div>
      <div className="mb-4 flex flex-wrap items-center gap-2" aria-label="Nifty outperformance period">
        <span className="mr-1 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>Period:</span>
        <button type="button" onClick={() => setDays(null)} className="min-h-9 rounded-full px-3 py-1.5 text-xs font-medium focus-visible:outline focus-visible:outline-2" style={{ backgroundColor: days === null ? "var(--accent-up)" : "var(--accent-dim)", color: days === null ? "var(--accent-contrast)" : "var(--text-primary)", outlineColor: "var(--accent-up)" }}>Today</button>
        {([5, 10, 20, 60, 120] as const).map((window) => <button key={window} type="button" onClick={() => setDays(window)} className="min-h-9 rounded-full px-3 py-1.5 text-xs font-medium focus-visible:outline focus-visible:outline-2" style={{ backgroundColor: days === window ? "var(--accent-up)" : "var(--accent-dim)", color: days === window ? "var(--accent-contrast)" : "var(--text-primary)", outlineColor: "var(--accent-up)" }}>{window}D</button>)}
      </div>

      {error && days !== null ? <p className="mb-3 text-sm" style={{ color: "var(--down-text)" }}>{error}</p> : null}
      {isLoading ? <p className="mb-3 text-xs" aria-live="polite" style={{ color: "var(--text-secondary)" }}>Downloading and checking the selected official Nifty history…</p> : null}
      {unavailable > 0 ? <p className="mb-3 text-xs" style={{ color: "var(--down-text)" }}>{unavailable} {readableScope(scope).toLowerCase()} index{unavailable === 1 ? "" : "es"} has no confirmed history yet; it is excluded from this ranking, never replaced by today&apos;s value.</p> : null}
      <div className="grid gap-3 md:grid-cols-2">
        <RankList title="Most ahead of Nifty" rows={leaders} tone="up" onSelect={onSelectIndex} />
        <RankList title="Most behind Nifty" rows={laggards} tone="down" onSelect={onSelectIndex} />
      </div>
    </section>
  );
}
