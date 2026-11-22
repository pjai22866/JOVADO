"use client";

import { useMemo, useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { AccumulationDistributionDay } from "@/types/stock-profile";

type Signal = AccumulationDistributionDay["signal"];

const SIGNAL_TONE: Record<Signal, BadgeTone> = {
  Accumulation: "up",
  Distribution: "down",
  "Weak Up": "dim",
  "Weak Down": "dim",
  Neutral: "neutral",
};

const CELL_COLOR: Record<Signal, string> = {
  Accumulation: "var(--accent-up)",
  Distribution: "var(--down)",
  "Weak Up": "var(--accent-up)",
  "Weak Down": "var(--down)",
  Neutral: "var(--text-secondary)",
};

const CELL_STRENGTH: Record<Signal, number> = {
  Accumulation: 85,
  Distribution: 85,
  "Weak Up": 35,
  "Weak Down": 35,
  Neutral: 18,
};

function shortDate(dateStr: string): string {
  const d = new Date(dateStr);
  return Number.isNaN(d.getTime()) ? dateStr : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

function dayOfMonth(dateStr: string): string {
  const d = new Date(dateStr);
  return Number.isNaN(d.getTime()) ? dateStr.slice(-2) : String(d.getDate());
}

export function AccumulationDistributionCalendar({ days }: { days: AccumulationDistributionDay[] }) {
  const [selectedDate, setSelectedDate] = useState<string | null>(null);

  // Backend returns most-recent-first (built for the old newest-at-top
  // table). The grid reads left-to-right as a timeline, so it needs
  // oldest-to-newest order — without this reversal the day numbers count
  // down instead of up (e.g. 7, 6, 5, 4, 3, 31, 30...).
  const chronological = useMemo(() => [...days].reverse(), [days]);

  if (chronological.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough delivery history for the last 15 days.
      </p>
    );
  }

  const active = chronological.find((d) => d.date === selectedDate) ?? chronological[chronological.length - 1];

  return (
    <div>
      <div className="flex items-center justify-between text-[10px]" style={{ color: "var(--text-secondary)" }}>
        <span>{shortDate(chronological[0].date)}</span>
        <span>{shortDate(chronological[chronological.length - 1].date)}</span>
      </div>

      {/* Grid with a column count matching the actual day count, not
          flex-wrap: fixed-size flex children left-pack and wrap instead
          of stretching, leaving empty space when the row doesn't divide
          evenly — same bug as the Seasonality heatmap was built with, and
          fixed the same way here for consistency between the two. */}
      <div className="mt-1.5 grid gap-1.5" style={{ gridTemplateColumns: `repeat(${chronological.length}, minmax(0, 1fr))` }}>
        {chronological.map((d) => {
          const isActive = active.date === d.date;
          const strength = CELL_STRENGTH[d.signal];
          return (
            <button
              key={d.date}
              type="button"
              onClick={() => setSelectedDate(d.date)}
              onMouseEnter={() => setSelectedDate(d.date)}
              className="flex aspect-square w-full flex-col items-center justify-center rounded text-[10px] font-medium"
              style={{
                backgroundColor: `color-mix(in srgb, ${CELL_COLOR[d.signal]} ${strength}%, var(--surface))`,
                color: strength > 50 ? "var(--bg)" : "var(--text-primary)",
                outline: isActive ? "2px solid var(--accent-peak)" : "1px solid transparent",
                outlineOffset: 1,
              }}
              title={`${d.date}: ${d.signal}`}
            >
              {dayOfMonth(d.date)}
            </button>
          );
        })}
      </div>

      <div className="mt-4 rounded-lg p-3" style={{ backgroundColor: "var(--accent-dim)" }}>
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium" style={{ color: "var(--text-primary)" }}>
            {active.date}
          </span>
          <Badge tone={SIGNAL_TONE[active.signal]}>{active.signal}</Badge>
        </div>
        <div className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
          <div>
            <div style={{ color: "var(--text-secondary)" }}>Price Δ</div>
            <div
              className="font-medium tabular-nums"
              style={{ color: active.price_change >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}
            >
              {active.price_change >= 0 ? "+" : ""}
              {active.price_change.toFixed(2)}
            </div>
          </div>
          <div>
            <div style={{ color: "var(--text-secondary)" }}>Deliv %</div>
            <div className="font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
              {active.deliv_pct.toFixed(1)}%
            </div>
          </div>
          <div>
            <div style={{ color: "var(--text-secondary)" }}>Vol Ratio</div>
            <div className="font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
              {active.vol_ratio.toFixed(2)}x
            </div>
          </div>
          <div>
            <div style={{ color: "var(--text-secondary)" }}>Deliv Vol</div>
            <div className="font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
              {active.deliv_vol_lakhs == null ? "Unavailable" : `${active.deliv_vol_lakhs.toFixed(1)}L`}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
