"use client";

import { useEffect, useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getSectorRelativeStrength, getSectorRotationRadar, type IndexValue } from "@/lib/api";
import type { SectorRadarRow, SectorRelativeStrengthRow, SectorRotationRadarResponse } from "@/types/all-index";

function number(value: number | null, suffix = ""): string {
  if (value === null) return "—";
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}${suffix}`;
}

function toneForState(value: string): BadgeTone {
  if (value === "Participation strengthening") return "up";
  if (value === "Accumulation watch") return "up";
  if (value === "Participation weakening") return "down";
  return "warning";
}

function toneForParticipation(value: string): BadgeTone {
  if (value === "Broad strength" || value === "Improving breadth") return "up";
  if (value === "Weak breadth") return "down";
  return "neutral";
}

// Older JOVADO backends can still provide the index grid even when a newly
// added radar endpoint has not been loaded yet. Keep the page useful in that
// transition: render a clearly labelled breadth-only fallback rather than a
// red "Not Found" panel. Full OBV/delivery evidence returns automatically as
// soon as the canonical backend endpoint is available.
function fallbackRadar(indices: IndexValue[]): SectorRotationRadarResponse {
  const benchmark = indices.find((index) => index.index_name === "Nifty 50");
  const benchmarkChange = benchmark?.chg_pct ?? null;
  const sectors = indices
    .filter((index) => index.category === "Sector")
    .map((index) => {
      const breadth = index.advancing_pct;
      const relativeMove = index.chg_pct !== null && benchmarkChange !== null
        ? Number((index.chg_pct - benchmarkChange).toFixed(2))
        : null;
      const participation = breadth === null
        ? "Data coverage limited"
        : breadth >= 60 ? "Broad strength"
          : breadth >= 45 ? "Improving breadth"
            : breadth <= 35 ? "Weak breadth"
              : "Mixed breadth";
      const state = participation === "Broad strength" && (relativeMove ?? 0) >= 0
        ? "Participation strengthening"
        : participation === "Weak breadth" || (relativeMove ?? 0) < -0.35
          ? "Participation weakening"
          : "Under review";
      return {
        index_name: index.index_name,
        value: index.value,
        change_pct: index.chg_pct,
        relative_move_pct: relativeMove,
        relative_move_label: relativeMove === null ? "Relative move unavailable" : relativeMove >= 0.35 ? "Leading Nifty today" : relativeMove <= -0.35 ? "Lagging Nifty today" : "In line with Nifty today",
        constituent_count: index.constituent_count ?? 0,
        coverage_count: index.constituent_count ?? 0,
        participation: {
          label: participation,
          detail: "Fallback view uses the already-available sector breadth. Open the sector for constituent-level evidence.",
          above_sma50_count: 0,
          above_sma50_pct: breadth,
          positive_count: index.advancing_count ?? 0,
        },
        flow_evidence: {
          label: "Open sector for flow evidence",
          detail: "Delivery and OBV evidence is shown in the sector drill-down.",
          obv_rising_count: 0,
          high_delivery_count: 0,
          bullish_divergence_count: 0,
        },
        rotation_state: state,
        rotation_detail: "Temporary breadth view while the detailed sector service refreshes; no flow data is guessed.",
        leaders: [],
      };
    })
    .sort((a, b) => (b.relative_move_pct ?? -Infinity) - (a.relative_move_pct ?? -Infinity));
  return { as_of: new Date().toISOString(), benchmark: { index_name: "Nifty 50", change_pct: benchmarkChange }, sectors };
}

function SectorCard({
  sector,
  selected,
  onSelect,
  relative,
  windowDays,
}: {
  sector: SectorRadarRow;
  selected: boolean;
  onSelect: () => void;
  relative: SectorRelativeStrengthRow | null;
  windowDays: number | null;
}) {
  const leaders = sector.leaders.map((leader) => leader.symbol).join(" · ");
  const breadth = sector.participation.above_sma50_pct === null
    ? "—"
    : `${sector.participation.above_sma50_pct.toFixed(0)}%`;
  const displayChange = relative?.sector_return_pct ?? sector.change_pct;

  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      className="w-full rounded-2xl text-left transition-transform duration-150 hover:-translate-y-0.5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
      style={{ outlineColor: "var(--accent-up)" }}
    >
      <GlassCard
        glow={selected ? "teal" : "none"}
        className="h-full p-4"
        style={selected ? { borderColor: "var(--accent-up)" } : undefined}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-base font-semibold" style={{ color: "var(--text-primary)" }}>
              {sector.index_name.replace(/^Nifty\s+/i, "")}
            </p>
            <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
              {relative ? `${relative.outperform_streak_days} day outperformance streak` : windowDays === null ? sector.relative_move_label : "Selected-period data unavailable"}
            </p>
          </div>
          <div className="text-right tabular-nums">
            <p className="text-lg font-semibold" style={{ color: (displayChange ?? 0) >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>
              {number(displayChange, "%")}
            </p>
            <p className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
              {relative ? `${relative.days}D vs Nifty ${number(relative.outperformance_pct, "%")}` : windowDays === null ? `vs Nifty ${number(sector.relative_move_pct, "%")}` : `Awaiting ${windowDays}D result`}
            </p>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-2">
          <Badge tone={toneForState(sector.rotation_state)}>{sector.rotation_state}</Badge>
          <Badge tone={toneForParticipation(sector.participation.label)}>{sector.participation.label}</Badge>
        </div>

        <div className="mt-4 grid grid-cols-3 gap-2 text-center text-xs tabular-nums">
          <div className="rounded-lg py-2" style={{ backgroundColor: "var(--accent-dim)" }}>
            <p className="font-semibold" style={{ color: "var(--text-primary)" }}>{breadth}</p>
            <p className="mt-0.5 text-[10px]" style={{ color: "var(--text-secondary)" }}>above 50D</p>
          </div>
          <div className="rounded-lg py-2" style={{ backgroundColor: "var(--accent-dim)" }}>
            <p className="font-semibold" style={{ color: "var(--text-primary)" }}>{sector.flow_evidence.obv_rising_count}</p>
            <p className="mt-0.5 text-[10px]" style={{ color: "var(--text-secondary)" }}>OBV rising</p>
          </div>
          <div className="rounded-lg py-2" style={{ backgroundColor: "var(--accent-dim)" }}>
            <p className="font-semibold" style={{ color: "var(--text-primary)" }}>{sector.flow_evidence.high_delivery_count}</p>
            <p className="mt-0.5 text-[10px]" style={{ color: "var(--text-secondary)" }}>high delivery</p>
          </div>
        </div>

        <p className="mt-3 line-clamp-2 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
          {sector.rotation_detail}
        </p>
        <p className="mt-3 text-xs" style={{ color: "var(--accent-up-text)" }}>
          {leaders ? `Leaders today: ${leaders}` : "Open sector drill-down"}
        </p>
      </GlassCard>
    </button>
  );
}

export function SectorRotationRadar({
  selectedIndexName,
  onSelectIndex,
  fallbackIndices,
}: {
  selectedIndexName: string | null;
  onSelectIndex: (indexName: string) => void;
  fallbackIndices: IndexValue[];
}) {
  const [data, setData] = useState<SectorRotationRadarResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [windowDays, setWindowDays] = useState<5 | 10 | 20 | 60 | 120 | null>(null);
  const [filter, setFilter] = useState<"all" | "outperforming" | "consistent">("all");
  const [relativeResult, setRelativeResult] = useState<{ days: number; rows: SectorRelativeStrengthRow[] } | null>(null);
  const [relativeIssue, setRelativeIssue] = useState<{ days: number; message: string } | null>(null);

  useEffect(() => {
    let active = true;
    getSectorRotationRadar()
      .then((result) => {
        if (!active) return;
        setData(result);
        setError(null);
      })
      .catch((cause) => {
        if (!active) return;
        if (cause instanceof ApiError && cause.status === 404) {
          setData(fallbackRadar(fallbackIndices));
          setError(null);
          return;
        }
        setError(cause instanceof ApiError ? cause.message : "Couldn't load the sector rotation radar.");
      });
    return () => {
      active = false;
    };
  }, [fallbackIndices]);

  useEffect(() => {
    if (windowDays === null) return;
    let active = true;
    getSectorRelativeStrength(windowDays)
      .then((result) => {
        if (!active) return;
        setRelativeResult({ days: windowDays, rows: result.sectors });
        setRelativeIssue(null);
      })
      .catch((cause) => {
        if (!active) return;
        setRelativeIssue({
          days: windowDays,
          message: cause instanceof ApiError ? cause.message : `Couldn't load ${windowDays}D sector performance.`,
        });
      });
    return () => { active = false; };
  }, [windowDays]);

  // A "Today" view deliberately ignores an earlier multi-day response. That
  // avoids a synchronous reset in this effect, which can trigger React's
  // update-depth guard, while preserving the response if the user switches
  // back to that chosen window.
  const selectedRows = windowDays !== null && relativeResult?.days === windowDays ? relativeResult.rows : [];
  const relativeBySector = new Map(selectedRows.map((row) => [row.index_name, row]));
  const visibleSectors = (data?.sectors ?? []).filter((sector) => {
    const relative = relativeBySector.get(sector.index_name);
    if (filter === "all" || windowDays === null) return true;
    if (!relative) return false;
    if (filter === "outperforming") return relative.outperformance_pct > 0;
    return relative.outperformance_pct > 0 && relative.outperform_streak_days >= 3;
  }).sort((a, b) => {
    if (windowDays !== null && selectedRows.length > 0) {
      return (relativeBySector.get(b.index_name)?.outperformance_pct ?? -Infinity) - (relativeBySector.get(a.index_name)?.outperformance_pct ?? -Infinity);
    }
    return (b.relative_move_pct ?? -Infinity) - (a.relative_move_pct ?? -Infinity);
  });
  const selectedLoading = windowDays !== null && relativeResult?.days !== windowDays && relativeIssue?.days !== windowDays;
  const selectedError = windowDays !== null && relativeIssue?.days === windowDays ? relativeIssue.message : null;

  return (
    <section aria-labelledby="sector-rotation-heading">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>
            Sector-first research
          </p>
          <h2 id="sector-rotation-heading" className="mt-1 font-[family-name:var(--font-heading)] text-2xl font-semibold" style={{ color: "var(--text-primary)" }}>
            Sector Rotation Radar
          </h2>
          <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>
            Daily participation evidence first. Open one sector for its Monthly/Weekly structure, major zones and stock drill-down.
          </p>
        </div>
        {data?.benchmark.change_pct !== null && data && (
          <Badge tone="dim">Nifty today {number(data.benchmark.change_pct, "%")}</Badge>
        )}
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2" aria-label="Sector outperformance filters">
        <span className="mr-1 text-xs font-medium" style={{ color: "var(--text-secondary)" }}>Compare with Nifty:</span>
        <button type="button" onClick={() => setWindowDays(null)} className="rounded-full px-3 py-1.5 text-xs font-medium" style={{ backgroundColor: windowDays === null ? "var(--accent-up)" : "var(--accent-dim)", color: windowDays === null ? "var(--accent-contrast)" : "var(--text-primary)" }}>Today</button>
        {([5, 10, 20, 60, 120] as const).map((days) => <button key={days} type="button" onClick={() => setWindowDays(days)} className="rounded-full px-3 py-1.5 text-xs font-medium" style={{ backgroundColor: windowDays === days ? "var(--accent-up)" : "var(--accent-dim)", color: windowDays === days ? "var(--accent-contrast)" : "var(--text-primary)" }}>{days}D</button>)}
        {windowDays !== null && <><span className="mx-1 h-4 w-px" style={{ backgroundColor: "var(--border-default)" }} /><button type="button" onClick={() => setFilter("all")} className="text-xs underline" style={{ color: filter === "all" ? "var(--accent-up-text)" : "var(--text-secondary)" }}>All</button><button type="button" onClick={() => setFilter("outperforming")} className="text-xs underline" style={{ color: filter === "outperforming" ? "var(--accent-up-text)" : "var(--text-secondary)" }}>Outperforming</button><button type="button" onClick={() => setFilter("consistent")} className="text-xs underline" style={{ color: filter === "consistent" ? "var(--accent-up-text)" : "var(--text-secondary)" }}>3+ day streak</button></>}
      </div>

      {selectedLoading && <p className="mb-3 text-xs" style={{ color: "var(--text-secondary)" }}>Loading confirmed {windowDays}D sector returns and re-ranking the cards…</p>}
      {selectedError && <p className="mb-3 text-sm" style={{ color: "var(--down-text)" }}>Selected-period comparison is unavailable: {selectedError}. The cards below still show today&apos;s move; they are not a {windowDays}D result.</p>}

      {error ? (
        <GlassCard>
          <p className="text-sm" style={{ color: "var(--down-text)" }}>{error}</p>
        </GlassCard>
      ) : !data ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true" aria-live="polite">
          {[0, 1, 2, 3, 4, 5].map((key) => (
            <div key={key} className="h-64 animate-pulse rounded-2xl" style={{ backgroundColor: "var(--surface)" }} />
          ))}
        </div>
      ) : data.sectors.length === 0 ? (
        <GlassCard>
          <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
            Sector constituents are not available yet, so the rotation radar cannot make a reliable sector read.
          </p>
        </GlassCard>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {visibleSectors.map((sector) => (
            <SectorCard
              key={sector.index_name}
              sector={sector}
              selected={selectedIndexName === sector.index_name}
              onSelect={() => onSelectIndex(sector.index_name)}
              relative={relativeBySector.get(sector.index_name) ?? null}
              windowDays={windowDays}
            />
          ))}
        </div>
      )}
      <p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>
        “Today” compares the sector&apos;s current move with Nifty 50. The radar is evidence for review, not a trade call or a sector score.
      </p>
    </section>
  );
}
