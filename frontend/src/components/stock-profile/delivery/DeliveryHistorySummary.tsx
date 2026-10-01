"use client";

import { useState } from "react";
import type { DeliveryPctHistory, TrendLabel } from "@/types/stock-profile";

interface SparkPoint {
  key: string;
  label: string;
  value: number | null;
}

function formatWeekEnd(dateStr: string): string {
  const d = new Date(dateStr);
  return Number.isNaN(d.getTime()) ? dateStr : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

function formatMonth(monthStr: string): string {
  const monthKey = monthStr.slice(0, 7);
  const d = new Date(`${monthKey}-01T00:00:00`);
  return Number.isNaN(d.getTime()) ? monthStr : d.toLocaleDateString("en-IN", { month: "short", year: "2-digit" });
}

function bestOf(points: SparkPoint[]): SparkPoint | null {
  let best: SparkPoint | null = null;
  for (const p of points) {
    if (p.value !== null && (best === null || p.value > (best.value as number))) best = p;
  }
  return best;
}

// Continuous opacity scale (not discrete tiers, unlike Volume Activity's
// spike/dry/normal categories) — value maps linearly onto [MIN,MAX]%
// so even the lowest point in the window stays visibly present.
const MIN_OPACITY = 15;
const MAX_OPACITY = 90;

function DeliveryPillStrip({ points, highlightKey }: { points: SparkPoint[]; highlightKey: string | null }) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const max = Math.max(...points.map((p) => p.value ?? 0), 1);
  const active = points.find((p) => p.key === selectedKey) ?? points[points.length - 1] ?? null;

  return (
    <div>
      <div className="flex items-center justify-between text-[10px]" style={{ color: "var(--text-secondary)" }}>
        <span>{points[0]?.label}</span>
        <span>{points[points.length - 1]?.label}</span>
      </div>
      <div className="mt-1 flex gap-1">
        {points.map((p) => {
          const opacity = p.value !== null ? MIN_OPACITY + (p.value / max) * (MAX_OPACITY - MIN_OPACITY) : 8;
          const isBest = p.key === highlightKey;
          const isSelected = p.key === active?.key;
          return (
            <button
              key={p.key}
              type="button"
              onClick={() => setSelectedKey(p.key)}
              onMouseEnter={() => setSelectedKey(p.key)}
              className="h-3 flex-1 rounded-sm"
              style={{
                backgroundColor: `color-mix(in srgb, var(--accent-up) ${opacity}%, var(--surface))`,
                outline: isBest ? "2px solid var(--accent-peak)" : isSelected ? "2px solid var(--text-secondary)" : "1px solid transparent",
                outlineOffset: 1,
              }}
              title={`${p.label}: ${p.value !== null ? `${p.value.toFixed(1)}%` : "—"}`}
            />
          );
        })}
      </div>
      {active && (
        <div className="mt-2 flex items-center justify-between rounded-lg p-2.5" style={{ backgroundColor: "var(--accent-dim)" }}>
          <span className="text-xs font-medium" style={{ color: "var(--text-primary)" }}>
            {active.label}
          </span>
          <span className="text-xs font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
            {active.value !== null ? `${active.value.toFixed(1)}%` : "—"}
          </span>
        </div>
      )}
    </div>
  );
}

function SparkSection({ title, points }: { title: string; points: SparkPoint[] }) {
  const best = bestOf(points);
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
          {title}
        </span>
        {best && (
          <span className="text-[10px] tabular-nums" style={{ color: "var(--accent-up-text)" }}>
            Best: {best.label}, {best.value?.toFixed(1)}%
          </span>
        )}
      </div>
      <div className="mt-1.5">
        {points.length === 0 ? (
          <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
            —
          </span>
        ) : (
          <DeliveryPillStrip points={points} highlightKey={best?.key ?? null} />
        )}
      </div>
    </div>
  );
}

export function DeliveryHistoryHeader({ history, trend }: { history: DeliveryPctHistory; trend: TrendLabel }) {
  const daily = history.daily_60d;
  const current = daily.length > 0 ? daily[daily.length - 1].deliv_pct : null;
  const avg60 = daily.length > 0 ? daily.reduce((sum, d) => sum + d.deliv_pct, 0) / daily.length : null;
  const diff = current !== null && avg60 !== null ? current - avg60 : null;

  return (
    <div>
      {current !== null && avg60 !== null && diff !== null ? (
        <p className="text-sm" style={{ color: "var(--text-primary)" }}>
          Latest confirmed delivery is{" "}
          <span className="font-medium tabular-nums" style={{ color: "var(--accent-up-text)" }}>
            {current.toFixed(1)}%
          </span>
          , against a 60-day average of{" "}
          <span className="font-medium tabular-nums">{avg60.toFixed(1)}%</span> (
          <span
            className="font-medium tabular-nums"
            style={{ color: diff >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}
          >
            {diff >= 0 ? "+" : ""}
            {diff.toFixed(1)} pts
          </span>
          ). Trend: <span className="font-medium">{trend.label}</span>.
        </p>
      ) : (
        <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
          Not enough delivery history to summarize.
        </p>
      )}

      {history.best_day_this_month && (
        <p className="mt-2 text-xs">
          <span style={{ color: "var(--text-secondary)" }}>Best day this month: </span>
          <span className="font-medium tabular-nums" style={{ color: "var(--accent-up-text)" }}>
            {history.best_day_this_month.date} · {history.best_day_this_month.deliv_pct}%
          </span>
        </p>
      )}
    </div>
  );
}

export function WeeklyDeliverySpark({ history }: { history: DeliveryPctHistory }) {
  const points: SparkPoint[] = history.weekly_12w.map((w) => ({
    key: w.week_end,
    label: formatWeekEnd(w.week_end),
    value: w.deliv_pct,
  }));
  return <SparkSection title="Weekly (12w)" points={points} />;
}

export function MonthlyDeliverySpark({ history }: { history: DeliveryPctHistory }) {
  const points: SparkPoint[] = history.monthly_12m.map((m) => ({
    key: m.month,
    label: formatMonth(m.month),
    value: m.deliv_pct,
  }));
  return <SparkSection title="Monthly (12m)" points={points} />;
}
