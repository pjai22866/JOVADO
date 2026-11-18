"use client";

import { useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getIndexStockRelativeStrength } from "@/lib/api";
import type { IndexStockRelativeStrengthRow } from "@/types/all-index";

type WindowDays = 5 | 10 | 20 | 60 | 120;
type Filter = "all" | "nifty" | "sector" | "consistent";

function percent(value: number): string {
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}%`;
}

function PerformanceCell({ value }: { value: number }) {
  return (
    <span className="tabular-nums" style={{ color: value >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
      {percent(value)}
    </span>
  );
}

export function IndexStockOutperformance({
  indexName,
  onSelectSymbol,
}: {
  indexName: string;
  onSelectSymbol: (symbol: string) => void;
}) {
  const [days, setDays] = useState<WindowDays>(20);
  const [filter, setFilter] = useState<Filter>("all");
  const [result, setResult] = useState<{ indexName: string; days: WindowDays; rows: IndexStockRelativeStrengthRow[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getIndexStockRelativeStrength(indexName, days)
      .then((result) => {
        if (!active) return;
        setResult({ indexName, days, rows: result.stocks });
        setError(null);
      })
      .catch((cause) => {
        if (!active) return;
        // A newly deployed UI can briefly be ahead of the local Python API.
        // Keep the sector page usable without presenting that rollout gap as
        // an investment-data failure.
        if (cause instanceof ApiError && cause.status === 404) {
          setError("Performance comparison will be ready after the local TradON service refreshes.");
          return;
        }
        setError(cause instanceof ApiError ? cause.message : "Couldn't load confirmed-close performance.");
      });
    return () => { active = false; };
  }, [indexName, days]);

  // An old response must never be presented as the newly selected sector or
  // period. Keeping its cache in state avoids a synchronous setState inside
  // the effect, while this guard makes it invisible until the matching
  // response returns.
  const rows = result?.indexName === indexName && result.days === days ? result.rows : null;
  const visibleRows = useMemo(() => (rows ?? []).filter((row) => {
    if (filter === "all") return true;
    if (filter === "nifty") return row.vs_nifty_pct > 0;
    if (filter === "sector") return row.vs_sector_pct > 0;
    return row.vs_nifty_pct > 0 && row.vs_sector_pct > 0 && row.nifty_outperform_streak_days >= 3;
  }), [filter, rows]);

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Stock selection filter</p>
          <h3 className="mt-1 font-[family-name:var(--font-heading)] text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Which stocks lead inside {indexName}?</h3>
          <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>
            Compare each stock with both Nifty 50 and its own sector. This is a review list—not an automatic entry list.
          </p>
        </div>
        {rows && <Badge tone="dim">{visibleRows.length} shown</Badge>}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2" aria-label="Stock relative performance filters">
        <span className="mr-1 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>Period:</span>
        {([5, 10, 20, 60, 120] as const).map((window) => (
          <button key={window} type="button" onClick={() => setDays(window)} className="rounded-full px-3 py-1.5 text-xs font-medium" style={{ backgroundColor: days === window ? "var(--accent-up)" : "var(--accent-dim)", color: days === window ? "var(--accent-contrast)" : "var(--text-primary)" }}>{window}D</button>
        ))}
        <span className="mx-1 h-4 w-px" style={{ backgroundColor: "var(--border-default)" }} />
        {([['all', 'All'], ['nifty', 'Beats Nifty'], ['sector', 'Beats sector'], ['consistent', '3+ day streak']] as const).map(([key, label]) => (
          <button key={key} type="button" onClick={() => setFilter(key)} className="text-xs underline" style={{ color: filter === key ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{label}</button>
        ))}
      </div>

      {error ? (
        <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>{error}</p>
      ) : !rows ? (
        <div className="mt-4 h-36 animate-pulse rounded-xl" style={{ backgroundColor: "var(--surface)" }} aria-busy="true" aria-live="polite" />
      ) : visibleRows.length === 0 ? (
        <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>No stock currently meets this selected comparison. Change the period or filter to review the complete sector list.</p>
      ) : (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-xs">
            <thead style={{ color: "var(--text-secondary)" }}>
              <tr className="border-b" style={{ borderColor: "var(--border-default)" }}>
                <th className="px-2 py-2 font-medium">Stock</th>
                <th className="px-2 py-2 text-right font-medium">{days}D return</th>
                <th className="px-2 py-2 text-right font-medium">vs Nifty</th>
                <th className="px-2 py-2 text-right font-medium">vs sector</th>
                <th className="px-2 py-2 text-right font-medium">Beat Nifty days</th>
                <th className="px-2 py-2 text-right font-medium">Current streak</th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.map((row) => (
                <tr key={row.symbol} className="border-b" style={{ borderColor: "var(--border-default)" }}>
                  <td className="px-2 py-3"><button type="button" onClick={() => onSelectSymbol(row.symbol)} className="font-semibold hover:underline focus-visible:outline focus-visible:outline-2" style={{ color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}>{row.symbol}</button></td>
                  <td className="px-2 py-3 text-right"><PerformanceCell value={row.stock_return_pct} /></td>
                  <td className="px-2 py-3 text-right"><PerformanceCell value={row.vs_nifty_pct} /></td>
                  <td className="px-2 py-3 text-right"><PerformanceCell value={row.vs_sector_pct} /></td>
                  <td className="px-2 py-3 text-right tabular-nums" style={{ color: "var(--text-primary)" }}>{row.beat_nifty_days}/{row.days}</td>
                  <td className="px-2 py-3 text-right tabular-nums" style={{ color: "var(--text-primary)" }}>{row.nifty_outperform_streak_days}D</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-4 text-xs" style={{ color: "var(--text-secondary)" }}>
        “Beats Nifty” and “Beats sector” use completed daily closes only. Use the chart, structure, delivery and OBV evidence before deciding any trade.
      </p>
    </GlassCard>
  );
}
