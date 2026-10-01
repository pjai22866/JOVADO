"use client";

import { useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { SeasonalityMonth } from "@/types/stock-profile";

// Directly ported from AccumulationDistributionCalendar.tsx's interaction
// pattern (click/hover to select, color-mix intensity, outline on active
// cell, detail panel below) — reused deliberately, not rebuilt, per the
// approved design. Two differences: strength is a continuous function of
// |avg_return| here (that component's signal was categorical, ours isn't),
// and the default-active cell is the current month rather than "most
// recent day", which doubles as the "current month outlined distinctly"
// requirement for free.

function cellColor(avgReturn: number): string {
  return avgReturn >= 0 ? "var(--accent-up)" : "var(--down)";
}

function cellStrength(avgReturn: number): number {
  return Math.min(90, 15 + Math.abs(avgReturn) * 8);
}

export function SeasonalityHeatmap({ months, currentMonth }: { months: SeasonalityMonth[]; currentMonth: number }) {
  const [selectedMonth, setSelectedMonth] = useState<number>(currentMonth);

  if (months.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough seasonality history yet.
      </p>
    );
  }

  const sorted = [...months].sort((a, b) => a.month - b.month);
  const active = sorted.find((m) => m.month === selectedMonth) ?? sorted[0];
  const activeTone: BadgeTone = active.avg_return >= 0 ? "up" : "down";

  return (
    <div>
      {/* Grid, not flex-wrap: 12 is a fixed count, so equal-width columns
          stretch across the full card width. flex-wrap with fixed-size
          cells (the AccumulationDistributionCalendar pattern this was
          modeled on) left-packs and wraps instead, leaving empty space on
          the right — fine for a variable, open-ended day count, wrong for
          a fixed 12-month row. Cell height/rounding/border matches
          YearByYearPills' compact pill treatment (h-12, rounded-xl,
          border) — same "compact card" family, not the bulkier
          aspect-square boxes this had before. */}
      <div className="grid grid-cols-12 gap-1.5">
        {sorted.map((m) => {
          const isActive = active.month === m.month;
          const isCurrent = m.month === currentMonth;
          const strength = cellStrength(m.avg_return);
          return (
            <button
              key={m.month}
              type="button"
              onClick={() => setSelectedMonth(m.month)}
              onMouseEnter={() => setSelectedMonth(m.month)}
              className="flex h-12 w-full flex-col items-center justify-center rounded-xl border text-[10px] font-medium"
              style={{
                backgroundColor: `color-mix(in srgb, ${cellColor(m.avg_return)} ${strength}%, var(--surface))`,
                borderColor: `color-mix(in srgb, ${cellColor(m.avg_return)} 35%, var(--border))`,
                color: strength > 50 ? "var(--bg)" : "var(--text-primary)",
                outline: isActive ? "2px solid var(--accent-peak)" : isCurrent ? "1.5px solid var(--text-secondary)" : "1px solid transparent",
                outlineOffset: 1,
              }}
              title={`${m.month_name}: ${m.avg_return >= 0 ? "+" : ""}${m.avg_return.toFixed(1)}%`}
            >
              <span>{m.month_name}</span>
              <span className="mt-0.5 font-semibold">
                {m.avg_return >= 0 ? "+" : ""}
                {m.avg_return.toFixed(1)}%
              </span>
            </button>
          );
        })}
      </div>

      <div className="mt-4 rounded-lg p-3" style={{ backgroundColor: "var(--accent-dim)" }}>
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium" style={{ color: "var(--text-primary)" }}>
            {active.month_name}
            {active.month === currentMonth && (
              <span className="ml-1.5" style={{ color: "var(--text-secondary)" }}>
                (current)
              </span>
            )}
          </span>
          <div className="flex items-center gap-2">
            {active.sample_tier && (
              <Badge tone={active.sample_tier === "ESTABLISHED" ? "up" : active.sample_tier === "PROVISIONAL" ? "warning" : "dim"}>
                {active.sample_tier}
              </Badge>
            )}
            <Badge tone={activeTone}>
              {active.avg_return >= 0 ? "+" : ""}
              {active.avg_return.toFixed(1)}%
            </Badge>
          </div>
        </div>
        <div className="mt-2 grid grid-cols-3 gap-2 text-xs">
          <div>
            <div style={{ color: "var(--text-secondary)" }}>Return</div>
            <div className="font-medium tabular-nums" style={{ color: activeTone === "up" ? "var(--accent-up-text)" : "var(--down-text)" }}>
              {active.avg_return >= 0 ? "+" : ""}
              {active.avg_return.toFixed(2)}%
            </div>
          </div>
          <div>
            <div style={{ color: "var(--text-secondary)" }}>Win rate</div>
            <div className="font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
              {active.win_rate.toFixed(0)}%
            </div>
          </div>
          <div>
            <div style={{ color: "var(--text-secondary)" }}>Completed samples</div>
            <div className="font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
              {active.years}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
